"""sessions_proxy.py (web/routes): the sessions manager's pages under `/sessions/`, for the board's owner alone.

    GET|HEAD|POST /sessions/<path>      is passed on as <path> to the manager's private HTTPS listener ([sessions_proxy], core/sessions_proxy_config.py)

The board's own browser sign-in says who is calling (or, when that names nobody, the sala app's cookie, which sala's verify answers: web/sala_owner.py), so the check is made here and not at the edge (the edge's `forward_auth` answers a connector's bearer token, never a browser's cookie).
  * signed out: a browser is sent to the sign-in and comes back to the address it asked for, a script gets the plain 401 (`_ui_guard`'s rule);
  * signed in and not the board's owner (`members.is_admin_email`: the people who run the board; on a board of several members that is the first one unless `admin = true` marks others): 403;
  * the owner: the request goes on with two headers the manager trusts, `X-Forwarded-User: <the owner's sign-in address>` and `X-Stackshot-Proxy-Key: <the key>`. The key is read from
    `key_file` and read again whenever the file's modification time (or size, or identity) changes, so a rotation needs no restart. A missing, unreadable, empty or too weak file
    answers 403 for every request and the key header is never sent empty. The key is never logged, never put in an answer and never kept anywhere but in this module's memory.

How the request is passed on (what a strip-prefix reverse proxy does, and what the manager's own docs ask for under a path prefix): `/sessions` is taken off the path; the query is kept;
the connection goes to the address in `url` with the certificate name in `host` as the TLS server name and as `Host`, and the certificate is always checked; the caller's own cookies and
authorization never leave this server (only a short list of request headers go: see FORWARD); a POST's `Origin` is checked against the `Host` the browser used (a cross-site POST is a 403) and
then put in the manager's own name, which is what the manager compares it with; the answer is streamed as it arrives, so the live event stream is never held back; `Set-Cookie` and the
connection headers of the answer are dropped. `/sessions/api/upload` (the page's attachment) is the exception to the 1 MiB cap: it goes through the relay, the body streamed both ways and counted against the relay's cap. The terminal is not reachable: `/sessions/tty...` and `/sessions/terminal...` are a 404 before anything is sent.

Standard shapes: an address that is no browser's (a dot segment, an empty part, a backslash, an encoded slash, dot or NUL) is a 404, as for a board's address (web/app.py BoardAddress).
"""
from __future__ import annotations

import os
import ssl
import sys
import threading
from functools import lru_cache
from typing import Any
from urllib.parse import quote, unquote, urlsplit

from starlette.requests import Request
from starlette.responses import PlainTextResponse, RedirectResponse, Response, StreamingResponse

from stackshot.core import frontdoor_files as _files
from stackshot.core import members as _members
from stackshot.core import readonly as _ro
from stackshot.core import sessions_proxy_config as _conf
from stackshot.web import sala_owner as _sala
from stackshot.web.auth import signin as _signin

PREFIX = "/sessions"
MAX_BODY = 1 << 20      # a send or a dialog answer is text: a request body above 1 MiB is refused
UPLOAD_PATH = "/api/upload"      # the one address under /sessions/ whose body is a file: it goes through the relay (web/sala_relay.py), the others are text and keep the 1 MiB cap
METHODS = ("GET", "HEAD", "POST")
_NO_STORE = {"Cache-Control": "no-store"}
FORWARD = ("accept", "accept-encoding", "accept-language", "cache-control", "content-type", "if-modified-since", "if-none-match", "if-range", "last-event-id", "pragma", "range", "user-agent")
_DROP_ANSWER = frozenset({"connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te", "trailer", "transfer-encoding", "upgrade", "set-cookie", "server"})
_REFUSED_FIRST = frozenset({"tty", "terminal"})      # the terminal's two addresses: never passed on
KEY_HEADER = "X-Stackshot-Proxy-Key"
USER_HEADER = "X-Forwarded-User"
PREFIX_HEADER = "X-Forwarded-Prefix"      # tells the manager where its pages are mounted, so it builds its links under /sessions


class _Key:
    """The shared key, read again when its file changes. Fails closed: whatever is wrong with the file is an empty value, and the reason (never the value) is logged once per change."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._stamp: Any = None
        self._value = ""

    def get(self, path: str) -> str:
        p = os.path.expanduser(path)
        try:
            st = os.stat(p)
            stamp: Any = (p, st.st_mtime_ns, st.st_size, st.st_ino)
        except OSError as e:
            stamp = (p, "missing")
            with self._lock:
                if stamp != self._stamp:
                    print(f"sessions_proxy: key_file {p} cannot be read ({e.strerror or type(e).__name__}): /sessions/ answers 403", file=sys.stderr, flush=True)
                self._stamp, self._value = stamp, ""
            return ""
        with self._lock:
            if stamp == self._stamp:
                return self._value
        try:
            value = _files.read_secret(p, "key_file")
            if not value.isascii() or any(c.isspace() for c in value):
                raise _files.FileError(f"key_file {p} has an unusable value (white space or a character outside ASCII)")
        except _files.FileError as e:
            print(f"sessions_proxy: {e}: /sessions/ answers 403", file=sys.stderr, flush=True)
            value = ""
        with self._lock:
            self._stamp, self._value = stamp, value
        return value


KEY = _Key()


def is_owner(address: str) -> bool:
    """Whether the signed-in `address` is one of the people who run this board (`members.is_admin_email`); False for no address."""
    return bool(address) and _members.is_admin_email(address)


def link_wanted() -> bool:
    """Whether a page may offer the Sessions link at all: the table names a usable listener."""
    return _conf.settings().enabled


def _text(status: int, text: str) -> Response:
    return PlainTextResponse(text, status_code=status, headers=_NO_STORE)


def _upstream_path(request: Request) -> str | None:
    """The path to ask the manager for (the request's own raw path without `/sessions`, always starting with `/`), or None for an address no browser sends or one that must not be passed on."""
    raw = request.scope.get("raw_path")
    raw_path = (raw.decode("latin-1") if isinstance(raw, (bytes, bytearray)) else quote(request.url.path, safe="/%:@!$&'()*+,;=~-._")).split("?", 1)[0]
    if not raw_path.startswith(PREFIX + "/"):
        return None
    rest = raw_path[len(PREFIX):]
    low = rest.lower()
    if "%2f" in low or "%5c" in low or "%2e" in low or "%00" in low or "\\" in rest or any(ord(c) < 32 or ord(c) == 127 for c in unquote(rest)):
        return None
    parts = unquote(rest).split("/")[1:]
    if any(p in (".", "..") for p in parts) or any(p == "" for p in parts[:-1]):
        return None
    if parts and parts[0].lower() in _REFUSED_FIRST:
        return None
    return rest


@lru_cache(maxsize=4)
def _ssl_context(cert_file: str) -> ssl.SSLContext:
    """The default verifying context (the system's authorities, or the file SSL_CERT_FILE names): a name that does not match, an expired or an unknown certificate fails the connection."""
    ctx = ssl.create_default_context()
    ctx.check_hostname = True
    ctx.verify_mode = ssl.CERT_REQUIRED
    return ctx


def _forward_headers(request: Request, s: _conf.Settings, who: str, key: str) -> dict[str, str]:
    h = {k: v for k, v in ((n, request.headers.get(n)) for n in FORWARD) if v}
    h["host"] = s.host
    h[USER_HEADER] = who
    h[KEY_HEADER] = key
    h[PREFIX_HEADER] = PREFIX      # always ours: a value the browser sent is not in FORWARD and never goes on
    if request.headers.get("origin"):
        h["origin"] = f"https://{s.host}"
    return h


def _answer_headers(headers: Any, s: _conf.Settings) -> dict[str, str]:
    out: dict[str, str] = {}
    for k, v in headers.items():
        if k.lower() in _DROP_ANSWER:
            continue
        if k.lower() == "location":
            own = f"https://{s.host}"
            if v == own or v.startswith(own + "/"):
                v = PREFIX + (v[len(own):] or "/")
        out[k] = v
    return out


def _cross_origin(request: Request) -> bool:
    """A write (any method but GET and HEAD) with no Origin, with `null`, or with an Origin that is not this server's own host: refused before it is passed on (the manager checks the Origin against its own name, which this proxy sets, so the check that matters is made here). GET and HEAD need none."""
    origin = request.headers.get("origin")
    if not origin:
        return request.method not in ("GET", "HEAD")
    if origin == "null":
        return True
    return urlsplit(origin).netloc.lower() != (request.headers.get("host") or "").lower()


async def proven_address(request: Request, script: bool = False) -> tuple[str, Response | None]:
    """(the address that is calling, None), or ("", the answer to give instead). The board's own sign-in says who; when that names nobody and the sala app's cookie is here, sala says who it is (an app's
    request is never sent to the sign-in page: 401, or 503 when sala did not answer). `script` marks a route that is only ever called by a script (the app's root calls): never the sign-in page either."""
    who = _signin._ui_signed_address(request)
    sala_cookie = _sala.cookie_of(request) if not who and _sala.enabled() else None
    if sala_cookie is not None:
        v = await _sala.verify(sala_cookie)
        if v.kind == "down":
            return "", PlainTextResponse("sala did not answer", status_code=503, headers={**_NO_STORE, "Retry-After": str(_sala.RETRY_AFTER_SECONDS), _sala.UNREACHABLE_HEADER[0]: _sala.UNREACHABLE_HEADER[1]})
        if v.kind == "no":
            return "", _text(401, "signed out: open the app to sign in again")
        who = v.email
    if not who:
        if script or not _signin._ui_is_navigation(request):
            return "", _text(401, "signed out: open the board in the browser to sign in again")
        nxt = request.url.path + (("?" + request.url.query) if request.url.query else "")
        return "", RedirectResponse("/ui/login?next=" + quote(nxt, safe=""), status_code=302, headers=_NO_STORE)
    return who, None


def _relay_settings(s: _conf.Settings) -> Any:
    """The relay's settings for a call of the sessions page: the `[sala_app]` limits when that table is on, else the defaults, always the address, name and key of `[sessions_proxy]`."""
    from stackshot.core import sala_app_config as _ac
    a = _ac.settings()
    return a if a.enabled else _ac.Settings(True, s.url, s.host, s.key_file)


async def sessions(request: Request) -> Response:
    s = _conf.settings()
    if not s.enabled:
        return _text(404, "not found")
    who, early = await proven_address(request)
    if early is not None:
        return early
    if not is_owner(who):
        return _text(403, "forbidden")
    if _ro.is_read_only():
        return _text(503, _ro.REFUSAL)
    if request.method not in METHODS:
        return PlainTextResponse("method not allowed", status_code=405, headers={**_NO_STORE, "Allow": ", ".join(METHODS)})
    if request.url.path == PREFIX:
        return RedirectResponse(PREFIX + "/" + (("?" + request.url.query) if request.url.query else ""), status_code=302, headers=_NO_STORE)
    path = _upstream_path(request)
    if path is None:
        return _text(404, "not found")
    key = KEY.get(s.key_file)
    if not key or not who.isprintable():
        return _text(403, "forbidden")
    if _cross_origin(request):
        return _text(403, "cross-origin request refused")
    if path == UPLOAD_PATH:      # the page's attachment: one POST of a file (and its GET), streamed by the relay, never held, up to the relay's own cap
        from stackshot.web import sala_relay as _relay      # here, not at the top: that module imports this one
        route = _relay.Route(headers=((USER_HEADER, who), (PREFIX_HEADER, PREFIX)), own_origin=True)
        return await _relay.relay(request, path, route, _relay_settings(s))
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > MAX_BODY:
        return _text(413, "request too large")
    body = await request.body() if request.method == "POST" else b""
    if len(body) > MAX_BODY:
        return _text(413, "request too large")
    import httpx2 as httpx      # installed with the `server` extra, as the front door needs it
    url = s.url + path + (("?" + request.url.query) if request.url.query else "")
    streaming = path.rstrip("/").endswith("/stream")      # a live stream has no read limit; every other call has the configured one
    timeout = httpx.Timeout(s.timeout_seconds, read=None if streaming else s.timeout_seconds)
    client = httpx.AsyncClient(trust_env=False, follow_redirects=False, timeout=timeout, verify=_ssl_context(os.environ.get("SSL_CERT_FILE", "")))
    try:
        req = client.build_request(request.method, url, headers=_forward_headers(request, s, who, key), content=body or None, extensions={"sni_hostname": s.host})
        resp = await client.send(req, stream=True)
    except Exception as e:  # noqa: BLE001  (a connection, certificate or timeout failure: one sentence, the class only)
        await client.aclose()
        print(f"sessions_proxy: the sessions manager did not answer ({e.__class__.__name__})", file=sys.stderr, flush=True)
        return _text(502, "the sessions manager did not answer")

    async def chunks():
        try:
            async for part in resp.aiter_raw():
                yield part
        finally:
            await resp.aclose()
            await client.aclose()

    headers = _answer_headers(resp.headers, s)
    if request.method == "HEAD":
        await resp.aclose()
        await client.aclose()
        return Response(status_code=resp.status_code, headers=headers)
    return StreamingResponse(chunks(), status_code=resp.status_code, headers=headers)


def register(mcp: Any) -> None:
    """Add the routes, before the catch-all of board_pages. The bare `/sessions` and everything under it. Always registered: with no `[sessions_proxy]` table they answer 404, so a config change needs no restart."""
    mcp.custom_route("/sessions", methods=["GET", "HEAD", "POST"])(sessions)      # literal paths and methods: tests/read_only_scenario.py reads each route's declared methods from these lines
    mcp.custom_route("/sessions/{rest:path}", methods=["GET", "HEAD", "POST"])(sessions)
