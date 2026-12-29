"""twin_pass.py: the daily pass over parked items that finds reworded twins, the server's own half of it (the rule is model/similar.py `twin_pairs`).

Once a calendar day of the instance's timezone, run from the audit tick (service/audit_ticks.py `_twin_daily_tick`), every open item's Goal words are compared with those of each parked item, in any project. A pair that
matches is told once to the board's owner, as a notice of the audit's own kind: one message that asks nothing, sent as the audit sends its summary, to `[audit] summary_to`, one line per pair in the findings' shape
(`board#N · reworded twin · …`), the newer item named in each. The pass never closes, moves or writes an item; the owner (or the mover he asks) decides which one carries the work.

The pairs told are kept in `<state>/twin-pairs/sent.json`, so a pair is never told twice, even after one of its items changes; a pair is kept in the record only after the message was delivered, and the day is marked
(`last-run`) only then too, so a failed delivery is tried again at the next tick. Follows the audit's own switch and mode (no key of its own), stands still in a read-only copy, runs one at a time (core/xlock.py), and never
raises into the audit tick. At most `SHOWN` pairs go in a message; the rest follow on the next day's pass, which finds them untold.

A service module: it reads the store and the clock and writes only its own folder under the state; the message goes through the function the audit tick hands it."""
from __future__ import annotations

import datetime as dt
import json
import os
import sys
import time
from typing import Any, Callable

from stackshot.service import owner_ok as _owner_ok
from stackshot.core import config as _cfg
from stackshot.core import readonly as _ro
from stackshot.core import store as _store
from stackshot.core import xlock as _xlock
from stackshot.core import statefile as _statefile
from stackshot.github import ghsync as _gh
from stackshot.model import item_project as _ip
from stackshot.model import similar as _sim
from stackshot.model import title_label as _tl
from stackshot.waits import waiting as _wt
from stackshot.core import atomic as _atomic
from stackshot.model.item import meta_of

SHOWN = 10                  # the most pairs one message names
DIR = "twin-pairs"          # <state>/twin-pairs/: the pairs told and the day marker
SENT = "sent.json"
MARK = "last-run"
LOCK = "twin-pairs"
KIND = "reworded twin"      # the notice's category word, the second field of each line as the audit's findings have it


def _say(msg: str) -> None:
    print(f"twin pass: {msg}", file=sys.stderr, flush=True)


def _day(now: float) -> str:
    return dt.datetime.fromtimestamp(now, _cfg.tz()).strftime("%Y-%m-%d")


def _write(path: Any, text: str) -> None:
    os.makedirs(path.parent, exist_ok=True)
    tmp = path.with_name("." + path.name + ".tmp")
    _atomic.write_text(path, text, tmp=tmp)


def marker() -> str:
    """The day of the last complete run, "" when there is none or the file cannot be read."""
    try:
        return (_cfg.state(DIR) / MARK).read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def told() -> set[str]:
    """The pairs told so far, each as `<older>-<newer>`; an unreadable record is no pair told (the pass then tells again, once, and writes the record whole)."""
    d = _statefile.read_object(_cfg.state(DIR) / SENT)
    return {str(k) for k in d.get("pairs", [])} if d is not None else set()


def _stored() -> "list[tuple[str, dict[str, Any]]]":
    held = _store.read_items(cached=False, must_list=True)      # read fresh: the run is under its lock, and its answer decides what is recorded as told
    return sorted(held.items(), key=lambda kv: (kv[0][0], int(kv[0][1:])))


def _line(older: str, newer: str, items: dict[str, dict[str, Any]], score: float) -> str:
    def one(g: str) -> str:
        it = items[g]
        proj = _ip.key_of(meta_of(it)) or "no project"
        where = ("parked, " if _wt.is_parked(it) else "") + proj
        return f'{_gh.shown(g)} "{" ".join(_tl.bare(it.get("subject")).split())[:80]}" ({where})'
    return (f"{_gh.shown(older)} · {KIND} · {one(older)} and {one(newer)} state the same goal in other words ({round(score * 100)}% of their goal words match); "
            f"{_gh.shown(newer)} is the newer · fix: if one already carries the work, update it and close {_gh.shown(newer)} as superseded; if both are needed, say what each one is for in its goal")


def _text(pairs: "list[tuple[str, str, float]]", items: dict[str, dict[str, Any]], more: int) -> str:
    n = len(pairs) + more
    head = (f"[stackshot] The daily twin check found {n} pair{'s' if n != 1 else ''} of items that state the same goal in other words, at least one of them parked. Nothing was closed or moved. "
            "Each pair is told once. No reply is owed.")
    return "\n".join([head, *(_line(a, b, items, sc) for a, b, sc in pairs), *([f"…and {more} more, told with the next day's pass"] if more else [])])


def run(deliver: "Callable[[str, str], tuple[bool, str]]", now: float | None = None) -> "dict[str, Any] | None":
    """The day's pass, once → {"day", "found": pairs not told before, "told": the pairs in the message, "delivered": bool} · None when it did nothing (a read-only copy, a run in progress, today already done).
    `deliver(to, text)` sends the notice to `to` → (delivered, the answer). Never raises."""
    try:
        if _ro.is_read_only():
            return None
        now = time.time() if now is None else float(now)
        day = _day(now)
        lock = _xlock.XLock(LOCK)
        if not lock.acquire(blocking=False):
            return None
        try:
            if marker() == day:
                return None
            stored = [(g, it) for g, it in _stored() if _owner_ok.record(it) is None]      # one that waits for the owner's OK is told to no agent
            items = dict(stored)
            old = told()
            fresh = [(a, b, sc) for a, b, sc in _sim.twin_pairs(stored, _wt.is_parked) if f"{a}-{b}" not in old]
            out: dict[str, Any] = {"day": day, "found": fresh, "told": [], "delivered": True}
            if fresh:
                shown = fresh[:SHOWN]
                ok, said = deliver(_cfg.audit_summary_to(), _text(shown, items, len(fresh) - len(shown)))
                out["delivered"] = ok
                if not ok:
                    _say(f"not delivered, the next tick tries again: {str(said)[:120]}")
                    return out
                out["told"] = shown
                _write(_cfg.state(DIR) / SENT, json.dumps({"pairs": sorted(old | {f"{a}-{b}" for a, b, _s in shown})}, indent=1))
            _write(_cfg.state(DIR) / MARK, day + "\n")
            return out
        finally:
            lock.release()
    except Exception as e:  # noqa: BLE001
        _say(f"not run: {e.__class__.__name__}: {e}")
        return None
