"""said_wait.py: an item whose own next line says it waits on something reads waiting, not on agent.

A session that sets a mover keeps its item on the board's "On agent" list for as long as nothing else says otherwise, so an item whose next line reads "waiting for the release of PR 12" or "after the freeze
ends" sat there for hours with nobody working on it. This module is the one rule that moves it: the board reads the item as waiting, with the line it says as the wait's name, so the home page counts it under
Waiting and shows what it waits on. It is DERIVED, never stored, like queued.py: nothing is written to an item, no wait watcher is armed, and the item's stored fields are unchanged. The wait ends when the
line is rewritten (the action someone takes now) or the item is given a wait of its own.

The rule reads one line: the item's first next line (the immediate step the home row shows; a step of its checklist is a line of next). It applies to an alive item with a session or the background agent as the
mover: an item on a member's move is the member's, and a stored wait already reads waiting. The line is read with the write guard's own wait phrases (model_guards.wait_lines, the `next_wait` guard), so a
negation ("no need to wait for CI") and a code span or a link pass, and the board and the save check agree on what a line that waits is.

The guard that refuses such a line on write (model_guards `next_wait`) keeps new items from reaching this reading; the rule here is for the items stored before it, or by a write that did not run it."""
from __future__ import annotations

from typing import Any

from stackshot.core import members as _members
from stackshot.model import model as _model
from stackshot.model import model_guards as _mg

NAME_MAX = 100      # the characters of the line the wait is named with


def _line(item: dict[str, Any]) -> str:
    """The first next line of the item (the immediate step the home row shows; a step is a line of next), "" when it has none."""
    meta = item.get("metadata") if isinstance(item.get("metadata"), dict) else {}
    lines = _mg.next_openers(meta.get("next"))
    return lines[0][0] if lines else ""


def said(item: dict[str, Any]) -> str:
    """What the item's line says it waits on, the line without its list marker and `<name>:` opener cut to NAME_MAX characters; "" when the line does not say it waits."""
    meta = item.get("metadata") if isinstance(item.get("metadata"), dict) else {}
    line = _line(item)
    if not line:
        return ""
    hits, _broad = _mg.wait_lines(line, meta.get("owner_step"))
    if not hits:
        return ""
    text = _mg._line_content(line) or line
    return text if len(text) <= NAME_MAX else text[:NAME_MAX - 1].rstrip() + "…"


def overlay(item: dict[str, Any], mod: "_model.Model") -> "_model.Model":
    """The reading of an alive item whose next line says it waits: waiting, of the event kind, the line as the wait's name (`Wait.said`), the same mover (it picks the item up when the line is rewritten or the wait is
    set). The reading of any other item is returned as it was; one the line cannot be read of too."""
    if mod.state != _model.ALIVE or not mod.mover or _members.is_member(mod.mover):
        return mod
    try:
        text = said(item)
    except Exception:  # noqa: BLE001  (an item whose line cannot be read stays as it was)
        return mod
    if not text:
        return mod
    wait = _model.Wait(kind="event", kind_explicit=False, event=text, mover=mod.mover, mover_explicit=mod.mover_explicit, due=False, said=True)
    return _model.Model(_model.WAITING, mod.today, mod.today_derived, "", False, "", False, "", wait, mod.conflicts)
