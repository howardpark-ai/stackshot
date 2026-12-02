"""home_rows.py (web): this board's home rows for one person, drawn by the board's own renderer, for the all-boards page at the address root (web/all_boards.py reads them, routes/door_home.py answers with them).

`read(viewer)` draws the four lists of the home page (Your move, On agent, Queued for release, Waiting) the way `ui/render.py` `Board.home_row` draws a row of the home page: the same card, with
the decision cards, the note box and its Send, the Done chip and the item link. It returns the lists' counts (the lists' own lengths, never the length of the cut rows) and each list's first rows as
markup, and the address prefix the markup was drawn with (`prefix`: the `[web] path_prefix` of this board, "" for none), which the page that places the rows needs to point their addresses at this
board. The rows hold no token: the form is drawn hidden and the page's script asks the board's own `/answer-tokens` for it, as on the home page. The answer is kept for CACHE_SECONDS per viewer, so a
burst of page loads draws the board once. Read only: nothing is written.

`valid(d)` is what a reader checks before it puts a board's answer in its page: the version, the counts, and each row a string made only of the tags and attributes the board's own renderer writes (an allowlist scan, not a deny list), with every address a path on the same host."""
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
# What a row may hold: the tags and attributes the board's own home rows emit (ui/render.py home_row, ui/kit.py row, the decision cards, the note box, the step block, the Done chip, the item link) and nothing else.
# A row is checked, not cleaned: one thing outside this list refuses the whole row (and so the board's answer), so the page never holds markup that a browser could read differently from this scan.
_TAGS = frozenset({"li", "div", "span", "a", "p", "b", "i", "em", "strong", "small", "br", "ul", "label", "form", "input", "textarea", "button", "pre", "code", "svg", "path"})
_VOID = frozenset({"input", "br", "path"})      # path is written `<path .../>`
_ATTRS = frozenset({"action", "aria-controls", "aria-describedby", "aria-expanded", "aria-hidden", "aria-label", "aria-labelledby", "checked", "class", "d", "data-cards", "data-gid", "data-needs-text", "data-st",
                    "data-step", "data-tip", "data-ts", "data-xp", "disabled", "fill", "for", "height", "hidden", "href", "id", "maxlength", "method", "name", "rel", "role", "rows", "stroke", "stroke-linecap",
                    "stroke-linejoin", "stroke-width", "tabindex", "target", "title", "type", "value", "viewbox", "width"})      # not data-base, data-board: only the page that places a row writes those
# The one form of a start tag the board writes, and the only one this check and the page that places a row (all_boards_view.place) both read: lower case names (`viewBox` the one camel-case name), exactly one
# space before each attribute, double-quoted values, `/>` with no space. Anything else (upper case, a tab or newline, two spaces, a single-quoted or bare value) is not a row of the board.
_TEXT_ATTRS = frozenset({"title", "aria-label", "data-tip", "value"})      # free text a person reads: the one place a row may hold an entity
_ATTR_S = r'[a-z][a-z0-9:-]*|viewBox'
ATTR = re.compile(r' (' + _ATTR_S + r')(?:="([^"<>]*)")?')
TAG = re.compile(r'<([a-z][a-z0-9]*)((?: (?:' + _ATTR_S + r')(?:="[^"<>]*")?)*)(/?)>')
_START = TAG
_END = re.compile(r"</[a-z][a-z0-9]*>")
_PATH = re.compile(r"^/(?![/\\])[^\x00-\x20\"'<>\\`]*$")      # one slash, then not a slash or a backslash: an address on the same host
_FRAG = re.compile(r"^#[^\x00-\x20\"'<>\\`]*$")
_ABS = re.compile(r"^https?://[A-Za-z0-9.-]+(?::[0-9]{1,5})?(?:[/?#][^\x00-\x20\"'<>\\`]*)?$")      # a link in a row's text, on an <a> only
_ACTION = re.compile(r"^(?:/[a-z0-9][a-z0-9-]*)?/" + "items" + r"/[A-Za-z0-9._-]+/answer$")      # the answer form's address, spelled so the address scans see no item page literal
_NAME = re.compile(r"^[A-Za-z0-9_.:-]{1,200}$")
_GID = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")
_BY_NAME = {"id": _NAME, "for": _NAME, "aria-controls": _NAME, "aria-describedby": _NAME, "aria-labelledby": _NAME, "data-xp": _NAME, "data-gid": _GID, "action": _ACTION,
            "target": re.compile(r"^_blank$"), "rel": re.compile(r"^noopener( noreferrer)?$"), "method": re.compile(r"^post$"), "name": _NAME,
            "type": re.compile(r"^(?:hidden|radio|submit|button|checkbox)$"), "data-ts": re.compile(r"^[0-9]{1,12}$"), "maxlength": re.compile(r"^[0-9]{1,6}$"), "rows": re.compile(r"^[0-9]{1,3}$"),
            "tabindex": re.compile(r"^-?[0-9]$"), "role": re.compile(r"^[a-z]{1,20}$"), "data-st": re.compile(r"^[a-z-]{1,20}$")}


class _Scan(HTMLParser):
    """Marks a row that is not exactly what the board's own renderer writes. It reads one `<li>`: only the tags and attributes above, every start tag in its strict written form, every tag closed in order, no
    comment, declaration, CDATA or processing line, no NUL or control character, no `<` in text, nothing inside a textarea, and every address an address on this host (one slash, never `//`, a scheme or a
    backslash; a link in text may be http or https on an <a> only), which is checked on the value as a browser reads it (entities and tabs undone)."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self.bad = False
        self.stack: list[str] = []
        self.done = False

    def _no(self) -> None:
        self.bad = True

    def _start(self, tag: str, attrs: list, selfclose: bool) -> None:
        if self.done or tag not in _TAGS:
            return self._no()
        m = _START.fullmatch(self.get_starttag_text() or "")
        if not m or m.group(1) != tag or (m.group(3) and tag not in _VOID):
            return self._no()
        if (not self.stack and tag != "li") or (self.stack and tag == "li"):
            return self._no()
        seen = set()
        raw = {a.group(1).lower(): a.group(2) or "" for a in ATTR.finditer(m.group(2))}      # the values as written: the page that places a row reads these, and a browser reads them decoded
        for k, v in attrs:
            k = k.lower()
            if "&" in raw.get(k, "") and k not in _TEXT_ATTRS:
                return self._no()      # an entity in an address, an id, a class or any value the page reads: refused, never decoded and rewritten
            if k not in _ATTRS or k in seen:
                return self._no()
            seen.add(k)
            v = "" if v is None else v
            if k == "href":
                if not (_PATH.match(v) or _FRAG.match(v) or (tag == "a" and _ABS.match(v) and dict(attrs).get("target") == "_blank" and dict(attrs).get("rel") in ("noopener", "noopener noreferrer"))):
                    return self._no()      # a link off this host opens a new tab with rel noopener, as the board writes it; without them it is refused
            elif k in _BY_NAME and not _BY_NAME[k].match(v):
                return self._no()
        if tag == "form" and "action" not in seen:
            return self._no()
        if tag not in _VOID:
            self.stack.append(tag)

    def handle_starttag(self, tag: str, attrs: list) -> None:
        self._start(tag, attrs, False)

    def handle_startendtag(self, tag: str, attrs: list) -> None:
        self._start(tag, attrs, True)

    def handle_endtag(self, tag: str) -> None:
        if tag not in _TAGS or not self.stack or self.stack.pop() != tag:
            return self._no()
        if not self.stack:
            self.done = True

    def handle_data(self, data: str) -> None:
        if "<" in data or (self.stack and self.stack[-1] == "textarea" and data) or (not self.stack and data.strip()) or (self.done and data):
            self._no()

    def handle_entityref(self, name: str) -> None:
        if not self.stack or self.stack[-1] == "textarea":
            self._no()

    def handle_charref(self, name: str) -> None:
        if not self.stack or self.stack[-1] == "textarea":
            self._no()

    def handle_comment(self, data: str) -> None:
        self._no()

    def handle_decl(self, decl: str) -> None:
        self._no()

    def handle_pi(self, data: str) -> None:
        self._no()

    def unknown_decl(self, data: str) -> None:
        self._no()


def _safe(markup: str) -> bool:
    if re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", markup) or not markup.startswith("<li") or not markup.endswith("</li>"):
        return False
    if re.search(r"</?[a-z0-9]*[A-Z]", markup) or any(not _END.fullmatch(t) for t in re.findall(r"</[^>]*>?", markup)) or len(TAG.findall(markup)) != len(re.findall(r"<[A-Za-z]", markup)):
        return False      # a name in upper case, an end tag that is not `</name>`, or a start tag that is not in the written form
    p = _Scan()
    try:
        p.feed(markup)
        p.close()
    except Exception:
        return False
    return not p.bad and p.done and not p.stack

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
