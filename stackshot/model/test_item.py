"""test_item.py: a test item, a throwaway item of a proof or test run (`create` with test=true, stored as metadata.test).

It never shows on a person's home, lists or counts, never makes a For you row or a Landed record, owes no page and makes no GitHub issue. The flag is set at create
and kept for the item's whole life (a close does not clear it, an update cannot set or clear it). An item without the key is a normal item.

The reads: core/store.py `items()` (the reader of every list, count, sheet and brief line) leaves a test item out, and the board's `rows` (web/render.py, web/ui/render.py) hold
none; a read by id still finds it. The writes: `asks_a_person` is the one rule create and update refuse a test item by, the same text from either."""
from __future__ import annotations

from typing import Any

from stackshot.core.store import TEST_KEY as KEY, is_test  # noqa: F401  — the flag and its test live in core, so every layer's reader can ask it

ASK_REFUSAL = ("Refused: a test item asks nothing of a person: test=true takes no ask, no needs=decision, no due date, no said (his words), no next step for a person, "
               "no person as mover or then, and no wait that comes to a person when it ends (a relay wait, or a wait a person picks up). "
               "File it without test=true, or drop those parameters.")


def asks_a_person(item: dict[str, Any], mod: Any = None) -> bool:
    """Does the item, as a write would store it, ask something of a person, now or later? Now: an ask, a decision need, a due date, his words (said), a line of next for a member,
    a member as mover or then, or a state that is his move (step_commands.owner_facing). Later: a wait that comes to a person when it ends, as service/watching.py `watch_fire` turns
    it (a relay wait, a list with a relay line, or a wait a member picks up). `mod` is the item's model as the caller reads it (default `model.derive`, which reads an outside item
    with no stored anchor as a relay). A session, the sender's own name included, is no person; "none" is no due date. A closed item asks nothing: a close always passes."""
    from stackshot.core import members as _members
    from stackshot.model import model as _model, model_guards as _mg, nextlines as _nl, step_commands as _sc
    from stackshot.model.needs import _needs_of
    from stackshot.waits import wait_list as _wl
    if item.get("status") == "completed":
        return False
    m = item.get("metadata") or {}
    due = str(m.get("due") or "").strip()
    if (str(m.get("ask") or "").strip() or (due and due.lower() not in _nl.NONE_WORDS) or m.get("said")
            or "decision" in [str(n).strip().lower() for n in _needs_of(m)] or _mg.owner_next_lines(m.get("next")) or _sc.owner_facing(item)
            or _members.is_member(_model.norm_who(m.get("mover"))) or _members.is_member(_model.norm_who(m.get("then")))):
        return True
    mod = _model.derive(item) if mod is None else mod
    if mod.state == _model.ALIVE:
        return _members.is_member(mod.mover)
    if mod.state == _model.WAITING and mod.wait is not None:
        return mod.wait.kind == "relay" or _members.is_member(mod.wait.mover) or bool(_wl.lines_by_kind(m, "relay"))
    return False
