"""stale_wake.py: wake the mover of an open item once when the item has had no visible activity for an hour. Part 1 of the stale-item rule. Pure reads and one record builder: no server import, no file, no clock read.

The module note is in docs/audit-modules.md. Pure reads and one record builder: no server import, no file, no clock read.
"""
from __future__ import annotations

from typing import Any

from stackshot.audit import audit_checks as _ac
from stackshot.audit import silence as _silence
from stackshot.model import last_activity as _la
from stackshot.waits import handoff as _ho
from stackshot.waits import waiting as _wt
from stackshot.core.nums import number_or_zero as _num

FIELD = "stale_wake"
AFTER_S = _la.BAND_BAD_S      # the quiet time past which the mover is woken: the board's "idle over 1 h" mark, strictly more than this


def record(meta: dict[str, Any] | None) -> dict[str, float]:
    """The item's wake record as {"at", "for"} (0.0 each when it has none or a torn one)."""
    r = (meta or {}).get(FIELD)
    return {"at": _num(r.get("at")), "for": _num(r.get("for"))} if isinstance(r, dict) else {"at": 0.0, "for": 0.0}


def woke_at(meta: dict[str, Any] | None) -> float:
    """When the mover was last woken for this item, 0.0 when never. What part 2 (moving the item on) counts its 30 minutes from."""
    return record(meta)["at"]


def woken(meta: dict[str, Any] | None, last_at: float) -> bool:
    """Was the mover already woken for the activity record at `last_at`? True when the wake was made for that record or a later one."""
    return record(meta)["for"] >= last_at > 0


def mark(meta: dict[str, Any], now: float, last_at: float) -> None:
    """Record the wake on the item's metadata: when, and the last-activity time it was for."""
    meta[FIELD] = {"at": now, "for": last_at}


def stale_wake_rows(items: dict[str, dict[str, Any]], now: float, queue: dict[str, str] | None = None, front: Any = None) -> list[tuple[str, dict[str, Any]]]:
    """[(gid, row)] of the open items whose mover is to be woken now (see the module doc), in id order; reads only. `queue` is {item: the item it is queued behind} (`silence.queued`, None reads none);
    `front(name, project)` says who is a front agent (None reads none). An item that cannot be read is left out."""
    queue = queue or {}
    out: list[tuple[str, dict[str, Any]]] = []
    for gid in sorted(items, key=_ac._num):
        if items[gid].get("status") != "open":
            continue
        try:
            it, meta, after_open, mover = _ac._item_view(items, gid)
            if _silence.reading(it, mover, after_open, now, queue.get(gid, "")) != "agent" or _wt.is_parked(it) or _ho.awaiting_session(it):
                continue
            project = str(meta.get("project") or "")
            if front is not None and front(mover, project):
                continue
            rec = _la.read(it, now)
            if rec is None or not (now - rec["at"] > AFTER_S) or woken(meta, rec["at"]):
                continue
            out.append((gid, {"mover": mover, "project": project, "last_at": rec["at"], "what": rec["what"]}))
        except Exception:  # noqa: BLE001
            continue
    return out


def message(lead: str, what: str) -> str:
    """The wake, in plain words: the item, the last line it shows, and what to do."""
    return (f"{lead}: nothing visible has happened on this item for over an hour. Its last line: \"{what}\". "
            "Write where it really stands (an update, a step done), or do its next step.")


def timeline_line(who: str, at_text: str) -> str:
    """The History line of a wake, said plainly: who was woken and when."""
    return f"woke {who} at {at_text}: no visible activity for over an hour"
