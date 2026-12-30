"""sessions_proxy.py (web/routes): the sessions manager's pages under `/sessions/`, for the board's owner alone.

    GET|HEAD|POST|PUT|DELETE|PATCH /sessions/<path>      is passed on as <path> to the manager's private HTTPS listener ([sessions_proxy], core/sessions_proxy_config.py)
    WebSocket /sessions/<path>                           the same, as a socket (the terminal's `/sessions/tty/ws`), see "The socket" below

The board's own browser sign-in says who is calling (or, when that names nobody, the sala app's cookie, which sala's verify answers: web/sala_owner.py), so the check is made here and not at the edge (the edge's `forward_auth` answers a connector's bearer token, never a browser's cookie).
  * signed out: a browser is sent to the sign-in and comes back to the address it asked for, a script gets the plain 401 (`_ui_guard`'s rule);
  * signed in and not the instance's owner (`members.is_instance_admin_email`: the people who run the main board, on every board of the instance; on a board of several members that is the first one unless `admin = true` marks others): 403;
  * the owner: the request goes on with two headers the manager trusts, `X-Forwarded-User: <the owner's sign-in address>` and `X-Stackshot-Proxy-Key: <the key>`, and with the visitor's address as `X-Forwarded-For` (`forwarded_for`). The key is read from
    `key_file` and read again whenever the file's modification time (or size, or identity) changes, so a rotation needs no restart. A missing, unreadable, empty or too weak file
    answers 403 for every request and the key header is never sent empty. The key is never logged, never put in an answer and never kept anywhere but in this module's memory.

How the request is passed on (what a strip-prefix reverse proxy does, and what the manager's own docs ask for under a path prefix): `/sessions` is taken off the path; the query is kept;
the connection goes to the address in `url` with the certificate name in `host` as the TLS server name and as `Host`, and the certificate is always checked; the caller's own cookies and
authorization never leave this server (only a short list of request headers go: see FORWARD); a write's (POST, PUT, DELETE, PATCH) `Origin` is checked against the `Host` the browser used (a cross-site write is a 403) and
then put in the manager's own name, which is what the manager compares it with; the answer is streamed as it arrives, so the live event stream is never held back; `Set-Cookie` and the
connection headers of the answer are dropped. The app's sign-out (`/sessions/app-signin/signout`, a GET that changes state) is passed on only by `/ui/logout`'s rule: another site, a sister origin, a frame or an image is a 403. The app's sign-in start (`/sessions/app-signin/start`) is passed on only for a browser's own sign-in: the app's cookie, and the session made for it, are a 403. `/sessions/api/upload` (the page's attachment) and `/sessions/api/upload/chunked...` (its chunks: PUT, DELETE) are the exception to the 1 MiB cap: they go through the relay, the body streamed both ways and counted against the relay's cap.

The terminal (`/sessions/tty/...`, `/sessions/terminal`) is passed on like any other address, its page by the HTTP route and its socket (`/sessions/tty/ws`) by `sessions_socket`. The socket, for the owner alone and checked before it is accepted:
  * an `Origin` that is missing, `null` or not the `Host` the browser used is refused (1008, which a browser sees as a 403 on the upgrade) before the manager is contacted, and so is a signed-out caller, a member who is no owner, a bad key file and a read-only standby copy
    (the terminal takes input, so it is off there);
  * the manager gets the owner's address and the key as the same two headers, `X-Forwarded-Prefix`, the visitor's address as `X-Forwarded-For`, and the `Origin` in its own name; the browser's cookie, authorization and any identity or key header it sent never go;
  * the subprotocol the manager chooses from the browser's offer (ttyd's `tty`) is the one accepted; text and binary frames go both ways without a size cap; a socket with no frame in either direction for WS_IDLE_SECONDS is closed;
    when either side closes, the other is closed with the same code.

An open terminal socket and an answer still being sent ask again every RECHECK_SECONDS whether their caller's account still stands (`_Account`), and are closed when it does not (the socket with 1008), with one line in the log.

With `chat_at_root = true` in `[sessions_proxy]` (off by default) the manager's page addresses live at the root of this address (ROOT_PAGE): `GET|HEAD` of `/chat`, `/s/<name>`, `/overview`, `/machines`, `/agents`, `/usage`, `/new`, `/side`, `/find`, `/harness`, `/shell?arg=<session>` (the terminal page; routes/user_shell.py hands it here),
`/board`, `/jobs`, `/jobs/<name>[/on/<machine>]` and `/lane/<id>` are passed on as the same path (same sign-in, owner check, key, `X-Forwarded-Prefix: /sessions`, query kept; `root_page`), and their old addresses under `/sessions/` answer a 301 to them
(query kept; `/sessions/` itself to `/chat`, `search` to `/find`, `list` to `/overview`, `schedules` to `/jobs`). The terminal, the assets, the API and every other address under `/sessions/` are unchanged. A signed-in member who is no owner is sent from `/board`
to `/`, and an owner's browser does not draw the board home at `/`: it is sent to `/chat` or `/board` (`chat_first`). The board does not depend on the manager: when it cannot be reached (no answer, or a proxy in front of it answers 502, 503 or 504), a `/board` page is a 302 to the board home at
`/?...&chat=down` (CHAT_DOWN), which `chat_first` leaves alone. While it is on, every request passed on (pages, static, `/api/`, the event stream, uploads and the socket) also carries `X-Forwarded-Chat-Root: 1`, which is how
the manager knows its pages are at the root; off, the header is never sent, and a value the browser sent is never passed on (it is not in FORWARD). Off, `/chat` and `/s/<name>` are the 302 to `/sessions/...` of routes/push_redirects.py, and every other of
these addresses answers what the board's catch-all answers.

While it is on, a page of the board (an item, a canvas, the list of canvases, Closed, Projects, a project's page, Search, Open, Runners, Audits, a board's own `/`) opened by the owner's browser as a whole page (`Sec-Fetch-Dest: document`) is a 302 to `/board?<path>`, which draws it in the manager's frame under the navigation (`framed_open`); its load
inside that frame is served as before, and when the manager cannot be reached `/board?<path>` goes back to the path with `chat=down`.

Standard shapes: an address that is no browser's (a dot segment, an empty part, a backslash, an encoded slash, dot or NUL) is a 404, as for a board's address (web/app.py BoardAddress).
"""
from __future__ import annotations
from stackshot.core import timing as _timing

import asyncio
import datetime
import ipaddress
import os
import re
import ssl
import sys
import threading
import time
from functools import lru_cache
from typing import Any
from urllib.parse import quote, unquote, urlsplit

from starlette.requests import HTTPConnection, Request
from starlette.responses import PlainTextResponse, RedirectResponse, Response, StreamingResponse
from starlette.routing import WebSocketRoute
from starlette.websockets import WebSocket

from stackshot.core import agentbox as _ab
from stackshot.core import config as _cfg
from stackshot.core import behind_door_members as _door_members
from stackshot.core import frontdoor_files as _files
from stackshot.core import invites as _invites
from stackshot.core import members as _members
from stackshot.core import readonly as _ro
from stackshot.core import sessions_proxy_config as _conf
from stackshot.model.ids import _ITEM_KEY
from stackshot.web import sala_owner as _sala
from stackshot.web import upstream_client as _upstream
from stackshot.web.auth import admin as _admin
from stackshot.web.auth import render_cookie as _render
from stackshot.web.auth import signin as _signin

PREFIX = "/sessions"
MAX_BODY = 1 << 20      # a send or a dialog answer is text: a request body above 1 MiB is refused
UPLOAD_PATH = "/api/upload"      # the addresses under /sessions/ whose body is a file: this one, and the chunked upload under UPLOAD_CHUNKED, go through the relay (web/sala_relay.py), the others are text and keep the 1 MiB cap
UPLOAD_CHUNKED = "/api/upload/chunked"      # its chunks are PUT to UPLOAD_CHUNKED/<folder> and the folder is DELETEd the same way
METHODS = ("GET", "HEAD", "POST", "PUT", "DELETE", "PATCH")
BODY_METHODS = ("POST", "PUT", "PATCH")      # the methods whose body is read (DELETE's is not)
WS_IDLE_SECONDS = 3600.0      # a terminal socket with no frame either way for this long is closed
WS_CLOSE_POLICY = 1008      # a refused socket: policy violation (a browser sees a 403 on the upgrade, as nothing was accepted)
RECHECK_SECONDS = 5.0      # how often an open socket or answer asks whether its caller's account still stands
_NO_STORE = {"Cache-Control": "no-store"}
SIGN_OUT = "/app-signin/signout"      # the app's sign-out: a GET that changes state there (it drops the owner's notifications), so it is passed on only by /ui/logout's rule
SIGN_OUT_REFUSED = "not signed out: sign out from the app's own menu, or in a browser type this site's /ui/logout into the address bar"
SIGN_IN_START = "/app-signin/start"      # hands out a code for a new app sign-in: for a browser's sign-in alone (signin._ui_browser_address), never the app's cookie
SIGN_IN_START_REFUSED = "not signed in: the app's sign-in starts from this site's sign-in in a browser"
FORWARD = ("accept", "accept-encoding", "accept-language", "cache-control", "content-type", "if-modified-since", "if-none-match", "if-range", "last-event-id", "pragma", "range", "user-agent")
_DROP_ANSWER = frozenset({"connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te", "trailer", "transfer-encoding", "upgrade", "set-cookie", "server"})
KEY_HEADER = "X-Stackshot-Proxy-Key"
USER_HEADER = "X-Forwarded-User"
PREFIX_HEADER = "X-Forwarded-Prefix"      # tells the manager where its pages are mounted, so it builds its links under /sessions
CHAT_ROOT_HEADER = "X-Forwarded-Chat-Root"      # sent as `1` on every request only while chat_at_root is on: the manager then serves its /chat page at the root
SHELL_HEADER = "X-Forwarded-Shell"      # sent with it: this server routes `/shell?arg=` to the manager, which then links its terminal page there


# the manager's page addresses that live at the root of this address while chat_at_root is on (their first segments are reserved board names: core/board_names.py)
ROOT_PAGE = re.compile(r"/(?:chat|overview|machines|agents|usage|new|side|find|harness|board|jobs(?:/[^/]+(?:/on/[^/]+)?)?|s/[^/]+|lane/[^/]+|shell)")      # shell: with ?arg= alone (user_shell.shell and _new_address); a bare /shell is a person's own machine
_RENAMED = {"/": "/chat", "/search": "/find", "/list": "/overview", "/schedules": "/jobs"}      # a page under /sessions/ whose address at the root has another name
CHAT_DOWN = "chat=down"      # in the board home's query: the manager did not answer `/board`, so this address draws the board and is never sent back there
_ITEM = r"/items/(?:" + _ITEM_KEY + ")"
_CANVAS = r"/canvas/\d+(?:/versions/[\w.-]+)?"
_HELD = re.compile(rf"((?:{_ITEM}(?=/answer-frame)|{_CANVAS}(?=/raw)))/(?:answer-frame|raw)/?$")      # a page that another page draws in a frame: opened whole, the page that holds it


def _pages() -> str:
    """The addresses of the board's own pages that have no navigation of their own, as one regex; the page dirs are read from the config on each call."""
    return (rf"/(?:(?:{_ITEM[1:]}(?:/brief|/answer-frame)?|{_CANVAS[1:]}(?:/raw)?|closed|projects|search|open|runners|audits|canvas|index\.html)/?"
            rf"|{_cfg.page_dirs_re()}/[\w./-]+)")


def _framed(path: str, own_address: bool) -> bool:
    """A page `framed_open` draws in the frame, as the routes see it (the board's name already off); `/` only on a board's own address (the unnamed `/` is `chat_first`'s)."""
    return (own_address and path == "/") or bool(re.fullmatch(_pages(), path))


def _framed_at(page: str) -> bool:
    """The same page as the browser asks for it, under a board name or not."""
    return bool(re.fullmatch(r"(?:/[A-Za-z][\w-]*)?" + _pages() + r"|/[A-Za-z][\w-]*/", page))


GATEWAY_DOWN = (502, 503, 504)      # from a proxy in front of the manager: a `/board` page treats these as no answer
BOARD_CONNECT_SECONDS = 5.0     # the longest `/board` waits to connect before the board is drawn instead (a machine that is off refuses nothing, it only stays silent)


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
    """Whether the signed-in `address` is one of the people who run the instance (`members.is_instance_admin_email`: an admin of the main board, whichever board is asked;
    an admin of another board alone is not). False for no address."""
    return bool(address) and _members.is_instance_admin_email(address)


def has_app_search(address: str) -> bool:
    """Whether the signed-in `address` can search the board in the app: this server serves the app's pages (`[sessions_proxy]` usable) and they are this person's (`is_owner`). The board's pages
    then draw no search box of their own for them (app.py `_search_box`)."""
    return _conf.settings().enabled and is_owner(address)


def _text(status: int, text: str) -> Response:
    return PlainTextResponse(text, status_code=status, headers=_NO_STORE)


def chat_at_root() -> bool:
    """Whether the manager's page addresses (ROOT_PAGE) are at the root of this address (`[sessions_proxy] chat_at_root`, with the table usable)."""
    s = _conf.settings()
    return s.enabled and s.chat_at_root


def _chat_root_headers(s: _conf.Settings) -> tuple[tuple[str, str], ...]:
    """`X-Forwarded-Chat-Root: 1` and `X-Forwarded-Shell: 1` for every request passed on while `chat_at_root` is on (the manager then serves `/chat` and `/shell` at the root), else nothing. Always ours: a value the browser sent is not in FORWARD."""
    return ((CHAT_ROOT_HEADER, "1"), (SHELL_HEADER, "1")) if s.enabled and s.chat_at_root else ()


def _new_address(request: Request, path: str) -> str:
    """The root address that replaces the page `/sessions<path>`, or "" when this request is passed on: the switch off, a write, an address that is no page, and `/?arg=...` (the manager sends it to the terminal)."""
    if request.method not in ("GET", "HEAD") or not chat_at_root() or (path == "/" and "arg" in request.query_params):
        return ""
    new = _RENAMED.get(path, path)
    if new == "/shell" and "arg" not in request.query_params:
        return ""
    return new if ROOT_PAGE.fullmatch(new) else ""


async def chat_first(request: Request) -> Response | None:
    """While chat_at_root is on, the 302 that keeps the board home off this address (`/`) for an owner's browser, else None and the root answers as ever.

    `/` with no query, opened from outside, goes to `/chat`. Every other way to the board home (a link, back link or redirect on a page of this origin, or any query) goes to `/board`, the manager's page that shows
    the board in a frame, with the query kept. Not moved: CHAT_DOWN (the manager just failed to answer), `?item=` and `?canvas=` (an item or a canvas, not the home; an answer's `sent` notice is the home), a frame or a script's fetch() (that frame is one), and anyone
    who could not open `/chat`: not the owner, the read-only render cookie (it reads pages only), a standby copy, no usable key."""
    if not chat_at_root() or request.url.path != "/" or request.scope.get("board_own_address") or request.scope.get(_render.MARK) or _ro.is_read_only():
        return None
    if not (_signin._ui_is_navigation(request) and _signin._ui_opened_as_page(request)):
        return None
    query, names = request.url.query, request.query_params
    if names.get("chat") == "down":
        return None
    if query and request.headers.get("sec-fetch-dest") != "document":      # a client that does not say may be a frame, and a redirect there would load /board inside /board for ever
        return None
    who, early = await proven_address(request, script=True, say=False)
    if early is not None or not is_owner(who) or not who.isprintable() or not KEY.get(_conf.settings().key_file):
        return None
    if not query and request.headers.get("sec-fetch-site") != "same-origin":
        return RedirectResponse("/chat", status_code=302, headers=_NO_STORE)
    return RedirectResponse(_board_at(query), status_code=302, headers=_NO_STORE)


def _board_at(query: str) -> str:
    """The manager's `/board` address that loads `/?query` in its frame. It reads what follows its own `?` as a board address from that address's `?` on, with `%` written `%25` and read back. `view=board` is how
    its frame asks for the bare home."""
    return "/board" if query in ("", "view=board") else "/board??" + query.replace("%", "%25")


async def framed_open(request: Request) -> Response | None:
    """The answer of a board page opened as a whole page while the chat is at the root, or None where the page answers as it did: the owner's browser goes to the manager's `/board`, which draws the
    same page in a frame under the navigation bars (`/board?<path>`, the query kept; a `#fragment` stays with the browser across the 302; a canvas's raw page and an item's answer frame: the canvas's and the item's page). The same readers as `chat_first` and no one else: never a frame's or a script's
    request, the render cookie, a standby copy, `?chat=down`, a member who is no owner or an owner with no usable key."""
    if not chat_at_root() or request.method not in ("GET", "HEAD") or request.scope.get(_render.MARK) or _ro.is_read_only():
        return None
    raw = request.scope.get("raw_path") or quote(request.url.path, safe="/%:@!$&'()*+,;=~-._").encode("latin-1")
    path = raw.decode("latin-1").split("?", 1)[0]
    if not _framed(path, bool(request.scope.get("board_own_address"))) or request.query_params.get("chat") == "down" or request.headers.get("sec-fetch-dest") != "document" or not _signin._ui_is_navigation(request):
        return None
    who, early = await proven_address(request, script=True, say=False)
    if early is not None or not is_owner(who) or not who.isprintable() or not KEY.get(_conf.settings().key_file):
        return None
    held = _HELD.match(path)
    path, query = (held.group(1), "") if held else (path, request.url.query)      # the frame's own query (`fit`, `lang`) is not the holding page's
    address = (request.scope.get("board_prefix") or "") + path + ("?" + query if query else "")
    return RedirectResponse(_board_at_page(address), status_code=302, headers=_NO_STORE)


class FramedOpen:
    """The app behind `framed_open`, inside the board's address check (web/app.py `BoardAddress`), so a non-member's answer is that check's."""

    def __init__(self, app):
        self.app = app

    def __getattr__(self, name: str):      # what the wrapper does not have itself (`state`, `router`, `routes` ...) is the app's
        return getattr(self.__dict__["app"], name)

    async def __call__(self, scope, receive, send):
        answer = await framed_open(Request(scope)) if scope.get("type") == "http" else None
        await (answer or self.app)(scope, receive, send)


def install_framed_open(mcp) -> None:
    """Make `mcp.http_app(...)` return the app inside `FramedOpen`; installed before the board's address check, so it is inside it."""
    plain = mcp.http_app

    def http_app(*a, **kw):
        return FramedOpen(plain(*a, **kw))
    mcp.http_app = http_app


def _board_at_page(address: str) -> str:
    """The manager's `/board` address that frames the page at this path (with its query); its script turns `%25` back into `%`."""
    return "/board?" + address.replace("%", "%25")


def _board_without_manager(request: Request) -> Response | None:
    """For a `/board` page the manager did not answer: the 302 to the board home it would have framed (`_board_at` read backwards), marked CHAT_DOWN. None for any other request. The home makes its own sign-in and board checks."""
    if request.url.path != "/board" or not (_signin._ui_is_navigation(request) and _signin._ui_opened_as_page(request)):
        return None
    query = request.url.query
    page, _, rest = query.replace("%25", "%").partition("?")
    if _framed_at(page):      # a page of `framed_open`: itself, and `?chat=down` keeps it from coming back here
        return RedirectResponse(page + "?" + (rest + "&" if rest else "") + CHAT_DOWN, status_code=302, headers=_NO_STORE)
    query = query[1:].replace("%25", "%") + "&" if query.startswith("?") else ""
    return RedirectResponse("/?" + query + CHAT_DOWN, status_code=302, headers=_NO_STORE)


def _upstream_path(request: HTTPConnection, prefix: str = PREFIX) -> str | None:
    """The path to ask the manager for (the request's own raw path without `prefix`, `/sessions` unless the page is at the root, always starting with `/`), or None for an address no browser sends."""
    raw = request.scope.get("raw_path")
    raw_path = (raw.decode("latin-1") if isinstance(raw, (bytes, bytearray)) else quote(request.url.path, safe="/%:@!$&'()*+,;=~-._")).split("?", 1)[0]
    if not raw_path.startswith(prefix + "/"):
        return None
    rest = raw_path[len(prefix):]
    low = rest.lower()
    if "%2f" in low or "%5c" in low or "%2e" in low or "%00" in low or "\\" in rest or any(ord(c) < 32 or ord(c) == 127 for c in unquote(rest)):
        return None
    parts = unquote(rest).split("/")[1:]
    if any(p in (".", "..") for p in parts) or any(p == "" for p in parts[:-1]):
        return None
    return rest


@lru_cache(maxsize=4)
def _ssl_context(cert_file: str) -> ssl.SSLContext:
    """The default verifying context (the system's authorities, or the file SSL_CERT_FILE names): a name that does not match, an expired or an unknown certificate fails the connection."""
    ctx = ssl.create_default_context()
    ctx.check_hostname = True
    ctx.verify_mode = ssl.CERT_REQUIRED
    return ctx


def caller_address(conn: HTTPConnection) -> str:
    """The address the connection comes from, as uvicorn gives it (`conn.client`; no header is read here), or "" when that is no IP address."""
    host = conn.client.host if conn.client else ""
    try:
        return str(ipaddress.ip_address(host))
    except ValueError:
        return ""


def forwarded_for(conn: HTTPConnection) -> tuple[tuple[str, str], ...]:
    """`X-Forwarded-For: <caller_address>` for a request passed on to the listener, which would otherwise take this server for the visitor; nothing without an address. Always ours: what the caller sent never goes on."""
    address = caller_address(conn)
    return (("X-Forwarded-For", address),) if address else ()


def _forward_headers(request: Request, s: _conf.Settings, who: str, key: str) -> dict[str, str]:
    h = {k: v for k, v in ((n, request.headers.get(n)) for n in FORWARD) if v}
    h["host"] = s.host
    h[USER_HEADER] = who
    h[KEY_HEADER] = key
    h[PREFIX_HEADER] = PREFIX      # always ours: a value the browser sent is not in FORWARD and never goes on
    h.update(_chat_root_headers(s))
    h.update(forwarded_for(request))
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


_ROUTE_WORDS = frozenset("api app-signin assets board call-record chat harness jobs agents lane machines new overview push s sessions shell side find start static terminal tty usage".split())


def log_refused(reason: str, path: str) -> None:
    """The one line of a refused sign-in check: the reason, the route and the time, nothing else. The route is the path's first word, two under
    /sessions, /api and /app-signin, and any part that is no word of ours is `*`: a path can name a session or a person."""
    parts = path.strip("/").split("/")
    parts = parts[:2 if parts[0] in ("sessions", "api", "app-signin") else 1]
    route = "/".join(p if p in _ROUTE_WORDS else "*" for p in parts)
    print(f"sign-in refused: reason={reason} route=/{route} time={datetime.datetime.now(_cfg.tz()):%Y-%m-%d %H:%M:%S %Z}", file=sys.stderr, flush=True)


@_timing.timed("auth")
async def proven_address(request: HTTPConnection, script: bool = False, say: bool = True) -> tuple[str, Response | None]:
    """(the address that is calling, None), or ("", the answer to give instead). The board's own sign-in says who; when that names nobody and the sala app's cookie is here, sala says who it is (an app's
    request is never sent to the sign-in page: 401, or 503 when sala did not answer). `script` marks a route that is only ever called by a script (the app's root calls): never the sign-in page either. `say`: False where no answer is refused (the caller serves the page it was asked for), so no refusal is logged."""
    who = _signin._ui_signed_address(request)
    sala_cookie = _sala.cookie_of(request) if not who and _sala.enabled() else None
    if sala_cookie is not None:
        v = await _sala.verify(sala_cookie)
        if v.kind == "down":
            if say:
                log_refused("sala_down", request.url.path)
            return "", PlainTextResponse("sala did not answer", status_code=503, headers={**_NO_STORE, "Retry-After": str(_sala.RETRY_AFTER_SECONDS), _sala.UNREACHABLE_HEADER[0]: _sala.UNREACHABLE_HEADER[1]})
        if v.kind == "no":
            if say:
                log_refused("app_cookie_refused", request.url.path)
            return "", _text(401, "signed out: open the app to sign in again")
        who = v.email
    if not who:
        if say:
            log_refused("signed_out", request.url.path)
        if script or not _signin._ui_is_navigation(request):
            return "", _text(401, "signed out: open the board in the browser to sign in again")
        nxt = request.url.path + (("?" + request.url.query) if request.url.query else "")
        return "", RedirectResponse("/ui/login?next=" + quote(nxt, safe=""), status_code=302, headers=_NO_STORE)
    return who, None


class _Account:
    """The account a connection was let in for, asked again while it is open: by the proof that opened it (`proven_address`), the board's own sign-in or sala's answer for the app's cookie.
    The board's own sign-in that has only reached its end date since is still standing: this is about the account. The app's cookie is sala's to judge, and its refusal of an expired one ends
    the connection. Members that cannot be read, sala not answering, its listener refusing our key and the relay being off say nothing about the account and keep it open."""

    def __init__(self, conn: HTTPConnection, who: str) -> None:
        self.who, self.path = who, conn.url.path
        email, sub, issued = _signin._ui_cookie_account(conn)
        # by the rule `proven_address` let it in by: the board's sign-in when it holds, else the app's cookie (an old board cookie of the same address may sit beside it)
        self.cookie = None if _signin._ui_signed_address(conn) == who or not _sala.enabled() else _sala.cookie_of(conn)
        self.sub, self.issued = (sub, issued) if self.cookie is None and email == who else ("", None)

    async def stands(self) -> bool | None:
        """False when the account has no access any more, None when that cannot be told now."""
        if self.cookie is not None:
            v = await _sala.verify(self.cookie)
            if v.kind == "ok":
                self.who = v.email
            elif v.about_cookie:
                return False
        failed = _door_members.failed_reads
        if self.cookie is None:
            holds = _invites.session_standing(self.who, self.sub, self.issued)
            if not holds:
                return holds
        if is_owner(self.who):
            return True
        return None if _door_members.failed_reads != failed else False

    async def removed(self, what: str) -> None:
        """Returns once the account no longer stands, after logging the refusal; `what` names the connection when it cannot be checked. A check that fails keeps the connection and is logged once."""
        said = False
        while True:
            await asyncio.sleep(RECHECK_SECONDS)
            try:
                stands = await self.stands()
            except Exception as e:  # noqa: BLE001  (whatever failed, it is no answer about the account; the class only)
                if not said:
                    said = True
                    print(f"sessions_proxy: could not check the account of {what} ({e.__class__.__name__}), which stays open", file=sys.stderr, flush=True)
                continue
            if stands is False:
                log_refused("access_ended", self.path)
                return


async def _while_it_stands(parts: Any, account: _Account) -> Any:
    """The answer body `parts` (an async generator) as it arrives, ended when the account is removed, also while the manager is sending nothing."""
    gone = asyncio.ensure_future(account.removed("an answer being sent"))
    part = None
    try:
        while True:
            part = asyncio.ensure_future(parts.__anext__())
            await asyncio.wait((part, gone), return_when=asyncio.FIRST_COMPLETED)
            if gone.done():
                return
            try:
                got = part.result()
            except StopAsyncIteration:
                return
            yield got
    finally:
        gone.cancel()
        if part is not None and not part.done():
            part.cancel()
            await asyncio.gather(part, return_exceptions=True)      # it must have let go of `parts` before that is closed
        await parts.aclose()


def _relay_settings(s: _conf.Settings) -> Any:
    """The relay's settings for a call of the sessions page: the `[sala_app]` limits when that table is on, else the defaults, always the address, name and key of `[sessions_proxy]`."""
    from stackshot.core import sala_app_config as _ac
    a = _ac.settings()
    return a if a.enabled else _ac.Settings(True, s.url, s.host, s.key_file)


async def _gate(request: Request) -> tuple[_conf.Settings, str, Response | None]:
    """The checks every call of the manager's pages passes first: a usable table, the signed-in owner, a primary (not a standby) and a known method. (the settings, the owner's address, None) or (.., .., the answer to give instead)."""
    s = _conf.settings()
    if not s.enabled:
        return s, "", _text(404, "not found")
    who, early = await proven_address(request)
    if early is not None:
        return s, "", early
    if not is_owner(who):
        _admin.log_refusal(who, request.url.path.strip("/").split("/")[0])      # /board too, though root_page then sends the member on to their own board
        log_refused("not_owner", request.url.path)
        return s, "", _text(403, "forbidden")
    if _ro.is_read_only():
        return s, "", _text(503, _ro.REFUSAL)
    if request.method not in METHODS:
        return s, "", PlainTextResponse("method not allowed", status_code=405, headers={**_NO_STORE, "Allow": ", ".join(METHODS)})
    return s, who, None


async def sessions(request: Request) -> Response:
    s, who, early = await _gate(request)
    if early is not None:
        return early
    bare = request.url.path == PREFIX
    path = "/" if bare else _upstream_path(request)
    if path is None:
        return _text(404, "not found")
    query = ("?" + request.url.query) if request.url.query else ""
    if new := _new_address(request, path):      # the page now lives at the root of this address: one permanent address for it
        return RedirectResponse(new + query, status_code=301, headers=_NO_STORE)
    if bare:
        return RedirectResponse(PREFIX + "/" + query, status_code=302, headers=_NO_STORE)
    return await _pass_on(request, s, who, path)


async def root_page(request: Request) -> Response:
    """`GET` of a ROOT_PAGE address, with `chat_at_root` on: the manager's page, passed on as the same path (the manager is told `X-Forwarded-Prefix: /sessions`)."""
    s, who, early = await _gate(request)
    if early is not None:
        if early.status_code == 403 and request.url.path == "/board":      # the board is at /board for everyone on it: a member who is no owner has it at the root
            return RedirectResponse("/", status_code=302, headers=_NO_STORE)
        return early
    path = _upstream_path(request, "")
    if path is None or not ROOT_PAGE.fullmatch(path):
        return _text(404, "not found")
    return await _pass_on(request, s, who, path)


async def root_view(request: Request) -> Response:
    """The routes of the root addresses that only chat_at_root brings: off, the answer the board's catch-all gave these addresses before (routes/board_pages.py site_file)."""
    if chat_at_root():
        return await root_page(request)
    from stackshot.web.routes import board_pages as _pages      # here, not at the top: that module imports this one
    request.path_params["name"] = request.url.path[1:]
    return await _pages.site_file(request)


async def _pass_on(request: Request, s: _conf.Settings, who: str, path: str) -> Response:
    if _ab.withheld():      # the sessions manager runs on the owner's machine
        return _text(404, "not found")
    key = KEY.get(s.key_file)
    if not key or not who.isprintable():
        return _text(403, "forbidden")
    if _cross_origin(request):
        return _text(403, "cross-origin request refused")
    if unquote(path).rstrip("/") == SIGN_OUT and not _signin._ui_may_sign_out(request):      # decoded as the manager reads it; with a slash at the end it redirects to the address
        return _text(403, SIGN_OUT_REFUSED)
    if unquote(path).rstrip("/") == SIGN_IN_START and not _signin._ui_browser_address(request):
        log_refused("app_cookie_refused", request.url.path)
        return _text(403, SIGN_IN_START_REFUSED)
    if path == UPLOAD_PATH or path == UPLOAD_CHUNKED or path.startswith(UPLOAD_CHUNKED + "/"):      # the page's attachment (one POST of a file and its GET) and its chunks (PUT, DELETE), streamed by the relay, never held, up to the relay's own cap
        from stackshot.web import sala_relay as _relay      # here, not at the top: that module imports this one
        route = _relay.Route(headers=((USER_HEADER, who), (PREFIX_HEADER, PREFIX), *_chat_root_headers(s), *forwarded_for(request)), own_origin=True, methods=METHODS)
        answer = await _relay.relay(request, path, route, _relay_settings(s))
        if isinstance(answer, StreamingResponse):
            answer.body_iterator = _while_it_stands(answer.body_iterator, _Account(request, who))
        return answer
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > MAX_BODY:
        return _text(413, "request too large")
    body = await request.body() if request.method in BODY_METHODS else b""
    if len(body) > MAX_BODY:
        return _text(413, "request too large")
    import httpx2 as httpx      # installed with the `server` extra, as the front door needs it
    url = s.url + path + (("?" + request.url.query) if request.url.query else "")
    streaming = path.rstrip("/").endswith("/stream")      # a live stream has no read limit; every other call has the configured one
    connect = min(s.timeout_seconds, BOARD_CONNECT_SECONDS) if request.url.path == "/board" else s.timeout_seconds
    timeout = httpx.Timeout(s.timeout_seconds, connect=connect, read=None if streaming else s.timeout_seconds)
    client = _upstream.client(s.url, s.host, _ssl_context(os.environ.get("SSL_CERT_FILE", "")))
    try:
        req = client.build_request(request.method, url, headers=_forward_headers(request, s, who, key), content=body or None, timeout=timeout, extensions={"sni_hostname": s.host})
        resp = await client.send(req, stream=True)
    except Exception as e:  # noqa: BLE001  (a connection, certificate or timeout failure: one sentence, the class only)
        print(f"sessions_proxy: the sessions manager did not answer ({e.__class__.__name__})", file=sys.stderr, flush=True)
        return _board_without_manager(request) or _text(502, "the sessions manager did not answer")
    if resp.status_code in GATEWAY_DOWN and (home := _board_without_manager(request)):
        await resp.aclose()
        print(f"sessions_proxy: the sessions manager did not answer ({resp.status_code})", file=sys.stderr, flush=True)
        return home

    async def chunks():
        try:
            async for part in resp.aiter_raw():
                yield part
        finally:
            await resp.aclose()

    headers = _answer_headers(resp.headers, s)
    if request.url.path == "/chat" and headers.get("location") == "./" and chat_at_root():      # no chat session set: the manager sends `/chat` to its root, which here is `/`, which would send the browser to `/chat` again
        headers["location"] = "/board"
    if request.method == "HEAD":
        await resp.aclose()
        return Response(status_code=resp.status_code, headers=headers)
    return _upstream.Relayed(resp, _while_it_stands(chunks(), _Account(request, who)), status_code=resp.status_code, headers=headers)


def _ws_origin_refused(conn: HTTPConnection) -> bool:
    """A socket upgrade carries the browser's Origin always: a missing one, `null` or one that is not the `Host` the browser used is refused (the same rule as a write)."""
    origin = conn.headers.get("origin")
    if not origin or origin == "null":
        return True
    return urlsplit(origin).netloc.lower() != (conn.headers.get("host") or "").lower()


def _ws_code(code: int | None) -> int:
    """A close code that may be sent in a close frame (never 1005, 1006, 1015 or one outside the registered and private ranges), else a normal close."""
    return code if code is not None and (1000 <= code <= 1003 or 1007 <= code <= 1014 or 3000 <= code <= 4999) else 1000


async def sessions_socket(ws: WebSocket) -> None:
    """The WebSocket of a sessions page (the terminal's `/sessions/tty/ws`), for the owner. Everything is checked before the socket is accepted and before the manager is contacted; see the module's text."""
    async def refuse() -> None:
        await ws.close(code=WS_CLOSE_POLICY)
    s = _conf.settings()
    if not s.enabled or _ab.withheld() or _ro.is_read_only() or _ws_origin_refused(ws):
        return await refuse()
    who, early = await proven_address(ws, script=True)
    if early is None and not is_owner(who):
        _admin.log_refusal(who, ws.url.path.strip("/").split("/")[0])
        log_refused("not_owner", ws.url.path)
        return await refuse()
    if early is not None:
        return await refuse()
    path = _upstream_path(ws)
    key = KEY.get(s.key_file)
    if path is None or not key or not who.isprintable():
        return await refuse()
    import websockets.asyncio.client as _wsc
    import websockets.exceptions as _wse
    query = ("?" + ws.url.query) if ws.url.query else ""
    target = urlsplit(s.url)
    try:      # the name in the certificate is the URI's host (the Host header, the TLS server name and the certificate check); the address in `url` is where the connection goes
        up = await _wsc.connect(f"wss://{s.host}{path}{query}", host=target.hostname, port=target.port or 443, ssl=_ssl_context(os.environ.get("SSL_CERT_FILE", "")),
                                origin=f"https://{s.host}", subprotocols=list(ws.scope.get("subprotocols") or []) or None,
                                additional_headers={USER_HEADER: who, KEY_HEADER: key, PREFIX_HEADER: PREFIX, **dict(_chat_root_headers(s)), **dict(forwarded_for(ws))}, proxy=None, compression=None, max_size=None,
                                open_timeout=s.timeout_seconds)
    except Exception as e:  # noqa: BLE001  (a connection, certificate, handshake or timeout failure: one sentence, the class only)
        print(f"sessions_proxy: the sessions manager did not take the socket ({e.__class__.__name__})", file=sys.stderr, flush=True)
        return await ws.close(code=1011)
    account = _Account(ws, who)
    await ws.accept(subprotocol=up.subprotocol)
    last = time.monotonic()
    closing = {"code": 1000}

    async def to_manager() -> None:
        nonlocal last
        while True:
            msg = await ws.receive()
            if msg["type"] == "websocket.disconnect":
                closing["code"] = _ws_code(msg.get("code"))
                return
            last = time.monotonic()
            if msg.get("text") is not None:
                await up.send(msg["text"])
            elif msg.get("bytes") is not None:
                await up.send(msg["bytes"])

    async def to_browser() -> None:
        nonlocal last
        try:
            async for frame in up:
                last = time.monotonic()
                await (ws.send_text(frame) if isinstance(frame, str) else ws.send_bytes(frame))
        except _wse.ConnectionClosed:
            pass
        closing["code"] = _ws_code(up.close_code)

    async def idle() -> None:
        while (left := last + WS_IDLE_SECONDS - time.monotonic()) > 0:
            await asyncio.sleep(left)

    tasks = [asyncio.ensure_future(f()) for f in (to_manager, to_browser, idle)]
    tasks.append(gone := asyncio.ensure_future(account.removed("a terminal socket")))
    cancelled: BaseException | None = None
    try:
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    except asyncio.CancelledError as e:      # the server is stopping: still close both sides
        cancelled = e
    if gone.done() and not gone.cancelled():
        closing["code"] = WS_CLOSE_POLICY
    for t in tasks:
        t.cancel()
    for step in (asyncio.gather(*tasks, return_exceptions=True), up.close(code=closing["code"]), ws.close(code=closing["code"])):
        try:
            await step
        except asyncio.CancelledError as e:
            cancelled = e
        except Exception:  # noqa: BLE001  (a side that is already closed)
            pass
    if cancelled is not None:
        raise cancelled


def register(mcp: Any) -> None:
    """Add the routes, before the catch-all of board_pages. The bare `/sessions` and everything under it. Always registered: with no `[sessions_proxy]` table they answer 404, so a config change needs no restart."""
    mcp.custom_route("/sessions", methods=["GET", "HEAD", "POST", "PUT", "DELETE", "PATCH"])(sessions)      # literal paths and methods: tests/read_only_scenario.py reads each route's declared methods from these lines
    mcp.custom_route("/sessions/{rest:path}", methods=["GET", "HEAD", "POST", "PUT", "DELETE", "PATCH"])(sessions)
    mcp._additional_http_routes.append(WebSocketRoute("/sessions/{rest:path}", sessions_socket))      # custom_route makes plain HTTP routes only: FastMCP keeps these in a list its app is built from, so a socket route goes into it directly
    # the root addresses of the manager's pages (`/chat` and `/s/<name>` are routes/push_redirects.py's)
    mcp.custom_route("/overview", methods=["GET"])(root_view)
    mcp.custom_route("/machines", methods=["GET"])(root_view)
    mcp.custom_route("/agents", methods=["GET"])(root_view)
    mcp.custom_route("/usage", methods=["GET"])(root_view)
    mcp.custom_route("/new", methods=["GET"])(root_view)
    mcp.custom_route("/side", methods=["GET"])(root_view)
    mcp.custom_route("/find", methods=["GET"])(root_view)
    mcp.custom_route("/harness", methods=["GET"])(root_view)
    mcp.custom_route("/board", methods=["GET"])(root_view)
    mcp.custom_route("/jobs", methods=["GET"])(root_view)
    mcp.custom_route("/jobs/{name}", methods=["GET"])(root_view)
    mcp.custom_route("/jobs/{name}/on/{machine}", methods=["GET"])(root_view)
    mcp.custom_route("/lane/{lane}", methods=["GET"])(root_view)
