"""triggers.py: which items the board health check looks at. Pure: no clock, no file, no server import beyond the board's own readers; every time comes in as an argument.

  trigger_a(items, now, queue, front, state, ...)   [(gid, why)]: a session's move with no progress for `minutes` (60)
  trigger_b(items, now, msg_rows, state, ...)       [(gid, why)]: a wake, hand-off or message the mover has not answered for `minutes` (30)
  seen_update(items, now, state)                    the first time the check saw each item on its present mover (state["_seen"]); an item's clock never starts before it
  episode_over(ep, mover, progress_at)              True when the item's episode is over: progress, or someone else moved the item

Trigger A. An open item the board shows on an agent (`silence.reading` == "agent": a session moves it, it is not the owner's move, not parked, not waiting on an outside party or a date, not queued behind the mover's
other item), not a test item, not a front agent's own item, not an untaken hand-off (the hand-off audit has it). Its clock runs from the newest of: its last real progress (`metadata.last_progress`), the newest status line on the mover's own open steps (a running check the mover reports), the first time
this check saw the mover on it, and the time the check first ran on the board. It is picked when that clock is at least `minutes` old, and when the stale wake did not tell the mover in that time (`metadata.stale_wake.at` absent or at
least `minutes` old): the mover is told once before the check looks at it.

Trigger B. The same items, but a front agent's too: a send to the mover (the stale wake, an open hand-off, a message that names the item) at least `minutes` (30) old with no answer since. Answered: the recipient wrote the
item since (`wrote(gid, who, since)`), the item's last activity moved past the send, or a later row of the message log is from the recipient. A wake says that no reply is owed, so a reply is not the signal.

An item with an open episode (state[gid]) is left to the episode: one look per item per episode."""
from __future__ import annotations

import datetime as dt
from typing import Any, Callable

from stackshot.audit import audit_checks as _ac
from stackshot.audit import silence as _silence
from stackshot.core import store as _store
from stackshot.model import last_activity as _la
from stackshot.model import steps as _steps
from stackshot.waits import handoff as _ho
from stackshot.waits import waiting as _wt

MIN = 60.0
SEEN, PASS = "_seen", "_pass"


def _num(v: Any) -> float:
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else 0.0


def _same(a: Any, b: Any) -> bool:
    return str(a or "").strip().casefold() == str(b or "").strip().casefold()


def progress_at(item: dict[str, Any], now: float, mover: str, same: Callable[[Any, Any], bool] = _same) -> float:
    """When the item last moved for `mover`, 0.0 when never: the newer of its real progress (model/last_activity.py `progress`) and the status line on an open step of the mover (its time moves only when the line changes)."""
    p = _la.progress(item, now)
    meta = item.get("metadata") if isinstance(item.get("metadata"), dict) else {}
    lines = [t["ts"] for s in _steps._valid(meta.get("steps"))
             if s["status"] == _steps.OPEN and same(_steps.opener(s["text"]), mover) and (t := _steps.tag_of(s)) and t["ts"] <= now + _la.SKEW_S]
    return max([float(p["at"]) if p else 0.0, *lines])


def pass_since(state: dict[str, Any]) -> float:
    p = state.get(PASS)
    return _num(p.get("since")) if isinstance(p, dict) else 0.0


def seen_update(items: dict[str, dict[str, Any]], now: float, state: dict[str, Any], same: Callable[[Any, Any], bool] = _same) -> None:
    """Record, for every open item, when the check first saw its present mover (a new mover starts a new clock); drop the records of items that are closed or gone. Changes `state` in place."""
    seen = state.setdefault(SEEN, {})
    live: set[str] = set()
    for gid in items:
        if items[gid].get("status") != "open":
            continue
        try:
            mover = _ac._item_view(items, gid)[3]
        except Exception:  # noqa: BLE001
            continue
        live.add(gid)
        cur = seen.get(gid)
        if not isinstance(cur, dict) or not same(cur.get("mover"), mover):
            seen[gid] = {"mover": mover, "since": now}
    for gid in [g for g in seen if g not in live]:
        del seen[gid]


def episode_over(ep: dict[str, Any] | None, mover: str, progress: float, same: Callable[[Any, Any], bool] = _same) -> bool:
    """Is an item's episode over: no episode, progress since it began, or the mover is neither the one it began with nor the one the check rerouted the item to (someone else moved it)."""
    if not isinstance(ep, dict):
        return True
    if progress > _num(ep.get("progress_at")):
        return True
    return not (same(ep.get("mover"), mover) or any(a.get("kind") == "reroute" and same(a.get("to"), mover) for a in ep.get("acts", []) if isinstance(a, dict)))


def _viewed(items: dict[str, dict[str, Any]], gid: str, now: float, queue: dict[str, str], skip_test: bool) -> tuple[dict[str, Any], dict[str, Any], str] | None:
    """(item, meta, mover) of an open, untested item the board shows on an agent; None for any other (or one that cannot be read)."""
    if items[gid].get("status") != "open":
        return None
    try:
        it, meta, after_open, mover = _ac._item_view(items, gid)
        if skip_test and _store.is_test(it):
            return None
        if _silence.reading(it, mover, after_open, now, queue.get(gid, "")) != "agent" or _wt.is_parked(it):
            return None
        return it, meta, str(mover or "")
    except Exception:  # noqa: BLE001
        return None


def clock(state: dict[str, Any], gid: str, mover: str, progress: float) -> float:
    """Where an item's no-progress clock starts: the newest of its last progress, the first time the check saw its mover, and the check's first run on the board."""
    s = state.get(SEEN, {}).get(gid)
    first = _num(s.get("since")) if isinstance(s, dict) else 0.0
    return max(progress, first, pass_since(state))


def trigger_a(items: dict[str, dict[str, Any]], now: float, queue: dict[str, str] | None, front: Callable[[str, str], bool] | None, state: dict[str, Any],
              minutes: float = 60, skip_test: bool = True, same: Callable[[Any, Any], bool] = _same) -> list[tuple[str, str]]:
    """[(gid, why)] of the items a session's move has not progressed for `minutes`, in id order (see the module text). Nothing before the check has run once on the board (`state["_pass"]`)."""
    queue = queue or {}
    if not pass_since(state):
        return []
    out: list[tuple[str, str]] = []
    for gid in sorted(items, key=_ac._num):
        v = _viewed(items, gid, now, queue, skip_test)
        if v is None:
            continue
        it, meta, mover = v
        try:
            if not mover or _ho.awaiting_session(it) or not _ho.is_session_name(mover):
                continue
            project = str(meta.get("project") or "")
            if front is not None and front(mover, project):
                continue
            prog = progress_at(it, now, mover, same)
            ep = state.get(gid) if isinstance(state.get(gid), dict) else None
            if ep is not None and not episode_over(ep, mover, prog, same):
                continue
            since = clock(state, gid, mover, prog)
            if not since or now - since < minutes * MIN:
                continue
            woke = _num((meta.get("stale_wake") or {}).get("at")) if isinstance(meta.get("stale_wake"), dict) else 0.0
            if woke and now - woke < minutes * MIN:
                continue
            out.append((gid, f"no progress for {int((now - since) // MIN)} min, mover {mover}"))
        except Exception:  # noqa: BLE001
            continue
    return out


def _at(row: dict[str, Any]) -> float:
    try:
        return dt.datetime.fromisoformat(str(row.get("t"))).timestamp()
    except (ValueError, TypeError):
        return 0.0


def sends(it: dict[str, Any], meta: dict[str, Any], mover: str, msg_rows: list[dict[str, Any]], shown: str, same: Callable[[Any, Any], bool] = _same) -> list[tuple[float, str, str]]:
    """[(when, to, what)] of what was sent to the item's mover about it: the stale wake, an open hand-off that is not taken, and the logged messages that name the item (`shown` as people read its id)."""
    out: list[tuple[float, str, str]] = []
    sw = meta.get("stale_wake")
    if isinstance(sw, dict) and _num(sw.get("at")) > 0:
        out.append((_num(sw["at"]), mover, "stale wake"))
    rec = _ho.record_of(it)
    if rec and not rec.get("taken_at"):
        at = _num(rec.get("delivered_at")) or _num(rec.get("at"))
        if at > 0:
            out.append((at, str(rec.get("to") or mover), "hand-off"))
    for row in msg_rows:
        out_s = str(row.get("outcome") or "").lower()
        if not shown or shown not in str(row.get("text") or "") or not same(row.get("to"), mover) or same(row.get("from"), mover) or out_s.startswith(("refus", "error", "fail")):
            continue
        at = _at(row)
        if at > 0:
            out.append((at, mover, "message"))
    return out


def trigger_b(items: dict[str, dict[str, Any]], now: float, msg_rows: list[dict[str, Any]], state: dict[str, Any], minutes: float = 30,
              queue: dict[str, str] | None = None, wrote: Callable[[str, str, float], bool] | None = None, shown: Callable[[str], str] = lambda g: g,
              skip_test: bool = True, same: Callable[[Any, Any], bool] = _same) -> list[tuple[str, str]]:
    """[(gid, why)] of the items whose mover has not answered a wake, hand-off or message for `minutes`, in id order (see the module text)."""
    queue = queue or {}
    if not pass_since(state):
        return []
    out: list[tuple[str, str]] = []
    for gid in sorted(items, key=_ac._num):
        v = _viewed(items, gid, now, queue, skip_test)
        if v is None:
            continue
        it, meta, mover = v
        try:
            if not mover or not _ho.is_session_name(mover):
                continue
            ep = state.get(gid) if isinstance(state.get(gid), dict) else None
            if ep is not None and not episode_over(ep, mover, progress_at(it, now, mover, same), same):
                continue
            floor = pass_since(state)
            la_at = _la.at(it, now)
            for at, to, what in sorted(sends(it, meta, mover, msg_rows, shown(gid), same), reverse=True):
                if at < floor or now - at < minutes * MIN:
                    continue
                if la_at > at or (wrote is not None and wrote(gid, to, at)) or any(same(r.get("from"), to) and _at(r) > at for r in msg_rows):
                    break      # answered: nothing is owed for the newest send
                out.append((gid, f"{what} to {to} unanswered for {int((now - at) // MIN)} min"))
                break
        except Exception:  # noqa: BLE001
            continue
    return out
