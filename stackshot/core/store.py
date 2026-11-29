"""store.py: the one store at the bottom layer: where it is (`STORE`, [paths] store), every item file in it, the next item id, and the write of one item file.

What reads an item (`_path`, `_load`) is service/store.py's: it resolves a moved item's old id through github/ghsync and reads the item through model/, both layers above this one, and an import
upward is what tests/layers_scenario.py refuses. `save`, the one writer, is service/writes.py's, with the item lock; the write of the file it ends with is `_write_item` here.
A suite that points the server at a copy of the store sets `STORE` on this module (`core_store.STORE = ...`), the one place it is read from: the readers in service/store.py and the server's own
reads (`_store.STORE`) see the same value. `NEXT_ID` is read where this module was imported, as it was when it lived in server.py.
`items()` is the reader of every list, count and brief line a person or a session sees: it leaves test items out (`is_test`), so a new reader built on it is safe."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Iterator

from stackshot.core import config as _cfg
from stackshot.core import readonly as _ro

STORE = _cfg.path("paths", "store")
LETTER = str(_cfg.get("ids", "letter") or "s")
NEXT_ID = STORE / "next-id"


TEST_KEY = "test"      # metadata.test: a test item (model/test_item.py), set at create for the item's whole life


def is_test(item: dict[str, Any] | None) -> bool:
    """Is the item (a stored item, or a board row, whose `metadata` is the item's) a test item?"""
    meta = (item or {}).get("metadata")
    return isinstance(meta, dict) and meta.get(TEST_KEY) is True


def items(store: Path | None = None, *, include_test: bool = False, mentions: str = "") -> Iterator[tuple[str, Path, dict[str, Any]]]:
    """The items of the store as (gid, path, the item as stored), in `_item_files` order: the reader for whatever a person or a session's brief
    is shown (a list, a count, a sheet, a brief line). A test item is left out unless include_test=True. `mentions`: only the files whose text
    holds it are parsed (a key the reader needs, read as text first). A file that cannot be read or holds no object is skipped, and a store that
    is not there has no items. `_item_files` lists every file, test items included: tests/test_item_readers_scenario.py names each function that
    may call it, and why."""
    try:
        files = _item_files(store)
    except OSError:
        return
    for gid, p in files:
        try:
            text = p.read_text(encoding="utf-8")
            if mentions and mentions not in text:
                continue
            it = json.loads(text)
        except (OSError, ValueError):
            continue
        if isinstance(it, dict) and (include_test or not is_test(it)):
            yield gid, p, it


def _item_files(store: Path | None = None) -> list[tuple[str, Path]]:
    """Every item file in the store (`STORE`, or `store`) as (gid, path), across all letter dirs, test items included."""
    out = []
    for d in sorted((STORE if store is None else store).iterdir()):
        if not (d.is_dir() and len(d.name) == 1 and d.name.isalpha()):
            continue
        for p in d.glob("*.json"):
            if p.name.startswith(".") or not p.stem.isdigit():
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
            cur = max([int(g[1:]) for g, _ in _item_files()] or [0])
        nxt = cur + 1
        f.seek(0); f.truncate(); f.write(str(nxt)); f.flush()
        fcntl.flock(f, fcntl.LOCK_UN)
    return f"{LETTER}{nxt}"


def _write_item(p: Path, item: dict[str, Any]) -> None:
    """Write one item's file whole: a temp file beside it, then a rename over it, so a reader never sees half of it."""
    tmp = p.with_name(f".{p.name}.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(item, f, ensure_ascii=False, indent=1)
    os.replace(tmp, p)
