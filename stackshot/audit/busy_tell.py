"""busy_tell.py: a long busy stretch tells the right agent once. The hourly audit line (audit/hourly.py) can go on for hours saying only that the mover's pane is in a turn, with nothing real happening on the item and nobody told;
this rule tells someone, once per stretch, and never the owner.

The module note is in docs/audit-modules.md. Warning: `metadata.busy_tell` is written in the save before anything is sent, so a crash between the two loses the message.
"""
from __future__ import annotations

from typing import Any, Callable

from stackshot.audit import audit_checks as _ac
from stackshot.audit import hourly as _hourly
from stackshot.audit import hourly_log as _log
from stackshot.audit import silence as _silence
from stackshot.core import config as _cfg
from stackshot.model import last_activity as _la
from stackshot.model import model as _model
from stackshot.core import members as _members
from stackshot.waits import waiting as _wt

KEY = "busy_tell"
KIND_MAIN, KIND_FRONT = "main", "front"      # who is told: the project's -main agent (a background mover's item), or the front agent that holds the item
EXTEND_GAP = _hourly.HOUR + _hourly.SLACK      # a pane-only line extends a stretch only when it follows the line before it (or the last real activity) within this: the fast cadence's gap (45 minutes, an hour at the most when a tick is skipped) plus the tick's slack; a longer gap (the slow cadence, a stalled server) starts a new stretch at that line's own time
MIN_LINES = 2      # the pane-only lines a stretch needs before a background mover is told: one sample is not "busy for 4 hours"
FRESH = _hourly.SLOW_EVERY + 900.0      # the newest line of a stretch older than this is no news (as in audit/hand_idle.py): the hourly pass is off, or the item was off the agent since


def enabled() -> bool:
    """`[audit] busy_tell` (default true): a TOML false (or any value that is not a TOML true) switches the pass off. Read at use, so a reload turns it on or off."""
    return _cfg.audit_busy_tell()


def hours() -> float:
    """`[audit] busy_tell_hours`: 4 by default, never under 1. Read at use."""
    return _cfg.audit_busy_tell_hours()


def _record(meta: dict[str, Any] | None) -> dict[str, Any]:
    r = (meta or {}).get(KEY)
    return r if isinstance(r, dict) else {}


def _stamp(v: Any) -> float:
    """A stamp as a number, 0.0 for one that is not (a bool, text, nan, nothing): a torn value is no stamp."""
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and v == v else 0.0


def told_since(meta: dict[str, Any] | None, since: float, now: float) -> bool:
    """Was the agent told at or after `since` (the start of the stretch)? Then this stretch is told of. A torn record is no record, and neither is one dated ahead of `now` by more than `hourly.HOUR` (a clock set far ahead once, or a bad
    write: it would otherwise hide every stretch until real time caught up)."""
    at = _stamp(_record(meta).get("at"))
    return at > 0 and at >= since and at <= now + _hourly.HOUR


def span(since: float, now: float, hrs: float) -> str:
    """How long the stretch has lasted, as the message and the History line say it: the real time since `since` in whole hours, rounded down so it never says more than there was, and never under the threshold (`hrs`, in its own wording: "4 hours", "2.5 hours", "1 hour"). A front agent's item counts from its last real
    activity, so the first pass after a deploy can find one that has been quiet for days: it is told so, not "about 4 hours"."""
    h = max(float(hrs), float(int((now - since) / _hourly.HOUR)))
    return "1 hour" if h == 1 else f"{h:g} hours"


def mark(meta: dict[str, Any], now: float, to: str, kind: str, since: float) -> None:
    """The agent was told of the stretch now. Written in the save, before anything is sent."""
    meta[KEY] = {"at": now, "to": str(to or "")[:80], "kind": kind, "since": since}


def _lines(meta: dict[str, Any], clock: float, now: float) -> list[dict[str, Any]]:
    """The audit lines written after the item's last real activity and not ahead of `now`, oldest first."""
    out = [e for e in _log.log_of(meta) if e.get("kind") in (_hourly.KIND_OK, _hourly.KIND_IDLE, _hourly.KIND_UNKNOWN) and clock < e["at"] <= now]
    return sorted(out, key=lambda e: e["at"])


def _whole(meta: dict[str, Any], clock: float) -> bool:
    """Does the log still hold every line written since the last real activity? The log keeps its last eight lines (`hourly_log.KEEP`): while it has fewer, or still holds a line from before the activity, none was dropped. A log that has rolled past the activity
    has lost the lines that came first, so the gap between the activity and the oldest line left says nothing (a stretch told of once must not read as a new one every time the window moves on)."""
    log = _log.log_of(meta)
    return len(log) < _log.KEEP or any(e["at"] <= clock for e in log)


def stretch_start(meta: dict[str, Any], clock: float, now: float) -> tuple[float, int] | None:
    """(where the busy stretch counts from, the pane-only lines in it) of a background mover's item, None when it has none: fewer than `MIN_LINES` pane-only lines in the stretch, or the newest line is not a pane-only one.
    A pane-only line extends the stretch only when it follows the line before it (the last real activity for the first, when the log still holds every line since it: `_whole`) within `EXTEND_GAP`; after a longer gap it starts a new stretch at its own time
    (one line), since it cannot vouch for the time between (an event of the pull request in that time is not in the lines, which verify only the last hour: `hourly.verified`). Any other line starts one at its own time with none."""
    since, run = clock, 0
    prev: float | None = clock if _whole(meta, clock) else None
    for e in _lines(meta, clock, now):
        if e.get("kind") == _hourly.KIND_OK and e.get("pane_only") is True:
            if prev is None or e["at"] - prev <= EXTEND_GAP:
                run += 1
            else:
                since, run = e["at"], 1
        else:
            since, run = e["at"], 0
        prev = e["at"]
    return (since, run) if run >= MIN_LINES else None


def due(items: dict[str, dict[str, Any]], gid: str, now: float, front: Callable[[Any, str], bool] | None = None,
        queue: dict[str, str] | None = None, hrs: float | None = None) -> dict[str, Any] | None:
    """The row of the open item `gid` when its stretch is long enough to be told of now (see the module doc), else None: {"mover", "project", "kind", "since", "shown", "lines"} (`since` is where the stretch counts from, for the once; `shown` is the start the lines can vouch for, what the message measures: it is `since`, but once the log has rolled past the last real activity the oldest line left). `front(name, project)` says who is a front agent (None reads none as front; one that raises
    reads as front: the agent holding the item is then told itself, never a guess at the -main agent), `queue` is {item: the item it is queued behind} (`silence.queued`; None reads none), `hrs` the threshold in hours (None reads `[audit] busy_tell_hours`)."""
    item = items.get(gid) or {}
    if item.get("status") != "open":
        return None
    it, meta, after_open, mover = _ac._item_view(items, gid)
    if not mover or _members.is_member(mover) or not _silence.reading(it, mover, after_open, now, (queue or {}).get(gid, "")) or _wt.is_parked(it):
        return None      # not on an agent as the board shows it (a hold, a park, a stored wait, the owner's or an outsider's move)
    clock = _silence.clock(it, mover)
    if not clock > 0:
        return None
    project = str(meta.get("project") or "")
    try:
        is_front = bool(front(mover, project)) if front is not None else False
    except Exception:  # noqa: BLE001
        is_front = True
    lines = _lines(meta, clock, now)
    if not lines or now - lines[-1]["at"] > (FRESH if is_front else EXTEND_GAP):
        return None      # no audit line since the last real activity, or none lately: nothing says the item is being watched. A background mover's stretch is told only while its newest line is within `EXTEND_GAP` of now, the same gap that joins its lines: the tell is built from lines about an hour apart up to the tell itself
    if is_front:
        since, n, kind = clock, len(lines), KIND_FRONT
        shown = since
    else:
        got = stretch_start(meta, clock, now)
        if got is None:
            return None
        (since, n), kind = got, KIND_MAIN
        shown = since
        rec = _la.read(it, now)
        if rec is not None and rec["kind"] != _la.AUDIT and rec["at"] > since:
            return None      # a recorded event (a CI result, a review, a comment, a commit, an update) after the stretch began that no audit line has seen yet: the message would say there was none. The next line verifies it and ends the stretch when the event is within an hour of it; after a skipped tick it is pane-only, stamps over the record and the hold lifts
        if since == clock and not _whole(meta, clock):
            shown = max(since, lines[0]["at"])      # the log has rolled past the activity: the lines show the stretch only from the oldest one left, so that is the length the message may name
    if now - since < (_hourly.HOUR * (_cfg.audit_busy_tell_hours() if hrs is None else hrs)) or told_since(meta, since, now):
        return None
    return {"mover": mover, "project": project, "kind": kind, "since": since, "shown": shown, "lines": n}


def due_all(items: dict[str, dict[str, Any]], now: float, front: Callable[[Any, str], bool] | None = None,
            queue: dict[str, str] | None = None, hrs: float | None = None) -> list[tuple[str, dict[str, Any]]]:
    """[(gid, row)] of every item to be told of now, in id order; reads only. An item that cannot be read is left out."""
    out: list[tuple[str, dict[str, Any]]] = []
    for gid in sorted(items, key=_ac._num):
        if items[gid].get("status") != "open":
            continue
        try:
            row = due(items, gid, now, front, queue, hrs)
        except Exception:  # noqa: BLE001
            continue
        if row is not None:
            out.append((gid, row))
    return out
