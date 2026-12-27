"""items.py: reads of the board's items through the store's cached reader (core/store.py `read_items`): a file that was not written is not opened again. `open_items` gives the open ones in the form service/store.py
`_load` gives one item; `item_rows` and `readable_rows` give each as its file holds it, the first failing where a file cannot be read and the second leaving that file out. For reads that answer a question only. What writes an item reads that one file with `_load`, under the item lock."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from stackshot.core import store as _store
from stackshot.model import item_project as _ip
from stackshot.service.store import _legacy_hold, _legacy_needs
from stackshot.model.item import is_open


def item_rows(open_only: bool = False) -> list[tuple[str, Path, Any]]:
    """(gid, path, value) of every item file, test items left out, in the store's order (`_item_files`), each value as the file holds it (no old form read as the current one). `open_only`: the items that store
    status "completed" are not unpacked. A file that cannot be read or parsed raises, and a store that cannot be listed raises OSError: for a reader that must not answer with part of the board."""
    bad: list[Path] = []
    held: dict[str, Any] = _store.read_items(open_only=open_only, must_list=True, skipped=bad)
    for p in bad:                                # left out by the shared reader: read here, so it fails in its own words (a file that holds no object is passed on as it is)
        with open(p, encoding="utf-8") as f:
            held[p.parent.name + p.stem] = json.load(f)
    return [(gid, _store.STORE / gid[0] / f"{gid[1:]}.json", held[gid]) for gid in sorted(held, key=lambda g: (g[0], int(g[1:])))]


def readable_rows(open_only: bool = False) -> list[tuple[str, Path, dict[str, Any]]]:
    """(gid, path, item) of every item file that reads as an object, test items left out, in the store's order (`_item_files`), each item as the file holds it. `open_only`: the items that store status "completed"
    are not unpacked. A file that cannot be read or parsed, or holds no object, is left out; a store that cannot be listed raises OSError. Each call gives new objects, the caller's own."""
    held = _store.read_items(open_only=open_only, must_list=True)
    return [(gid, _store.STORE / gid[0] / f"{gid[1:]}.json", held[gid]) for gid in sorted(held, key=lambda g: (g[0], int(g[1:])))]


def open_items() -> list[tuple[str, Path, dict[str, Any]]]:
    """(gid, path, item) of every open item (a held one is open), test items left out, in the store's order (`_item_files`). Each call gives new objects, the caller's own."""
    out = []
    for gid, path, it in readable_rows(open_only=True):
        _legacy_hold(it)                         # a file the start-time migration has not rewritten yet reads as it will be
        _legacy_needs(it)
        _ip.read_through(it)                     # metadata.project is the page the item's project id points at now
        if is_open(it):
            out.append((gid, path, it))
    return out
