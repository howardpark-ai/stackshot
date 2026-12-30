"""store.py: the one store at the bottom layer: where it is (`STORE`, [paths] store), every item file in it, the next item id, and the write of one item file.

`read_items` is the one reader of the whole board: it parses an item file again only when it was written. What reads one item (`_path`, `_load`) is service/store.py's: it resolves a moved item's old id through github/ghsync and reads the item through model/, both layers above this one, and an import
upward is what tests/layers_scenario.py refuses. `save`, the one writer, is service/writes.py's, with the item lock; the write of the file it ends with is `_write_item` here.
A suite that points the server at a copy of the store sets `STORE` on this module (`core_store.STORE = ...`), the one place it is read from: the readers in service/store.py and the server's own
reads (`_store.STORE`) see the same value. `NEXT_ID` is read where this module was imported, as it was when it lived in server.py."""
from __future__ import annotations

import collections
import json
import os
import re
import sys
import threading
from pathlib import Path
from typing import Any, Callable

from stackshot.core import config as _cfg
from stackshot.core import filecache as _filecache
from stackshot.core import readonly as _ro

STORE = _cfg.path("paths", "store")
LETTER = str(_cfg.get("ids", "letter") or "s")
NEXT_ID = STORE / "next-id"


_ITEM_REF = re.compile(r"[a-z]\d+")      # <letter folder><file name>: what `read_items` takes for an item
TEST_KEY = "test"          # metadata.test: an item a proof or a live check made; set at create, never by an update
_TEST_MARK = re.compile(rb'"test"\s*:\s*true')      # a file with no such bytes is no test item, and is not parsed
_TEST_SEEN: dict[str, tuple[int, int, bool]] = {}      # path -> (mtime_ns, size, is a test item): a file is parsed once per version


def is_test(item: Any) -> bool:
    """Is this item (as loaded) a test item: one a proof or a live check made, which no list a person reads shows?"""
    meta = item.get("metadata") if isinstance(item, dict) else None
    return isinstance(meta, dict) and meta.get(TEST_KEY) is True


def file_is_test(p: Path) -> bool:
    """Is the item file `p` a test item? Read through a per-file cache keyed by its stat, so a pass over the store parses only the files that name the mark."""
    try:
        st = p.stat()
    except OSError:
        return False
    hit = _TEST_SEEN.get(str(p))
    if hit and hit[0] == st.st_mtime_ns and hit[1] == st.st_size:
        return hit[2]
    try:
        raw = p.read_bytes()
        found = _TEST_MARK.search(raw) is not None and is_test(json.loads(raw))
    except (OSError, ValueError):
        found = False
    _TEST_SEEN[str(p)] = (st.st_mtime_ns, st.st_size, found)
    return found


def _letter_dirs(root: Path) -> "list[Path]":
    """The one-letter folders of the store, sorted. A store that cannot be listed (missing, unreadable, not a folder) raises OSError: it is no empty board."""
    return sorted(d for d in root.iterdir() if d.is_dir() and len(d.name) == 1 and d.name.isalpha())


def _item_files(test: bool = False) -> list[tuple[str, Path]]:
    """Every item file in the store as (gid, path), across all letter dirs. A test item's file is left out (`test` True: kept, for the passes that move an item along and the id counter), so a list built from this one never shows it."""
    out = []
    for d in _letter_dirs(STORE):
        for p in d.glob("*.json"):
            if p.name.startswith(".") or not p.stem.isdigit():
                continue
            if not test and file_is_test(p):
                continue
            out.append((f"{d.name}{p.stem}", p))
    return sorted(out, key=lambda t: (t[0][0], int(t[0][1:])))


def read_items(store: "Path | None" = None, *, test: bool = False, open_only: bool = False, skipped: "list[Path] | None" = None, cached: bool = True, must_list: bool = False) -> "dict[str, dict[str, Any]]":
    """The items of the store (`STORE`, or the folder `store`) by id, each as its file holds it, in the order of the sorted paths: the reader every read of the whole board takes. A file that was not written since
    this process last read it is not opened again (core/filecache.py `read_json_dir`); each call gives new objects, the caller's own to change. `test`: the test items too. `open_only`: the files that store
    status "completed" are left out without being unpacked (the caller still judges the status of the rest: an item of a retired status is open). A file that cannot be read or parsed, or holds no JSON object,
    is left out; with `skipped` given its path is appended there. A kept file is used only while its `stat` (mtime, ctime, size, inode) is as it was, so a write by any process is read at the next call. `cached` False reads every file and neither uses nor keeps what was read. A store that cannot be listed reads as empty, as the reports' walk always did; `must_list`: it raises OSError."""
    out: "dict[str, dict[str, Any]]" = {}
    bad: list[Path] = []
    root = STORE if store is None else Path(store)
    for folder in _letter_dirs(root) if must_list else sorted(root.glob("[a-z]")):
        failed: list[str] = []
        for name, item in _filecache.read_json_dir(folder, "completed" if open_only else "", failed, cached):
            p = Path(name)
            gid = folder.name + p.stem
            if not _ITEM_REF.fullmatch(gid):
                continue
            if not isinstance(item, dict):
                bad.append(p)
            elif test or not is_test(item):
                out[gid] = item
        bad.extend(p for p in map(Path, failed) if _ITEM_REF.fullmatch(folder.name + p.stem))
    if skipped is not None:
        skipped.extend(sorted(bad))
    return out


def load_dir(d: "str | os.PathLike[str]", test: bool = False, skip_status: str = "") -> "dict[str, dict[str, Any]]":
    """Every item file of one letter folder by the id it holds, each with `_path`, through the cached reader; a file that fails or holds no item is left out. A test item (metadata.test) is left out unless `test` is True, so no
    board list, count or page of the board reads it. `skip_status`: items of that status are left out too."""
    out = {}
    for p, t in _filecache.read_json_dir(d, skip_status):     # parsed once per written file; each call gets its own dicts, which the renderers write into
        if not isinstance(t, dict) or "id" not in t:
            continue
        if not test and is_test(t):
            continue
        t["_path"] = p
        out[str(t.get("id"))] = t
    return out


def _next_id() -> str:
    """Allocate the next global id. The file is the single counter; seeded from the highest id in the store."""
    import fcntl
    _ro.guard("id allocation")                # next-id is part of the store
    NEXT_ID.parent.mkdir(parents=True, exist_ok=True)
    with open(NEXT_ID, "a+", encoding="utf-8") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        f.seek(0)
        raw = f.read().strip()
        cur = int(raw) if raw.isdigit() else 0
        if cur == 0:
            cur = max([int(g[1:]) for g, _ in _item_files(test=True)] or [0])
        nxt = cur + 1
        f.seek(0); f.truncate(); f.write(str(nxt)); f.flush()
        fcntl.flock(f, fcntl.LOCK_UN)
    return f"{LETTER}{nxt}"


_writes = 0      # moved by wrote(): a reader that keeps what it drew from the item files compares writes()
_WRITTEN_MAX = 1024
_written: "collections.deque[tuple[int, Path | None]]" = collections.deque(maxlen=_WRITTEN_MAX)      # (writes() as of the write, the item file) of the newest writes
_written_lock = threading.Lock()      # guards the two above, for a few instructions: nothing is read or written under it


def wrote(p: "Path | None" = None) -> None:
    """The item file `p` was written or removed by this process (called after the change is in place). Without `p`, which file changed cannot be told."""
    global _writes
    with _written_lock:
        _writes += 1
        _written.append((_writes, p))


def writes() -> int:
    return _writes


def written_since(n: int) -> "list[Path] | None":
    """The item files this process wrote or removed after `writes()` read `n`, each once, for a reader that keeps what it drew; None when that cannot be told (a write that named no file, or more writes than are kept).
    A write by another process is not in it."""
    with _written_lock:
        if _writes == n:
            return []
        rows = list(_written)
    if not rows or rows[0][0] > n + 1:
        return None
    since = [p for at, p in rows if at > n]
    paths = [p for p in since if p is not None]
    return list(dict.fromkeys(paths)) if len(paths) == len(since) else None


AFTER_WRITE: "list[Callable[[Path, dict[str, Any], bool], None]]" = []      # (file, item, was there none) of each item written here: a service registers, so core imports none


def _write_item(p: Path, item: dict[str, Any]) -> None:
    """Write one item's file whole: a temp file beside it, then a rename over it, so a reader never sees half of it."""
    tmp = p.with_name(f".{p.name}.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(item, f, ensure_ascii=False, indent=1)
    new = not p.exists()
    os.replace(tmp, p)
    wrote(p)
    for after in AFTER_WRITE:
        try:
            after(p, item, new)
        except Exception as e:  # noqa: BLE001  — what is kept beside an item never fails its write
            print(f"after a write of {p.name}: {type(e).__name__}: {e}", file=sys.stderr, flush=True)
