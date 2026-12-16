"""stale_wake.py: wake the mover of an open item once when the item has had no visible activity for an hour. Part 1 of the stale-item rule. Pure reads and one record builder: no server import, no file, no clock read.

Until now an item with no visible activity past `last_activity.BAND_BAD_S` (60 minutes, strictly more) only read "idle over 1 h" on the board. Nobody was woken, so items sat stale for hours. This pass wakes the
item's mover once, naming the item and quoting the last line of its activity record (`metadata.last_activity.what`), and records on the item that it did.

  stale_wake_rows(items, now, queue, front)   [(gid, row)] of the items to wake now, in id order; reads only. row: {"mover", "project", "last_at", "what"}
  message(lead, what)                         the words sent to the mover
  mark(meta, now, last_at)                    the record `metadata.stale_wake = {"at": when it woke, "for": the last_activity time it woke for}`
  timeline_line(who, now_text)                the History line, "woke <mover> at <time>", written whether or not the mover was online (a message to an offline session waits in its queue)

An item is picked when all of these hold:

  - it is open and on an agent as the board shows it (`silence.reading`): a session is its mover (not a member, not the owner, not an outside party), its state is not the owner's move, and the board does not
    show it waiting. A park, a dated wake (`until`), an item it waits after, a stored wait and an item queued behind its mover's other item are left alone, as the hourly audit line leaves them. A completed
    item is never read. A front agent's item and an untaken hand-off are left alone (the front gate and the hand-off audit have them);
  - it has a last-activity record and the record is older than an hour (`BAND_BAD_S`, strictly: exactly an hour is still amber, as the row reads it);
  - it was not woken for this record: `stale_wake.for` is older than the record's time. Any later visible activity moves the record on, so the same item woken for its first stale spell wakes again in a
    second one, and one spell wakes once however many ticks it lasts. The wake itself is no activity (a History line and the record are the server's own writes: model/last_activity.py).

Part 2 (moving the item to the least-loaded engineer 30 minutes after the wake) reads `woke_at` here and nothing else of this file; it is not built."""
from __future__ import annotations

from typing import Any

from stackshot.audit import audit_checks as _ac
from stackshot.audit import silence as _silence
from stackshot.model import last_activity as _la
from stackshot.waits import handoff as _ho
from stackshot.waits import waiting as _wt

FIELD = "stale_wake"
AFTER_S = _la.BAND_BAD_S      # the quiet time past which the mover is woken: the board's "idle over 1 h" mark, strictly more than this


def _num(v: Any) -> float:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else 0.0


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
