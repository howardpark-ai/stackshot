"""stall_alarm.py: the stalled top-priority alarm. A p1 item an agent moves that has had no real progress for 30 minutes, or whose mover's stated ETA has passed, raises ONE message to the mover and ONE to the owner's front agent.

The pure half: no server import, no clock read, no file. service/stall_alarm.py reads the board and sends; this module decides.

It is separate from the stall pass (stall.py): that one chases a quiet pane on a ladder after 10 minutes and moves the item; this one only tells two people, keeps no ladder and moves nothing.

In scope: an open item with `priority` p1 whose mover is a session, and that is due now (`stall.not_due`: not parked, not behind an `after`, not on a wait of any kind, not the owner's or an outsider's move). An item that waits on the owner
(a `decision` need, a need that names him, an open `ask`) is out of scope too, whatever its mover.

Real progress (`last_activity.PROGRESS_KINDS`, stored by the same stamping as the activity record in `metadata.last_progress`): a checklist step marked done, a pull request opened or merged on one of the item's anchors, a commit on an anchored pull
request, a verification verdict that passed. Not progress: a confirm, a `next` edit, a work-line (status) edit, a note, a message, a description edit, a CI result, a comment, and the server's own writes. The clock counts from the later of the
last real progress and the moment the pass first saw the item in scope for this mover (so an item leaving a wait or park, or one handed to a new mover, gets its minutes first, and a deploy raises nothing for a stretch before the pass ran).

Trigger (`reason`): `quiet` when `[stall] alarm_minutes` (30) have passed since that moment, or `eta` when the newest work line of the item (the status of an open step, `steps.tag_of`) states `ETA HH:MM` and that time has passed with no real
progress since it. The form accepted is exactly `ETA` (any case), white space, then a 24-hour `H:MM` or `HH:MM` ("ETA 14:30", "eta 9:05", "ETA: 14:30"); the time is read in the owner's time zone, on the day the work line was written (a time more than
6 hours before the moment the line was written is the next day: "ETA 00:10" written at 23:50). Nothing else is an ETA.

Limit: an item alarms at most once per `GAP` (an hour). With more than `GROUP_OVER` (3) items alarming in one pass the messages go grouped, one per recipient."""
from __future__ import annotations

import datetime as dt
import re
from typing import Any

from stackshot.model import last_activity as _la
from stackshot.model import steps as _steps

MINUTES = 30.0          # [stall] alarm_minutes: no real progress for this long
GAP = 3600.0            # an item alarms at most once in this long
GROUP_OVER = 3          # more items than this alarming in one pass go as one message per recipient
PRIORITY = "p1"
BACK_DAY_S = 6 * 3600.0     # an ETA clock time this much before the work line was written is the next day's

_ETA = re.compile(r"(?<![\w:])eta(?::|\s)\s*([01]?\d|2[0-3]):([0-5]\d)(?![\d:])", re.I)


def minutes(raw: Any) -> float:
    """`[stall] alarm_minutes` (a value that is not a positive number is MINUTES)."""
    try:
        v = float(raw)
        return v if v > 0 else MINUTES
    except (TypeError, ValueError):
        return MINUTES


def eta_in(text: Any, written: float, tz: Any) -> float | None:
    """The time (epoch) the first `ETA HH:MM` in `text` states, on the day `written` falls on in `tz`; the next day when that clock time is more than BACK_DAY_S before `written`. None when the text has none."""
    m = _ETA.search(str(text or ""))
    if not m or not written or written <= 0:
        return None
    try:
        w = dt.datetime.fromtimestamp(float(written), tz)
        t = w.replace(hour=int(m.group(1)), minute=int(m.group(2)), second=0, microsecond=0)
        if t.timestamp() < float(written) - BACK_DAY_S:
            t = (w + dt.timedelta(days=1)).replace(hour=int(m.group(1)), minute=int(m.group(2)), second=0, microsecond=0)
        return t.timestamp()
    except (ValueError, OverflowError, OSError):
        return None


def work_line(meta: dict[str, Any] | None) -> tuple[str, float] | None:
    """The newest work line of the item: (text, written at) of the open step whose status line was written last; None when no open step has one or the state is `done`."""
    best: tuple[str, float] | None = None
    for s in _steps.open_in_line_order(_steps.with_lines(_steps._valid((meta or {}).get("steps")), meta)):      # two lines written at the same time: the earlier line of next wins
        t = _steps.tag_of(s)
        if t and t["state"] != "done" and (best is None or t["ts"] > best[1]):
            best = (t["text"], t["ts"])
    return best


def eta_of(meta: dict[str, Any] | None, tz: Any) -> float | None:
    """The ETA the newest work line states (see the form above), None when it states none."""
    w = work_line(meta)
    return eta_in(w[0], w[1], tz) if w else None


def last_progress(item: dict[str, Any] | None, now: float) -> dict[str, Any] | None:
    """The item's last real progress {"at", "kind", "what"}, None when it has none recorded."""
    return _la.progress(item, now)


def reason(prog_at: float, since: float, eta: float | None, now: float, mins: float) -> str:
    """Why the item is stalled now: "quiet" (no real progress for `mins` minutes, counted from the later of the last progress and `since`), "eta" (its stated ETA passed with no real progress since), or "" (not stalled)."""
    base = max(float(prog_at or 0), float(since or 0))
    if base > 0 and now - base >= mins * 60.0:
        return "quiet"
    if eta is not None and eta <= now and float(prog_at or 0) < eta:
        return "eta"
    return ""


def allowed(rec: dict[str, Any] | None, now: float) -> bool:
    """May the item alarm now: not within GAP of its last alarm."""
    return not (rec and now - float(rec.get("at") or 0) < GAP)


def quiet_minutes(prog_at: float, since: float, now: float) -> int:
    """Whole minutes since the last real progress; with none recorded, since `since` (when the pass first saw the item in scope for this mover)."""
    return max(0, int((now - (float(prog_at or 0) or float(since or 0))) // 60))


def grouped(n: int) -> bool:
    """Do `n` alarming items in one pass go as one message per recipient?"""
    return n > GROUP_OVER
