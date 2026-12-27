"""red_minutes.py: the minutes each board's open items sat red, per day.

An item is RED when its activity line reads "idle over 1 h": the board shows it on an agent (not held, not parked, not waiting on an open item, not on the owner's move, not queued behind another item) and its
last activity is more than an hour old (model/last_activity.py `is_red`, the band the home row and the item page draw: this module has no second definition of it). An item with no activity record is not red.

The ten-minute audit tick (service/audit_ticks.py `_red_minutes_tick`) takes one sample: it counts the red items now and adds `count x minutes since the last sample` to today's total, the day of the instance's timezone.
The totals are kept in `<paths.state>/red-minutes.json`, one file for each board, written only by that board's own runner (whole, through a temp file and a rename); the last 30 days stay, older days are dropped.

    {"v": 1, "at": epoch of the last sample, "red": the items red at it, "days": {"YYYY-MM-DD": minutes}}

The first sample, a sample after a gap longer than `CAP_S` (a stopped server: the items' state in the gap is unknown) and a sample whose clock stands before the last one's are counted by `STEP_S` or not at all, never by the
whole gap. A restart keeps the file, so the totals go on. The sampler reads items and writes only its own file: no item is saved, nobody is told.

  red_ids(items, now, queue)      the ids of the red items
  sample(path, items, now, queue) take one sample into `path`; the new record
  view(now)                       {"boards": {name: {"red_now", "sampled_at", "today", "days": {date: minutes, today first, three days back}}}} read from the files of every board of the registry
Standard library plus the repo's config, board registry and the audit's own readers."""
from __future__ import annotations

import datetime as dt
import json
import math
import os
import sys
import time
from pathlib import Path
from typing import Any

from stackshot.audit import audit_checks as _ac
from stackshot.audit import silence as _silence
from stackshot.core import boards as _boards
from stackshot.core import config as _cfg
from stackshot.model import last_activity as _la
from stackshot.waits import waiting as _wt
from stackshot.core import atomic as _atomic

FILE = "red-minutes.json"      # <paths.state>/red-minutes.json
KEEP_DAYS = 30                 # days kept in the file
SHOWN_DAYS = 4                 # today and the three days before it, as `view` gives them
STEP_S = 600.0                 # the ten-minute tick: what a first sample, or one after a long gap, stands for
CAP_S = 1200.0                 # a gap up to this is counted whole; a longer one counts one step


def red_ids(items: dict[str, dict[str, Any]], now: float, queue: dict[str, str] | None = None) -> list[str]:
    """The ids of the open items that read red at `now`, in id order. `queue` is `silence.queued` ({item: the item it is queued behind}); None reads none. An item that cannot be read is left out."""
    out: list[str] = []
    for gid in sorted(items, key=_ac._num):
        if items[gid].get("status") != "open":
            continue
        try:
            it, _meta, after_open, mover = _ac._item_view(items, gid)
            if _wt.is_parked(it) or after_open(it):
                continue
            if _silence.reading(it, mover, after_open, now, (queue or {}).get(gid, "")) != "agent":
                continue
            if _la.is_red(it, now):
                out.append(gid)
        except Exception:  # noqa: BLE001
            continue
    return out


def _num(v: Any) -> float | None:
    """The number as a float when it is finite and not negative; None for anything else (a bool, NaN, infinity such as 1e999)."""
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and v >= 0 else None


def load(path: Path) -> dict[str, Any]:
    """The record in `path`; an empty one when the file is missing or torn (a day or a time that cannot be read is dropped, the rest is kept)."""
    out: dict[str, Any] = {"v": 1, "at": 0.0, "red": 0, "days": {}}
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return out
    if not isinstance(d, dict):
        return out
    out["at"] = _num(d.get("at")) or 0.0
    out["red"] = int(_num(d.get("red")) or 0)
    days = d.get("days")
    if isinstance(days, dict):
        for k, v in days.items():
            try:
                dt.date.fromisoformat(str(k))
            except ValueError:
                continue
            if _num(v) is not None:
                out["days"][str(k)] = float(v)
    return out


def _write(path: Path, st: dict[str, Any]) -> None:
    os.makedirs(path.parent, exist_ok=True)
    tmp = path.with_name("." + path.name + ".tmp")
    _atomic.write_text(path, json.dumps(st, sort_keys=True), tmp=tmp)


def sample(path: Path, items: dict[str, dict[str, Any]], now: float, queue: dict[str, str] | None = None) -> dict[str, Any]:
    """Take one sample: add the red items x the minutes since the last sample to the day of `now` in `path`, keep the last KEEP_DAYS, write the record whole, return it. A file that cannot be written is a stderr line."""
    st = load(path)
    gap = now - st["at"]
    secs = STEP_S if st["at"] <= 0 or gap > CAP_S else max(0.0, gap)
    n = len(red_ids(items, now, queue))
    today = dt.datetime.fromtimestamp(now, _cfg.tz()).date()
    if n and secs:
        key = today.isoformat()
        st["days"][key] = round(st["days"].get(key, 0.0) + n * secs / 60.0, 2)
    floor = (today - dt.timedelta(days=KEEP_DAYS - 1)).isoformat()
    st["days"] = {k: v for k, v in st["days"].items() if k >= floor}
    st["at"], st["red"] = now, n
    try:
        _write(path, st)
    except OSError as e:
        print(f"red minutes: not written: {e}", file=sys.stderr, flush=True)
    return st


def _name(b: Any) -> str:
    return (_boards.main_name() or _boards.MAIN) if b.main else _boards.board_name_of(b)


def view(now: float | None = None) -> dict[str, Any]:
    """Today and the three days before it for every board of the registry, from the boards' own files (a board never sampled reads zero and `sampled_at` None). Reads only."""
    now = time.time() if now is None else now
    today = dt.datetime.fromtimestamp(now, _cfg.tz()).date()
    keys = [(today - dt.timedelta(days=d)).isoformat() for d in range(SHOWN_DAYS)]
    try:
        found = _boards.listing()[0]
    except Exception:  # noqa: BLE001
        found = [_boards.main_board()]
    out: dict[str, Any] = {}
    for b in found:
        if b.state is None:
            continue
        st = load(Path(b.state) / FILE)
        days = {k: st["days"].get(k, 0.0) for k in keys}
        out[_name(b)] = {"red_now": st["red"], "sampled_at": st["at"] or None, "today": days[keys[0]], "days": days}
    return {"boards": out}
