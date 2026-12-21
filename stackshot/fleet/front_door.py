"""front_door.py: the board's front agent has one door, its back session (`[front] back`, `[front] agent`).

The one rule of where a line for the front agent goes, in the domain so that the delivery script (push.py) and the service's senders (front_turn.py, telling.py, messaging.py) ask the same one."""
from __future__ import annotations

import logging
from typing import Callable

from stackshot.anchors import anchors as _anc
from stackshot.core import config as _cfg

log = logging.getLogger(__name__)


def door_back() -> str:
    """`[front] back`: the one back session that stands at the board's front agent's door (the name of a session). "" when the key is missing, is no name or is not set: nothing changes for the instance (a message or notice for the front agent goes to it as before)."""
    raw = _cfg.get("front", "back", default="")
    return raw.strip() if isinstance(raw, str) else ""


def door_alive(back: str) -> bool:
    """Can a line still reach the back session `back`? Its row is in the sessions index under that name or id, is running or gone for less than the grace, is no retired name-line session and its pane is not dead (liveness.pane_dead).
    False on any failure and for a session the index does not know: the door then stays open to the front agent (fail open)."""
    try:
        from stackshot.fleet import liveness as _lv
        from stackshot.fleet import sessions_registry as _sr
        idx = _sr._sessions_index()
        rows = [r for k, r in idx.items() if isinstance(r, dict) and (k == back or str(r.get("name") or "") == back)]
        if not rows:
            return False
        roles = _anc.session_roles()
        held = next((k for k in roles if k.casefold() == back.casefold()), "")
        if held and roles[held].get("retired") and not any(_lv.running(r) for r in rows):
            return False
        return any(_lv.present(r) and not _lv.pane_dead(r) for r in rows)
    except Exception:  # noqa: BLE001
        return False


def door_front() -> str:
    """The front agent the door guards: the one front agent anchors.sole_front resolves, else, with `[front] back` set, the name `[front] agent` (or the board's record) gives as it stands, so a board whose roster has no entry for the configured name still guards its door. "" with no `back`."""
    if not door_back():
        return ""
    return _anc.sole_front() or _anc.front_value()


def door_for(agent: str, alive: Callable[[str], bool] | None = None) -> str:
    """The back session a message or notice for `agent` goes to instead, when `agent` is the board's front agent (anchors.sole_front, else the name `[front] agent` or the board's record gives: `door_front`) and `[front] back` names a back session that is alive (`door_alive`); else "".
    "" for any other agent, for the back session itself, with no `back` key and on any failure: today's routing stands."""
    try:
        back = door_back()
        if not back or not str(agent or "").strip():
            return ""
        front = door_front()
        if not front or not _anc.same_session(agent, front) or _anc.same_session(agent, back):
            return ""
        return back if (alive or door_alive)(back) else ""
    except Exception as exc:  # noqa: BLE001
        log.warning("front door: door_for gave no door after %s; the message goes where it was addressed", type(exc).__name__)
        return ""
