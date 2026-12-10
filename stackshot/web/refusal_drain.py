"""refusal_drain.py (web): a refusal waits for the request's body, as a pure ASGI wrapper around the HTTP app.

The sign-in check answers 401 from the headers alone. A client that sends its headers and its body in two sends (python's http.client does) can then find the socket closed before the body has
arrived: the kernel answers the late bytes with a reset, and the client loses the refusal it was sent. So before any status of 400 or more goes out, what the client is still sending is read, up to
`DRAIN_BYTES` and `DRAIN_SECONDS`. A longer body can still meet a reset. Any other answer passes untouched, and nothing is buffered.

A client that said `Expect: 100-continue` sends no body until it is told to, and asking the server for the body is what tells it. When nothing has asked, the refusal goes out at once.
"""
from __future__ import annotations

import asyncio
from typing import Any

DRAIN_BYTES, DRAIN_SECONDS = 65536, 2.0


class RefusalDrain:
    def __init__(self, app: Any):
        self.app = app

    def __getattr__(self, name: str) -> Any:      # what the wrapper does not have itself (`state`, `router`, `routes` ...) is the app's, as the other wrappers do
        return getattr(self.__dict__["app"], name)

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return
        done = False
        held = any(k == b"expect" and v.lower() == b"100-continue" for k, v in scope.get("headers") or ())      # the client keeps the body until the first receive

        async def read() -> dict[str, Any]:
            nonlocal done, held
            held = False
            m = await receive()
            done = m["type"] != "http.request" or not m.get("more_body")
            return m

        async def drain() -> None:
            n = 0
            while not done and n < DRAIN_BYTES:
                n += len((await read()).get("body") or b"")

        async def send_after_body(m: dict[str, Any]) -> None:
            if m["type"] == "http.response.start" and m["status"] >= 400 and not held:
                try:
                    await asyncio.wait_for(drain(), DRAIN_SECONDS)
                except asyncio.TimeoutError:
                    pass
            await send(m)

        await self.app(scope, read, send_after_body)


def install(mcp: Any) -> None:
    """Make `mcp.http_app(...)` (what `run_async` serves) return the app inside the wrapper."""
    plain = mcp.http_app

    def http_app(*a: Any, **kw: Any) -> Any:
        return RefusalDrain(plain(*a, **kw))

    mcp.http_app = http_app
