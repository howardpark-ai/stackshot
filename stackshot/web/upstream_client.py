"""upstream_client.py (web): the HTTPS client the calls to the private listener of `[sessions_proxy]` share, so a connection and its TLS handshake are reused.

The client is shared between people, so it holds nothing of a request: its cookie jar takes and gives nothing, it has no default auth and no default timeout, and a caller puts every header and
the timeout on the request itself. One client per address, certificate name and verifying context: a pooled connection is found by address alone, so one opened for another certificate name or
against other authorities must never be found. A changed setting is another key and so another client; the one it replaces keeps serving what it was already sending and is closed at shutdown.
An idle connection is kept for KEEPALIVE_SECONDS, below the 5 seconds after which uvicorn closes one by default: a request is not sent on a connection the
listener is about to close, which matters because a write is never sent twice. One the listener has closed already is seen as closed and replaced.
"""
from __future__ import annotations

import asyncio
import ssl
from http.cookiejar import CookieJar, DefaultCookiePolicy
from typing import Any

from starlette.responses import StreamingResponse

from stackshot.web import stopping as _stopping

KEEPALIVE_SECONDS = 3.0
MAX_IDLE = 20
CLOSE_SECONDS = 5.0
_clients: dict[tuple[asyncio.AbstractEventLoop, str, str, ssl.SSLContext], Any] = {}


def client(url: str, host: str, context: ssl.SSLContext) -> Any:
    """The shared client of the listener at `url` whose certificate is checked for `host` by `context`, on the running loop. Never close it: close each answer."""
    import httpx2 as httpx      # installed with the `server` extra, as the front door needs it
    key = (asyncio.get_running_loop(), url, host, context)
    found = _clients.get(key)
    if found is None:
        for old in [k for k in list(_clients) if k[0].is_closed()]:
            _clients.pop(old, None)
        found = _clients[key] = httpx.AsyncClient(
            trust_env=False, follow_redirects=False, verify=context,
            cookies=CookieJar(DefaultCookiePolicy(allowed_domains=[])),      # no domain is allowed, so a Set-Cookie is never kept
            limits=httpx.Limits(max_connections=None, max_keepalive_connections=MAX_IDLE, keepalive_expiry=KEEPALIVE_SECONDS))      # no cap: a live stream holds its connection for hours
    return found


class Relayed(StreamingResponse):
    """A streamed answer that gives its upstream answer back however it ends, also when the caller left before the first part was read."""

    def __init__(self, upstream: Any, content: Any, **kw: Any) -> None:
        super().__init__(content, **kw)
        self._upstream = upstream

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        try:
            await super().__call__(scope, receive, send)
        finally:
            await self._upstream.aclose()


async def close_all() -> None:
    """Close the clients of the running loop."""
    loop = asyncio.get_running_loop()
    for key in [k for k in list(_clients) if k[0] is loop]:
        await _clients.pop(key).aclose()


def _close_at_stop() -> None:
    """Called off the loop's thread at shutdown (web/stopping.py): each loop closes its own clients."""
    for loop in {k[0] for k in list(_clients)}:
        if loop.is_running():
            asyncio.run_coroutine_threadsafe(close_all(), loop).result(CLOSE_SECONDS)


_stopping.BEFORE_STOP.append(_close_at_stop)
