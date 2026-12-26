"""local_socket.py: the board server on a Unix socket (`[server] socket`, off by default) and how the services on this machine reach it.

With the key set the server listens on that socket in place of its TCP port, in a folder only its own account can enter (0700, made at start). `[server] port` stays set: it is
still the number that names the board in this config (the front door's loopback `url`, the splitter's routes), and nothing listens on it. A reader is told the url as before and
asks `of(url)` for the socket behind it: the own board's `[server] socket`, or the `socket` of the `[[frontdoor.backends]]` board on the url's port. "" = TCP, as ever.
A brain stays on TCP (`gbrain serve` takes a port only)."""
from __future__ import annotations

import http.client
import os
import re
import socket
import stat
import sys
import urllib.request
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from stackshot.core import config as _cfg

LOOPBACK = ("127.0.0.1", "::1", "localhost")
_MAX_BYTES = 107                 # sun_path of a Unix socket address on Linux, less its ending zero
_PLAIN = re.compile(r"[A-Za-z0-9_./@+:,=-]+")      # the path is written into the Caddyfile and into a unit's shell line, so it needs no quoting in either


def problem(path: str) -> str:
    """Why `path` (expanded) cannot be a socket's, "" when it can."""
    if not os.path.isabs(path):
        return "is not an absolute path"
    if len(os.fsencode(path)) > _MAX_BYTES:
        return f"is longer than the {_MAX_BYTES} bytes a Unix socket's path may have"
    if not _PLAIN.fullmatch(path):
        return "holds a character other than letters, digits and _ . / @ + : , = -"
    return ""


def path_of(value: Any) -> str:
    """A configured socket value as a path, "" for none."""
    return os.path.expanduser(value.strip()) if isinstance(value, str) and value.strip() else ""


def own(cfg: dict[str, Any] | None = None) -> str:
    """The path of `[server] socket`, "" when the server listens on TCP."""
    return path_of(_cfg.get("server", "socket", cfg=cfg))


def beside(mine: str, name: str) -> str:
    """The socket of the board `name` made beside one that listens on `mine`: in the same folder, "" when `mine` is."""
    return os.path.join(os.path.dirname(mine), f"board-{name}.sock") if mine else ""


def _port(url: str) -> int | None:
    try:
        u = urlsplit(url)
        return u.port if u.scheme == "http" and (u.hostname or "").lower() in LOOPBACK else None
    except ValueError:
        return None


def of(url: str, cfg: dict[str, Any] | None = None) -> str:
    """The socket that the plain-http loopback `url` is reached through, "" for TCP."""
    port = _port(url)
    if port is None:
        return ""
    mine = own(cfg)
    if mine and str(_cfg.get("server", "port", cfg=cfg)) == str(port):
        return mine
    for table, default in (("frontdoor", 8020), ("frontdoor_signin", 8021)):      # the defaults of their listen_port
        path = path_of(_cfg.get(table, "socket", cfg=cfg))
        if path and str(_cfg.get(table, "listen_port", cfg=cfg) or default) == str(port):
            return path
    rows = _cfg.get("frontdoor", "backends", cfg=cfg)
    for r in rows if isinstance(rows, list) else []:
        if isinstance(r, dict) and r.get("kind", "board") == "board" and _port(str(r.get("url") or "")) == port:
            return path_of(r.get("socket"))
    return ""


def distrust(path: str) -> str:
    """Why a client sends nothing over the socket at `path`, "" when it may: another account that can write to its folder, or to a folder above it, can put a socket of its own there.
    The path is walked one name at a time, so every folder it passes through is checked, those of each link in a chain of links included: it belongs to this account or root (a link's
    owner too) and is closed to writing by group and others. A sticky folder such as /tmp passes, since no other account can replace an entry there, unless the socket or a link to it
    stands in it."""
    mine = (os.geteuid(), 0)
    at, todo, links = "/", list(Path(os.path.abspath(path)).parts[1:]), 0
    try:
        while todo:
            name = todo.pop(0)
            st = os.stat(at)
            if st.st_uid not in mine:
                return f"{at} belongs to another account"
            if st.st_mode & 0o022 and (not todo or not st.st_mode & stat.S_ISVTX):
                return f"{at} is writable by other accounts"
            entry = os.path.normpath(os.path.join(at, name))      # `at` holds no link, so `..` of a link's target is the folder above
            try:
                there = os.lstat(entry)
            except FileNotFoundError:
                if todo:
                    raise
                break                                             # no socket yet: the connection fails by itself
            if stat.S_ISLNK(there.st_mode):
                if there.st_uid not in mine:
                    return f"{entry} belongs to another account"
                links += 1
                if links > 40:
                    return f"the folders of {path} cannot be checked (too many links)"
                target = Path(os.readlink(entry))
                if target.is_absolute():
                    at = "/"
                todo[:0] = target.parts[1 if target.is_absolute() else 0:]
            elif todo:
                if there.st_uid not in mine:
                    return f"{entry} belongs to another account"
                at = entry
    except OSError as e:
        return f"the folders of {path} cannot be checked ({e.strerror})"
    return ""


class Connection(http.client.HTTPConnection):
    """An HTTP connection over the Unix socket `path`; `host` and `port` only fill the Host header."""

    def __init__(self, path: str, host: str, port: int | None = None, timeout: float | None = None):
        super().__init__(host, port, timeout=timeout)
        self.path = path

    def connect(self) -> None:
        if why := distrust(self.path):
            raise OSError(f"nothing is sent over the socket {self.path}: {why}")
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        if isinstance(self.timeout, (int, float)):
            self.sock.settimeout(self.timeout)
        self.sock.connect(self.path)


class _Handler(urllib.request.HTTPHandler):
    def __init__(self, path: str):
        super().__init__()
        self.path = path

    def http_open(self, req):
        return self.do_open(lambda host, **kw: Connection(self.path, host, **kw), req)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def urlopen(req: urllib.request.Request | str, timeout: float, cfg: dict[str, Any] | None = None, path: str = ""):
    """`urllib.request.urlopen`, over `path` or the socket `of` names for the address, else TCP. Over a socket a 3xx is an HTTPError: nothing follows it, so no token is carried on."""
    path = path or of(req if isinstance(req, str) else req.full_url, cfg)
    if not path:
        return urllib.request.urlopen(req, timeout=timeout)
    return urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect, _Handler(path)).open(req, timeout=timeout)


def transport(path: str, **options: Any) -> Any:
    """The httpx2 transport over the socket at `path`, which sends no request while `distrust` names a reason."""
    import httpx2       # installed with the `server` extra, as every caller of this needs it

    class Checked(httpx2.AsyncHTTPTransport):
        async def handle_async_request(self, request):
            if why := distrust(path):
                raise httpx2.ConnectError(f"nothing is sent over the socket {path}: {why}", request=request)
            return await super().handle_async_request(request)
    return Checked(uds=path, **options)


def mounts(urls: list[str], cfg: dict[str, Any] | None = None, **options: Any) -> dict[str, Any]:
    """The `mounts=` of an httpx2.AsyncClient that asks `urls`: a socket transport for each address that has one."""
    out: dict[str, Any] = {}
    for url in urls:
        if path := of(url, cfg):
            out[f"http://{urlsplit(url).netloc}"] = transport(path, **options)
    return out


class Refused(Exception):
    """The server does not start on this socket."""


def listen(path: str, key: str = "[server] socket") -> socket.socket:
    """Bind and listen on `path`: its folder is made 0700 when missing and must be this account's alone, the folders above it must be what a client sends over (`distrust`), and a
    socket file that nothing listens on is replaced."""
    if why := problem(path):
        raise Refused(f"{key} {path} {why}")
    folder = Path(path).parent
    for missing in reversed([f for f in (folder, *folder.parents) if not f.exists()]):
        missing.mkdir(mode=0o700, exist_ok=True)          # the parents too: under a umask of 002 they would else be writable by the group
    st = folder.stat()
    if st.st_uid != os.geteuid() or st.st_mode & 0o077:
        raise Refused(f"the folder {folder} of {key} must belong to this account and be closed to group and others (chmod 700)")
    if why := distrust(path):
        raise Refused(f"{key} {path}: {why}, so no client would send anything over it")
    try:
        there = os.lstat(path)
    except FileNotFoundError:
        there = None
    if there is not None:
        if not stat.S_ISSOCK(there.st_mode):
            raise Refused(f"{key} {path} exists and is not a socket")
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as probe:
            probe.settimeout(2)
            try:
                probe.connect(path)
            except ConnectionRefusedError:
                os.unlink(path)
            else:
                raise Refused(f"socket {path} is taken, most likely by another stackshot server")
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        sock.bind(path)
        os.chmod(path, 0o600)
        sock.listen(2048)
    except OSError:
        sock.close()
        raise
    return sock


def take(path: str) -> socket.socket:
    """`listen` for the server's start: a refusal, or a [server] host that is not a loopback address, exits 1 with one line."""
    try:
        if str(_cfg.CFG["server"]["host"]).strip().lower() not in LOOPBACK:
            raise Refused("with [server] socket set, [server] host must be a loopback address, which the services on this machine are told")
        return listen(path)
    except (Refused, OSError) as e:
        print(f"stackshot: not started: {e}; config {_cfg.PATH}; nothing was touched.", file=sys.stderr, flush=True)
        sys.exit(1)


def wrap(mcp: Any, address: tuple[str, int] | None = None) -> None:
    """With `address` given, or `[server] socket` set, make `mcp`'s HTTP app a `UnixPeer` one; nothing without them."""
    if address is None and own():
        address = (str(_cfg.CFG["server"]["host"]), int(_cfg.CFG["server"]["port"]))
    if address:          # the outermost wrapper: every guard inside it sees the caller's address
        plain = mcp.http_app
        mcp.http_app = lambda *a, **kw: UnixPeer(plain(*a, **kw), address)


class UnixPeer:
    """The outermost ASGI wrapper of a server on a socket. A socket has no peer address, so a caller is taken for the loopback address (only this account reaches the socket),
    and X-Forwarded-For and X-Forwarded-Proto from the proxy in front are honored exactly as uvicorn honors them on the loopback port."""

    def __init__(self, app: Any, address: tuple[str, int]):
        from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware
        self.inner, self.address = app, address
        self.proxied = ProxyHeadersMiddleware(app, trusted_hosts="127.0.0.1")

    def __getattr__(self, name: str) -> Any:
        return getattr(self.inner, name)

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope["type"] == "lifespan":
            return await self.inner(scope, receive, send)
        scope["client"], scope["server"] = ("127.0.0.1", 0), self.address
        await self.proxied(scope, receive, send)
