"""timing.py (core): where a page request's time goes, read live: a `Server-Timing` header on each page GET and one stderr line for a slow one. Names and milliseconds only, and on the line the counts of COUNTS.

`install(mcp)` wraps the HTTP app. The wrapper holds one dict per GET or HEAD request in a context variable, so the code that draws a page (worker threads and tasks inherit the context) adds to it
with `phase`, `timed` or `in_thread`; with no request held they do nothing. A phase is wall time, summed over its repeats, and may hold other phases (docs/request-log.md lists which); one entered
inside itself counts once. Every slow one also prints a second line, `slow draw:`, that splits each step into wall and CPU time: the phases, plus the steps only that line has (`step`, `locked`: lock waits by name, subprocesses, the reads of a draw). The header goes on a 2xx HTML answer to a signed-in request (`signed_in`, called by the sign-in's own reads); the line is printed for one, a redirect, or a `home_rows` answer, that took more than SLOW_MS to start."""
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

try:
    import resource      # POSIX only: the puller reaches this module on a Windows box (docs/windows.md)
except ImportError:
    resource = None

SLOW_MS = 800.0
TIMED_READS = ("home_rows", "client_items")      # the JSON reads that print the slow lines too: the longest part of the all-boards page, and the read a client's watch repeats
COUNTS = frozenset({"openrows"})      # what `count` records: a number beside the phases on the slow line, no time, and left out of the header
_held: "contextvars.ContextVar[dict[str, float] | None]" = contextvars.ContextVar("stackshot.timing", default=None)
_open: "contextvars.ContextVar[frozenset[str]]" = contextvars.ContextVar("stackshot.timing.open", default=frozenset())
_lock = threading.Lock()
_who: "contextvars.ContextVar[list[bool] | None]" = contextvars.ContextVar("stackshot.timing.who", default=None)
_page: "contextvars.ContextVar[list[str] | None]" = contextvars.ContextVar("stackshot.timing.page", default=None)


_WALL, _CPU, _USE = "w:", "c:", "n:"      # keys of the held dict that only the `slow draw` line reads: a step's wall time, a step's thread CPU time, a count of what the thread did
_USES = (("inblock", "ru_inblock"), ("majflt", "ru_majflt"), ("vcsw", "ru_nvcsw"), ("icsw", "ru_nivcsw"))      # blocks read from disk, major page faults, the times the thread blocked and was preempted
_RUSAGE_THREAD = getattr(resource, "RUSAGE_THREAD", None)      # None where a thread's own usage cannot be read: the `slow draw` line then leaves the _USES counts out
_gc_ms, _gc_from = 0.0, 0.0      # garbage collection stops every thread, so a request is charged what the process spent while it ran, not what its own threads set off


def _collected(when: str, _info: dict) -> None:
    global _gc_ms, _gc_from
    if when == "start":
        _gc_from = time.perf_counter()
    elif _gc_from:
        _gc_ms += (time.perf_counter() - _gc_from) * 1000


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
        return {k: round(v) for k, v in rec.items() if k not in COUNTS and ":" not in k}


def count(name: str, n: int) -> None:
    """Put the number `n` on the request's slow line as `name` (one of COUNTS)."""
    rec = _held.get()
    if rec is not None:
        with _lock:
            rec[name] = float(n)


@contextlib.contextmanager
def phase(name: str, cpu: bool = False, longest: bool = False, threaded: bool = True) -> Iterator[None]:
    """Time the block as phase `name`. `cpu`: the thread's CPU time of the block is added to `cpu` as well (wall far above it means the thread waited: a busy process or box, or a disk). `threaded` False: the block is awaited, so its thread's CPU time is not its own and is not recorded."""
    if _held.get() is None or name in _open.get():
        yield
        return
    outer = threaded and not _open.get()      # counted once for each outermost phase of a thread
    use0 = resource.getrusage(_RUSAGE_THREAD) if outer and _RUSAGE_THREAD is not None else None
    token = _open.set(_open.get() | {name})
    t0, c0 = time.perf_counter(), time.thread_time()
    try:
        yield
    finally:
        add(name, (time.perf_counter() - t0) * 1000, longest)
        if cpu:
            add("cpu", (time.thread_time() - c0) * 1000)
        if threaded:
            add(_CPU + name, (time.thread_time() - c0) * 1000, longest)
        if use0 is not None:
            use = resource.getrusage(_RUSAGE_THREAD)
            for key, field in _USES:
                add(_USE + key, getattr(use, field) - getattr(use0, field))
        _open.reset(token)


@contextlib.contextmanager
def step(name: str) -> Iterator[None]:
    """Time the block as a step of the `slow draw` line alone (wall and thread CPU): not in the header, not on the `slow page` line. With no request held it does nothing."""
    if _held.get() is None or _WALL + name in _open.get():
        yield
        return
    token = _open.set(_open.get() | {_WALL + name})
    t0, c0 = time.perf_counter(), time.thread_time()
    try:
        yield
    finally:
        add(_WALL + name, (time.perf_counter() - t0) * 1000)
        add(_CPU + name, (time.thread_time() - c0) * 1000)
        _open.reset(token)


@contextlib.contextmanager
def locked(lock: Any, name: str) -> Iterator[None]:
    """`with lock`, the wait for it recorded as the step `lock.<name>`."""
    with step("lock." + name):
        lock.acquire()
    try:
        yield
    finally:
        lock.release()


def timed(name: str, cpu: bool = False) -> Callable:
    """`phase` around every call of a function, plain or async."""
    def wrap(fn: Callable) -> Callable:
        if inspect.iscoroutinefunction(fn):
            @functools.wraps(fn)
            async def awaited(*a: Any, **kw: Any) -> Any:
                with phase(name, threaded=False):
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
        add("queue", (time.perf_counter() - asked) * 1000)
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
        t0, gc0, proc0 = time.perf_counter(), _gc_ms, time.process_time()

        async def out(message: dict[str, Any]) -> None:
            if message.get("type") == "http.response.start":
                if _gc_ms - gc0 >= 1:
                    add("gc", _gc_ms - gc0)
                message = _answered(message, rec, (time.perf_counter() - t0) * 1000, named, bool(who), (time.process_time() - proc0) * 1000)
            await send(message)
        try:
            await self.app(scope, receive, out)
        finally:
            _held.reset(token)
            _page.reset(label)
            _who.reset(asker)


def _answered(message: dict[str, Any], rec: dict[str, float], total: float, named: list[str], signed: bool, proc_cpu: float = 0.0) -> dict[str, Any]:
    """The response's start message, with the header when it is a page. A failure here sends the message as it was."""
    try:
        status = int(message.get("status") or 0)
        headers = list(message.get("headers") or ())
        page = 200 <= status < 300 and any(k.lower() == b"content-type" and v.lower().startswith(b"text/html") for k, v in headers)
        read = next((x for x in named if x in TIMED_READS), "")
        if not page and not 300 <= status < 400 and not read:
            return message
        with _lock:
            held = dict(rec)
        phases = [*((k, v) for k, v in held.items() if ":" not in k), ("total", total)]
        if total > SLOW_MS:
            print(f"slow page: page={read or (named[0] if named else '-')} status={status} " + " ".join(f"{k}={v:.0f}" + ("" if k in COUNTS else "ms") for k, v in phases), file=sys.stderr, flush=True)
            print(_drawn_line(held, total, proc_cpu, read or (named[0] if named else "-")), file=sys.stderr, flush=True)
        if page and signed:
            message = {**message, "headers": [*headers, (b"server-timing", ", ".join(f"{k};dur={v:.1f}" for k, v in phases if k not in COUNTS).encode("ascii"))]}
    except Exception as e:  # noqa: BLE001  — a timing that cannot be written never costs the page
        print(f"page timing not written: {e.__class__.__name__}", file=sys.stderr, flush=True)
    return message


def _drawn_line(held: dict[str, float], total: float, proc_cpu: float, name: str) -> str:
    """The `slow draw` line: `<step>=<wall>/<thread CPU>ms` for each phase and step, the whole process's CPU time over the request (near `wall` with a small CPU of the request's own: other threads had the
    interpreter), the threads alive, and what the request's threads did (_USES). Names and numbers only."""
    steps = {k[len(_WALL):] if k.startswith(_WALL) else k: v for k, v in held.items() if k.startswith(_WALL) or (":" not in k and k not in COUNTS and k not in ("cpu", "gc"))}
    parts = [f"slow draw: page={name} wall={total:.0f}ms cpu={held.get('cpu', 0.0):.0f}ms proc_cpu={proc_cpu:.0f}ms threads={threading.active_count()} gc={held.get('gc', 0.0):.0f}ms"]
    parts += [f"{k}={v:.0f}/{held[_CPU + k]:.0f}ms" if _CPU + k in held else f"{k}={v:.0f}ms" for k, v in steps.items()]
    parts += [f"{key}={held.get(_USE + key, 0):.0f}" for key, _field in _USES if _USE + key in held]
    return " ".join(parts)


def install(mcp: Any) -> None:
    """Make `mcp.http_app(...)` return the app inside the wrapper."""
    plain = mcp.http_app
    if _collected not in gc.callbacks:
        gc.callbacks.append(_collected)
        atexit.register(gc.callbacks.remove, _collected)      # the interpreter's last collections run with `time` already cleared, and each would print a traceback

    def http_app(*a: Any, **kw: Any) -> Any:
        return Timing(plain(*a, **kw))
    mcp.http_app = http_app
