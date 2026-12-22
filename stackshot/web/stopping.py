"""stopping.py (web): a held request learns that the server was told to stop, so it ends at once instead of at the graceful-stop timeout.

uvicorn's graceful stop waits for every open request, and only then sends the app its lifespan shutdown: a held request cannot learn of the stop from the lifespan. The one thing that is
known at the start is the stop signal itself. So when the lifespan starts (uvicorn has by then put its own SIGTERM and SIGINT handlers in place), a pure ASGI wrapper puts a handler in front of each:
it notes the stop and then calls uvicorn's, which does the stopping as before. The only request the server holds open by design is the client long poll (`POST /client/poll`, in
web/routes/client_api.py); it asks `stopping()` and waits with `pause()`, which returns at once when the stop is noted.

The same wrapper holds back the app's "shutdown complete" until BEFORE_STOP has run: once uvicorn has it, it raises the stop signal again, and on SIGTERM the process dies there, threads and all.
"""
from __future__ import annotations

import asyncio
import signal
from typing import Any

_STOP = False                              # the stop was noted
_LOOP: Any = None                          # the loop the lifespan runs on, and the event on it a held request waits on
_EVENT: Any = None
AFTER_START: list[Any] = []                # called once, on the loop's thread, when the lifespan startup completes (the server answers from here); each must return at once (start a thread)
BEFORE_STOP: list[Any] = []                # called off the loop's thread when the lifespan shuts down, before the process may end; each limits its own time


def stopping() -> bool:
    return _STOP


def begin(*_: Any) -> None:
    """Note the stop and wake what waits. Safe from a signal handler: the wake goes through the loop's thread-safe call."""
    global _STOP
    _STOP = True
    if _LOOP is not None and _EVENT is not None:
        try:
            _LOOP.call_soon_threadsafe(_EVENT.set)
        except RuntimeError:               # the loop is already closed: nothing waits
            pass


async def pause(seconds: float) -> None:
    """Wait up to `seconds`, or less when the stop is noted (at once if it already was)."""
    if _STOP:
        return
    if _EVENT is None:
        await asyncio.sleep(seconds)
        return
    try:
        await asyncio.wait_for(_EVENT.wait(), seconds)
    except asyncio.TimeoutError:
        pass


def arm() -> None:
    """On the running loop: a fresh event, and `begin` in front of the handler each stop signal has now."""
    global _STOP, _LOOP, _EVENT
    _STOP, _LOOP, _EVENT = False, asyncio.get_running_loop(), asyncio.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            prev = signal.getsignal(sig)
            if callable(prev):
                signal.signal(sig, lambda s, f, _prev=prev: (begin(), _prev(s, f)))
        except ValueError:                 # not the main thread: no handler to put in front of, the held request ends at its own deadline
            pass


def _lifespan(send: Any) -> Any:
    """`send` that, after the app reports its startup complete, calls and empties AFTER_START, and before it reports its shutdown over, runs BEFORE_STOP. A callback that raises is passed over: the server serves and stops either way."""
    async def wrapped(message: dict[str, Any]) -> None:
        if message.get("type") in ("lifespan.shutdown.complete", "lifespan.shutdown.failed"):
            for fn in BEFORE_STOP:
                try:
                    await asyncio.to_thread(fn)
                except Exception:  # noqa: BLE001
                    pass
        await send(message)
        if message.get("type") == "lifespan.startup.complete":
            while AFTER_START:
                try:
                    AFTER_START.pop(0)()
                except Exception:  # noqa: BLE001
                    pass
    return wrapped


class Watch:
    """The pure ASGI wrapper: arms at the lifespan scope and changes nothing else."""

    def __init__(self, app: Any):
        self.app = app

    def __getattr__(self, name: str) -> Any:      # what the wrapper does not have itself (`state`, `router`, `routes` ...) is the app's, as the other wrappers do
        return getattr(self.__dict__["app"], name)

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope.get("type") == "lifespan":
            arm()
            send = _lifespan(send)
        await self.app(scope, receive, send)


def install(mcp: Any) -> None:
    """Make `mcp.http_app(...)` (what `run_async` serves) return the app inside the wrapper. On a warm standby copy too: it serves the same polls."""
    plain = mcp.http_app

    def http_app(*a: Any, **kw: Any) -> Any:
        return Watch(plain(*a, **kw))
    mcp.http_app = http_app
