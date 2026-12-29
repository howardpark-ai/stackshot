"""front_door.py: the board's front agent has one door, its back session (the board's `back` field).

The one rule of where a line for the front agent goes, in the domain so that the delivery script (push.py) and the service's senders (front_turn.py, telling.py, messaging.py) ask the same one."""
from __future__ import annotations

import logging

from stackshot.anchors import anchors as _anc
from stackshot.core import board_fields as _bf

log = logging.getLogger(__name__)


def door_back() -> str:
    """The board's `back` field (core/board_fields.py, `project.py board-set back NAME`): the one back session that stands at the board's front agent's door (the name of a session). "" when the board stores none: nothing changes for the instance (a message or notice for the front agent goes to it as before)."""
    return _bf.get(_bf.BACK)


def door_front(reg: dict | None = None) -> str:
    """The front agent the door guards: the one front agent anchors.sole_front resolves, else, with a `back`, the name `[front] agent` (or the board's record) gives as it stands, so a board whose roster has no entry for the configured name still guards its door. "" with no `back`.
    `reg`: the page registry the caller holds, asked in place of the live one (a caller inside the registry build must pass it). With one, a front agent set by name is that name, with no lookup: the answer is the same, and the build asks once a page."""
    if not door_back():
        return ""
    value = _anc.front_value()
    if reg is not None and "/" not in value:
        return value
    return _anc.sole_front(reg) or value


def is_door_back(name: str) -> bool:
    """Is `name` the back session standing at the door of a board that has a front agent? False on any failure."""
    try:
        back = door_back()
        return bool(back and str(name or "").strip() and door_front() and _anc.same_session(name, back))
    except Exception:  # noqa: BLE001
        return False


def is_back_to_front(sender: str, to: str, reg: dict | None = None) -> bool:
    """Is this a line from the back session to the front agent whose door it stands at? False on any failure."""
    try:
        return is_door_back(sender) and _anc.same_session(to, door_front(reg))
    except Exception:  # noqa: BLE001
        return False


def door_for(agent: str, reg: dict | None = None) -> str:
    """The back session a message or notice for `agent` goes to instead, when `agent` is the board's front agent (anchors.sole_front, else the name `[front] agent` or the board's record gives: `door_front`) and the board's `back` field names one; else "".
    Whether that session can take a line now is not asked: a line it cannot take waits for it (push.hold_for_back), it never goes to the front agent.
    "" for any other agent, for the back session itself, with no `back` and on any failure: today's routing stands."""
    try:
        back = door_back()
        if not back or not str(agent or "").strip():
            return ""
        front = door_front(reg)
        if not front or not _anc.same_session(agent, front) or _anc.same_session(agent, back):
            return ""
        return back
    except Exception as exc:  # noqa: BLE001
        log.warning("front door: door_for gave no door after %s; the message goes where it was addressed", type(exc).__name__)
        return ""
