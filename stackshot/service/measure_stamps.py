"""measure_stamps.py: the times the delivery measures read, stamped by the one save (`writes.save`), so no caller can leave one out.

  `metadata.asked_at`    every time something was put to a member, oldest first (epochs), kept for the item's life: a new ask while the item is on their move, and a new open step that opens with a member's
                         name (the server's own step for an ask or a your-step included, so a your-step, an ask asked again after an answer and a step that comes back after a wait each count), and an
                         item handed from one member to another. One save adds at most one time. A step the server only now makes for an ask stored before it made steps is not new. The server wording its own question again (waits/watchers.py apply_refresh) asks nothing new.
  `metadata.decided_at`  the last time a save took the item off a member's move, whoever wrote it: their answer on the board, a session applying a decision given elsewhere, a close, a wait, or the item passing to
                         another member. "On their move" is the board's own reading (model.view), the one that lists it under Your move.

Records accrue from the release that added them: nothing is filled in for what happened before. A failure here never fails a write.

A service module: it reads the store (the items an `after` names) and writes only the item it is handed."""
from __future__ import annotations

import re
import sys
from typing import Any, Callable

from stackshot.core import members as _members
from stackshot.model import ask_leaves as _askl
from stackshot.model import model as _model
from stackshot.model import steps as _steps
from stackshot.service import item_read as _item_read
from stackshot.model.item import is_open as item_is_open, meta_of

ASKED = "asked_at"
DECIDED = "decided_at"
_MORE = re.compile(r"\s*\(\+\d+ more\)$")      # the count a split step's summary ends with (model/step_split.MORE_FORM)


def _on_move(gid: str, item: dict[str, Any]) -> str:
    """The member whose move the item is now, "" for no one's."""
    it = dict(item, gid=gid)
    mod = _model.view(it, _item_read._model_of(it), after_open=lambda i_: _item_read._after_open(meta_of(i_)))
    return _members.person_of(mod.mover).name if mod.owner_moves else ""


def _member_steps(meta: dict[str, Any]) -> set[tuple[str, str]]:
    """(member, the step's first line) of each open step that opens with a member's name. The first line without its `(+N more)`, so that lines nested under a step (tools nesting a flat list, more detail)
    make no new step."""
    out = set()
    for s in _steps.view(meta, keeper=str(meta.get("owner") or "")):
        who = _members.person_of(_steps.opener(s["text"])) if s["status"] == _steps.OPEN else None
        if who:
            out.add((who.name, _MORE.sub("", _steps.owner_key(s["text"].split("\n", 1)[0]))))
    return out


def _reworded(meta: dict[str, Any], was: dict[str, Any]) -> bool:
    """Is this save the server wording its own question again (watch.reworded says what it read before)?"""
    w = meta.get("watch")
    r = w.get("reworded") if isinstance(w, dict) else None
    return isinstance(r, dict) and r.get("to") == meta.get("ask") and r.get("ask") == was.get("ask") != meta.get("ask")


def stamp(gid: str, before: dict[str, Any] | None, item: dict[str, Any], now: float, settled: Callable[[], dict[str, Any]]) -> None:
    """Add this save's times to `item`, against `before`, the item as its file held it (None for a create). Called once the mover, the checklist and the phase are final.
    `settled` gives `before` as a save that changes nothing would leave it: a step the server only now makes for an ask stored before it made steps is not a new ask."""
    meta = item.get("metadata")
    if not isinstance(meta, dict):
        return
    try:
        was_meta = meta_of(before or {})
        was = _on_move(gid, before) if before else ""
        is_open = item_is_open(item)
        if not was and not is_open:
            return
        now_on = _on_move(gid, item)
        if was and now_on != was:
            meta[DECIDED] = now
        if not is_open or _reworded(meta, was_meta):
            return
        new_steps = _member_steps(meta) - _member_steps(was_meta)
        if new_steps and before:
            new_steps -= _member_steps(meta_of(settled()))
        handed_over = bool(was and now_on and now_on != was)      # from one member to another: put to the new one, whatever the checklist says
        if (now_on and _askl.changed(meta, was_meta)) or new_steps or handed_over:
            meta[ASKED] = [*(meta.get(ASKED) or []), now]
    except Exception as e:  # noqa: BLE001  — a record for later measures: a write is never refused for it
        print(f"measures: {gid} not stamped: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
