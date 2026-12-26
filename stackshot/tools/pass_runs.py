"""The run folder of a data pass run from tools/ (tools/members_migrate.py): its lock, the pruning of old pass folders, the undo file's reading and the entries a run that died left without a result."""
from __future__ import annotations

import contextlib
import datetime as dt
import fcntl
import json
import os
import re
import shutil
import time
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from stackshot.tools import migrate_model as MM  # noqa: E402  — say
from stackshot.tools import stamp_phase as SP  # noqa: E402  — write_atomic

say = MM.say
EXIT_LEFT_OVER = 3          # the pass was applied and some items were left as they are (refused, listed or already due): not a failure, but a person has items to look at
KST = ZoneInfo("Asia/Seoul")      # the zone the stamps of a run are written in (the owner's); a machine field stays ISO
PASS_DIR_RX = re.compile(r"\d{8}-\d{6}-[0-9a-f]{6}")      # a pass folder's name (stamp_phase.new_pass_id)
PRUNE_DAYS = 60            # a pass folder older than this is removed …
PRUNE_KEEP = 5             # … unless it is one of the newest this many
ITEM_RX = re.compile(r"[a-z]\d{1,9}")      # an item's file id as an undo entry names it (g12): the letter folder and the number of its file in the store


def show(d: dict[str, Any]) -> str:
    return json.dumps(d, ensure_ascii=False, sort_keys=True)


def human_date(iso: Any) -> str:
    """A stored date (YYYY-MM-DD, or YYYY-MM-DDTHH:MM) in the rulebook's form for a date a person reads: "Tue Nov 24th", with the time of day after it when the date has one ("Tue Nov 24th 14:30").
    Anything that is not a date is returned as it is. Machine fields (the JSON rows, the signature, the stored keys) keep the ISO form."""
    s = str(iso or "").strip()
    try:
        t = dt.datetime.fromisoformat(s)
    except ValueError:
        return s
    d = t.day
    suffix = "th" if 11 <= d % 100 <= 13 else {1: "st", 2: "nd", 3: "rd"}.get(d % 10, "th")
    return f"{t:%a %b} {d}{suffix}" + (f" {t:%H:%M}" if "T" in s or " " in s else "")


def kst_stamp() -> str:
    """The time now for a stamp in a pass or undo file: "Thu Nov 12th 15:30 KST" (Asia/Seoul, the zone named)."""
    n = dt.datetime.now(KST)
    return f"{human_date(n.strftime('%Y-%m-%dT%H:%M'))} KST"


class RunLocked(Exception):
    """Another --apply or --undo holds the run directory."""


@contextlib.contextmanager
def run_lock(run_dir: Path):
    """An exclusive flock in the run directory (its `.lock` file; the directory itself is left to systemd-tmpfiles' and the test scratch's own shared lock) for the length of one --apply or --undo (two at once would both
    read the same plan and write the same items twice). A second one waits for nothing: RunLocked."""
    run_dir.mkdir(parents=True, exist_ok=True)
    fd = os.open(run_dir / ".lock", os.O_RDWR | os.O_CREAT, 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RunLocked(str(run_dir)) from None
        yield
    finally:
        os.close(fd)


def prune_runs(run_dir: Path, store: Path, now: float | None = None, days: int = PRUNE_DAYS, keep: int = PRUNE_KEEP) -> list[str]:
    """Remove the pass folders of the run directory (<run-dir>/<pass id>/: the backup and the undo file) that are older than `days` days, keeping the newest `keep` whatever their age. → the names removed.
    Only a real folder (never a link) that sits directly in `run_dir` and is named like a pass id is a candidate; one that is, or holds, or lies inside the live store is never touched; so is nothing else in the
    run directory. The age is the pass id's own time. A folder whose undo file is unfinished (`unfinished`: an entry with no recorded result, not undone) is kept whatever its age: it is the only record of
    what that pass wrote."""
    now = time.time() if now is None else now
    out: list[str] = []
    try:
        names = sorted(d.name for d in run_dir.iterdir() if PASS_DIR_RX.fullmatch(d.name) and d.is_dir() and not d.is_symlink())
    except OSError:
        return out
    live = store.resolve()
    open_passes: set[str] | None = None      # the folders with an unfinished undo file, read once and only when a folder is old enough to be removed
    for name in names[:-keep] if keep > 0 else names:
        try:
            at = time.mktime(time.strptime(name[:15], "%Y%m%d-%H%M%S"))
        except (ValueError, OverflowError):
            continue
        d = run_dir / name
        r = d.resolve()
        if now - at < days * 86400 or r == live or live in r.parents or r in live.parents:
            continue
        if open_passes is None:
            open_passes = {f.parent.name for f in unfinished(run_dir)}
        if name in open_passes:
            continue
        shutil.rmtree(d, ignore_errors=True)
        out.append(name)
    return out


def _holds_before(rec: dict[str, Any], e: dict[str, Any]) -> bool:
    """Does the entry's item, as its file stands now, still hold the wait keys the entry planned as `before` (and not `after`), and is it open? A False for anything else, an item that cannot be read included:
    only a clear answer resolves an entry."""
    # Resolving an unrecorded entry to `same` assumes the server is no longer finishing that batch: an apply started within seconds of a crashed or timed-out batch could mark an entry `same`
    # while the batch still writes it, and a later undo would then skip it.
    try:
        item, before, after = e.get("item"), e.get("before"), e.get("after")
        if not (isinstance(item, str) and ITEM_RX.fullmatch(item) and isinstance(before, dict) and before and isinstance(after, dict)):
            return False
        from stackshot.core import config as _cfg  # noqa: PLC0415
        store = Path(rec["store"]) if isinstance(rec.get("store"), str) and rec["store"] else _cfg.path("paths", "store")
        raw = json.loads((store / item[0] / f"{item[1:]}.json").read_text(encoding="utf-8"))
        if not isinstance(raw, dict) or raw.get("status") != "open":
            return False
        meta = raw.get("metadata") or {}
        now = {k: meta.get(k) for k in before}
        return now == before and now != after
    except Exception:  # noqa: BLE001  — an item that does not read stays unresolved
        return False


def resolve_unrecorded(rec: dict[str, Any], quiet: bool = False) -> int:
    """An entry whose result is still None is one the run died on, between the server writing its batch and the script recording the answer. The server keeps every batch's real results in its pass record
    (<state>/migration/<pass id>.json): for such an entry the record's action and keys are taken in place of the planned ones, in memory. An entry the record does not name (the run died before the server's
    write, or no record is here) keeps its planned values, which the undo checks against the item as it stands: the item holds `before` (nothing to put back) or `after` (put back). One narrow rule closes
    such an entry without an undo: when the item is open and its keys still equal the entry's planned `before` and not its `after`, the server wrote nothing for it and the entry is `same`; an item that holds
    `after`, or anything else, stays unresolved. → how many were resolved."""
    pend = [e for e in rec["items"] if e.get("result") is None]
    if not pend:
        return 0
    by_shown: dict[Any, Any] = {}
    try:
        from stackshot.core import config as _cfg
        srv = json.loads(_cfg.state("migration", f"{rec.get('pass_id')}.json").read_text(encoding="utf-8"))
        by_shown = {r.get("item"): r for r in srv.get("items") or [] if isinstance(r, dict)}
    except Exception as e:  # noqa: BLE001  — no record, or one that does not read: the planned values stand
        if not quiet:
            say(f"{len(pend)} entries have no recorded result and the server's pass record could not be read ({e.__class__.__name__}): their planned values are used")
    n = untouched = 0
    for e in pend:
        r = by_shown.get(e.get("shown"))
        if r and r.get("action") in ("set", "same", "moved", "refused"):
            e["result"] = r["action"]
            if r["action"] in ("set", "same"):
                e["before"], e["after"], e["history"], e["dropped"] = r["before"], r["after"], r.get("history", e.get("history", "")), r.get("dropped", e.get("dropped", []))
            n += 1
        elif _holds_before(rec, e):
            e["result"] = "same"
            n += 1
            untouched += 1
    if not quiet:
        say(f"{len(pend)} entries had no recorded result: {n - untouched} taken from the server's pass record, {untouched} found still holding their old keys (nothing was written for them), {len(pend) - n} keep their planned values")
    return n


def read_undo(path: Path) -> dict[str, Any]:
    """The undo file at `path`, checked: an object whose `items` is a list of objects that each carry what an undo sends (`item` as text, `before` and `after` as objects). Raises OSError, ValueError or
    RecursionError (a file nested too deep to parse) for anything else, so the callers refuse it in one line before they do anything."""
    rec = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(rec, dict) or not isinstance(rec.get("items"), list):
        raise ValueError("it holds no list of items")
    for i, e in enumerate(rec["items"], 1):
        if not isinstance(e, dict):
            raise ValueError(f"entry {i} is not an object")
        if not isinstance(e.get("item"), str) or not e["item"].strip() or not isinstance(e.get("before"), dict) or not isinstance(e.get("after"), dict):
            raise ValueError(f"entry {i} lacks an item and its before and after keys")
    return rec


def unfinished(run_dir: Path) -> list[Path]:
    """The undo files of earlier passes in the run directory that have an entry with no recorded result (a run that died) and have not been undone. An entry the server's pass record names is resolved
    here and the real result written into the file (so a pass that died after writing, or one a later run completed, stops being listed); the files left are those with entries the record does not name."""
    out: list[Path] = []
    for f in sorted(run_dir.glob("*/undo.json")) if run_dir.is_dir() else []:
        try:
            rec = read_undo(f)
            if rec.get("undone") or not any(e.get("result") is None for e in rec.get("items", [])):
                continue
            if resolve_unrecorded(rec, quiet=True):
                SP.write_atomic(f, rec)
            if any(e.get("result") is None for e in rec.get("items", [])):
                out.append(f)
        except (OSError, ValueError, RecursionError):
            continue
    return out
