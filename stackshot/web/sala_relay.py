"""sala_relay.py (web): a streaming relay to the private listener of the sala app, for routes a later change adds.

    return await relay(request, "/some/path", Route(...))

This module registers no route. A caller (a route function in a later change) decides who may call, which path is asked for and what is special about it, and hands the request to `relay`.
The relay does the part every such route shares:
  * off unless the config has a `[sala_app]` table (core/sala_app_config.py) on top of a usable `[sessions_proxy]`: then it answers 404 and sends nothing;
  * the address, the certificate name (TLS server name and `Host`), the key file and the certificate check are exactly the sessions page's (web/routes/sessions_proxy.py): the same key
    reader, the same verifying context, the same list of request headers that may go on (FORWARD). Nothing the caller sent outside that list goes on: no cookie, no authorization,
    no door header, no forwarded-for. The key header is the relay's own and replaces any the caller sent; `Route.headers` adds headers the calling route chooses, and those win;
  * `Origin` is checked here and never passed on (the listener compares it with the Host it sees), unless the route sets `own_origin`: then a caller's Origin goes on as the listener's own name. A write with no Origin is refused unless the route is marked `carve_out`;
    an Origin that is `null` or not this server's own host is 403 either way;
  * bodies are never held: the request body is handed to the upstream chunk by chunk as it arrives and counted. A Content-Length above the cap is 413 before the listener is even
    contacted; a body that turns out longer than the cap (or than the length it declared) is cut there, the upstream connection is dropped and the answer is 413. The answer's body is
    streamed back the same way, with its own Content-Length kept (it is passed as it came, still encoded);
  * the connection to the listener is reused, on a client that keeps no cookie and nothing else of a request (web/upstream_client.py);
  * timeouts: `connect_timeout_seconds` and `read_timeout_seconds` of the table, no limit on the total time of a body that keeps moving;
  * `Set-Cookie` of the answer is dropped except for the cookie names the route lists in `Route.set_cookies` (byte for byte, every attribute kept). The relay passes none by default.
Cookie values and the key are never logged: a failure logs one line with the class of the error only.
"""
from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from typing import Any, AsyncIterator
from urllib.parse import urlsplit

from starlette.requests import Request
from starlette.responses import PlainTextResponse, Response

from stackshot.core import agentbox as _ab
from stackshot.core import readonly as _ro
from stackshot.core import sala_app_config as _conf
from stackshot.web import upstream_client as _upstream
from stackshot.web.routes import sessions_proxy as _sp

METHODS = ("GET", "HEAD", "POST")
KEY_HEADER = _sp.KEY_HEADER
_NO_STORE = {"Cache-Control": "no-store"}
_DROP_ANSWER = _sp._DROP_ANSWER      # hop-by-hop headers, `server` and every Set-Cookie: the cookies the route allows are put back one by one
# Never taken from the caller and never accepted from a route either: the relay owns these.
_RESERVED = frozenset({"host", "origin", "cookie", "authorization", "content-length", "transfer-encoding", "connection", KEY_HEADER.lower()})
_CHUNK_LIMIT_MESSAGE = "request too large"
_JOIN = 1024 * 1024


@dataclass(frozen=True)
class Route:
    """What the calling route says about one path."""
    carve_out: bool = False                          # a write with no Origin is accepted (an app that sends none); an Origin that is present must still be this server's own
    set_cookies: frozenset[str] = frozenset()        # the names of the Set-Cookie headers of the answer that are passed on, byte for byte; any other is dropped
    headers: tuple[tuple[str, str], ...] = ()        # headers the route adds to the request, replacing what the caller sent of the same name (never Host, Origin, Cookie, the key or a length)
    own_origin: bool = False                         # a caller that sent an Origin (it passed the check above) has it passed on as the listener's own name, which is what the listener compares it with; one that sent none still sends none
    methods: tuple[str, ...] = METHODS               # the methods the route lets through: GET, HEAD and POST unless the calling route widens it (the sessions page's chunked upload takes PUT and DELETE); any other is a 405

    def __post_init__(self) -> None:
        for name, _ in self.headers:
            if name.lower() in _RESERVED:
                raise ValueError(f"a route cannot set the {name} header: the relay owns it")


def _text(status: int, text: str, headers: dict[str, str] | None = None) -> Response:
    return PlainTextResponse(text, status_code=status, headers={**_NO_STORE, **(headers or {})})


def origin_refused(request: Request, carve_out: bool) -> bool:
    """Whether the caller's Origin makes the request a 403. GET and HEAD need none; any other method needs one that is this server's own host, or none at all on a carve-out path."""
    origin = request.headers.get("origin")
    if not origin:
        return request.method not in ("GET", "HEAD") and not carve_out
    if origin == "null":
        return True
    return urlsplit(origin).netloc.lower() != (request.headers.get("host") or "").lower()


def _forward_headers(request: Request, s: _conf.Settings, key: str, route: Route) -> dict[str, str]:
    h = {k: v for k, v in ((n, request.headers.get(n)) for n in _sp.FORWARD) if v}
    h["host"] = s.host
    h[KEY_HEADER] = key
    for name, value in route.headers:
        h[name.lower()] = value
    if route.own_origin and request.headers.get("origin"):
        h["origin"] = f"https://{s.host}"
    return h


def _allowed_cookies(raw_headers: list[tuple[bytes, bytes]], names: frozenset[str]) -> list[tuple[bytes, bytes]]:
    wanted = {n.encode("latin-1") for n in names}
    return [(b"set-cookie", v) for k, v in raw_headers if k.lower() == b"set-cookie" and v.split(b"=", 1)[0].strip() in wanted]


class _Counted:
    """The request body as the upstream client reads it: chunk by chunk, counted, and cut when it passes `limit`. Nothing is kept."""

    def __init__(self, request: Request, limit: int) -> None:
        self._request, self._limit = request, limit
        self.count = 0
        self.cut = False

    async def __aiter__(self) -> AsyncIterator[bytes]:
        held: list[bytes] = []
        size = 0
        async for part in self._request.stream():
            if not part:
                continue
            self.count += len(part)
            if self.count > self._limit:
                self.cut = True
                raise _Cut()
            held.append(part); size += len(part)
            if size >= _JOIN:      # the server hands over small pieces; fewer, larger writes upstream cost far less per byte (never more than _JOIN is held)
                yield b"".join(held)
                held, size = [], 0
        if held:
            yield b"".join(held)


class _Cut(Exception):
    pass


async def relay(request: Request, path: str, route: Route = Route(), settings: _conf.Settings | None = None) -> Response:
    """Pass `request` on as `path` (starting with `/`, no query: the request's own query is kept) to the sala listener and stream its answer back. See the module's text."""
    s = settings or _conf.settings()
    if not s.enabled or _ab.withheld():      # the listener is on the owner's machine, and a member board shares the server's [sessions_proxy] table
        return _text(404, "not found")
    if request.method not in route.methods:
        return PlainTextResponse("method not allowed", status_code=405, headers={**_NO_STORE, "Allow": ", ".join(route.methods)})
    if not path.startswith("/") or "\x00" in path or "\\" in path or any(ord(c) < 32 or ord(c) == 127 for c in path):
        return _text(404, "not found")
    if request.method not in ("GET", "HEAD") and _ro.is_read_only():
        return _text(503, _ro.REFUSAL)
    key = _sp.KEY.get(s.key_file)
    if not key:
        return _text(403, "forbidden")
    if origin_refused(request, route.carve_out):
        return _text(403, "cross-origin request refused")
    headers = _forward_headers(request, s, key, route)
    declared = request.headers.get("content-length")
    if declared is not None and not (declared.isascii() and declared.isdigit()):
        return _text(400, "bad request")
    limit = s.max_body_bytes
    body: _Counted | None = None
    if request.method not in ("GET", "HEAD"):      # a write carries a body (or none: a DELETE); it is counted the same way
        if declared is not None:
            if int(declared) > s.max_body_bytes:
                return _text(413, _CHUNK_LIMIT_MESSAGE)
            limit = min(limit, int(declared))
            headers["content-length"] = str(int(declared))
        if declared is not None or request.headers.get("transfer-encoding"):
            body = _Counted(request, limit)
    import httpx2 as httpx      # installed with the `server` extra, as the front door needs it
    url = s.url + path + (("?" + request.url.query) if request.url.query else "")
    timeout = httpx.Timeout(connect=s.connect_timeout_seconds, read=s.read_timeout_seconds, write=s.read_timeout_seconds, pool=s.connect_timeout_seconds)
    client = _upstream.client(s.url, s.host, _sp._ssl_context(os.environ.get("SSL_CERT_FILE", "")))
    try:
        req = client.build_request(request.method, url, headers=headers, content=body, timeout=timeout, extensions={"sni_hostname": s.host})
        resp = await client.send(req, stream=True)
    except BaseException as e:  # noqa: BLE001  (a connection, certificate, timeout or cut-body failure: one sentence, the class only)
        if body is not None and body.cut:
            return _text(413, _CHUNK_LIMIT_MESSAGE)
        if not isinstance(e, Exception):
            raise
        print(f"sala_relay: the sala listener did not answer ({e.__class__.__name__})", file=sys.stderr, flush=True)
        return _text(502, "the sala listener did not answer")

    async def chunks() -> AsyncIterator[bytes]:
        try:
            async for part in resp.aiter_raw():
                yield part
        finally:
            await resp.aclose()

    raw = list(resp.headers.raw)
    out = [(k, v) for k, v in raw if k.decode("latin-1").lower() not in _DROP_ANSWER]
    cookies = _allowed_cookies(raw, route.set_cookies)
    if request.method == "HEAD":
        await resp.aclose()
        answer: Response = Response(status_code=resp.status_code)
    else:
        answer = _upstream.Relayed(resp, chunks(), status_code=resp.status_code)
    answer.raw_headers = out + cookies
    return answer
