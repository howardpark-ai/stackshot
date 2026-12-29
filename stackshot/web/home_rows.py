"""home_rows.py (web): this board's home rows for one person, drawn by the board's own renderer, for the all-boards page at the address root (web/all_boards.py reads them, routes/door_home.py answers with them).

`read(viewer)` draws the four lists of the home page (Your move, On agent, Queued for release, Waiting) the way `ui/render_home.py` `Board.home_row` draws a row of the home page: the same card, with
the decision cards, the note box and its Confirm, the Done chip and the item link. It returns the lists' counts (the lists' own lengths, never the length of the cut rows) and each list's first rows as
markup, and the address prefix the markup was drawn with (`prefix`: the `[web] path_prefix` of this board, "" for none), which the page that places the rows needs to point their addresses at this
board. The rows hold no token: the form is drawn hidden and the page's script asks the board's own `/answer-tokens` for it, as on the home page. The answer is kept for CACHE_SECONDS per viewer and language, so a
burst of page loads draws the board once. Read only: nothing is written.

`lists["landed"]` (the closes not cleared yet, the New section of the board's Closed page, each row with its own Clear form to this board's `/landed/clear`) and `lists["closed"]` (the last 14 days) are what the all-boards page's review of several boards (`/closed?board=a,b`) draws; a board of an older release sends no `landed` list, and the review links that board's own Closed page.

`valid(d)` is what a reader checks before it puts a board's answer in its page: the version, the counts, and each row a string made only of the tags and attributes the board's own renderer writes (an allowlist scan, not a deny list), with every address a path on the same host.
`checked(d, board)` is what the all-boards page uses: an answer whose whole shape is wrong is None (the board reads as unread), and a single row that fails its check is never hidden, it is drawn as plain text in its place (counts kept as the board sent them) and logged with its item.
`parse(row)` reads one row into its tokens, the one reading both that check and the page that places a row (all_boards_view.place) use."""
from __future__ import annotations

import contextlib
import contextvars
import html
import logging
import re
import threading
import time
from concurrent.futures import Future, wait
from typing import Any, NamedTuple

from stackshot.core import board_names as _bn
from stackshot.core import timing as _timing
from stackshot.github import ghsync as _gh
from stackshot.web import board_home as _board_home
from stackshot.core.text import one_line

log = logging.getLogger("stackshot.home_rows")
ROWS_MAX = 200               # rows kept of one list; its count is the whole list's
ROW_BYTES_MAX = 200_000      # one row's markup
CACHE_SECONDS = 5.0
CACHE_MAX = 64
WAIT_SECONDS = 2.0           # a read that has finished rows to fall back to waits this long for a draw, then returns them; below the reader's own limit (all_boards.TIMEOUT_SECONDS)
ASKED_SECONDS = 600.0        # a key read this lately is redrawn after a write with no reader asking
REDRAW_AFTER = CACHE_SECONDS      # and not before its newest rows are this old
POLL_SECONDS = 0.5           # how often the redrawing thread, and a read past WAIT_SECONDS with nothing to return yet, look again
IDLE = "idle"                # the Nobody on it list: in the answer only while it holds something, so not in LISTS; a board of an older release sends none
CLOSED = "closed"            # the fifth list: what the board closed in the last 14 days (the Closed card); not an actionable list, so not in LISTS
CLOSED_ROWS = 50             # its rows kept; its count is the whole list's
LANDED = "landed"            # the sixth list, in `lists` only: the closes not cleared yet (the New section of the board's Closed page), each with its own Clear form; its count is `new`. A board of an older release sends none
LISTS = ("your-move", "agents", "release", "waiting")      # the home page's four lists (web/home.py YOUR_MOVE, AGENTS, ui/render_state.py RELEASE_LIST, web/home.py WAITING)
VERSION = 2
# What a row may hold: the tags and attributes the board's own home rows emit (ui/render_home.py home_row, ui/kit.py row, the decision cards (a draft's head is a <dl>), the note box, the step block, the Done chip, the item link) and nothing else.
# A row is checked, not cleaned: one thing outside this list refuses the whole row (and so the board's answer), so the page never holds markup that a browser could read differently from this scan.
_TAGS = frozenset({"li", "div", "span", "a", "p", "b", "i", "em", "strong", "small", "br", "ul", "ol", "details", "summary", "dl", "dt", "dd", "label", "form", "input", "textarea", "button", "pre", "code", "svg", "path"})
_VOID = frozenset({"input", "br", "path"})      # path is written `<path .../>`
_ATTRS = frozenset({"action", "aria-controls", "aria-describedby", "aria-expanded", "aria-hidden", "aria-label", "aria-labelledby", "checked", "class", "d", "data-at", "data-b", "data-cards", "data-gid", "data-key", "data-l", "data-needs-text", "data-st",
                    "data-step", "data-tip", "data-ts", "data-w-bad", "data-w-ok", "data-w-warn", "data-xp", "disabled", "fill", "for", "height", "hidden", "href", "id", "maxlength", "method", "name", "rel", "role", "rows", "start", "stroke", "stroke-linecap",
                    "stroke-linejoin", "stroke-width", "tabindex", "target", "title", "type", "value", "viewBox", "width"})      # not data-base, data-board: only the page that places a row writes those
_BARE = frozenset({"checked", "data-cards", "data-needs-text", "data-step", "disabled", "hidden"})      # the flags, which the board writes with no value and only so; every other attribute has one
_TEXT_ATTRS = frozenset({"title", "aria-label", "data-tip", "data-w-bad", "data-w-ok", "data-w-warn", "value"})      # free text a person reads: the one place a row may hold an entity
_PATH = re.compile(r"/(?![/\\])[^\x00-\x20\"'<>\\`]*")      # one slash, then not a slash or a backslash: an address on the same host
_BAD_SEG = re.compile(r"(?:^|/)(?:\.|%2e){1,2}(?:/|$)|%2f|%5c", re.I)      # a `.` or `..` segment, in the letters or percent-encoded, or an encoded slash or backslash: a path that can leave the board
_FRAG = re.compile(r"#[^\x00-\x20\"'<>\\`]*")
_ABS = re.compile(r"https?://[A-Za-z0-9.-]+(?::[0-9]{1,5})?(?:[/?#][^\x00-\x20\"'<>\\`]*)?")      # a link in a row's text, on an <a> only
_CANVAS = re.compile(r"/\?board=[A-Za-z0-9_.%~-]+&canvas=[1-9][0-9]{0,9}")      # the canvas line's address in the `/` shell (routes/my_boards_links.py `canvas_at`), as the browser reads it
_ACTION = re.compile(r"(?:/[a-z0-9][a-z0-9-]*)?/(?:" + "items" + r"/[A-Za-z0-9._-]+/answer|landed/clear)")      # the answer form's address, spelled so the address scans see no item page literal, and the Clear form's of a New close
_NAME = re.compile(r"[A-Za-z0-9_.:-]{1,200}")
_GID = re.compile(r"[A-Za-z0-9_.-]{1,64}")
_BY_NAME = {"id": _NAME, "for": _NAME, "aria-controls": _NAME, "aria-describedby": _NAME, "aria-labelledby": _NAME, "data-xp": _NAME, "data-gid": _GID, "data-key": _NAME, "action": _ACTION,
            "target": re.compile(r"_blank|_top"), "rel": re.compile(r"noopener( noreferrer)?"), "method": re.compile(r"post"), "name": _NAME,
            "type": re.compile(r"hidden|radio|submit|button|checkbox"), "data-ts": re.compile(r"[0-9]{1,12}"), "data-at": re.compile(r"[0-9]{1,12}"), "data-b": re.compile(r"ok|warn|bad"), "data-l": re.compile(r"age\.label\.[a-z_]{1,20}"), "maxlength": re.compile(r"[0-9]{1,6}"), "rows": re.compile(r"[0-9]{1,3}"), "start": re.compile(r"[0-9]{1,4}"),
            "tabindex": re.compile(r"-?[0-9]"), "role": re.compile(r"[a-z]{1,20}"), "data-st": re.compile(r"[a-z-]{1,20}")}      # each held with fullmatch: `$` would take a value that ends in a newline

# A row is read once, by `parse`, into tokens, and the check and the page that places a row (all_boards_view.place) both use that one list: the check passes or refuses the list, and place writes the row
# back from it and never reads the markup again, so the two cannot read a tag two ways. The one form of a start tag the board writes: `<name`, then for each attribute exactly one space, its name and
# `="value"` (no `"`, `<` or `>` in the value; a flag of _BARE has no value), then `>` or `/>`. A name is read whole, up to the `=`, space or `>` after it, and is held to the lists above as spelled there, so
# upper case, `viewbox` and an unlisted name are all refused by that one lookup. Whatever the reader cannot take to the row's end refuses the row: a tab, newline or two spaces in a tag, a single-quoted or
# bare value, `a="x"b="y"`, `</x >`, a comment or declaration, a `<` that starts no tag.
class Start(NamedTuple):
    tag: str
    attrs: tuple[tuple[str, str | None], ...]      # in the order written: (name, value as written), None the value of a flag
    void: bool                                     # written `/>`


class End(NamedTuple):
    tag: str


Token = Start | End | str      # str: text as written
_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_TEXT = re.compile(r"[^<]+")
_OPEN = re.compile(r"<([A-Za-z][A-Za-z0-9]*)")
_ATTR = re.compile(r' ([A-Za-z][A-Za-z0-9-]*)(?:="([^"<>]*)")?')
_CLOSE = re.compile(r"</([A-Za-z][A-Za-z0-9]*)>")


def parse(markup: str) -> list[Token] | None:
    """The tokens of one row as the board wrote it, or None for a row that is not exactly what the board's own renderer writes (the reader, `_tokens`, then `_ok`)."""
    toks = _tokens(markup)
    return toks if toks is not None and _ok(toks) else None


def _tokens(markup: str) -> list[Token] | None:
    """The row read into tokens, or None where the reader cannot take it to its end (the form of a start tag, a stray `<`, a control character). Nothing is held to the allowlist here."""
    if _CTRL.search(markup):
        return None
    toks: list[Token] = []
    i = 0
    while i < len(markup):
        if markup[i] != "<":
            m = _TEXT.match(markup, i)
            toks.append(m.group())
        elif m := _CLOSE.match(markup, i):
            toks.append(End(m.group(1)))
        elif m := _OPEN.match(markup, i):
            attrs, j = [], m.end()
            while not markup.startswith((">", "/>"), j):
                a = _ATTR.match(markup, j)
                if not a:
                    return None
                attrs.append((a.group(1), a.group(2)))
                j = a.end()
            void = markup.startswith("/>", j)
            toks.append(Start(m.group(1), tuple(attrs), void))
            i = j + (2 if void else 1)
            continue
        else:
            return None
        i = m.end()
    return toks


def _ok(toks: list[Token]) -> bool:
    """Whether the tokens are one `<li>` the board's own renderer writes: only the tags and attributes above, every tag closed in order, an `<li>` only as the row itself or directly in an `<ol>` or `<ul>` (a step's numbered lines), no text outside the row or inside a textarea, and
    every attribute held to its rule (_start_ok)."""
    stack: list[str] = []
    done = False
    for t in toks:
        if done or (stack and stack[-1] == "textarea" and t != End("textarea")):
            return False      # nothing after the row's own </li>, and nothing in a textarea, where a browser reads a tag as text
        if isinstance(t, str):
            if not stack:
                return False
        elif isinstance(t, End):
            if not stack or stack.pop() != t.tag:
                return False
            done = not stack
        else:
            if t.tag not in _TAGS or (t.void and t.tag not in _VOID) or (t.tag == "li") != (not stack or stack[-1] in ("ol", "ul")) or not _start_ok(t):
                return False
            if t.tag not in _VOID:
                stack.append(t.tag)
    return done


def _local(v: str) -> bool:
    """`v` is a path on this host that stays under the board: the path part (before `?` or `#`) has no `.` or `..` segment, plain or percent-encoded, and no encoded slash."""
    return bool(_PATH.fullmatch(v)) and not _BAD_SEG.search(re.split(r"[?#]", v, 1)[0])


def _own_host(v: str) -> bool:
    """`v`, an https address, is on this server's own host ([instance] board_url): a link the board's renderer writes for its own pages is a same-tab link (web/render.py _a_html) and carries no rel, and no target but the Drive opener's `_top`."""
    from urllib.parse import urlsplit
    from stackshot.core import config as _cfg
    try:
        own = (urlsplit(str(_cfg.get("instance", "board_url") or "")).hostname or "").lower()
        return bool(own) and (urlsplit(v).hostname or "").lower() == own
    except ValueError:
        return False


def _start_ok(t: Start) -> bool:
    """One start tag's attributes: each listed, once, a flag bare and the rest with a value; an entity (`&`) only in free text and, as `&amp;`, in an <a>'s http(s) address or the canvas line's; every address a path on this host, a `#fragment`, or on an <a> an http(s) link
    that opens a new tab with rel noopener, as the board writes it; the other values held to their pattern whole. A form names its action."""
    at = dict(t.attrs)
    if len(at) != len(t.attrs):
        return False
    for k, v in t.attrs:
        if k not in _ATTRS or (v is None) != (k in _BARE):
            return False
        if v is None:
            continue
        u = v
        if "&" in v and k == "href" and t.tag == "a" and "&" not in v.replace("&amp;", ""):
            u = v.replace("&amp;", "&")      # the one entity an address may hold: the escaped ampersand of a query string, as the board's renderer writes a link's address; the address is held to its rule as the browser reads it
            if not (_ABS.fullmatch(u) or _CANVAS.fullmatch(u)):      # of this host's paths, the canvas line's alone
                return False
        elif "&" in v and k not in _TEXT_ATTRS:
            return False      # an entity in an address, an id, a class or any value the page reads: refused, never decoded and rewritten
        if k == "href":
            if not (_local(u) or _FRAG.fullmatch(u) or (t.tag == "a" and _ABS.fullmatch(u) and (_own_host(u) or (at.get("target") == "_blank" and at.get("rel") in ("noopener", "noopener noreferrer"))))):
                return False
        elif k in _BY_NAME and not _BY_NAME[k].fullmatch(v):
            return False
    return t.tag != "form" or "action" in at

_lock = threading.Lock()
_gen = 0      # moved by clear(): a draw begun before it is not kept
_kept: dict[tuple[str, str, int, bool, bool], tuple[float, tuple[int, int, int], dict[str, Any]]] = {}      # (language, viewer, page, closed_rows, cards) -> (when, (_stamp() before the draw, rows)
_newest: dict[tuple[str, str, int, bool, bool, bool], tuple[float, float, dict[str, Any], tuple[int, int, int]]] = {}      # of the last-begun draw that finished since clear(): (when it began, the same as epoch seconds, rows, _stamp() before it)
_asked: dict[tuple[str, str, int, bool, bool, bool], tuple[float, tuple[int, int, int] | None, float]] = {}      # key -> (last read, the _stamp() of the last background draw started for it, when)
_drawer: threading.Thread | None = None
_redrawing: _Draw | None = None      # the one background draw of the process


class _Draw:
    """One draw of a key's rows: the one under way, or the one queued behind it."""
    def __init__(self) -> None:
        self.seen: tuple[int, int, int] | None = None      # _stamp() when it began; None until it does, so any reader may still join it
        self.since = 0.0                              # when it took the running place
        self.go = threading.Event()                   # set when it takes that place
        self.done: Future = Future()
        self.hung = False                             # given up as hung: a read waiting on it leaves it


_draws: dict[tuple[str, str, int, bool, bool], list[_Draw]] = {}      # the same key -> the draw under way and at most one queued behind it, which takes every reader the first began too early for
HUNG_SECONDS = 30.0      # a draw under way this long is given up and the queued one takes its place: far above a slow draw (about 3 s on the live server)


def _start(d: _Draw) -> None:
    d.since = time.monotonic()
    d.go.set()


def _leave(q: list[_Draw]) -> None:
    """The draw under way gives up its place to the queued one. Called with _lock held."""
    del q[0]
    if q:
        _start(q[0])


def _left(key: tuple[str, str, int, bool, bool, bool]) -> float:
    """The seconds until the key's draw under way counts as hung; one already there is given up now. Called without _lock."""
    with _lock:
        q = _draws.get(key)
        if q and time.monotonic() - q[0].since >= HUNG_SECONDS:
            q[0].hung = True
            _leave(q)
        return max(0.0, q[0].since + HUNG_SECONDS - time.monotonic()) if q else 0.0


_made: contextvars.ContextVar[list | None] = contextvars.ContextVar("stackshot_home_board", default=None)      # the request's place for the Board its rows were drawn from


def keep_board() -> None:
    """This request also draws the page around the rows (web/routes/my_boards.py): the Board the shared rows are drawn from is kept for it (`kept_board`), so the page does not load the store a second time."""
    _made.set([])


def kept_board():
    """The Board `read("")` drew rows from in this request since `keep_board`, else None (rows from the copy kept here, a viewer's own rows, no `keep_board`)."""
    have = _made.get()
    return have.pop() if have else None


def viewer_of(address: str) -> str:
    """The member the home is drawn for when `address` (a sign-in address) is signed in: the member's name on a board of several members, "" otherwise (the page every member shares), as a request's home is."""
    from stackshot.core import members as _members
    if len(_members.members()) < 2:
        return ""
    p = _members.person_of_email(address)
    return p.name if p is not None else ""


def pages_of(n: int) -> int:
    """The pages of CLOSED_ROWS that a list of `n` closed items makes (at least 1)."""
    return max(1, -(-n // CLOSED_ROWS))


def _draw(viewer: str, page: int = 1, closed_rows: bool = True, cards: bool = True) -> dict[str, Any]:
    from stackshot.web.ui import render_state as _state
    with _state.one_read():      # as every page draw: the members, the fleet's session names and whatever else no row changes are read once a draw, not once a row
        return _lists(viewer, page, closed_rows, cards)


def _lists(viewer: str, page: int, closed_rows: bool, cards: bool) -> dict[str, Any]:
    from stackshot.core import store as _store
    from stackshot.web import ui as _ui
    from stackshot.web.ui import render as R
    board = R.Board(str(_store.STORE), **({"viewer": viewer} if viewer else {}))
    with _timing.phase("lists", cpu=True):
        lists = board.home_lists()
    out: dict[str, Any] = {"v": VERSION, "prefix": _ui.PREFIX, "counts": {}, "lists": {}}
    with _timing.phase("cards", cpu=True):
        for name in LISTS:
            out["counts"][name] = len(lists[name])
            out["lists"][name] = [board.home_row(r, mod, name) for r, mod in lists[name][:ROWS_MAX]] if cards else []
        if lists[IDLE]:
            out["counts"][IDLE] = len(lists[IDLE])
            out["lists"][IDLE] = [board.home_row(r, mod, IDLE) for r, mod in lists[IDLE][:ROWS_MAX]] if cards else []
        out["counts"][CLOSED] = len(board.done)
        page = min(max(page, 1), pages_of(len(board.done)))      # the page of the Last 14 days list asked for (`closed_page` in the answer says which one is drawn; a board of an older release sends none and draws the first)
        out["closed_page"] = page
        out["lists"][CLOSED] = [board.done_row(r, named=True) for r in board.done[(page - 1) * CLOSED_ROWS:page * CLOSED_ROWS]] if closed_rows else []
        out["new"] = board.landed_count()      # the closes of agents not cleared yet: the "N new" of the Closed card
        out["lists"][LANDED] = [board.landed_line(rec, r) for rec, r in board.landed_rows()[:ROWS_MAX]] if closed_rows else []      # the rows of the New section, newest first: the page that shows several boards' closed rows places them and posts each Clear to this board
    if not viewer and (have := _made.get()) is not None:
        have[:] = [board]      # drawn: nothing here touches it again
    return out


def read(viewer: str, page: int = 1, closed_rows: bool = True, cards: bool = True) -> dict[str, Any]:
    """The rows for `viewer` ("" for the shared page), in the request's language, from the copy kept for CACHE_SECONDS or drawn now. `page` is the page of the Last 14 days rows (CLOSED_ROWS to a page). The copy is kept per language: the rows hold the words of the draw (the Done chip's), and the board's own page and the front door's read ask in different languages. `closed_rows` False leaves the rows of the Closed page (lists `closed` and `landed`) undrawn and empty, for a page that shows only the four home lists; the counts are the same. `cards` False leaves the rows of the four home lists undrawn and empty, for the Closed page, which shows only their counts. Each key has at most one draw under way and one queued behind it. A read that arrives during a draw waits for it; one that a write or clear() has made too late for it waits for the queued draw, with every other such read. A draw that raises raises in every read that waited for it: none draws again. Neither a kept copy nor a draw is taken that began before clear() was called, the kept home was dropped or this process wrote an item file, where that happened before the read.

    The one exception: a read whose draw is not done WAIT_SECONDS after the read began returns the newest finished rows of its key, of any age and whatever was written since, with `drawn`, the epoch second their draw began, added; the draw goes on and its rows become the newest. Never rows whose draw began before the last clear(): with none since, the read waits for its draw. A key read within ASKED_SECONDS is also redrawn after a write with no reader asking (`_keep_drawn`)."""
    from stackshot.web import i18n as _i18n
    key = (_i18n.current(), viewer, page, closed_rows, cards, _board_home.links_open())      # rows drawn with session links are never another reader's
    args = (viewer, page, closed_rows, cards)
    came = time.monotonic()
    while True:
        with _lock:
            _remember(key)
            seen = _stamp()
            have = _kept.get(key)
            if have and have[1] == seen and time.monotonic() - have[0] < CACHE_SECONDS:
                return have[2]
            q = _draws.setdefault(key, [])
            d = q[0] if q and q[0].seen in (None, seen) else q[1] if len(q) > 1 else None
            mine = d is None
            if mine:
                d = _Draw()
                q.append(d)
                if len(q) == 1:
                    _start(d)
            alone = mine and len(q) == 1 and key not in _newest      # nothing to fall back to and no draw ahead: this thread draws
        if alone:
            break
        made, own = _made.get(), None
        if mine:      # on a thread of its own, so that this read can leave it
            own = None if made is None else []      # the Board of a draw this read is not there to take is never handed to its request
            ctx = contextvars.copy_context()
            ctx.run(_made.set, own)
            threading.Thread(target=ctx.run, args=(_to_the_end, key, d, args), name="home-rows-draw", daemon=True).start()
        with contextlib.nullcontext() if mine else _timing.phase("wait"):
            while not d.done.done():
                left = _left(key)
                if d.hung:      # given up, by this read's _left or another's: the seconds left are the next draw's
                    break
                rest = came + WAIT_SECONDS - time.monotonic()
                if rest <= 0:
                    with _lock:
                        new = _newest.get(key)
                    if new:
                        return {**new[2], "drawn": new[1]}
                wait([d.done], timeout=min(left, rest if rest > 0 else POLL_SECONDS))
        if d.done.done():
            got = d.done.result()
            if own:
                made[:] = own
            return got
    return _run(key, d, args)


def _run(key: tuple[str, str, int, bool, bool, bool], d: _Draw, args: tuple[str, int, bool, bool]) -> dict[str, Any]:
    """The draw `d`, whose turn it is."""
    with _lock:
        d.seen = seen = _stamp()
    try:
        got = _draw(*args)
    except BaseException as e:
        _end(key, d)
        d.done.set_exception(e)
        raise
    _end(key, d, seen, got)
    d.done.set_result(got)
    return got


def _to_the_end(key: tuple[str, str, int, bool, bool, bool], d: _Draw, args: tuple[str, int, bool, bool]) -> None:
    """The draw `d` on a thread of its own: in its turn, whether or not a read still waits for it."""
    while not d.go.wait(_left(key)):
        pass
    try:
        _run(key, d, args)
    except Exception as e:  # noqa: BLE001  (a read still waiting raises it from d.done)
        log.warning("home rows draw failed: %s", type(e).__name__)


def _remember(key: tuple[str, str, int, bool, bool, bool]) -> None:
    """Note that the key was read, and have the redrawing thread running. Called with _lock held."""
    global _drawer
    was = _asked.pop(key, None)
    _asked[key] = (time.monotonic(), *(was[1:] if was else (None, 0.0)))
    while len(_asked) > CACHE_MAX:
        del _asked[next(iter(_asked))]
    if _drawer is None or not _drawer.is_alive():
        _drawer = threading.Thread(target=_keep_drawn, name="home-rows-drawer", daemon=True)      # daemon: it ends with the process
        _drawer.start()


def _keep_drawn() -> None:
    """For as long as the process runs: after a write, redraw the keys read lately, one at a time, the longest undrawn first."""
    while True:
        time.sleep(POLL_SECONDS)
        try:
            with _lock:
                _redraw_due()
        except Exception as e:  # noqa: BLE001  (the next look tries again)
            log.warning("home rows redraw not started: %s", type(e).__name__)


def _redraw_due() -> None:
    """Start the one due background draw, if any. Called with _lock held."""
    global _redrawing
    now = time.monotonic()
    for k in [k for k, v in _asked.items() if now - v[0] >= ASKED_SECONDS]:
        del _asked[k]
    last = _redrawing
    if not _asked or (last and not last.done.done() and now - last.since < HUNG_SECONDS):
        return
    seen = _stamp()
    due = []
    for key, (_at, tried, tried_at) in _asked.items():
        new = _newest.get(key)
        if key not in _draws and tried != seen and (new is None or new[3] != seen):      # `tried`: a draw that failed waits for the next write
            since = max(new[0] if new else 0.0, tried_at)
            if now - since >= REDRAW_AFTER:
                due.append((since, key))
    if not due:
        return
    key = min(due, key=lambda x: x[0])[1]
    _asked[key] = (_asked[key][0], seen, now)
    d = _redrawing = _Draw()
    _draws[key] = [d]
    _start(d)
    threading.Thread(target=contextvars.Context().run, args=(_redraw, key, d), name="home-rows-redraw", daemon=True).start()      # no request's: the key says all a draw takes


def _redraw(key: tuple[str, str, int, bool, bool, bool], d: _Draw) -> None:
    from stackshot.web import i18n as _i18n
    lang, viewer, page, closed_rows, cards, links = key
    with _i18n.use(lang), _board_home.use_links_open(links):
        _to_the_end(key, d, (viewer, page, closed_rows, cards))


def _stamp() -> tuple[int, int, int]:
    """What a kept copy or a draw must still match: clear(), a drop of the kept home, this process's item writes."""
    from stackshot.core import store as _store
    return _gen, _board_home.drops(), _store.writes()


def _end(key: tuple[str, str, int, bool, bool, bool], d: _Draw, seen: tuple[int, int, int] | None = None, got: dict[str, Any] | None = None) -> None:
    """A draw is over: its place goes to the queued one, and its rows are kept unless it failed, was given up, or something was written since it began. Its rows are the key's newest (`read`'s fallback) whatever was written while it ran, unless clear() was called or a later draw has finished."""
    with _lock:
        if got is not None and seen[0] == _gen and (key not in _newest or d.since >= _newest[key][0]):
            _newest.pop(key, None)
            _newest[key] = (d.since, time.time() - (time.monotonic() - d.since), got, seen)
            while len(_newest) > CACHE_MAX:
                del _newest[next(iter(_newest))]
        q = _draws.get(key)
        if not q or q[0] is not d:
            return
        _leave(q)
        if not q:
            del _draws[key]
        if got is None or seen != _stamp():
            return
        _kept[key] = (time.monotonic(), seen, got)
        while len(_kept) > CACHE_MAX:
            _kept.pop(min(_kept, key=lambda k: _kept[k][0]))


def clear() -> None:
    global _gen
    with _lock:
        _gen += 1
        _kept.clear()
        _newest.clear()


def _whole(d: Any) -> list[tuple[str, list]] | None:
    """The answer's lists as (name, rows) when its whole shape is right (the version, a prefix that is empty or a path, a non-negative whole count for each list and at most that many rows), else None.
    The rows themselves are not looked at here: a row is held to its own check (`_row_ok`)."""
    try:
        if not isinstance(d, dict) or d.get("v") != VERSION:
            return None
        pre = d["prefix"]
        if not isinstance(pre, str) or (pre and not re.fullmatch(r"/[a-z0-9][a-z0-9-]*", pre)):
            return None
        if type(d["new"]) is not int or d["new"] < 0:
            return None
        out = []
        for name in LISTS + (CLOSED,) + ((IDLE,) if IDLE in d["lists"] else ()):
            n, rows = d["counts"][name], d["lists"][name]
            if type(n) is not int or n < 0 or not isinstance(rows, list) or len(rows) > min(n, ROWS_MAX):
                return None
            out.append((name, rows))
        rows = d["lists"].get(LANDED, [])      # absent from a board of an older release: the page then links that board's own Closed page
        if not isinstance(rows, list) or len(rows) > min(d["new"], ROWS_MAX):
            return None
        if LANDED in d["lists"]:
            out.append((LANDED, rows))
        return out
    except (KeyError, TypeError, AttributeError):
        return None


def _row_ok(r: Any) -> bool:
    return isinstance(r, str) and len(r) <= ROW_BYTES_MAX and parse(r) is not None


def valid(d: Any) -> bool:
    """Whether `d` has the shape `read` gives: the whole shape (`_whole`) and every row a row that carries no script (`_row_ok`)."""
    w = _whole(d)
    return w is not None and all(_row_ok(r) for _, rows in w for r in rows)


_ITEM = re.compile(r'class="ir-id">#?(?:(?i:' + _bn.NAME + r')#)?([0-9]{1,12})<|href="(?:/[a-z0-9][a-z0-9-]*)?' + _gh.item_page(r"([0-9]{1,12})") + r'[/?#"]')
_TAG = re.compile(r"<[^<>]*>")
UNDRAWN = "hgoal undrawn"      # the class of the one-line row's words: the page that places the row writes them in its language (boards.row.undrawn), so no language is cached with the answer
_NOTE = "this item could not be drawn, open it"      # stands in until then


def _item_of(r: Any) -> str:
    """The item number a row names, from its id chip or its item link, or "" (read from the start of the row only, and only digits)."""
    m = _ITEM.search(r[:4000]) if isinstance(r, str) else None
    return (m.group(1) or m.group(2)) if m else ""


def _refused(r: Any) -> str:
    """Where a row fails, as names only (never its text): each refused start tag and attribute (`a href`, `script`), `unreadable` for a row the reader cannot take to its end."""
    toks = _tokens(r) if isinstance(r, str) and len(r) <= ROW_BYTES_MAX else None
    if toks is None:
        return "unreadable"
    out, stack = [], []
    for t in toks:
        if isinstance(t, End):
            if stack:
                stack.pop()
        elif isinstance(t, Start):
            if _tag_bad(t, stack):
                out.extend([f"{t.tag} {k}" for k in _bad_attrs(t)] or [t.tag])
            if t.tag not in _VOID:
                stack.append(t.tag)
    return ", ".join(out[:5]) or "structure"


def _bad_attrs(t: Start) -> list[str]:
    """The names of the attributes of `t` that fail the check on their own."""
    return [k for k, v in t.attrs if not _start_ok(Start(t.tag, ((k, v),), t.void))]


def _tag_bad(t: Start, stack: list[str]) -> bool:
    return t.tag not in _TAGS or (t.void and t.tag not in _VOID) or (t.tag == "li") != (not stack or stack[-1] in ("ol", "ul")) or not _start_ok(t)


_BARE_AMP = re.compile(r"&(?!#?\w{1,32};)")      # an `&` that starts no entity
_START = re.compile(r"<[A-Za-z][^<>]*>")
_VALUE = re.compile(r'(?<= )([A-Za-z][A-Za-z0-9-]*)="([^"<>]*)"')


def _amp_fix(row: str, notes: list[str]) -> str:
    """The row with each bare `&` in an attribute value written `&amp;` (what the board's renderer writes); each such attribute is named in `notes` as `tag attribute`."""
    def tag(m: re.Match) -> str:
        name = re.match(r"<([A-Za-z][A-Za-z0-9]*)", m.group()).group(1)
        def val(v: re.Match) -> str:
            new = _BARE_AMP.sub("&amp;", v.group(2))
            if new != v.group(2):
                notes.append(f"{name} {v.group(1)}")
            return f'{v.group(1)}="{new}"'
        return _VALUE.sub(val, m.group())
    return _START.sub(tag, row)


def _write(toks: list[Token]) -> str:
    out = []
    for t in toks:
        if isinstance(t, str):
            out.append(t)
        elif isinstance(t, End):
            out.append(f"</{t.tag}>")
        else:
            out.append(f"<{t.tag}" + "".join(f" {k}" if v is None else f' {k}="{v}"' for k, v in t.attrs) + ("/>" if t.void else ">"))
    return "".join(out)


def repair(r: Any) -> tuple[str | None, list[str]]:
    """A row that fails its check, kept: first each bare `&` in an attribute value written `&amp;`; then, each refused start tag, however many, without the attribute that is refused (without all its attributes where
    no one attribute is), else taken out with its end tag and its content kept. → (the repaired row, what was changed as `tag attribute` names, never text), (None, ...) only for a row the reader cannot take to its end, which is `_plain`'s. The row that comes back passes `_row_ok`."""
    notes: list[str] = []
    if not isinstance(r, str) or len(r) > ROW_BYTES_MAX:
        return None, notes
    row = _amp_fix(r, notes)
    if parse(row) is not None:
        return row, notes
    toks = _tokens(row)
    if toks is None:
        return None, notes
    out: list[Token] = []
    stack: list[tuple[str, bool]] = []      # (tag, kept)
    for t in toks:
        if isinstance(t, End):
            if not stack or stack[-1][0] != t.tag:
                return None, notes
            if stack.pop()[1]:
                out.append(t)
        elif isinstance(t, Start):
            kept = [x for x, k in stack if k]
            if _tag_bad(t, kept):
                if t.tag in _TAGS and not (t.void and t.tag not in _VOID) and (t.tag == "li") == (not kept or kept[-1] in ("ol", "ul")):
                    one = [a for a in t.attrs if parse_ok_without(t, a)] if t.tag != "a" else []
                    if len(one) == 1:
                        t2 = Start(t.tag, tuple(a for a in t.attrs if a is not one[0]), t.void)
                        notes.append(f"{t.tag} {one[0][0]}")
                    else:
                        t2 = Start(t.tag, (), t.void)
                        notes.extend(f"{t.tag} {k}" for k in _bad_attrs(t))
                    if not _tag_bad(t2, kept):
                        t = t2
                        out.append(t)
                        if t.tag not in _VOID:
                            stack.append((t.tag, True))
                        continue
                notes.append(t.tag)      # the tag itself: taken out, its words stay
                if not t.void and t.tag not in _VOID:
                    stack.append((t.tag, False))
                continue
            out.append(t)
            if t.tag not in _VOID:
                stack.append((t.tag, True))
        else:
            out.append(t)
    fixed = _write(out)
    return (fixed if parse(fixed) is not None else None), notes


def parse_ok_without(t: Start, a: tuple[str, str | None]) -> bool:
    """Whether the start tag `t` passes its attribute check with the attribute `a` left off (so `a` is the one that is refused)."""
    return _start_ok(Start(t.tag, tuple(x for x in t.attrs if x is not a), t.void))


def _plain(r: Any, board: str, name: str) -> str:
    """A row that failed its check, drawn so that it stays in its list: first the row itself with each link that fails turned into plain text (a bare `<a>`), then the row's whole text as escaped plain text,
    then a one-line row that links the item. Whatever comes back passes `_row_ok`."""
    item = _item_of(r)
    log.warning("home row of board %s refused (list %s, item %s, refused %s): shown as plain text", board, name, item or "unknown", _refused(r))
    if isinstance(r, str) and len(r) <= ROW_BYTES_MAX:
        bare = re.sub(r"<a(?: [^<>]*)?>", lambda m: m.group() if parse("<li>" + m.group() + "x</a></li>") is not None else "<a>", r)
        if parse(bare) is not None:
            return bare
        text = one_line(html.unescape(_TAG.sub(" ", r)))
        text = _CTRL.sub("", text)[:2000]
        row = f'<li class="irow hrow"><span class="hgoal">{html.escape(text)}</span></li>'
        if text and parse(row) is not None:
            return row
    link = f'<a class="ir-link" href="{_gh.item_page(item)}"><span class="ir-id">#{item}</span> <span class="{UNDRAWN}">{_NOTE}</span></a>' if item else f'<span class="{UNDRAWN}">{_NOTE}</span>'
    return f'<li class="irow hrow">{link}</li>'


def text_check(text: str, plain: bool = False) -> tuple[str, list[str]]:
    """How a card would draw `text` a person or an agent writes, for the save paths: each line drawn as the card draws a line of words (`plain`: shown escaped, as a draft is), put in a row and checked.
    → ("ok", []), ("repaired", names) when the row is refused as drawn and `repair` keeps it (the names of the tags and attributes it changes), or ("refused", [what]) when it is not kept: the card would fall to plain text."""
    from stackshot.web.ui.render_text import esc, md_inline
    lines = [x.strip() for x in str(text or "").split("\n") if x.strip()]
    body = "<br>".join(esc(x) if plain else md_inline(re.sub(r"^(?:[-*] |[0-9]{1,3}[.)] )", "", x)) for x in lines)
    row = f'<li class="irow hrow"><span class="hgoal">{body}</span></li>'
    if parse(row) is not None:
        return "ok", []
    fixed, notes = repair(row)
    if fixed is not None:
        return "repaired", notes
    return "refused", [_refused(row)]


def _keep(r: Any, board: str, name: str) -> str:
    """A row that failed its check: repaired where `repair` can (one line in the log with the board, the list, the item and the tag and attribute names), else `_plain`."""
    fixed, notes = repair(r)
    if fixed is None:
        return _plain(r, board, name)
    log.warning("home row of board %s repaired (list %s, item %s, changed %s)", board, name, _item_of(r) or "unknown", ", ".join(notes[:5]) or "none")
    return fixed


def checked(d: Any, board: str = "") -> dict[str, Any] | None:
    """The answer of board `board` ready to place, or None when its whole shape is wrong (the board then reads as unread). A row that fails its check is never dropped, and the counts stay the board's own: it
    is drawn by `_plain` in its place and logged with its item."""
    w = _whole(d)
    if w is None:
        return None
    lists = {}      # only the lists this reader knows: one more a board sends is not passed on unchecked
    for name, rows in w:
        lists[name] = [r if _row_ok(r) else _keep(r, board, name) for r in rows]
    return {**d, "lists": lists}
