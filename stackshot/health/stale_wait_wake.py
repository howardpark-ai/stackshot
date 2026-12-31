"""stale_wake.py: a parked item held on a basis that already happened is found when it happens, and its mover is woken.

  check(moment, now)   [gid]: the items woken by this check
  check_later(moment)  the same check on a background thread; returns at once
  finish(seconds)      the process is stopping: wait, up to `seconds` (STOP_WAIT), for that thread and for the notices sent off

The board health pass looks at the parked items every 30 minutes (`parked.flagged`, health/parked.py) and only lists what it finds. This check runs the same function, with no second copy of its rules, at three more moments, so
an item whose awaited item has just closed or been answered does not sit until the next pass: the server's start (service start-up work, web/server.py `_late_passes`; a pane restart is the fleet's own event and is not seen
here), right after an owner's answer is recorded (service/answer.py `_answer`), and right after a release is recorded (web/routes/client_api.py, the `released` and `sweep-released` calls). Each runs on this server's own board.
The check reads the whole store, so a request never waits for it: the answer and the release ask through `check_later`. One background check runs at a time, and whatever is asked while it runs is answered by one more run after it.
A check that never returns therefore blocks every later background check until a restart.

The mark is written before the send, so a stop waits (`finish`, run by web/stopping.py BEFORE_STOP in the server and by web/minute.py in the minute runner) for the running background check and for the notices being sent. From the stop on nothing new is started, and a
queued run is dropped: it has marked nothing, so the server's next check tells them. Past the limit the stop goes on, and an item already marked whose notice has not gone out gets none. The start's own check is not waited
for (its notices already being sent are).

An item it still finds held, with a session as mover, is told once through the health pass's own wake route (`seams.tell`, kind exempt, the notice shape of `notice.message`). The mark of what was told is
`_stale` in the health record (`{gid: why}`, state.py `stale_swap`): the same item on the same words is told once; an item no longer found drops out of the mark, so a later hold on a new basis is told again. The mark is
written before the notice is sent. A VM mover whose report does not tell its state (`seams.unread`) is not told and gets no new mark, so a later check tells it once it reads; a mark it already has is kept. `[health] mode` off, a read-only copy, a paused board and a stall pass that is off or paused do nothing (the pass's own gates); mode shadow journals what it would do and writes nothing.
A failure here never reaches the answer, the release or the start that ran it."""
from __future__ import annotations

import sys
import threading
import time

from stackshot.core import config as _cfg
from stackshot.health import notice as _notice
from stackshot.health import parked as _parked
from stackshot.health import seams as _seams
from stackshot.health import state as _state

_PICK_UP = "Take its next step, or write where it stands."

STOP_WAIT = 30.0            # seconds a server stop waits, under systemd's default stop timeout of 90

_ASK_LOCK = threading.Lock()
_asked: list[str] = []      # the moments asked for and not yet looked at
_worker: threading.Thread | None = None      # the background thread draining `_asked`
_closing = False            # the process is stopping: no check is started


def check_later(moment: str) -> None:
    """Ask for `check(moment)` on a background thread and return at once. Never raises."""
    global _worker
    with _ASK_LOCK:
        if _closing:
            return
        _asked.append(moment)
        if _worker is not None:
            return
        thread = threading.Thread(target=_drain, name="stale-wait-check")
        try:
            thread.start()
        except RuntimeError as e:
            print(f"health: stale-wait check ({moment}) not started: {e}", file=sys.stderr, flush=True)
            return
        _worker = thread


def _drain() -> None:
    global _worker
    try:
        while True:
            with _ASK_LOCK:
                if not _asked or _closing:
                    _worker = None      # in the same hold as the look at `_asked`: a later ask starts a new thread
                    return
                moment = _asked[-1]
                _asked.clear()
            check(moment)      # asked for before this run started, so this run reads what each of them wrote
    finally:
        with _ASK_LOCK:
            if _worker is threading.current_thread():
                _worker = None


def finish(seconds: float | None = None) -> None:
    """The process is stopping: start no more checks, and wait up to `seconds` (STOP_WAIT) for the running one and for the notices sent off. Never raises."""
    global _closing
    with _ASK_LOCK:
        _closing = True
        worker = _worker
    seconds = STOP_WAIT if seconds is None else seconds
    end = time.monotonic() + seconds
    if worker is not None:
        worker.join(seconds)
    unsent = _seams.join_unwaited(max(0.0, end - time.monotonic()))
    if unsent or (worker is not None and worker.is_alive()):
        print(f"health: stale-wait check: not finished {seconds:g} s after the stop ({unsent} notice(s) still being sent): an item already marked may get no notice", file=sys.stderr, flush=True)


def check(moment: str, now: float | None = None) -> list[str]:
    """Run the stale-wait check of `parked.flagged` on this board now (`moment` names the trigger in the journal) → the ids whose mover was woken. Never raises."""
    try:
        return _check(moment, time.time() if now is None else now)
    except Exception as e:  # noqa: BLE001  — the answer, the release or the start that asked is never stopped
        print(f"health: stale-wait check ({moment}) failed: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
        return []


def _check(moment: str, now: float) -> list[str]:
    from stackshot.audit import audit_checks as _ac
    from stackshot.service import audit_ticks as _audit_ticks
    from stackshot.service.stall_hooks import hooks as _hooks
    mode = _cfg.health_mode()
    if _notice.skip_reason(now, mode):
        return []
    skip_test = _cfg.health_skip_test_items()
    items = _hooks().next_report_all(None)
    front = getattr(_audit_ticks._silence_env(), "is_front", None)
    found = dict(_parked.flagged(items, now, front, skip_test))
    movers = {gid: str(_ac._item_view(items, gid)[3] or "") for gid in found}
    unread = {gid for gid in found if movers[gid] and _seams.unread(movers[gid])}
    if unread:
        print(f"health: stale-wait check: left alone, the VM reports no readable state: {', '.join(sorted({movers[g] for g in unread}))}", file=sys.stderr, flush=True)
        found = {gid: why for gid, why in found.items() if gid not in unread}
    if mode == "shadow":
        for gid, why in found.items():
            print(f"health: {gid} (shadow) stale wait found at {moment}, would wake its mover: {why}", file=sys.stderr, flush=True)
        return []
    reach = {gid: why for gid, why in found.items() if movers[gid] and _seams.usable(movers[gid])}      # an item with no mover to tell is not marked: the next moment tries it again
    for gid in found.keys() - reach.keys():
        print(f"health: {gid} stale wait found at {moment}: no mover to wake: {found[gid]}", file=sys.stderr, flush=True)
    woke: list[str] = []
    for gid in _state.stale_swap(reach, **({"keep": unread} if unread else {})):      # `keep` only when a mover is unread: with none the call is `stale_swap(found)`
        mover = movers[gid]
        text = _notice.message("wake", _notice.lead(gid, items[gid]), gid, mover, found[gid], f"{found[gid]}. {_PICK_UP}")
        ok, bad = _seams.tell(gid, mover, text, wait=False)
        if not ok:
            _state.stale_forget(gid)
            print(f"health: {gid} stale wait: the notice to {mover} was not sent: {bad}", file=sys.stderr, flush=True)
            continue
        print(f"health: {gid} stale wait found at {moment}, woke {mover}: {found[gid]}", file=sys.stderr, flush=True)
        woke.append(gid)
    return woke
