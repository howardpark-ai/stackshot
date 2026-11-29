"""store.py: the reads of one item by id: the file of one item (`_path`, a moved item's old id read as its id now), an item as `_load` reads it (an old stored form read as the current one), every item read so
(`_items`, test items left out), and the text of a write with a bare store id (g7) written as the item's shown id (board#N).

The store's path (`STORE`), the list of its item files, the next item id and the write of an item file are core/store.py's (the owner of `STORE`; a suite that points the server at a copy of the
store sets it there). The reads of one item are here, in the service layer, because they resolve a moved item's old id through github/ghsync and read the item through model/ (the project it
is read through, the stored forms of needs and hold), both layers above core/, which imports neither. The one writer of an item is `save` in service/writes.py, which reads the file through `_path`.
server.py imports `_load`, `_path`, `_shown_ids`, `_legacy_hold` and `_legacy_needs` for its own use."""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path
from typing import Any, Iterator

from fastmcp.exceptions import ToolError

from stackshot.core import store as _cstore
from stackshot.github import ghsync as _gh
from stackshot.model import item_project as _ip
from stackshot.model.ids import _CODE_FENCE, _CODE_SPAN, _without_mq_groups
from stackshot.model.needs import _canon_needs, _needs_list, _needs_of, _needs_store


def _path(gid: str) -> Path:
    p = _cstore.STORE / gid[0] / f"{gid[1:]}.json"
    if not p.exists():                       # an old id kept in a field (after, superseded_by) after its item moved
        alt = _gh.resolve(gid)
        if alt != gid:
            return _cstore.STORE / alt[0] / f"{alt[1:]}.json"
    return p


def _load(gid: str) -> dict[str, Any]:
    p = _path(gid)
    if not p.exists():
        raise ToolError(f"no item {gid}")
    with open(p, encoding="utf-8") as f:
        return _read_through(json.load(f))


def _read_through(it: dict[str, Any]) -> dict[str, Any]:
    """The item as `_load` reads it, in place: an old stored form read as the current one."""
    _legacy_hold(it)                         # a file the start-time migration has not rewritten yet reads as it will be
    _legacy_needs(it)
    _ip.read_through(it)                     # metadata.project is the page the item's project id points at now (a moved or renamed page keeps its items)
    return it


def _items(*, include_test: bool = False) -> Iterator[tuple[str, Path, dict[str, Any]]]:
    """Every item of the store as `_load` reads it, as (gid, path, item): core/store.py `items`, the reader of what a person or a session's brief is shown, so a test item is
    left out unless include_test=True."""
    for gid, p, it in _cstore.items(include_test=include_test):
        yield gid, p, _read_through(it)


# The minute passes read every item file to find the few that are open (96% of a store is closed). A file read as not open is remembered by what the file system says about it
# (modification time in ns, size, inode), so the next pass skips it with a `stat` and no parse: a write replaces the file (new inode, new time) and the entry no longer matches.
# A file written in the last _RACY_NS is never remembered: a second write in the same clock tick of the same size would look the same (git's "racy" case).
_CLOSED: dict[str, tuple[int, int, int]] = {}
_CLOSED_MAX = 50_000
_RACY_NS = 200_000_000


def _remembered_closed(p: Path, st: os.stat_result) -> bool:
    """Has a read found the item file `p` closed, and is it as it was then (`st` is its `stat` now)?"""
    return _CLOSED.get(str(p)) == (st.st_mtime_ns, st.st_size, st.st_ino)


def _remember_closed(p: Path, st: os.stat_result) -> None:
    """`st` is the `stat` of `p` taken before a read that found it closed: remember it, unless the file is only just written (see _RACY_NS)."""
    if time.time_ns() - st.st_mtime_ns > _RACY_NS:
        if len(_CLOSED) >= _CLOSED_MAX:
            _CLOSED.clear()
        _CLOSED[str(p)] = (st.st_mtime_ns, st.st_size, st.st_ino)


def _load_open(gid: str) -> dict[str, Any] | None:
    """`_load(gid)` when the item is open (a held one is open), None for any other status: the form of `it = _load(gid)` followed by `if it.get("status") != "open": continue`, which every
    scan of the store makes. An item that cannot be read raises as `_load` does. A closed item whose file has not changed since a read that found it closed is answered None from its `stat` alone."""
    p = _path(gid)
    try:
        st = os.stat(p)
    except OSError:
        return _load(gid)                    # absent or unreadable: `_load` says so, in its own words
    if _remembered_closed(p, st):
        return None
    it = _load(gid)
    if it.get("status") == "open":
        return it
    _remember_closed(p, st)
    return None


def _legacy_needs(item: dict[str, Any]) -> bool:
    """An item stored before an earlier change (needs a word, the linked agent in metadata.agent) → in memory, needs a list with the agent
    in it, the agent key gone. → True when it was one. The migration and _load's tolerance only."""
    meta = item.get("metadata")
    if not isinstance(meta, dict):
        return False
    changed = False
    if isinstance(meta.get("needs"), str):
        _needs_store(meta, _needs_list(meta["needs"])); changed = True
    elif meta.get("needs") is not None and not isinstance(meta.get("needs"), list):
        meta.pop("needs", None); changed = True
    ag = str(meta.pop("agent", "") or "").strip()
    if ag:
        if item.get("status") == "open":          # a closed item's agent is a record, and a close carries no needs
            _needs_store(meta, _canon_needs(_needs_of(meta) + [ag]))
        changed = True
    return changed


def _legacy_hold(item: dict[str, Any]) -> bool:
    """An item stored before on hold became a property (status "on_hold", since retired) → in
    memory, status open + metadata.hold, its wake kept. → True when it was one. The migration and _load's tolerance only."""
    if item.get("status") != "on_hold":
        return False
    item["status"] = "open"
    item["metadata"] = {**(item.get("metadata") or {}), "hold": True}
    return True


# The store keys an issue-numbered item as g<n>, but a person
# reads it as board#N, and once a session has seen g<n> nothing kept it out of what it wrote. So every write that takes text in
# (create, update and complete: subject, description, next, ask, the options' label and line, the close's reason and a work
# line's text; the message tool's text) passes through _shown_ids, which writes a bare g<n> that names an item as it is shown.
# Bare means a whole word: not glued to a word, and not after # / \ - . : @ (board#g7, x/g7, x-g7, a path or a handle);
# not before a word character, - / \ or a dot-word (g7abc, g7-x, g7/, g7.json). Never inside code (a fenced block, an inline
# span), a markdown link (its [text] and its (url)) or a URL. An id that names no item stays as written; the other stored forms
# (s<n>, l<n>) are left as they are. The text a write stores and the reply that echoes it then show board#N; a gbrain page's
# timeline is not stackshot's to rewrite.
_SHOWN_SKIP = re.compile(r"!?\[[^\]\n]*\]\([^)\n]*\)|!?\[[^\]\n]*\]\[[^\]\n]*\]|<?https?://[^\s)>\]]+>?")


def _shown_ids(text: str) -> str:
    """Text a write takes in → the same, each bare store id of an issue-numbered item (g7) that names an item written as it is
    shown; code, links, URLs, unknown ids and every other form untouched (above)."""
    text = str(text or "")
    L = _gh.letter()
    if not text or L not in text:
        return text
    blank = lambda m: re.sub(r"[^\n]", "\0", m.group(0))
    masked = _without_mq_groups(_SHOWN_SKIP.sub(blank, _CODE_SPAN.sub(blank, _CODE_FENCE.sub(blank, text))))
    rx = re.compile(r"(?<![\w#/\\\-.:@])" + re.escape(L) + r"[1-9]\d*(?![\w\-/\\]|\.\w)")
    out, at = [], 0
    for m in rx.finditer(masked):
        gid = _gh.resolve(m.group(0))
        try:
            ok = _path(gid).exists()
        except Exception:  # noqa: BLE001
            ok = False
        label = _gh.shown(gid) if ok else ""
        if label and label != m.group(0):
            out += [text[at:m.start()], label]; at = m.end()
    return "".join(out) + text[at:] if out else text
