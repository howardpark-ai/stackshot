"""parked.py: the board health check's third look, at a parked item with nothing behind its park. Pure: no clock, no file, no server import beyond the board's own readers.

  flagged(items, now, front, skip_test)   [(gid, why)]: a parked or waiting item that still has an open step of a session and whose wait has no basis left

The case. A session parks its own item until a day (a hand-off, a "check back Monday") with nothing behind it: no reason stored, no item it waits after, no anchor, no event. Its open step is
then ready work that sits until the day, and nobody is told. The check lists such an item with the reason in everyday words. It sends nothing and writes nothing to the item.

The wait is read as the item model reads it (`model.derive`: the kind and what it names) and as the server's watchers read an end (`watchers.due`), never a second time:

  time    a park on a date: its basis is the stored `wait_basis` of that date, or the owner's recorded words. None of the two: empty
  item    waits after other items: it names none: empty; every one of them has closed: met
  anchor  waits on an anchor event: it names no anchor: empty; a tied pull request merged since the park began: met
  event   waits on a fleet event: it names none: empty; a `pr_merged` wait whose pull request merged since the park began: met (an event nothing stores the arrival of is read as still ahead)
  relay   waits on news only the owner relays: it names no event or party: empty
  list    waits on a list: met when every line has arrived
  the day it comes back anyway (`watchers.due`: a backstop, a list's day) having passed is met, for every kind but time and relay (their own day is the scheduler's own turn, not a flag)

An item on the owner's move (a decision), a test item, a closed item and one whose open steps are all the owner's or a front agent's are left out."""
from __future__ import annotations

from typing import Any, Callable

from stackshot.audit import audit_checks as _ac
from stackshot.core import store as _store
from stackshot.model import last_activity as _la
from stackshot.model import model as _model
from stackshot.model import steps as _steps
from stackshot.waits import event_waits as _ew
from stackshot.waits import handoff as _ho
from stackshot.waits import wait_list as _wl
from stackshot.waits import waiting as _wt
from stackshot.waits import watchers as _watch

_DATE_WORDS = {"backstop": "the day it was to come back anyway has passed", "item": "every item it waited for has closed", "time": "its day has come", "relay": "its day has come"}


def _since(item: dict[str, Any]) -> float:
    """When the park began: the time its hold or basis was recorded, else the item's last state change (the stale-waits check's reading, audit/stale_waits.py `wait_since`)."""
    from stackshot.audit import stale_waits as _sw  # noqa: PLC0415
    return _sw.wait_since(item)


def session_steps(item: dict[str, Any], meta: dict[str, Any], project: str = "", front: Callable[[str, str], bool] | None = None) -> list[str]:
    """The open steps of the item that a session is to do (the name before the colon is a session, not the owner and not a front agent), as their first lines."""
    out: list[str] = []
    for s in _steps.view(meta):
        if s.get("status") != _steps.OPEN:
            continue
        name = _steps.opener(s.get("text"))
        if not name or _steps.is_his(s.get("text")) or not _ho.is_session_name(name) or name.lower() in _steps.KINDS:
            continue
        if front is not None and front(name, project):
            continue
        out.append(_steps.first_line(s.get("text")))
    return out


def happened(item: dict[str, Any], kind: str, event: str, since: float, now: float) -> bool:
    """Did what the wait names happen since the park began, as the item itself records it: a tied pull request's merge for an anchor wait, the merge for a `pr_merged` wait. Only a pull request's events are stored on the item; any other event reads as not yet."""
    rec = _la.pr_event(item, now)
    if not rec or rec["at"] <= since or rec["kind"] != _la.PR_MERGED:
        return False
    if kind == "anchor":
        return True
    try:
        spec = _ew.parse(event)
    except _ew.EventWaitError:
        return False
    return spec.kind == _ew.PR_MERGED


def basis_problem(item: dict[str, Any], after_open: Callable[[dict[str, Any]], Any], now: float) -> str:
    """"" when the item's wait has a live basis (or the item waits on nothing this reads), else why it has none, in everyday words."""
    meta = item.get("metadata") or {}
    mod = _model.derive(item, now, after_open)
    w = mod.wait
    if mod.state != _model.WAITING or w is None:
        return ""
    day = f" until {w.until}" if w.until else ""
    nothing = f"it is parked{day} and nothing on it says what it waits for"
    if w.kind == "time":
        return "" if (w.basis or w.owner_words) else nothing
    if w.kind == "item":
        if not w.after:
            return "it is parked behind other items but names none"
        return "it is parked behind other items, and every one of them has closed" if not after_open(item) else ""
    if w.kind == "anchor":
        if not w.anchor:
            return "it is parked on an event but names no anchor"
    elif w.kind == "event":
        if not w.event:
            return "it is parked on an event but names none"
    elif w.kind == "relay":
        return "" if (w.event or w.until) else "it is parked on news only the owner relays but names none"
    elif w.kind == _wl.LIST:
        return "it is parked on a list and everything on it has arrived" if _wl.done(meta) else ""
    if happened(item, w.kind, w.event, _since(item), now):
        return "it is parked on an event that has already happened"
    cause = _watch.due(item, now, list(after_open(item) or []))
    return f"it is parked, but {_DATE_WORDS.get(cause, 'its wait is over')}" if cause else ""


def flagged(items: dict[str, dict[str, Any]], now: float, front: Callable[[str, str], bool] | None = None, skip_test: bool = True) -> list[tuple[str, str]]:
    """[(gid, why)] in id order of the open parked or waiting items with an open step of a session whose wait has no basis left (see the module text)."""
    out: list[tuple[str, str]] = []
    for gid in sorted(items, key=_ac._num):
        try:
            if items[gid].get("status") != "open":
                continue
            it, meta, after_open, _mover = _ac._item_view(items, gid)
            if skip_test and _store.is_test(it):
                continue
            if any(x.lower() == "decision" for x in _wt.needs_of(meta)):
                continue
            if not (_wt.is_parked(it) or _model.derive(it, now, after_open).state == _model.WAITING):
                continue
            steps = session_steps(it, meta, str(meta.get("project") or ""), front)
            if not steps:
                continue
            why = basis_problem(it, after_open, now)
            if why:
                out.append((gid, f"{why}, and its step is still open: {steps[0][:100]}"))
        except Exception:  # noqa: BLE001  — one item that cannot be read never stops the others
            continue
    return out
