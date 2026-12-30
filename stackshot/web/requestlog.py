"""requestlog.py (web): the request log's ASGI middleware, and the one tool-middleware hook that names a tool call's route.

`RequestLogMiddleware` is a pure ASGI wrapper around the whole HTTP app, outside every other layer (FastMCP's request context, the sign-in, the router, the tool middleware), so its `ms` is a request's whole time, from the
first byte in to the last byte out. It passes the request and every response message through as they come: it reads no body, buffers nothing and changes nothing, so the MCP endpoint's streams run as they did.
It keeps a status, a byte count and a clock, and writes one line when the request ends (core/requestlog.py has the file and its fields).

A second, shorter record, the arrival log (`<state>/arrivals/`, kept ARRIVAL_KEEP_DAYS = 14 days, same writer and pruning), is written for each page request (GET or HEAD, not an MCP or client-API call): the route and status, how it
arrived (`ref`, the Referer, and `to`, the Location of a redirect, each through `clean_url`), the device class, the signed-in member's short name and the client address (see `_client`). Its line never holds a cookie, a
header other than those two (the host is stored as a name, the user agent as its app token and version or a browser family), a token or a query value other than `board` and `item`. A failure writing it never reaches the request. It is formed and written on a worker thread (the member lookup reads files), so it never holds a response up, and a day file stops at ARRIVAL_DAY_MAX_BYTES.

What a line of the request log never holds: the query string (the route is the path, with each path parameter's value replaced by its name), a header, a cookie, a token, a body, an address, a user agent, the text of an exception.
No free text of a visitor's reaches the file: a path that matched no route is `(unmatched)`, a path parameter is its name, a file the board does not have is `/{name}`, a client verb is kept only when the
client API's handler took it (`/client/<verb>`; any other is `/client/{other}`), the method is one of the standard seven or `OTHER`, and an exception is written as its type and the place it was raised (`err`), never its message.
The one label a caller supplies is the `sender` of an MCP tool call: it is the line's `caller` only for a tool the server has, after the call was accepted, and only in the strict shape a session name has; any other is `anon`.

The MCP endpoint is one path for every call, so its route comes from the tool layer, which has parsed the call anyway: `RequestRoute`, the outermost tool middleware, puts `mcp:<json-rpc method>` and, for a tool call,
`tool:<name>` (the name of a tool the server has; `tool:{other}` for any other) and the call's `sender` on a small dict that lives on the request's ASGI scope (`note`); the wrapper reads it when the request ends. The
client API's routes put the machine's name, and the verb they handled, there the same way (`note` in routes/client_api.py). A request nobody noted is `anon`.

`install(mcp)` makes `mcp.http_app` return the wrapped app. A warm standby copy (STACKSHOT_READ_ONLY) writes nothing under its state directory, so it keeps no log."""
from __future__ import annotations

import asyncio
import ipaddress
import os
import re
import time
from typing import Any
from urllib.parse import parse_qsl, urlsplit

from fastmcp.server.middleware import Middleware as _MW

from stackshot import paths as _paths, version as _version
from stackshot.core import config as _cfg, members as _members, readonly as _ro
from stackshot.core import requestlog as _log
from stackshot.core import timing as _timing
from stackshot.core import proc as _proc
from stackshot.core.text import one_line

KEY = "stackshot.requestlog"          # the scope key of the dict the tool layer and the routes note into
UNMATCHED = "(unmatched)"
METHODS = frozenset({"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"})     # the methods a line names; the parser takes any token as a method, so any other is "OTHER"
_SENDER = re.compile(r"^[a-z0-9][a-z0-9-]{0,60}$")         # the shape of a session name as a caller label; the tools check no shape themselves
OTHER = "{other}"                     # what a client verb or a tool name the server does not have is called
_RENAMED = {"what": "other"}          # the path parameter /client/{what} when no handler took its value: named by what it means, not by the value

_LOG: Any = None                      # the process's RequestLog, made on first use
_ARRIVALS: Any = None                 # the process's arrival log (how a page request arrived), made on first use
ARRIVAL_KEEP_DAYS = 14                # the arrival log's retention; the request log's own stays `core.requestlog.KEEP_DAYS` (90)
ARRIVAL_DAY_MAX_BYTES = 5 * 1024 * 1024   # one arrival day file's ceiling: a line that would pass it is dropped (14 days at most 70 MiB)
ARRIVAL_PENDING_MAX = 256             # arrival lines waiting for their thread (the member lookup and the write); one more is dropped, never the page


def log() -> Any:
    """The process's request log under `<state>/requests`."""
    global _LOG
    if _LOG is None:
        _LOG = _log.RequestLog(_cfg.state("requests"))
    return _LOG


def arrivals() -> Any:
    """The process's arrival log under `<state>/arrivals`: the same writer, day files, gzip and pruning as the request log, kept ARRIVAL_KEEP_DAYS days."""
    global _ARRIVALS
    if _ARRIVALS is None:
        _ARRIVALS = _log.RequestLog(_cfg.state("arrivals"), keep_days=ARRIVAL_KEEP_DAYS, max_bytes=ARRIVAL_DAY_MAX_BYTES)
    return _ARRIVALS


def note(scope_or_request: Any, **fields: Any) -> None:
    """Put `route`, `caller`, `reason` (a fixed word for why it was refused) and/or `times` (a page's phases, names to milliseconds) on the request's line. Never raises; a request with no log holder (a test client without the wrapper) takes nothing."""
    try:
        scope = getattr(scope_or_request, "scope", scope_or_request)
        holder = scope.get(KEY)
        if holder is not None:
            holder.update({k: v for k, v in fields.items() if v})
    except Exception:  # noqa: BLE001
        pass


def _label(v: Any, n: int = 60) -> str:
    return one_line(v)[:n]


def template(path: str, params: dict[str, Any], status: int, matched: bool) -> str:
    """The route of a request that nobody named: the path with each path parameter's value replaced by `{name}` (the client verb's by `{other}`), so one route groups and no value a visitor chose is kept;
    a catch-all is one `{name}` whatever its first folder; a path no route took is UNMATCHED. `status` is not used: the same path is the same route whatever the answer."""
    if not matched:
        return UNMATCHED
    out = path
    for k, v in sorted(params.items(), key=lambda kv: -len(str(kv[1]))):
        s = str(v)
        if not s:
            continue
        name = "{" + _RENAMED.get(k, k) + "}"
        if "/" in s or out.endswith("/" + s):                   # a `{name:path}` tail: the rest of the path
            i = out.rfind(s)
            out = out[:i] + name
            continue
        parts = out.split("/")
        for j, seg in enumerate(parts):
            if seg == s:
                parts[j] = name
                break
        out = "/".join(parts)
    return out or "/"


# ---------------------------------------------------------------------------- how a page request arrived
_URL_QUERY_KEPT = frozenset({"board", "item"})              # the only query parameters a stored referer or redirect target keeps (by name: a value under any other name is dropped, whatever it looks like)
_URL_VALUE = re.compile(r"[A-Za-z0-9_.\-]{1,64}")           # and only when the value is name-shaped
_TOKENISH = re.compile(r"[A-Za-z0-9_\-]")
_TOKEN_MIN = 20                                              # a path segment with this many of [A-Za-z0-9_-] is written `{token}`, with a digit or not
_TOKEN_CHARS = ".%+=;"                                       # and so is one holding any of these (an encoded value, a file name, a matrix parameter)
_SECRET_AFTER = frozenset({"files-up"})                      # a prefix whose next path segment is a secret (the memo box's upload token)
_CTRL = re.compile(r"[\x00-\x20\x7f-\x9f]")
_BOT = re.compile(r"bot|crawl|spider|slurp|preview|fetch|monitor|curl|wget|python|httpx|java/|go-http|okhttp|node|axios|mail|slack|discord|telegram|whatsapp|facebookexternal", re.I)
_PHONE = re.compile(r"iphone|ipod|android|mobile|windows phone", re.I)
ARRIVAL_SKIP = ("mcp:", "tool:", "/client/", "/mcp")                 # the machines' own calls are not page requests
ARRIVAL_SKIP_PATHS = ("/client", "/keys")                            # the machines' and callers' own paths, bare or with a tail: a catch-all route labels an unmatched one `/{name}`, which the route prefixes above miss
UA_MAX = 80
HOST_MAX = 100
_HOST = re.compile(r"[a-z0-9][a-z0-9.\-]*")                                  # a host name as stored: the leading run of name characters (no port, no path, no query)
_APP = re.compile(r"(?<![\w./-])([A-Za-z][A-Za-z0-9._-]{0,30})/([0-9][A-Za-z0-9.]{0,15})")     # an app's `name/version` token of a User-Agent
_ENGINE = frozenset({"mozilla", "applewebkit", "khtml", "gecko", "chrome", "chromium", "safari", "version", "mobile", "firefox", "edg", "edge", "edga", "edgios", "opr", "crios", "fxios", "samsungbrowser", "build"})
_FAMILIES = (("Edge", re.compile(r"\b(?:edg|edga|edgios|edge)/", re.I)), ("Opera", re.compile(r"\bopr/", re.I)), ("Firefox", re.compile(r"\b(?:firefox|fxios)/", re.I)),
             ("Chrome", re.compile(r"\b(?:chrome|chromium|crios)/", re.I)), ("Safari", re.compile(r"\bsafari/", re.I)))


def _tokenish(seg: str) -> bool:
    """True for a path segment or query value that may be a secret: 20 or more characters of [A-Za-z0-9_-] (a digit or not), or any of `.` `%` `+` `=` `;`."""
    return len(_TOKENISH.findall(seg)) >= _TOKEN_MIN or any(c in seg for c in _TOKEN_CHARS)


def _segment(seg: str) -> str:
    """A path segment as it may be stored: itself, or `{token}`. A page's `.html` ending is set aside before the check (`12.html` is the page of item 12), so it is no reason to mask."""
    stem = seg[:-5] if seg.endswith(".html") else seg
    return "{token}" if _tokenish(stem) else seg


def clean_url(raw: Any, n: int = 200) -> str:
    """A referer or a redirect target as it may be stored: scheme and host (no port, no user or password), the path with a token-looking segment replaced by `{token}`, and of the query only
    `board` and `item` with a name-shaped value. The fragment and every other parameter go. "" for an empty value, a scheme that is not http(s), or text that does not parse."""
    s = _CTRL.sub("", str(raw or ""))[:2000]
    if not s:
        return ""
    try:
        u = urlsplit(s)
        host = u.hostname or ""
    except ValueError:
        return ""
    if u.scheme and (u.scheme not in ("http", "https") or not host):
        return ""
    segs = u.path.split("/")
    path = "/".join("{token}" if (i and segs[i - 1] in _SECRET_AFTER) else _segment(seg) for i, seg in enumerate(segs))
    keep = [f"{k}=" + ("{token}" if _tokenish(v) or not _URL_VALUE.fullmatch(v) else v)
            for k, v in parse_qsl(u.query, keep_blank_values=False, max_num_fields=50) if k in _URL_QUERY_KEPT]
    out = (f"{u.scheme}:" if u.scheme else "") + (f"//{host}" if host else "") + path + ("?" + "&".join(keep) if keep else "")      # a scheme-relative `//user:pw@h/p` keeps its two slashes and no scheme
    return out[:n]


def device(ua: str) -> str:
    """`bot`, `phone` or `desktop` from a User-Agent text; no User-Agent is `bot` (a script)."""
    if not ua or _BOT.search(ua):
        return "bot"
    return "phone" if _PHONE.search(ua) else "desktop"


def host_of(raw: str) -> str:
    """The request's host as it may be stored: lowercased, its leading run of `[a-z0-9.-]` (a port, a path or anything after it is cut), at most HOST_MAX characters; "" for none."""
    m = _HOST.match(str(raw or "").strip().lower()[:300])
    return m.group(0)[:HOST_MAX] if m else ""


def app_of(ua: str) -> str:
    """The app token of a User-Agent, never its text: `name/version` of the first token that is not a browser engine's own (`salaapp/0.5.10`; name [A-Za-z0-9._-] at most 31, version at most 16), else a browser's family
    only (`Edge`, `Opera`, `Firefox`, `Chrome`, `Safari`), else "". Never raises."""
    ua = _CTRL.sub(" ", str(ua or ""))[:512]
    for m in _APP.finditer(ua):
        if m.group(1).lower() not in _ENGINE:
            return f"{m.group(1)}/{m.group(2)}"
    for name, rx in _FAMILIES:
        if rx.search(ua):
            return name
    return ""


def _header(scope: Any, name: bytes) -> str:
    for k, v in scope.get("headers") or ():
        if k.lower() == name:
            return v.decode("latin-1")
    return ""


def _member(scope: Any) -> str:
    """The signed-in member's short name (the key the members file stores), "" when the request carries no valid sign-in. Only the name: never the cookie, the address or the account id."""
    from starlette.requests import Request
    from stackshot.core import members as _members
    from stackshot.web.auth import signin as _signin
    d = _signin._ui_session(Request(scope))
    p = _members.person_of_email(d.get("email")) if d else None
    return _label(p.name, 40) if p else ""


def _client(scope: Any) -> str:
    """The real client address: `scope["client"]`, which uvicorn has already set from X-Forwarded-For when (and only when) the connection comes from the loopback proxy in front of the server. A header is never read here."""
    c = scope.get("client")
    try:
        return str(ipaddress.ip_address(str(c[0]))) if c and c[0] else ""
    except ValueError:
        return ""


def arrival(scope: Any, route: str, status: int, location: str) -> dict[str, Any] | None:
    """The arrival line of a page request (GET or HEAD, not a machine's own call), None for any other. Empty fields are left out. Raises nothing the caller does not catch."""
    path = str(scope.get("path") or "")
    if scope.get("method") not in ("GET", "HEAD") or route.startswith(ARRIVAL_SKIP) or any(path == p or path.startswith(p + "/") for p in ARRIVAL_SKIP_PATHS) or path == "/mcp" or path.startswith("/mcp/"):
        return None
    ua = _CTRL.sub(" ", _header(scope, b"user-agent")).strip()
    dev = device(ua)
    rec: dict[str, Any] = {"method": scope.get("method"), "route": route, "status": status, "dev": dev, "ref": clean_url(_header(scope, b"referer")),
                           "to": clean_url(location) if 300 <= status < 400 else "", "who": "", "ip": _client(scope),
                           "host": host_of(_header(scope, b"host")), "app": app_of(ua)}
    if dev == "bot" and ua:
        rec["ua"] = ua[:UA_MAX]                                  # a bot's name says which tool opened the link (a preview of a link in chat or mail); a person's browser string is not kept
    try:
        rec["who"] = _member(scope)
    except Exception:  # noqa: BLE001  — a line without a member is still a line
        pass
    return {k: v for k, v in rec.items() if v not in ("", None)}


def _method(m: Any) -> str:
    """The request's method when it is one of METHODS, else "OTHER": a raw request line can carry any token, and a line must hold nothing a visitor chose."""
    return m if isinstance(m, str) and m in METHODS else "OTHER"


def _err(e: BaseException) -> str:
    """Where an exception came from, and nothing it says: its type name and the innermost frame's `module:function:line`. The message and the arguments are never read (they can hold a URL with a
    password, a header, a body); the server's own traceback, in its journal, has them."""
    tb = e.__traceback__
    while tb is not None and tb.tb_next is not None:
        tb = tb.tb_next
    where = ""
    if tb is not None:
        where = f" at {tb.tb_frame.f_globals.get('__name__', '?')}:{tb.tb_frame.f_code.co_name}:{tb.tb_lineno}"
    return f"{e.__class__.__name__}{where}"


class RequestLogMiddleware:
    """The pure ASGI wrapper. `app` is the whole HTTP application; the attributes the server reads off it (`state`, `router`, ...) come from it."""

    def __init__(self, app: Any, requests: Any = None, clock: Any = time.perf_counter, arrivals: Any = None) -> None:
        self.app = app
        self.requests = requests
        self.clock = clock
        self.arrivals = arrivals            # a test's arrival log; with `requests` given and no `arrivals`, no arrival line is written
        self._pending = 0                   # arrival lines handed to a thread and not yet done

    def __getattr__(self, name: str) -> Any:      # only what the wrapper does not have itself: app.state.path and the like
        return getattr(self.__dict__["app"], name)

    def _sink(self) -> Any:
        return self.requests if self.requests is not None else log()

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        kind = scope.get("type")
        if kind == "lifespan":
            await self._lifespan(scope, receive, send)
            return
        if kind != "http":
            await self.app(scope, receive, send)
            return
        t0 = self.clock()
        holder: dict[str, Any] = {}
        scope[KEY] = holder
        scope[_timing.ARRIVED] = t0      # where a write's timing starts (core/timing.py)
        seen: dict[str, Any] = {"status": 0, "bytes": 0, "end": None, "length": None, "location": ""}

        async def send_logged(message: Any) -> None:
            t = message.get("type")
            if t == "http.response.start":
                seen["status"] = message.get("status", 0)
                for k, v in message.get("headers") or ():
                    if k.lower() == b"content-length":
                        try:
                            seen["length"] = int(v)
                        except ValueError:
                            pass
                    elif k.lower() == b"location":
                        seen["location"] = v.decode("latin-1")
            elif t == "http.response.body":
                seen["bytes"] += len(message.get("body") or b"")
                if not message.get("more_body"):
                    seen["end"] = self.clock()
            elif t == "http.response.pathsend" and seen["end"] is None:
                seen["end"] = self.clock()
            await send(message)

        err = ""
        try:
            await self.app(scope, receive, send_logged)
        except BaseException as e:
            if isinstance(e, Exception):
                err = _err(e)
            raise
        finally:
            try:
                self._finish(scope, holder, seen, t0, err)
            except Exception:  # noqa: BLE001  — the line is lost, the request is not
                pass

    def _finish(self, scope: Any, holder: dict[str, Any], seen: dict[str, Any], t0: float, err: str) -> None:
        end = seen["end"] if seen["end"] is not None else self.clock()
        status = seen["status"] or (500 if err else 0)
        if not err and status >= 500:
            err = f"status {status}"                                   # an answer of the app's own: no exception, so no type or place
        route = holder.get("route") or template(str(scope.get("path") or ""), scope.get("path_params") or {}, status, scope.get("endpoint") is not None)
        size = seen["bytes"] or seen["length"] or 0
        rec: dict[str, Any] = {"method": _method(scope.get("method")), "route": route, "status": status, "ms": round((end - t0) * 1000.0, 1),
                               "bytes": size, "caller": _label(holder.get("caller")) or "anon"}
        if holder.get("reason"):
            rec["reason"] = _label(holder.get("reason"))
        if holder.get("times"):
            rec["times"] = holder["times"]
        if err:
            rec["err"] = err
        self._sink().write(rec)
        try:                                                           # the arrival line is its own write, on a thread: a failure or a slow member lookup never touches the request line or the response
            if self._arrival_sink() is not None and self._pending < ARRIVAL_PENDING_MAX:
                fut = asyncio.get_running_loop().run_in_executor(None, self._write_arrival, scope, route, status, seen["location"])
                self._pending += 1                                     # only the loop's thread changes the count; the callback runs there too
                fut.add_done_callback(self._arrival_done)
        except Exception:  # noqa: BLE001
            pass

    def _arrival_sink(self) -> Any:
        """Where an arrival line goes, None for none: a standby copy writes nothing, checked at each write (the switch can change after the wrapper is built)."""
        return None if _ro.is_read_only() else (self.arrivals if self.arrivals is not None else (arrivals() if self.requests is None else None))

    def _write_arrival(self, scope: Any, route: str, status: int, location: str) -> None:
        """On a worker thread: form the line (the member lookup is in it) and write it. Raises nothing."""
        try:
            sink = self._arrival_sink()
            a = arrival(scope, route, status, location) if sink is not None else None
            if a is not None:
                sink.write(a)
        except Exception:  # noqa: BLE001
            pass

    def _arrival_done(self, fut: Any) -> None:
        self._pending = max(0, self._pending - 1)

    async def _lifespan(self, scope: Any, receive: Any, send: Any) -> None:
        async def send_logged(message: Any) -> None:
            t = message.get("type")
            try:
                if t == "lifespan.startup.complete":
                    self._sink().write({"kind": "start", "pid": os.getpid(), **_start_facts()})
                elif t == "lifespan.shutdown.complete":
                    self._sink().write({"kind": "stop", "pid": os.getpid()})
            except Exception:  # noqa: BLE001
                pass
            await send(message)
        await self.app(scope, receive, send_logged)


def _start_facts() -> dict[str, Any]:
    """What a start line says besides the pid: the checkout's short head and where the minute runner runs ("inline", or "unit")."""
    out: dict[str, Any] = {}
    try:
        head = _proc.git(_paths.ROOT, "rev-parse", "--short", "HEAD", text=True, timeout=3).stdout.strip()
        if head:
            out["head"] = head
    except Exception:  # noqa: BLE001  — a start with no head is still a start
        pass
    v = _version.read()
    if v:
        out["version"] = v
    try:
        out["mode"] = _cfg.runner_process()
    except Exception:  # noqa: BLE001
        pass
    return out


class RequestRoute(_MW):
    """The outermost tool middleware: names the request the call arrived in. A message gets `mcp:<json-rpc method>`; a tool call `tool:<name>` and its `sender` as the caller. It reads what the
    tool layer has parsed and changes nothing."""

    async def on_message(self, context, call_next):  # type: ignore[override]
        self._note(context, route="mcp:" + _label(getattr(context, "method", "") or "?", 40))
        return await call_next(context)

    async def on_call_tool(self, context, call_next):  # type: ignore[override]
        msg = context.message
        name = str(getattr(msg, "name", "") or "")
        args = getattr(msg, "arguments", None)
        sender = args.get("sender") if isinstance(args, dict) else ""
        known = False
        try:                                                             # a name the caller made up is not a route
            known = (await context.fastmcp_context.fastmcp.get_tool(name)) is not None
        except Exception:  # noqa: BLE001
            pass
        self._note(context, route="tool:" + (name if known else OTHER))
        out = await call_next(context)                                   # a call the tool layer refused (a made-up argument, a bad value) raises here and names no caller
        now = getattr(msg, "arguments", None)      # a member who does not run the board is re-stamped further in: the name the call gave is not noted
        if known and isinstance(sender, str) and _SENDER.match(sender) and not (isinstance(now, dict) and _members.from_label(now.get("sender"))):
            self._note(context, caller=sender)
        return out

    @staticmethod
    def _note(context: Any, **fields: Any) -> None:
        try:
            from fastmcp.server.dependencies import get_http_request
            note(get_http_request(), **fields)
        except Exception:  # noqa: BLE001  — no HTTP request (an in-process call): nothing to name
            pass


def install(mcp: Any) -> None:
    """Make `mcp.http_app(...)` (what `run_async` serves) return the app inside the wrapper. Not on a warm standby copy."""
    if _ro.is_read_only():
        return
    plain = mcp.http_app

    def http_app(*a: Any, **kw: Any) -> Any:
        return RequestLogMiddleware(plain(*a, **kw))
    mcp.http_app = http_app

