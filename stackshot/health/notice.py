"""notice.py: what a run of the board health check and the stale-wait wake both use: the gates of acting on a board and the notice a mover is sent. It imports neither run.py nor stale_wait_wake.py.

  skip_reason(now, mode)  "" when a check may act on this board now, else why not
  lead(gid, item)         how a notice names the item
  message(...)            the notice's text
"""
from __future__ import annotations

from typing import Any

from stackshot.health import seams as _seams


def lead(gid: str, item: dict[str, Any]) -> str:
    from stackshot.anchors import anchors as _anc
    meta = item.get("metadata") if isinstance(item.get("metadata"), dict) else {}
    return f"{_seams.shown(gid)} \"{_anc.notice_title(item)}\" ({meta.get('project') or ''})"


def _link(gid: str) -> str:
    from stackshot.service import telling as _telling
    return _telling.notice_link(gid)


def message(kind: str, lead: str, gid: str, mover: str, why: str, extra: str) -> str:
    if kind == "reroute":
        body = f"{lead} was handed to you: {mover} has not taken it ({why}). Take it: write where it stands, or do its next step."
    elif extra:
        body = f"{lead}: {extra}"
    else:
        body = f"{lead} has had no progress for a while ({why}). Write where it really stands (an update, a step done), or do its next step."
    return f"[stackshot] {body} (no reply is owed) -> {_link(gid)}"


def skip_reason(now: float, mode: str) -> str:
    """"" when the check may act on this board now, else why not: the gates of a run (`[health] mode` off, a read-only copy, a paused board, the stall pass off or paused). The stale-wait wake (health/stale_wait_wake.py) asks the same."""
    from stackshot.core import readonly as _ro
    from stackshot.service import handoff as _handoff
    from stackshot.service import stall as _stallsvc
    if mode == "off":
        return "[health] mode is off"
    if _ro.is_read_only():
        return "a read-only copy"
    if _handoff.handoff_paused():
        return "the board is paused"
    if not _stallsvc.stall_on(now):
        return "the stall pass is off or paused"
    return ""
