"""parked_step.py — a member's own step that they postponed comes back to them when the wait ends.

A note on a step (or a "Park until" pick on an ask beside it) ends the `your-step` state, and the item waits as the then-mover's. `metadata.noted_step` keeps what is needed to hand the step back, so no
session has to remember it:

  {"step": the step text, "step_lines": the record of its split lines or null, "who": whose step it is, "armed": bool, "line": bool}

`armed`: the item was parked on their words. The server arms it when it reads the later time itself (or applies the pick); after a note it could not read, the then-mover's own time park arms it, as the
notice asks of it ("leave their step open and hand no new step back"). `line`: their step's line stayed open on the checklist (the server's own park), so a session that drops it withdraws the step; a
note the server could not read ticked the line, and restoring the state adds it anew.

`open`: the note ticked nothing (a question, or a put-off with no time the server reads), so the line stays open: the server's own saves do not drop it, and a session's park makes it `line`.

The record goes, and the step is not handed back, once the item asks them something new or a session takes the work on (a new state, step or ask; after an unread note, also a write of the checklist that
parks nothing)."""
from __future__ import annotations

from typing import Any

from stackshot.core import members as _members
from stackshot.model import model as _model
from stackshot.model import owner_steps as _hs
from stackshot.model import steps as _steps
from stackshot.waits import watchers as _watch

KEY = "noted_step"


def forget(meta: dict[str, Any]) -> None:
    meta.pop(KEY, None)


def keep(meta: dict[str, Any], step: str, step_lines: Any, who: str, armed: bool, unticked: bool = False) -> None:
    """Record the step `who` answered without finishing it. `armed`: the server parks the item on those words now."""
    meta[KEY] = {"step": step, "step_lines": step_lines, "who": who, "armed": armed, "line": armed and bool(_hs.recorded(meta))}
    if unticked:
        meta[KEY]["open"] = True


def armed(meta: dict[str, Any]) -> bool:
    rec = meta.get(KEY)
    return isinstance(rec, dict) and bool(rec.get("armed")) and bool(_steps.clean(rec.get("step")))


def restore(meta: dict[str, Any], then: str, now: float, what: str = "") -> None:
    """The wait is over: the item is their `your-step` again, with `then` (who takes it after them) beside it."""
    rec = meta.pop(KEY)
    _watch.end_wait(meta)
    who = rec.get("who") or _members.first().name
    meta["state"], meta["step"] = "your-step", rec["step"]
    if meta.get(_hs.SENT_KEY) == "":      # a script's route's line, taken by the wait unanswered (owner_steps.route_wait_dropped): the step is asked now, so it is sent and the route's own again
        meta[_hs.ROUTE_KEY] = meta[_hs.SENT_KEY] = rec["step"]
    if rec.get("step_lines") is not None:
        meta["step_lines"] = rec["step_lines"]
    then = then or _model.norm_who(meta.get("then")) or _model.norm_who(meta.get("mover"))
    meta.pop("then", None)
    if then and not _members.is_member(then):
        meta["then"] = then
    meta["needs"], meta["mover"] = [], who
    if what:
        meta["woke"] = {"what": what, "to": who, "at": now}


def settle(meta: dict[str, Any], before: dict[str, Any], keeper: str, waits: bool, stands: bool, by_session: bool, now: float) -> bool:
    """On every save that is not their own answer: keep the record in step with the write `before` → `meta`. `waits`: the item waits now; `stands`: it is already their move.
    → True while their parked step holds, so the save must not drop its line."""
    rec = meta.get(KEY)
    if not isinstance(rec, dict):
        return False
    took_on = by_session and any(meta.get(k) not in (None, "", before.get(k)) for k in ("state", "step", "ask"))
    if stands or took_on:
        forget(meta)
        return False
    if not rec.get("armed"):
        if waits and by_session and _watch.stored_kind(meta) == "time":
            rec = meta[KEY] = {**rec, "armed": True, "line": bool(rec.get("open") and _hs.recorded(meta))}
            return True
        if by_session and (waits or any(meta.get(k) != before.get(k) for k in ("next", "steps"))):
            forget(meta)
            return False
        return bool(rec.get("open"))
    if rec.get("line"):
        line = _hs.recorded(meta)
        if not line or not any(_hs.same_line(s["text"], line) for s in _steps.view(meta, keeper=keeper) if s["status"] == _steps.OPEN):
            forget(meta)
            return False
    if waits:
        return True
    restore(meta, "", now)
    return False
