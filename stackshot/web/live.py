"""live.py (web): how an open page learns that something changed, with no request on a timer.

The page opens one server-sent event stream (`?live=1` on an address it may already read, so the same sign-in check answers it). The server looks at what the page shows every few seconds and sends an
event only when it differs from what it sent last; an unchanged page gets a `ping` every PING_S seconds, which carries the latest state and keeps the connection open through a proxy. The look is shared:
`shared()` computes once for all the streams that ask for the same thing, so more open tabs do not mean more reads.

The script half (WATCH_JS, `window.ssWatch`) closes the stream while the tab is hidden and opens it again when it is shown (the first event is the catch-up), and reconnects after a lost connection
with a wait that doubles from 1 s to 60 s."""
from __future__ import annotations

import asyncio
import json
import threading
import time
import weakref
from typing import Any, Awaitable, Callable

from starlette.requests import Request
from starlette.responses import StreamingResponse

from stackshot.web import board_home as _board_home, i18n as _i18n, stopping as _stopping

EVERY_S = 5.0          # how often a stream looks
PING_S = 25.0          # the longest silence on a stream: under the idle limits of the proxies in front, and the page's 60 s watchdog
_KEEP = 256            # shared results kept at most

_CACHE: "dict[Any, tuple[float, Any]]" = {}                       # key -> (monotonic time it was made, value)
_CACHE_LOCK = threading.Lock()
_FLIGHT: "weakref.WeakKeyDictionary[Any, dict[Any, asyncio.Lock]]" = weakref.WeakKeyDictionary()      # per event loop: one computation per key at a time


def wanted(request: Request) -> bool:
    """True when the request asks for the event stream of its address."""
    return request.query_params.get("live") == "1"


async def shared(key: Any, ttl: float, make: Callable[[], Awaitable[Any]]) -> Any:
    """`make()`'s result, made at most once per `ttl` seconds for all who ask with `key`."""
    locks = _FLIGHT.setdefault(asyncio.get_running_loop(), {})
    async with locks.setdefault(key, asyncio.Lock()):
        with _CACHE_LOCK:
            held = _CACHE.get(key)
        if held is not None and time.monotonic() - held[0] < ttl:
            return held[1]
        at = time.monotonic()
        value = await make()
        with _CACHE_LOCK:
            if len(_CACHE) >= _KEEP:
                _CACHE.pop(min(_CACHE, key=lambda k: _CACHE[k][0]), None)
            _CACHE[key] = (at, value)
        return value


def _event(name: str, data: Any) -> str:
    return (f"event: {name}\n" if name else "") + "data: " + json.dumps(data, separators=(",", ":")) + "\n\n"


def stream(look: Callable[[], Awaitable["tuple[Any, Any] | None"]], wake: "Callable[[], Awaitable[None]] | None" = None, done: "Callable[[], None] | None" = None) -> StreamingResponse:
    """The event stream. `look()` answers (what to compare, what to send), or None when the reader may no longer read (the stream ends, and the page's reconnect meets the plain refusal).
    `wake()` returns when a change may have happened before EVERY_S is over; `done()` runs when the stream ends. `look()` runs in the request's language and for its viewer: the body is sent
    after the handler has returned, where neither is set any more."""
    lang, who, links = _i18n.current(), _board_home.viewer(), _board_home.links_open()

    async def events():
        last, sent = object(), 0.0
        try:
            while not _stopping.stopping():
                try:
                    with _i18n.use(lang), _board_home.use_viewer(who), _board_home.use_links_open(links):
                        got = await look()
                except Exception:  # noqa: BLE001  — a look that fails ends the stream: the page reconnects, waiting longer each time
                    return
                if got is None:
                    return
                key, data = got
                now = time.monotonic()
                if key != last:
                    yield _event("", data)
                    last, sent = key, now
                elif now - sent >= PING_S:
                    yield _event("ping", data)
                    sent = now
                waits = [asyncio.ensure_future(_stopping.pause(EVERY_S))] + ([asyncio.ensure_future(wake())] if wake else [])
                try:
                    await asyncio.wait(waits, return_when=asyncio.FIRST_COMPLETED)
                finally:
                    for w in waits:
                        w.cancel()
        finally:
            if done:
                done()

    return StreamingResponse(events(), media_type="text/event-stream", headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


# window.ssWatch(url, on, lost) -> {stop}. `on(data)` gets every event and ping; `lost()` is called once when a connection is lost or refused, before the reconnects. One stream per url: a second call
# (the sala shell drawing a page again) stops the first, and a stream whose page fragment was taken out of the document stops at its next event.
WATCH_JS = (r"window.ssWatch=function(url,on,lost){var all=window.ssWatches||(window.ssWatches={});if(all[url])all[url].stop();"
            r"var es=null,wait=1000,t=0,w=0,ended=false,told=false,root=document.querySelector('[data-ss-fragment]'),me={stop:stop};all[url]=me;"
            r"function shut(){clearTimeout(t);clearTimeout(w);if(es){es.close();es=null}}"
            r"function gone(){if(root&&!root.isConnected)stop();return ended}"
            r"function stop(){ended=true;shut()}"
            r"function alive(){clearTimeout(w);w=setTimeout(retry,60000)}"
            r"function retry(){shut();if(gone()||document.hidden)return;if(!told){told=true;if(lost)lost()}if(ended)return;t=setTimeout(open,wait+Math.random()*wait/4);wait=Math.min(wait*2,60000)}"
            r"function get(e){if(gone())return;wait=1000;told=false;alive();var d;try{d=JSON.parse(e.data)}catch(x){return}on(d)}"
            r"function open(){if(es||gone()||document.hidden||!window.EventSource)return;es=new EventSource(url);alive();es.onmessage=get;es.addEventListener('ping',get);es.onerror=retry}"
            r"function now(){if(ended)return;shut();wait=1000;told=false;open()}"
            r"document.addEventListener('visibilitychange',function(){if(document.hidden)shut();else now()});"
            r"window.addEventListener('online',now);window.addEventListener('pagehide',shut);window.addEventListener('pageshow',function(e){if(e.persisted)now()});"
            r"open();return me};")
