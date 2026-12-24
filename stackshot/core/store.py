"""store.py: the one store at the bottom layer: where it is (`STORE`, [paths] store), every item file in it, the next item id, and the write of one item file.

What reads an item (`_path`, `_load`) is service/store.py's: it resolves a moved item's old id through github/ghsync and reads the item through model/, both layers above this one, and an import
upward is what tests/layers_scenario.py refuses. `save`, the one writer, is service/writes.py's, with the item lock; the write of the file it ends with is `_write_item` here.
A suite that points the server at a copy of the store sets `STORE` on this module (`core_store.STORE = ...`), the one place it is read from: the readers in service/store.py and the server's own
reads (`_store.STORE`) see the same value. `NEXT_ID` is read where this module was imported, as it was when it lived in server.py."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

from stackshot.core import config as _cfg
from stackshot.core import readonly as _ro

STORE = _cfg.path("paths", "store")
LETTER = str(_cfg.get("ids", "letter") or "s")
NEXT_ID = STORE / "next-id"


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


def _item_files(test: bool = False) -> list[tuple[str, Path]]:
    """Every item file in the store as (gid, path), across all letter dirs. A test item's file is left out (`test` True: kept, for the passes that move an item along and the id counter), so a list built from this one never shows it."""
    out = []
    for d in sorted(STORE.iterdir()):
        if not (d.is_dir() and len(d.name) == 1 and d.name.isalpha()):
            continue
        for p in d.glob("*.json"):
            if p.name.startswith(".") or not p.stem.isdigit():
                continue
            if not test and file_is_test(p):
                continue
            out.append((f"{d.name}{p.stem}", p))
    return sorted(out, key=lambda t: (t[0][0], int(t[0][1:])))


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


def wrote() -> None:
    """An item file was written by this process (called after the file is in place)."""
    global _writes
    _writes += 1


def writes() -> int:
    return _writes


def _write_item(p: Path, item: dict[str, Any]) -> None:
    """Write one item's file whole: a temp file beside it, then a rename over it, so a reader never sees half of it."""
    tmp = p.with_name(f".{p.name}.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(item, f, ensure_ascii=False, indent=1)
    os.replace(tmp, p)
    wrote()
