"""timing.py (core): where a page request's time goes, read live: a `Server-Timing` header on each page GET and one stderr line for a slow one. Names and milliseconds only, and on the line the counts of COUNTS.

`install(mcp)` wraps the HTTP app. The wrapper holds one dict per GET or HEAD request in a context variable, so the code that draws a page (worker threads and tasks inherit the context) adds to it
with `phase`, `timed` or `in_thread`; with no request held they do nothing. A phase is wall time, summed over its repeats, and may hold other phases (docs/request-log.md lists which); one entered
inside itself counts once. The header goes on a 2xx HTML answer to a signed-in request (`signed_in`, called by the sign-in's own reads); the line is printed for one, a redirect, or a `home_rows` answer, that took more than SLOW_MS to start."""
from __future__ import annotations

import atexit
import contextlib
import contextvars
import functools
import gc
import inspect
import sys
import threading
import time
from typing import Any, Callable, Iterator

from stackshot.core import xlock as _xlock

SLOW_MS = 800.0
COUNTS = frozenset({"openrows"})      # what `count` records: a number beside the phases on the slow line, no time, and left out of the header
_held: "contextvars.ContextVar[dict[str, float] | None]" = contextvars.ContextVar("stackshot.timing", default=None)
_open: "contextvars.ContextVar[frozenset[str]]" = contextvars.ContextVar("stackshot.timing.open", default=frozenset())
_lock = threading.Lock()
_who: "contextvars.ContextVar[list[bool] | None]" = contextvars.ContextVar("stackshot.timing.who", default=None)
_page: "contextvars.ContextVar[list[str] | None]" = contextvars.ContextVar("stackshot.timing.page", default=None)


_gc_ms, _gc_from = 0.0, 0.0      # garbage collection stops every thread, so a request is charged what the process spent while it ran, not what its own threads set off


def _collected(when: str, _info: dict) -> None:
    global _gc_ms, _gc_from
    if when == "start":
        _gc_from = time.perf_counter()
    elif _gc_from:
        _gc_ms += (time.perf_counter() - _gc_from) * 1000


# ---- where a write's time goes: one stderr line for each update, create, complete and answer of a person
ARRIVED = "stackshot.arrived"      # the ASGI scope key of the request's arrival time (time.perf_counter), set by the request log's wrapper
PARTS = ("sign_in", "registry", "lock_wait", "gates", "model", "page_debt", "github", "tell", "save", "reply")      # the line's parts, in order; no part holds another's time, so they add up to the total
ITEM_PARTS = ("sign_in", "queue", "registry", "sessions", "load", "contact", "chips", "history", "draw", "header", "panel", "css", "other")      # those of an item's views (op=item_page|item_full|item_panel)
_write: "contextvars.ContextVar[_Write | None]" = contextvars.ContextVar("stackshot.timing.write", default=None)
_frames: "contextvars.ContextVar[list | None]" = contextvars.ContextVar("stackshot.timing.write.frame", default=None)      # the open part: the time parts inside it took, and its name
_AS_PART = {"registrydb": "registry", "sessionfile": "sessions"}      # a page phase that is also a part of a write


class _Write:
    def __init__(self, t0: float, parts: tuple[str, ...]) -> None:
        self.t0 = t0
        self.ms: dict[str, float] = dict.fromkeys(parts, 0.0)
        self.gates: float | None = None      # set when the first save starts: what came before it and is in no other part
        self.open = True                      # False once the line is written: a thread that runs on adds nothing
        self.refused = False

    def since(self) -> float:
        return (time.perf_counter() - self.t0) * 1000


def _take(w: "_Write", name: str, own: float, whole: float) -> None:
    with _lock:
        w.ms[name] += max(0.0, own)
        outer = _frames.get()
        if outer is not None:
            outer[0] += whole


@contextlib.contextmanager
def part(name: str) -> Iterator[None]:
    """Count the block as part `name` of the write being timed (PARTS), less what parts inside it count; nothing with no write timed or for another name. The first `save` also closes `gates`."""
    w = _write.get()
    if w is None or not w.open or name not in w.ms:
        yield
        return
    if name == "save" and w.gates is None:
        with _lock:
            w.gates = max(0.0, w.since() - sum(w.ms.values()))
    outer = _frames.get()
    if name == "draw" and outer is not None and outer[1] in ("header", "panel", "css"):      # the header's and the panel's own `draw` phase: their time is theirs
        yield
        return
    inner: list = [0.0, name]
    token = _frames.set(inner)
    t0 = time.perf_counter()
    try:
        yield
    finally:
        whole = (time.perf_counter() - t0) * 1000
        _frames.reset(token)
        _take(w, name, whole - inner[0], whole)


def parted(name: str) -> Callable:
    """`part` around every call of a plain function."""
    def wrap(fn: Callable) -> Callable:
        @functools.wraps(fn)
        def called(*a: Any, **kw: Any) -> Any:
            with part(name):
                return fn(*a, **kw)
        return called
    return wrap


def _lock_waited(seconds: float) -> None:
    w = _write.get()
    if w is not None and w.open and "lock_wait" in w.ms:
        _take(w, "lock_wait", seconds * 1000, seconds * 1000)


_xlock.XLock.waited = staticmethod(_lock_waited)


def sign_in_done() -> None:
    """The caller is known and checked: what passed since the request arrived, less the parts counted already, is `sign_in`."""
    w = _write.get()
    if w is not None and w.open:
        with _lock:
            w.ms["sign_in"] = max(0.0, w.since() - sum(v for k, v in w.ms.items() if k != "sign_in"))


@contextlib.contextmanager
def write(op: str, arrived: float | None = None, parts: tuple[str, ...] = PARTS) -> "Iterator[_Write | None]":
    """Time one write and print its line when the block ends: `write timing: op=<op> outcome=ok|refused total=<n>ms <part>=<n>ms …`. No item, person or text is on it. `arrived`: the request's arrival
    (ARRIVED), where the total starts. `parts`: the line's parts; a page passes ITEM_PARTS, and what no part claims is `other`. Inside a write already timed this does nothing."""
    if _write.get() is not None:
        yield None
        return
    w = _Write(arrived if arrived is not None else time.perf_counter(), parts)
    token = _write.set(w)
    try:
        yield w
    except BaseException:
        w.refused = True
        raise
    finally:
        with _lock:
            w.open = False
            total = w.since()
            rest = max(0.0, total - sum(w.ms.values()) - (w.gates or 0.0))
            if "gates" not in w.ms:
                w.ms["other"] = rest
            elif w.gates is None:
                w.ms["gates"] = rest          # nothing was saved: all of it was checking
            else:
                w.ms["gates"], w.ms["reply"] = w.gates, rest
        _write.reset(token)
        print(f"write timing: op={op} outcome={'refused' if w.refused else 'ok'} total={total:.0f}ms " + " ".join(f"{k}={ms:.0f}ms" for k, ms in w.ms.items()), file=sys.stderr, flush=True)


def written(op: str) -> Callable:
    """`write` around an async route: the arrival is read off the request's scope, and an answer of 400 or more is `refused`."""
    def wrap(fn: Callable) -> Callable:
        @functools.wraps(fn)
        async def called(request: Any) -> Any:
            with write(op, request.scope.get(ARRIVED)) as w:
                response = await fn(request)
                if w is not None:
                    w.refused = getattr(response, "status_code", 200) >= 400
                return response
        return called
    return wrap


def page(name: str) -> None:
    """Name the request's page for the slow line: the handler's own name, never the address (it holds a board's name and an item's id)."""
    held = _page.get()
    if held is not None:
        held.append(name)


def signed_in() -> None:
    """The request showed a sign-in that holds: its page answer may say where its time went. A request that never says so gets no header."""
    held = _who.get()
    if held is not None:
        held.append(True)


def add(name: str, ms: float, longest: bool = False) -> None:
    """Add `ms` to the request's phase `name`; with `longest`, keep the larger of the two (for work done side by side)."""
    rec = _held.get()
    if rec is not None:
        with _lock:
            rec[name] = max(rec.get(name, 0.0), ms) if longest else rec.get(name, 0.0) + ms


def phases() -> dict[str, int]:
    """The request's phases so far in whole milliseconds, without the counts of COUNTS; {} with no request held."""
    rec = _held.get()
    if rec is None:
        return {}
    with _lock:
        return {k: round(v) for k, v in rec.items() if k not in COUNTS}


def count(name: str, n: int) -> None:
    """Put the number `n` on the request's slow line as `name` (one of COUNTS)."""
    rec = _held.get()
    if rec is not None:
        with _lock:
            rec[name] = float(n)


@contextlib.contextmanager
def phase(name: str, cpu: bool = False, longest: bool = False) -> Iterator[None]:
    """Time the block as phase `name`. `cpu`: the thread's CPU time of the block is added to `cpu` as well (wall far above it means the thread waited: a busy process or box, or a disk)."""
    with part(_AS_PART.get(name, name)):      # also a part of the line of a write or an item's page, when one is being timed
        if _held.get() is None or name in _open.get():
            yield
            return
        token = _open.set(_open.get() | {name})
        t0, c0 = time.perf_counter(), time.thread_time()
        try:
            yield
        finally:
            add(name, (time.perf_counter() - t0) * 1000, longest)
            if cpu:
                add("cpu", (time.thread_time() - c0) * 1000)
            _open.reset(token)


def timed(name: str, cpu: bool = False) -> Callable:
    """`phase` around every call of a function, plain or async."""
    def wrap(fn: Callable) -> Callable:
        if inspect.iscoroutinefunction(fn):
            @functools.wraps(fn)
            async def awaited(*a: Any, **kw: Any) -> Any:
                with phase(name):
                    return await fn(*a, **kw)
            return awaited

        @functools.wraps(fn)
        def called(*a: Any, **kw: Any) -> Any:
            with phase(name, cpu):
                return fn(*a, **kw)
        return called
    return wrap


async def in_thread(fn: Callable, *a: Any, **kw: Any) -> Any:
    """Starlette's run_in_threadpool, with the wait for a worker thread counted as `queue`."""
    from starlette.concurrency import run_in_threadpool
    asked = time.perf_counter()

    def run() -> Any:
        waited = (time.perf_counter() - asked) * 1000
        add("queue", waited)
        w = _write.get()
        if w is not None and w.open and "queue" in w.ms:
            _take(w, "queue", waited, waited)
        return fn(*a, **kw)
    return await run_in_threadpool(run)


class Timing:
    """The pure ASGI wrapper (module doc). It reads no body and changes nothing but the one header."""

    def __init__(self, app: Any):
        self.app = app

    def __getattr__(self, name: str) -> Any:      # `state`, `router`, `routes` ... are the app's
        return getattr(self.__dict__["app"], name)

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope.get("type") != "http" or scope.get("method") not in ("GET", "HEAD"):
            await self.app(scope, receive, send)
            return
        rec: dict[str, float] = {}
        named: list[str] = []
        who: list[bool] = []
        token, label, asker = _held.set(rec), _page.set(named), _who.set(who)
        t0, gc0 = time.perf_counter(), _gc_ms

        async def out(message: dict[str, Any]) -> None:
            if message.get("type") == "http.response.start":
                if _gc_ms - gc0 >= 1:
                    add("gc", _gc_ms - gc0)
                message = _answered(message, rec, (time.perf_counter() - t0) * 1000, named, bool(who))
            await send(message)
        try:
            await self.app(scope, receive, out)
        finally:
            _held.reset(token)
            _page.reset(label)
            _who.reset(asker)


def _answered(message: dict[str, Any], rec: dict[str, float], total: float, named: list[str], signed: bool) -> dict[str, Any]:
    """The response's start message, with the header when it is a page. A failure here sends the message as it was."""
    try:
        status = int(message.get("status") or 0)
        headers = list(message.get("headers") or ())
        page = 200 <= status < 300 and any(k.lower() == b"content-type" and v.lower().startswith(b"text/html") for k, v in headers)
        if not page and not 300 <= status < 400 and named[:1] != ["home_rows"]:      # the other board's read of the all-boards page is JSON, and the longest part of that page
            return message
        with _lock:
            phases = [*rec.items(), ("total", total)]
        if total > SLOW_MS:
            print(f"slow page: page={named[0] if named else '-'} status={status} " + " ".join(f"{k}={v:.0f}" + ("" if k in COUNTS else "ms") for k, v in phases), file=sys.stderr, flush=True)
        if page and signed:
            message = {**message, "headers": [*headers, (b"server-timing", ", ".join(f"{k};dur={v:.1f}" for k, v in phases if k not in COUNTS).encode("ascii"))]}
    except Exception as e:  # noqa: BLE001  — a timing that cannot be written never costs the page
        print(f"page timing not written: {e.__class__.__name__}", file=sys.stderr, flush=True)
    return message


def install(mcp: Any) -> None:
    """Make `mcp.http_app(...)` return the app inside the wrapper."""
    plain = mcp.http_app
    if _collected not in gc.callbacks:
        gc.callbacks.append(_collected)
        atexit.register(gc.callbacks.remove, _collected)      # the interpreter's last collections run with `time` already cleared, and each would print a traceback

    def http_app(*a: Any, **kw: Any) -> Any:
        return Timing(plain(*a, **kw))
    mcp.http_app = http_app
