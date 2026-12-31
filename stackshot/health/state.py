"""state.py: what the board health check remembers, on one board: `<paths.state>/health.json` (under the XLock "health", as the stall record is) and `metadata.health` on the item.

  {"_pass": {"since": when the check first ran on this board},                   no clock starts before it: a deploy never raises an old item
   "_day":  {"day": "YYYY-MM-DD", "calls": n, "raises": n},                    the day's model calls and raises, for the daily caps
   "_seen": {gid: {"mover": who, "since": when the check first saw that mover on it}},
   "_stale": {gid: why}                                                          the stale-wait wake sent for that item on that basis (stale_wait_wake.py); the server writes it, a run keeps it
   gid:     {"trigger": "A"|"B", "mover": who, "since": ..., "progress_at": ..., "acts": [{"at", "kind", "to"}], "raised_at": 0.0}}      one episode of one item

An episode ends on progress (a later `progress_at`) or when someone else changes the mover; the check's own reroute keeps it. `metadata.health = {"raised_at", "for"}` is written with the raise, so a lost state file
cannot raise the same stall twice: `for` is the progress time the raise was for."""
from __future__ import annotations

import datetime as dt
import json
import os
from pathlib import Path
from typing import Any

from stackshot.core import config as _cfg
from stackshot.core import xlock as _xlock
from stackshot.core.nums import number_or_zero as num
from stackshot.core import atomic as _atomic
from stackshot.core import statefile as _statefile

LOCK = _xlock.XLock("health")
META = "health"
STALE = "_stale"      # {gid: why}: the stale-wait wake sent for that item on that basis (health/stale_wait_wake.py); gone when the item is no longer found
ACTS_KEEP = 12


def path() -> Path:
    return _cfg.state("health.json")


def load() -> dict[str, Any]:
    """The record; {} for none or a torn file."""
    return _statefile.read_object(path()) or {}


def save(st: dict[str, Any]) -> None:
    """Write the record. The stale-wait wakes (`STALE`) are the server's, written between a run's load and its save: the file's own are kept."""
    disk = load().get(STALE)
    if disk is None:
        st.pop(STALE, None)
    else:
        st[STALE] = disk
    _write(st)


def _write(st: dict[str, Any]) -> None:
    p = path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + f".{os.getpid()}.tmp")
    _atomic.write_text(p, json.dumps(st, ensure_ascii=False, indent=1, sort_keys=True), tmp=tmp)


def episode(st: dict[str, Any], gid: str) -> dict[str, Any] | None:
    r = st.get(gid)
    return r if isinstance(r, dict) and not gid.startswith("_") and isinstance(r.get("acts"), list) else None


def meta_record(meta: dict[str, Any] | None) -> dict[str, float]:
    r = (meta or {}).get(META)
    return {"raised_at": num(r.get("raised_at")), "for": num(r.get("for"))} if isinstance(r, dict) else {"raised_at": 0.0, "for": 0.0}


def raised_for(meta: dict[str, Any] | None, progress_at: float) -> bool:
    """Was this stall (the progress time it began after) already raised on the item itself: a state file lost or deleted cannot raise it twice."""
    r = meta_record(meta)
    return r["raised_at"] > 0 and r["for"] >= progress_at


def day_of(now: float) -> str:
    return dt.datetime.fromtimestamp(now, _cfg.tz()).strftime("%Y-%m-%d")


def day(st: dict[str, Any], now: float) -> dict[str, Any]:
    d = st.get("_day")
    if not isinstance(d, dict) or d.get("day") != day_of(now):
        d = {"day": day_of(now), "calls": 0, "raises": 0}
        st["_day"] = d
    return d


def add_act(ep: dict[str, Any], now: float, kind: str, to: str) -> None:
    ep["acts"] = [*ep.get("acts", []), {"at": now, "kind": kind, "to": to}][-ACTS_KEEP:]


def forget(st: dict[str, Any], gid: str) -> bool:
    """Drop an item's episode. When the check first saw its mover (`_seen`) stays: without it the item's clock would fall back to its old progress."""
    had = gid in st and not gid.startswith("_")
    if had:
        del st[gid]
    return had


def stale_swap(found: dict[str, str], keep: "set[str] | frozenset[str]" = frozenset()) -> list[str]:
    """Under the lock: the ids in `found` ({gid: why}) not yet woken on that same `why`, then `found` is what is kept (an item no longer found drops out, so a later find wakes again; one in `keep` holds the mark it has). The mark is stored before anything is sent."""
    with LOCK:
        st = load()
        old = st.get(STALE) if isinstance(st.get(STALE), dict) else {}
        new = [g for g, w in found.items() if old.get(g) != w]
        st[STALE] = {**{g: old[g] for g in keep if g in old}, **found}
        _write(st)
    return new


def stale_forget(gid: str) -> None:
    """Under the lock: drop the mark of an item whose notice was not sent, so the next check tries again."""
    with LOCK:
        st = load()
        if isinstance(st.get(STALE), dict) and gid in st[STALE]:
            del st[STALE][gid]
            _write(st)
