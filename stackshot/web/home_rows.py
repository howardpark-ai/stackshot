"""home_rows.py (web): this board's home rows for one person, drawn by the board's own renderer, for the all-boards page at the address root (web/all_boards.py reads them, routes/door_home.py answers with them).

`read(viewer)` draws the four lists of the home page (Your move, On agent, Queued for release, Waiting) the way `ui/render.py` `Board.home_row` draws a row of the home page: the same card, with
the decision cards, the note box and its Send, the Done chip and the item link. It returns the lists' counts (the lists' own lengths, never the length of the cut rows) and each list's first rows as
markup, and the address prefix the markup was drawn with (`prefix`: the `[web] path_prefix` of this board, "" for none), which the page that places the rows needs to point their addresses at this
board. The rows hold no token: the form is drawn hidden and the page's script asks the board's own `/answer-tokens` for it, as on the home page. The answer is kept for CACHE_SECONDS per viewer, so a
burst of page loads draws the board once. Read only: nothing is written.

`valid(d)` is what a reader checks before it puts a board's answer in its page: the version, the counts, and each row a string with no script element, no event attribute and no `javascript:` address (an HTML scan, not a pattern on the text)."""
from __future__ import annotations

import re
import threading
from html.parser import HTMLParser
import time
from typing import Any

ROWS_MAX = 200               # rows kept of one list; its count is the whole list's
ROW_BYTES_MAX = 200_000      # one row's markup
CACHE_SECONDS = 5.0
CACHE_MAX = 64
CLOSED = "closed"            # the fifth list: what the board closed in the last 14 days (the Closed card); not an actionable list, so not in LISTS
CLOSED_ROWS = 50             # its rows kept; its count is the whole list's
LISTS = ("your-move", "agents", "release", "waiting")      # the home page's four lists (web/home.py YOUR_MOVE, AGENTS, ui/render.py RELEASE_LIST, web/home.py WAITING)
VERSION = 2
_BARRED = frozenset({"script", "iframe", "object", "embed", "base", "meta", "link", "style", "frame", "frameset", "applet"})


class _Scan(HTMLParser):
    """Marks markup that could run script: a barred element, an event attribute, or a javascript: address."""
    bad = False

    def handle_starttag(self, tag: str, attrs: list) -> None:
        if tag in _BARRED:
            self.bad = True
        for k, v in attrs:
            if k.startswith("on") or (k in ("href", "src", "action", "formaction", "xlink:href", "data") and re.sub(r"[\s\x00-\x20]", "", v or "").lower().startswith(("javascript:", "data:", "vbscript:"))):
                self.bad = True


def _safe(markup: str) -> bool:
    p = _Scan(convert_charrefs=True)
    p.feed(markup)
    p.close()
    return not p.bad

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
    from stackshot.web import ui as _ui
    from stackshot.web.ui import render as R
    board = R.Board(str(_store.STORE), **({"viewer": viewer} if viewer else {}))
    lists = board.home_lists()
    out: dict[str, Any] = {"v": VERSION, "prefix": _ui.PREFIX, "counts": {}, "lists": {}}
    for name in LISTS:
        out["counts"][name] = len(lists[name])
        out["lists"][name] = [board.home_row(r, mod, name) for r, mod in lists[name][:ROWS_MAX]]
    out["counts"][CLOSED] = len(board.done)
    out["lists"][CLOSED] = [board.done_row(r, named=True) for r in board.done[:CLOSED_ROWS]]
    out["new"] = board.landed_count()      # the closes of agents not cleared yet: the "N new" of the Closed card
    return out


def read(viewer: str) -> dict[str, Any]:
    """The rows for `viewer` ("" for the shared page), from the copy kept for CACHE_SECONDS or drawn now."""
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


def clear() -> None:
    with _lock:
        _kept.clear()


def valid(d: Any) -> bool:
    """Whether `d` has the shape `read` gives: the version, a prefix that is empty or a path, a non-negative whole count for each list and at most that many rows of markup that carry no script."""
    try:
        if not isinstance(d, dict) or d.get("v") != VERSION:
            return False
        pre = d["prefix"]
        if not isinstance(pre, str) or (pre and not re.fullmatch(r"/[a-z0-9][a-z0-9-]*", pre)):
            return False
        if type(d["new"]) is not int or d["new"] < 0:
            return False
        for name in LISTS + (CLOSED,):
            n, rows = d["counts"][name], d["lists"][name]
            if type(n) is not int or n < 0 or not isinstance(rows, list) or len(rows) > min(n, ROWS_MAX):
                return False
            for r in rows:
                if not isinstance(r, str) or len(r) > ROW_BYTES_MAX or not _safe(r):
                    return False
        return True
    except (KeyError, TypeError):
        return False
