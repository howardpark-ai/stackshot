"""frontdoor_splitter_config.py: the `[frontdoor_splitter]` table, read and judged in one place.

The splitter is a Caddy reverse proxy on the board's machine that takes the port the board listened on before it moved behind the front door: a call to
the MCP path is checked by the sign-in service (`forward_auth`) and goes to the front door, everything else goes to the board. `install.sh units`
renders its unit and its Caddyfile (`units/stackshot-splitter.*.in`) from these settings, and `stackshot/frontdoor/splitter.py` holds the unit to
them at every start.

    settings, problems = parse(cfg)
    why = blocking(settings, cfg)       # why the splitter is neither rendered nor started ([] when it is)
    fill = values(settings, cfg)        # what the two templates are filled with; call it only when `why` is empty

The one thing these checks protect is the board's port: a splitter whose port is the one `[server] port` gives the board is never rendered and never
started, so a config that was put back after a switch cannot let the splitter take that port again, after a reboot either.

The values are text and numbers only: this module opens no network connection, and imports nothing but the config modules and the board names (core/board_addresses.py reads the one small file of the boards' names, beside the members file).
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import Any

from urllib.parse import urlsplit

from stackshot.core import board_addresses as _addresses
from stackshot.core import board_names as _names
from stackshot.core import config as _cfg
from stackshot.core import frontdoor_config as _door, frontdoor_signin_config as _signin, local_socket as _local

TABLE = "frontdoor_splitter"
DEFAULT_CADDY = "/usr/bin/caddy"
MCP_PATH = "/mcp"                               # the front door serves this path and no other, so the splitter sends this one to it
APP_PORTS = range(1024, 65536)                  # the ports `app_listen_port` may take
_HOST = re.compile(r"[A-Za-z0-9.:-]+")          # a listen host that can be written into a unit and a Caddyfile as it is
_PROGRAM = re.compile(r"/[A-Za-z0-9._+/-]+")    # a program's path that a unit can name as it is: absolute, no space, quote or %
_LOCAL = frozenset({"127.0.0.1", "::1", "localhost"})   # the hosts a board's url may name: the splitter proxies to this machine only


@dataclass(frozen=True)
class Settings:
    present: bool                    # the config has a [frontdoor_splitter] table
    port: int = 0                    # 0: no usable listen_port
    caddy: str = DEFAULT_CADDY       # the Caddy the unit runs
    app_port: int = 0                # 0: no app-only listener (key unset or 0)
    app_bad: str = ""                # why `app_listen_port` is not usable ("" when it is, or unset)


def parse(cfg: dict[str, Any] | None = None) -> tuple[Settings, list[str]]:
    """(the settings, the problems) of the config `cfg` (the running one when None). Never raises. No `[frontdoor_splitter]` table: (Settings(present=False), [])."""
    t = _cfg.get(TABLE, cfg=cfg)
    if t is None:
        return Settings(present=False), []
    if not isinstance(t, dict):
        return Settings(present=True), [f"[{TABLE}] is not a table, so no splitter is installed: write [{TABLE}] with listen_port"]
    out: list[str] = []
    port = t.get("listen_port")
    if port is None:
        out.append(f"[{TABLE}] has no listen_port, so no splitter is installed: set it to the port the clients of the board connect to")
        port = 0
    elif isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
        out.append(f"[{TABLE}] listen_port = {str(port)[:60]!r} is not a whole number from 1 to 65535, so no splitter is installed")
        port = 0
    if "listen_host" in t:
        out.append(f"[{TABLE}] listen_host is not a key: the splitter listens on the loopback address only, behind the tunnel or the proxy on this machine")
    caddy = t.get("caddy", DEFAULT_CADDY)
    if isinstance(caddy, str):
        caddy = os.path.expanduser(caddy.strip())
    if not isinstance(caddy, str) or not _PROGRAM.fullmatch(caddy):
        out.append(f"[{TABLE}] caddy = {str(t.get('caddy'))[:60]!r} is not the absolute path of a program (no spaces or quotes in it), so {DEFAULT_CADDY} is used")
        caddy = DEFAULT_CADDY
    app, app_bad = 0, ""
    raw_app = t.get("app_listen_port")
    if raw_app is not None and raw_app != 0:
        if isinstance(raw_app, bool) or not isinstance(raw_app, int) or not APP_PORTS.start <= raw_app < APP_PORTS.stop:
            app_bad = f"[{TABLE}] app_listen_port = {str(raw_app)[:60]!r} is not a whole number from {APP_PORTS.start} to {APP_PORTS.stop - 1} (leave it out for no app-only listener)"
        else:
            app = raw_app
    return Settings(True, port, caddy, app, app_bad), out


def _board(cfg: dict[str, Any] | None) -> tuple[str, int, str]:
    """(host, port, path) of `[server]`: port 0 when it is not a number."""
    host = str(_cfg.get("server", "host", cfg=cfg) or "127.0.0.1").strip()
    try:
        port = int(_cfg.get("server", "port", cfg=cfg))
    except (TypeError, ValueError):
        port = 0
    return host, port, str(_cfg.get("server", "path", cfg=cfg) or MCP_PATH)


def address(host: str, port: int) -> str:
    """host:port to connect to a service that listens on `host`: the loopback address for a wildcard one, brackets around an IPv6 address."""
    h = host.strip().strip("[]")
    h = {"0.0.0.0": "127.0.0.1", "": "127.0.0.1", "::": "::1", "*": "127.0.0.1"}.get(h, h)
    return f"[{h}]:{port}" if ":" in h else f"{h}:{port}"


def _upstream(socket_path: str, host: str, port: int) -> str:
    """What the Caddyfile proxies to: the service's Unix socket when it has one, else host:port."""
    return f"unix/{socket_path}" if socket_path else address(host, port)


def board_routes(cfg: dict[str, Any] | None = None) -> tuple[list[tuple[str, str]], list[str]]:
    """(the (address, host:port) of each other board the Caddyfile routes by its path, why none is rendered ([] when all is well)).
    Other: a `[[frontdoor.backends]]` board that is not on the port the catch-all serves ([server] port). Its path is the board's one name (core/board_addresses.py: the names file, else the `address` key, else the
    backend name). Its url must be plain http to a loopback host with a port.
    Anything else is a problem, so the Caddyfile is never half written."""
    first = _board(cfg)[1]
    raw = _cfg.get("frontdoor", "backends", cfg=cfg)
    mf = _cfg.get("frontdoor", "members_file", cfg=cfg)
    stored = _addresses.stored(mf) if isinstance(mf, str) and mf.strip() else {}
    routes: list[tuple[str, str]] = []
    out: list[str] = []
    taken: set[str] = set()
    for r in raw if isinstance(raw, list) else []:
        if not (isinstance(r, dict) and r.get("kind") == "board" and isinstance(r.get("name"), str)):
            continue
        name = r["name"].strip()
        label = f"[[frontdoor.backends]] {name!r}"
        url = r.get("url")
        try:
            u = urlsplit(url.strip()) if isinstance(url, str) else None
            port, host = (u.port, u.hostname) if u else (None, None)
        except ValueError:
            u = port = host = None
        if u is None or u.scheme != "http" or host not in _LOCAL or port is None or not 1 <= port <= 65535 or u.username is not None or u.password is not None:
            out.append(f"{label} url {str(url)[:60]!r} is not plain http to a loopback host (127.0.0.1, ::1 or localhost) and a port, so the splitter cannot route this board")
            continue
        if port == first:               # the board the catch-all serves
            continue
        if stored.get(name):
            addr = stored[name]
        elif r.get("address") is not None:
            addr = r["address"].strip() if isinstance(r["address"], str) else r["address"]
            if why := _names.valid(addr):
                out.append(f"{label} address: {why}")
                continue
        elif why := _names.valid(name):
            out.append(f"{label} has no address, and its name cannot be one: {why}")
            continue
        else:
            addr = name
        if addr.lower() in taken:
            out.append(f"{label} address {addr!r} is already the address of another board of this front door")
            continue
        taken.add(addr.lower())
        routes.append((addr.lower(), _upstream(_local.path_of(r.get("socket")), host, port)))
    return routes, out


def _backend_ports(cfg: dict[str, Any] | None) -> list[tuple[str, int]]:
    """(name, port) of every `[[frontdoor.backends]]` whose url names a port (any kind): the ports `app_listen_port` must not take."""
    raw = _cfg.get("frontdoor", "backends", cfg=cfg)
    found: list[tuple[str, int]] = []
    for r in raw if isinstance(raw, list) else []:
        try:
            p = urlsplit(r["url"].strip()).port if isinstance(r, dict) and isinstance(r.get("url"), str) else None
        except ValueError:
            p = None
        if p:
            found.append((str(r.get("name", "?"))[:40], p))
    return found


def blocking(settings: Settings, cfg: dict[str, Any] | None = None) -> list[str]:
    """Why the splitter is neither rendered nor started with this config ([] when it is)."""
    if not settings.present:
        return [f"the config has no [{TABLE}] table"]
    out = []
    if not settings.port:
        out.append("no usable listen_port")
    door, _ = _door.parse(cfg)
    signin, _ = _signin.parse(cfg)
    if not door.present:
        out.append("no [frontdoor] table: the splitter sends the MCP path to the front door")
    elif not door.identity_header:
        out.append("[frontdoor] names no usable identity_header")
    if not signin.present:
        out.append(f"no [{_signin.TABLE}] table: the splitter asks the sign-in service about every call of the MCP path")
    host, port, path = _board(cfg)
    if path != MCP_PATH:
        out.append(f"[server] path is {path[:60]!r}: the front door serves {MCP_PATH}, so the board's MCP path has to be {MCP_PATH}")
    if not port:
        out.append("[server] port is not a number")
    rows = _cfg.get("frontdoor", "backends", cfg=cfg)
    own_sockets = [("[server] socket", _local.own(cfg)), ("[frontdoor] socket", door.socket if door.present else ""),
                   (f"[{_signin.TABLE}] socket", signin.socket if signin.present else "")]
    given = [p for _, p in own_sockets if p]
    if len(set(given)) != len(given):
        out.append("the board, the front door and the sign-in service need a socket each (two of their `socket` keys name one path)")
    for label, path_ in own_sockets + [(f"[[frontdoor.backends]] {str(r.get('name'))[:40]!r} socket", _local.path_of(r.get("socket")))
                                                                   for r in (rows if isinstance(rows, list) else []) if isinstance(r, dict) and r.get("kind", "board") == "board"]:
        if path_ and (why := _local.problem(path_)):
            out.append(f"{label} {path_[:120]!r} {why}")
    for label, h in (("[server] host", host),) + ((("[frontdoor] listen_host", door.host),) if door.present else ()):
        if not _HOST.fullmatch(h.strip().strip("[]")):
            out.append(f"{label} = {h[:60]!r} is not a host name or address the splitter can connect to")
    if door.present:
        out += board_routes(cfg)[1]
    if settings.app_bad:
        out.append(settings.app_bad)
    elif settings.app_port:
        door_, signin_ = _door.parse(cfg)[0], _signin.parse(cfg)[0]
        used = {"listen_port": settings.port, "[server] port": port, "the front door's port": door_.port if door_.present else 0,
                "the sign-in service's port": signin_.port if signin_.present else 0, **{f"the port of board {n!r}": p for n, p in _backend_ports(cfg)}}
        clash = [what for what, p in used.items() if p == settings.app_port]
        if clash:
            out.append(f"[{TABLE}] app_listen_port {settings.app_port} is already used by {', '.join(clash)}: give the app-only listener a port of its own")
    if settings.port and settings.port == port:
        out.append(f"listen_port {settings.port} is the port [server] port gives the board: the splitter takes a port only after the board's settings moved the board to another one")
    elif settings.port and door.present and signin.present:
        taken = [port, door.port, signin.port, settings.port]
        if len(set(taken)) != len(taken):
            out.append(f"the board, the front door, the sign-in service and the splitter need four different ports (now {', '.join(map(str, taken))})")
    return out


def values(settings: Settings, cfg: dict[str, Any] | None = None) -> dict[str, str]:
    """What `units/stackshot-splitter.*.in` are filled with, by the name of the placeholder without its @ signs. Only for settings `blocking` has nothing against."""
    door, _ = _door.parse(cfg)
    signin, _ = _signin.parse(cfg)
    host, port, _path = _board(cfg)
    return {"LISTEN_PORT": str(settings.port), "BOARD_ADDR": _upstream(_local.own(cfg), host, port), "DOOR_ADDR": _upstream(door.socket, door.host, door.port),
            "SIGNIN_ADDR": _upstream(signin.socket, _signin.HOST, signin.port), "IDENTITY_HEADER": door.identity_header, "CADDY": settings.caddy}


def board_routes_text(cfg: dict[str, Any] | None = None) -> str:
    """The Caddyfile lines (tab-indented, each ending in a newline) that fill the `@BOARD_ROUTES@` line of the template: "" with no other board. Not a value of the unit:
    the start check holds the unit to `values`, and the routes live in the Caddyfile only."""
    found = board_routes(cfg)[0]
    return ("\t\t# the other boards of [[frontdoor.backends]], each at /<its name> and under /<its name>/ (written by install.sh from the front door's config)\n" if found else "") \
        + "".join(f"\t\t@b_{a} path /{a} /{a}/*\n\t\t@long_b_{a} {{\n\t\t\tpath /{a} /{a}/*\n\t\t\timport long_body\n\t\t}}\n\t\treverse_proxy @long_b_{a} {hp} {{\n\t\t\timport no_reuse\n\t\t}}\n"
                  f"\t\treverse_proxy @b_{a} {hp} {{\n\t\t\timport restart_wait_send\n\t\t}}\n" for a, hp in found)


_STRIP = re.compile(r"(?m)^\t\trequest_header -\S+\n")
_DEFAULT = re.compile(r"(?ms)^\t\t@long \{\n.*?^\t\treverse_proxy @BOARD_ADDR@ \{\n.*?^\t\t\}\n")
# The one address under a closed path that the app block passes on, to the board: Android's App Links check (web/routes/app_links.py), asked with no sign-in. Matched on the request line as sent, not on
# Caddy's cleaned path, so no case, encoded, doubled-slash or trailing-slash spelling gets through.
_ASSETLINKS = ("\t\t@app_assetlinks {\n\t\t\tmethod GET HEAD\n\t\t\tvars_regexp {http.request.orig_uri} ^/\\.well-known/assetlinks\\.json(\\?|$)\n\t\t}\n"
               "\t\treverse_proxy @app_assetlinks @BOARD_ADDR@ {\n\t\t\timport restart_wait_send\n\t\t}\n")
CLOSED_PATHS = ("/mcp /mcp/*", "/client /client/*", "/frontdoor /frontdoor/*", "/.well-known/*", "/authorize", "/token", "/register", "/consent", "/auth/callback", "/join", "/keys /keys/*")


def app_site_text(template: str, settings: Settings, cfg: dict[str, Any] | None = None) -> str:
    """The Caddyfile text (ending in a newline) of the app-only site block, to append to the rendered template: "" when `app_listen_port` is not set. The header strip and the default
    backend are taken from `template` (the main block's own lines, so the two cannot drift), the board routes from `board_routes_text`. No connector route: every path in CLOSED_PATHS answers 404, the one
    address of _ASSETLINKS excepted."""
    if not settings.app_port:
        return ""
    strip, default = _STRIP.findall(template), _DEFAULT.search(template)
    if not strip or default is None:
        raise ValueError("the splitter template has no identity header strip or no default backend to copy")
    closed = "".join(f"\t\t@app_closed_{i} path {p}\n\t\trespond @app_closed_{i} 404\n" for i, p in enumerate(CLOSED_PATHS))
    return (f"\n# the app-only listener ([{TABLE}] app_listen_port): the same board, none of the connector's routes (the hostname that reaches it is gated by the sala sign-in)\n"
            f"http://:{settings.app_port} {{\n\tbind 127.0.0.1\n\troute {{\n\t\t# a client's own copy of any identity header goes first\n" + "".join(strip) + _ASSETLINKS + closed
            + board_routes_text(cfg) + default.group(0) + "\t}\n}\n")


def notes(cfg: dict[str, Any] | None = None) -> list[str]:
    """The `[frontdoor_splitter]` lines of the config notes: [] when the config has no such table, else what `parse` found wrong and why no splitter would run."""
    settings, out = parse(cfg)
    if not settings.present:
        return []
    why = [w for w in blocking(settings, cfg) if w != "no usable listen_port"]
    return out + ([f"[{TABLE}] the splitter is neither installed nor started with this config: {'; '.join(why)}"] if why else [])
