"""item_times.py: when an item was created, when it was completed and when it last really moved, read from the store's git History, the way the item page's History reads it.

The item file stores no created or completed time, so the times come from the item's versions in the store's git (model/last_activity_pass.py `store_log` and `git_versions`: the whole store's log is walked
once per head commit, never `--follow`), each version dated by its own clock (`updated` or `confirmed`, else its commit), as the History dates it.

  created    the time of the item's first version.
  completed  the time of the last version that has status completed where the version before it had not (a reopened and closed item shows its last close); None for an item that is not completed.
  progress   the last time the item really moved: the newest signal of the History's replay (`last_activity_pass.replay`, the same test a save goes through: model/progress.py `moved`): a step marked done or
             dropped, a state change (the status, the phase, the kind of a wait, the mover, the state, the needs: an answer that hands the item on is one), a pull request recorded as merged; the first version
             counts as the item being created. A mover's own work line with new text (a stored `last_activity` record of kind `update`, read in every version, since a later audit or comment replaces the record) counts when it is later. A confirm, an audit line, a new or reworded step,
             a note, a reply and a description edit do not.
  confirmed  the newest `confirmed` clock across the versions: when a mover last confirmed the item. It is not progress; the `times:` line shows it only when it is later than `progress`.

A store outside git, a History that cannot be read, or a missing item gives None for all three: nothing is made up. A file git has not seen (untracked or not yet committed) is dated by its own clock.

`of` reads git. A read of the board takes `kept` instead: the times are worked out when an item is written (`note`, the new version against the one they were worked out from: no git) and kept in one small file
per item under the state dir; what has none is filled from the History by a thread of its own (`keep_filling`), which takes no item lock."""
from __future__ import annotations

import json
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable, NamedTuple, cast

from stackshot.core import atomic as _atomic
from stackshot.core import config as _cfg
from stackshot.core import readonly as _ro
from stackshot.core import statefile as _statefile
from stackshot.core import store as _cstore
from stackshot.model import last_activity as _la
from stackshot.model import last_activity_pass as _lap
from stackshot.model.schema import Item


class Times(NamedTuple):
    created: float | None
    completed: float | None
    progress: float | None
    confirmed: float | None = None


NONE = Times(None, None, None, None)


def _rel(gid: str) -> str:
    return f"{gid[0]}/{gid[1:]}.json"


def _closed_at(v: dict[str, Any], t: float) -> float:
    """When the version that is first seen completed was closed: its state change, not a later write it also holds."""
    return min(t, _lap._num(v.get("state_updated")) or t)


def _compute(versions: list[tuple[float, dict[str, Any]]], now: float) -> Times:
    """The times of an item's versions, oldest first, each with the time it is dated by when it has no clock of its own."""
    stamps = [(_lap.vtime(v) or ct, v) for ct, v in versions]
    created = stamps[0][0]
    completed = None
    before = ""
    for t, v in stamps:
        status = str(v.get("status") or "open")
        if status == "completed" and before != "completed":
            completed = _closed_at(v, t)
        before = status
    if before != "completed":
        completed = None
    sigs, why = _lap.replay(versions, now)
    progress = max((float(s["at"]) for s in sigs), default=None) if not why else None
    for _ct, v in versions:      # the record keeps only the newest event of any kind, so a later audit or comment replaces a work line: every version's record is read
        rec = _la.read(v, now)
        if rec and rec["kind"] == _la.UPDATE and (progress is None or rec["at"] > progress):
            progress = float(rec["at"])
    confirmed = max((_lap._num(v.get("confirmed")) for _ct, v in versions), default=0.0)
    return Times(created or None, completed, progress, confirmed or None)


def of(gid: str, now: float, store: Path | None = None) -> Times:
    """The times of item `gid` (the letter and number as the store names it: "s5"), None where they cannot be told."""
    store = Path(store if store is not None else _cstore.STORE)
    try:
        log, why = _lap.store_log(store)
        if why:
            return NONE
        versions, why = _lap.git_versions(store, _rel(gid), log)
        if why:
            return NONE
        cur = _statefile.read_object(store / _rel(gid))
        if cur is not None and (not versions or versions[-1][1] != cur):      # the server commits on a debounce: the file on disk is the newest version when git has not seen it yet
            versions.append((float(_lap.vtime(cur) or (store / _rel(gid)).stat().st_mtime), cur))
        if not versions:
            return NONE
        return _compute(versions, now)
    except Exception:  # noqa: BLE001 — a time that cannot be read never fails a read of the item
        return NONE


# ---------------------------------------------------------------- kept beside the item
FILL_EVERY_S = 60.0
_KEEP_LOCK = threading.Lock()      # one read-change-save of a kept record at a time; never held across git
_UNFILLABLE: dict[str, list[int]] = {}      # item file -> the version whose History could not be read: not walked for again until the file changes


def _record_path(gid: str) -> Path:
    return _cfg.state("item_times", f"{gid}.json")


def _version(path: Path) -> list[int]:
    st = path.stat()
    return [st.st_mtime_ns, st.st_size, st.st_ino]


def _record(gid: str, path: Path) -> dict[str, Any] | None:
    """The kept record of the item file `path`: {"file", "version", "times", "item": the version the times were worked out from}."""
    rec = _statefile.read_object(_record_path(gid))
    return rec if rec and rec.get("file") == str(path) else None


def _save(gid: str, path: Path, version: list[int], times: Times, item: dict[str, Any]) -> None:
    if _ro.is_read_only():
        return
    to = _record_path(gid)
    to.parent.mkdir(parents=True, exist_ok=True)
    _atomic.write_fresh(to, json.dumps({"file": str(path), "version": version, "times": list(times), "item": item}, ensure_ascii=False), prefix=f".{to.name}.", suffix=".tmp")


def _step(rec: dict[str, Any], cur: dict[str, Any], at: float, now: float) -> Times:
    """The kept times moved on to the version `cur` (dated `at` when it has no clock): the same tests `of` makes, on this one change."""
    times, prev = Times(*rec["times"]), rec["item"]
    if cur == prev:
        return times
    t = _lap.vtime(cur) or at
    pair = [(_lap.vtime(prev) or t, prev), (t, cur)]
    sigs, why = _lap.replay(pair, now)
    first, why_first = _lap.replay(pair[:1], now)
    progress = times.progress
    if not why and not why_first:
        progress = max([progress or 0.0, *(float(x["at"]) for x in sigs[len(first):])]) or None
    said = _la.read(cast(Item, cur), now)
    if said and said["kind"] == _la.UPDATE:
        progress = max(progress or 0.0, float(said["at"]))
    completed = times.completed
    if str(cur.get("status") or "open") != "completed":
        completed = None
    elif str(prev.get("status") or "open") != "completed":
        completed = _closed_at(cur, t)
    confirmed = max(times.confirmed or 0.0, _lap._num(cur.get("confirmed"))) or None
    return Times(times.created, completed, progress, confirmed)


def kept(gid: str, store: Path | None = None) -> Times:
    """The times of item `gid` with no git, no lock and no replay of its History: the kept ones, moved on to the file as it stands. NONE while none are kept."""
    path = Path(store if store is not None else _cstore.STORE) / _rel(gid)
    try:
        rec = _record(gid, path)
        if rec is None:
            return NONE
        version = _version(path)
        if version == rec["version"]:
            return Times(*rec["times"])
        cur = _statefile.read_object(path)
        return Times(*rec["times"]) if cur is None else _step(rec, cur, version[0] / 1e9, time.time())
    except Exception:  # noqa: BLE001 — a time that cannot be read never fails a read of the item
        return NONE


def _catch_up(gid: str, path: Path) -> None:
    """Saves the kept record of an item moved on to its file, when it has one that is behind (under `_KEEP_LOCK`)."""
    rec = _record(gid, path)
    if rec is None:
        return
    version = _version(path)
    cur = _statefile.read_object(path) if version != rec["version"] else None
    if cur is not None:
        _save(gid, path, version, _step(rec, cur, version[0] / 1e9, time.time()), cur)


def note(path: Path, item: dict[str, Any], new: bool) -> None:
    """An item was written: its kept times move on with it, and an item made now gets its first ones. An older item with none waits for the fill."""
    store = Path(_cstore.STORE)
    if path.parent.parent != store:
        return
    gid = path.parent.name + path.stem
    with _KEEP_LOCK:
        if _record(gid, path) is not None:
            _catch_up(gid, path)
        elif new and any((d / ".git").exists() for d in (store, *store.parents)):      # outside git nothing is told, as `of`
            version = _version(path)
            _save(gid, path, version, _compute([(version[0] / 1e9, item)], time.time()), item)


def fill(store: Path | None = None) -> int:
    """One pass: catches up the records that are behind and makes the missing ones, one item after another, from one walk of the store's log → how many were made."""
    store = Path(store if store is not None else _cstore.STORE)
    missing: list[tuple[str, Path]] = []
    for path in sorted(store.glob("?/*.json")):
        if not path.stem.isdigit():
            continue
        gid = path.parent.name + path.stem
        try:
            if _record(gid, path) is None:
                if _UNFILLABLE.get(str(path)) != _version(path):
                    missing.append((gid, path))
            else:
                with _KEEP_LOCK:
                    _catch_up(gid, path)
        except Exception as e:  # noqa: BLE001 — one item never stops the pass
            print(f"item times: {gid}: {type(e).__name__}: {e}", file=sys.stderr, flush=True)
    if not missing:
        return 0
    log, why = _lap.store_log(store)
    if why:
        if why != _lap.LOG_BUSY:
            print(f"item times: not filled: {why}", file=sys.stderr, flush=True)
        return 0
    made = 0
    for gid, path in missing:
        try:
            version = _version(path)      # before the reads: a write meanwhile is caught up from here
            versions, why = _lap.git_versions(store, _rel(gid), log)
            cur = _statefile.read_object(path)
            if why or cur is None:
                _UNFILLABLE[str(path)] = version
                continue
            if not versions or versions[-1][1] != cur:
                versions.append((version[0] / 1e9, cur))
            times = _compute(versions, time.time())
            with _KEEP_LOCK:
                if _record(gid, path) is None:
                    _save(gid, path, version, times, cur)
                    made += 1
        except Exception as e:  # noqa: BLE001
            _UNFILLABLE[str(path)] = _version(path) if path.exists() else []
            print(f"item times: {gid}: {type(e).__name__}: {e}", file=sys.stderr, flush=True)
        time.sleep(0.01)      # requests get the interpreter between two items
    return made


def keep_filling(also: Callable[[], Any] | None = None) -> None:
    """The server's thread: a pass at once, then every FILL_EVERY_S, each followed by `also` (what else the server fills behind the requests)."""
    while True:
        try:
            fill()
            if also:
                also()
        except Exception as e:  # noqa: BLE001
            print(f"item times: pass failed: {type(e).__name__}: {e}", file=sys.stderr, flush=True)
        time.sleep(FILL_EVERY_S)


_cstore.AFTER_WRITE.append(note)
