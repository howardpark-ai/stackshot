"""audit/run_records.py — reading the daily audit's run records, `<paths.state>/audit/run-*.json` (their names and fields: audit.py's docstring): the list, the newest one and the one in progress.

Reads only: it makes no folder and writes nothing. audit.py imports these names, so callers go on reading `audit.runs`, `audit.running`, `audit.last` and `audit._epoch`. Stdlib only."""
from __future__ import annotations

import datetime as dt
import json
import math
import time
from pathlib import Path
from typing import Any

from stackshot.core import config as _cfg

RUNNING_MAX = 2 * 3600            # s: an unfinished record older than this is a crashed run


def _record_date(stem: str) -> str | None:
    """The day a record file's stem names: `run-2099-03-05` (the agent's) or `run-2099-03-05-050000` (a script run's); None for any other name."""
    if not stem.startswith("run-"):
        return None
    rest = stem[len("run-"):]
    date, tail = rest[:10], rest[10:]
    if tail and not (len(tail) == 7 and tail[0] == "-" and tail[1:].isdigit()):
        return None
    try:
        dt.date.fromisoformat(date)
    except ValueError:
        return None
    return date


def runs(limit: int | None = None) -> list[dict[str, Any]]:
    """The run records, newest first (by the day in the file name, then by `started` within a day, so a second run the same day reads as the newer), each with its `date`; a file that does not parse
    as a JSON object is skipped."""
    days: dict[str, list[Path]] = {}
    folder = _cfg.state("audit")
    if not folder.is_dir():         # no folder, no records: reading them (the Audits page, the card, /audit/status) makes nothing
        return []
    for p in folder.glob("run-*.json"):
        d = _record_date(p.stem)
        if d is not None:
            days.setdefault(d, []).append(p)
    out: list[dict[str, Any]] = []
    for date in sorted(days, reverse=True):
        day = []
        for p in days[date]:
            try:
                rec = json.loads(p.read_text(encoding="utf-8"))
            except Exception:
                continue
            if isinstance(rec, dict):
                day.append((_epoch(rec.get("started")) or 0.0, p.name, {**rec, "date": date}))
        out += [r for _s, _n, r in sorted(day, key=lambda x: (x[0], x[1]), reverse=True)]
        if limit is not None and len(out) >= limit:
            break
    return out[:limit] if limit is not None else out


def _epoch(v: Any) -> float | None:
    """A run record's time as epoch seconds, or None when it is absent or cannot be read. The agent writes a number or an ISO-8601
    string (`2099-03-28T05:10+00:00`, a trailing `Z` too; a string with no offset is read in the [instance] timezone, the zone of the
    record's date); a bool, a non-finite number, an empty or unreadable string is None, never an error."""
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, str):
        s = v.strip()
        try:
            t = float(s)
        except ValueError:
            try:
                d = dt.datetime.fromisoformat(s)
                t = (d if d.tzinfo else d.replace(tzinfo=_cfg.tz())).timestamp()
            except (ValueError, OverflowError, OSError):
                return None
    else:
        try:
            t = float(v)
        except (TypeError, ValueError, OverflowError):
            return None
    return t if math.isfinite(t) else None


def running(now: float | None = None) -> dict[str, Any] | None:
    """The run in progress: a record with `finished` null whose `started` is less than two hours before `now`; else None."""
    now = time.time() if now is None else now
    for rec in runs():
        started = _epoch(rec.get("started"))
        if rec.get("finished") is None and started is not None and 0 <= now - started < RUNNING_MAX:
            return rec
    return None


def last() -> dict[str, Any] | None:
    """The newest run record (finished, running or crashed), or None."""
    r = runs(limit=1)
    return r[0] if r else None
