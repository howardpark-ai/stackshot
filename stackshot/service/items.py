"""items.py: the open items of the board, in the form service/store.py `_load` gives one item, read through the store's cached reader (core/store.py `read_items`): a closed item is not unpacked, and a file that
was not written is not opened again. For reads that answer a question only. What writes an item reads that one file with `_load`, under the item lock."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from stackshot.core import store as _store
from stackshot.model import item_project as _ip
from stackshot.service.store import _legacy_hold, _legacy_needs


def open_items() -> list[tuple[str, Path, dict[str, Any]]]:
    """(gid, path, item) of every open item (a held one is open), test items left out, in the store's order (`_item_files`). Each call gives new objects, the caller's own."""
    out = []
    for gid, it in _store.read_items(open_only=True, must_list=True).items():
        _legacy_hold(it)                         # a file the start-time migration has not rewritten yet reads as it will be
        _legacy_needs(it)
        _ip.read_through(it)                     # metadata.project is the page the item's project id points at now
        if it.get("status") == "open":
            out.append((gid, _store.STORE / gid[0] / f"{gid[1:]}.json", it))
    out.sort(key=lambda t: (t[0][0], int(t[0][1:])))
    return out
