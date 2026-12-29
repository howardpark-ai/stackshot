"""parked_step.py — a member's own step that carries their note: open until a session judges the note, and theirs again when a wait they asked for ends.

A note on a step (or a "Park until" pick on an ask beside it) ends the `your-step` state, and the item is the then-mover's. `metadata.noted_step` keeps the step:

  {"step": the step text, "step_lines": the record of its split lines or null, "who": whose step it is, "armed": bool, "line": bool, "note": the note as the step shows it, "at": when they wrote it}

`armed`: the item was parked on their words. The server arms it when it reads the later time itself (or applies the pick); after a note it could not read, the then-mover's own time park arms it, as the
notice asks of it ("leave their step open and hand no new step back"). `line`: their step's line stands open on the checklist. A session that drops it withdraws the step; with no such line, restoring
the state adds it anew.

A record with a line and not armed is a note NOT JUDGED YET (`unjudged`). The server never reads from the words of a note whether the step is finished: the session that took the item says so by what it
does, and until then the line stays open, whatever else is written:

  done=[n], or a close as done   the note finished the step: the step shows it, as their own answer (`judge`)
  the item is theirs again       the note did not (a question, a request): the step they are handed is asked, the same line when it has the same words
  a park until a time            they will do it later: armed, theirs again at the time
  dropped=[n], step="none"       the step is not wanted any more

The record goes, and the step is not handed back, once the item asks them something new or a session takes the parked work on (a new state, step or ask)."""
from __future__ import annotations

from collections.abc import Collection
from typing import Any

from stackshot.core import members as _members
from stackshot.core.instance import NAME
from stackshot.model import model as _model
from stackshot.model import owner_steps as _hs
from stackshot.model import steps as _steps
from stackshot.waits import watchers as _watch

KEY = "noted_step"


def forget(meta: dict[str, Any]) -> None:
    meta.pop(KEY, None)


def keep(meta: dict[str, Any], step: str, step_lines: Any, who: str, armed: bool, at: float, note: str = "") -> None:
    """Record the step `who` answered at `at` with no word that it is finished. `armed`: the server parks the item on those words now. `note`: their note as the step shows it once a session marks it done."""
    meta[KEY] = {"step": step, "step_lines": step_lines, "who": who, "armed": armed, "line": _line_at(meta, str(meta.get("owner") or "")) >= 0, "note": note, "at": at}


def armed(meta: dict[str, Any]) -> bool:
    rec = meta.get(KEY)
    return isinstance(rec, dict) and bool(rec.get("armed")) and bool(_steps.clean(rec.get("step")))


def _line_at(meta: dict[str, Any], keeper: str) -> int:
    """The position (0-based, on the checklist) of the open line of the step the server recorded, -1 when it is not open."""
    line, cl = _hs.recorded(meta), _steps.view(meta, keeper=keeper)
    return next((i for i in _steps.open_order(cl) if _hs.same_line(cl[i]["text"], line)), -1) if line else -1


def unjudged(meta: dict[str, Any]) -> int:
    """The position (0-based, on the checklist) of a member's open step that carries a note no session has judged yet, -1 when there is none."""
    rec = meta.get(KEY)
    return _line_at(meta, str(meta.get("owner") or "")) if isinstance(rec, dict) and rec.get("line") and not rec.get("armed") else -1


def beside_note(meta: dict[str, Any]) -> dict[str, Any]:
    """The item's metadata as the checks of `next` read it: without the line of a step whose note is not judged yet, since the item is with the session that judges it and not with the member. A copy; `meta`
    itself when there is no such step."""
    i = unjudged(meta)
    if i < 0:
        return meta
    out, keeper = dict(meta), str(meta.get("owner") or "")
    _steps.unline(out, [_steps.view(meta, keeper=keeper)[i]], keeper)
    return out


def judge(before: dict[str, Any], meta: dict[str, Any], steps: list[dict[str, Any]], marked: Collection[int]) -> None:
    """A session's write marks the steps `marked` (positions) done or dropped (`before` → `meta`; `steps`: the checklist it leaves, changed in place). The step that carries a note, when it is one of them, is
    judged: its record goes. Done says that the note is the member's answer, so the step shows it, done by them at the time they wrote it, as the server's own tick of an answer does."""
    i, rec = unjudged(before), before.get(KEY)
    if i not in marked:
        return
    forget(meta)
    if steps[i]["status"] == _steps.DONE:
        steps[i] = {**steps[i], "text": _hs.with_answer(steps[i]["text"], str(rec.get("note") or "")), "by": rec.get("who") or _members.first().name, "at": rec.get("at") or steps[i].get("at")}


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
    → True while their step holds (parked, or its note not judged yet), so the save must not drop its line."""
    rec = meta.get(KEY)
    if not isinstance(rec, dict):
        return False
    new = lambda *keys: by_session and any(meta.get(k) not in (None, "", before.get(k)) for k in keys)
    if not rec.get("armed") and rec.get("line"):      # a note not judged yet: only one of the four acts above ends it (a mark is read by `judge`), never a write about something else
        if stands or new("step", "ask"):
            forget(meta)
            return False
        if _line_at(meta, keeper) < 0:
            if not by_session or _line_at(before, keeper) < 0:      # the member marked it on the page, or it was gone before this write
                forget(meta)
                return False
            _hs.ensure(meta, _hs.recorded(before), keeper, NAME, now, NAME)      # wiped with the rest of next (clear_next), which says nothing about this step: made again, as the save makes the step of an item that waits on them
        if waits and by_session and _watch.stored_kind(meta) == "time":
            meta[KEY] = {**rec, "armed": True}
        return True
    if stands or new("state", "step", "ask"):
        forget(meta)
        return False
    if not rec.get("armed"):
        if waits and by_session and _watch.stored_kind(meta) == "time":
            meta[KEY] = {**rec, "armed": True}
            return True
        if by_session and (waits or any(meta.get(k) != before.get(k) for k in ("next", "steps"))):
            forget(meta)
        return False
    if rec.get("line") and _line_at(meta, keeper) < 0:
        forget(meta)
        return False
    if waits:
        return True
    restore(meta, "", now)
    return False
