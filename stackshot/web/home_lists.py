"""home_lists.py (web): this board's three home lists as data, for the all-boards view at the address root (web/all_boards.py, routes/door_home.py).

`read(viewer)` is the classification the home page draws from (`ui/render.py` `Board.home_pairs`, drawn for `viewer` the way a member's own home is): Your move, On agent and Waiting, each as its
count and its first rows. The counts are the lists' own lengths, never the length of the cut rows, so a reader adds counts and never recounts. A row is {id, path, subject, since}: the id as a
person reads it, the item's page path on its board (`/items/<id>`, without any board address: the reader puts the board's own address in front), the subject and when its state began (epoch
seconds, 0 for none). The answer is kept for CACHE_SECONDS per viewer, so a burst of page loads draws the board once. Read only: nothing is written."""
from __future__ import annotations

import threading
import time
from typing import Any

from stackshot.github import ghsync as _gh

ROWS_MAX = 200               # rows kept of one list; its count is the whole list's
CACHE_SECONDS = 5.0
CACHE_MAX = 64
LISTS = ("your-move", "agents", "waiting")      # the home page's list names (web/home.py YOUR_MOVE, AGENTS, WAITING)
VERSION = 1

_lock = threading.Lock()
_kept: dict[str, tuple[float, dict[str, Any]]] = {}


def viewer_of(address: str) -> str:
    """The member the home is drawn for when `address` (a sign-in address) is signed in: the member's name on a board of several members, "" otherwise (the page every member shares), as a request's home is."""
    from stackshot.core import members as _members
    if len(_members.members()) < 2:
        return ""
    p = _members.person_of_email(address)
    return p.name if p is not None else ""


def _draw(viewer: str) -> dict[str, Any]:
    from stackshot.core import store as _store
    from stackshot.web.ui import render as R
    board = R.Board(str(_store.STORE), **({"viewer": viewer} if viewer else {}))
    pairs = board.home_pairs()
    out: dict[str, Any] = {"v": VERSION, "counts": {}, "lists": {}}
    for name in LISTS:
        rows = []
        for r, mod in pairs[name]:
            if len(rows) >= ROWS_MAX:
                break
            rows.append({"id": R.rid(r), "path": R._gh.item_path(r["gid"]), "subject": board.bare(r["subject"]), "since": int(R._home.since(r, mod, R.same_ref) or 0)})
        out["counts"][name] = len(pairs[name])
        out["lists"][name] = rows
    return out


def read(viewer: str) -> dict[str, Any]:
    """The lists for `viewer` ("" for the shared page), from the copy kept for CACHE_SECONDS or drawn now."""
    now = time.monotonic()
    with _lock:
        have = _kept.get(viewer)
        if have and now - have[0] < CACHE_SECONDS:
            return have[1]
    got = _draw(viewer)
    with _lock:
        _kept[viewer] = (time.monotonic(), got)
        while len(_kept) > CACHE_MAX:
            _kept.pop(min(_kept, key=lambda k: _kept[k][0]))
    return got


def valid(d: Any) -> bool:
    """Whether `d` has the shape `read` gives (what a reader checks before it trusts a board's answer): the version, a non-negative whole count for each list and at most that many well-formed rows."""
    try:
        if not isinstance(d, dict) or d.get("v") != VERSION:
            return False
        for name in LISTS:
            n, rows = d["counts"][name], d["lists"][name]
            if type(n) is not int or n < 0 or not isinstance(rows, list) or len(rows) > min(n, ROWS_MAX):
                return False
            for r in rows:
                if not (isinstance(r, dict) and isinstance(r["id"], str) and isinstance(r["subject"], str) and isinstance(r["path"], str) and r["path"].startswith(_gh.item_page(""))
                        and type(r["since"]) is int):
                    return False
        return True
    except (KeyError, TypeError):
        return False
