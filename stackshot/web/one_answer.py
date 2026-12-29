"""one_answer.py (web): a request gets one answer, as a pure ASGI wrapper around the HTTP app.

The MCP library's transport can answer a request and then answer it again with its own error: it answers a notification 202 before it hands the message on, and when the session ended in between (the
client's DELETE, the session's server task gone) the hand-over fails. The server refuses the second answer with a RuntimeError. So once an answer is complete, what else the app sends for that request is
dropped, and the closed stream that followed is not raised: the client has its answer and there is no one left to hand the message to. A dropped answer is one line on stderr, with the method and the
status of both answers; the library logs the failure behind it.

Installed inside every other wrapper, so the request log records the answer the client got.
"""
from __future__ import annotations

import sys
from typing import Any

import anyio


class OneAnswer:
    def __init__(self, app: Any):
        self.app = app

    def __getattr__(self, name: str) -> Any:      # what the wrapper does not have itself (`state`, `router`, `routes` ...) is the app's, as the other wrappers do
        return getattr(self.__dict__["app"], name)

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return
        answered, status = False, 0

        async def send_once(message: dict[str, Any]) -> None:
            nonlocal answered, status
            if answered:
                if message.get("type") == "http.response.start":
                    print(f"one_answer: a second answer ({message.get('status')}) to a {scope.get('method')} answered {status} was dropped", file=sys.stderr, flush=True)
                return
            if message.get("type") == "http.response.start":
                status = message.get("status")
            answered = message.get("type") == "http.response.body" and not message.get("more_body")
            await send(message)

        try:
            await self.app(scope, receive, send_once)
        except (anyio.BrokenResourceError, anyio.ClosedResourceError):
            if not answered:
                raise


def install(mcp: Any) -> None:
    """Make `mcp.http_app(...)` (what `run_async` serves) return the app inside the wrapper."""
    plain = mcp.http_app

    def http_app(*a: Any, **kw: Any) -> Any:
        return OneAnswer(plain(*a, **kw))

    mcp.http_app = http_app
