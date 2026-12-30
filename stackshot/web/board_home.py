"""board_home.py: the kept home of the board's root, as the state the server and the publisher share (its cache and its renders are routes/board_pages.py's): the dict, the lock that numbers its generations, and the drop a publish and a write from a page make.

The root page is drawn per request and kept for a moment; a write (or a publish) drops the kept copy, so the next read draws it again. The cache is keyed by the language and the viewer, the signed-in
member of a board of several members ("" for the page every member shares: one member, nobody signed in, a sign-in that is no member). With no viewer, English has one slot (`_BOARD_HOME`) and every
other language its own (`_BOARD_HOME_OTHER`); a viewer's slots are `_BOARD_HOME_VIEWERS`, at most `_VIEWER_SLOTS_MAX` of them, the one used longest ago going first. All are made on first use by
`_board_home_slot`. A slot is {at, html, gen, drawn, failed}: `gen` is bumped under `_BOARD_GEN_LOCK` by every drop, so a render that started before the drop is not kept."""
from __future__ import annotations

import collections
import contextlib
import contextvars
import threading
import time
from typing import Any, Iterator

_BOARD_HOME: dict[str, Any] = {"at": 0.0, "html": None, "gen": 0, "drawn": 0, "failed": 0.0}
_BOARD_GEN_LOCK = threading.Lock()
_BOARD_HOME_OTHER: dict[str, dict[str, Any]] = {}      # a language other than English: its own kept home, the same keys as _BOARD_HOME (the English draw is the one above)
_BOARD_HOME_VIEWERS: "collections.OrderedDict[tuple[str, str], dict[str, Any]]" = collections.OrderedDict()      # (language, viewer) -> that member's kept home, the one used longest ago first
_VIEWER_SLOTS_MAX = 32

_VIEWER: contextvars.ContextVar[str] = contextvars.ContextVar("stackshot_home_viewer", default="")


def viewer() -> str:
    """The member the request's home is drawn for, "" for the shared page."""
    return _VIEWER.get()


@contextlib.contextmanager
def use_viewer(name: str) -> Iterator[None]:
    """Draw and read the home of the member `name` for the code run inside (the server wraps a request in it)."""
    tok = _VIEWER.set(name or "")
    try:
        yield
    finally:
        _VIEWER.reset(tok)


_LINKS: contextvars.ContextVar[bool] = contextvars.ContextVar("stackshot_home_links", default=False)


def links_open() -> bool:
    """Whether the request's reader is known to be an admin of the instance where `viewer()` does not say so (a search by the sala app's cookie, a write, an admin who is no member of this board)."""
    return _LINKS.get()


@contextlib.contextmanager
def use_links_open(on: bool) -> Iterator[None]:
    """`links_open` for the code run inside: what is drawn there may link a session's view."""
    tok = _LINKS.set(bool(on))
    try:
        yield
    finally:
        _LINKS.reset(tok)


def _new_slot() -> dict[str, Any]:
    return {"at": 0.0, "html": None, "gen": 0, "drawn": 0, "failed": 0.0}


def _board_home_slot(lang: str = "en", who: str = "") -> dict[str, Any]:
    """The kept home of `lang` for the viewer `who`: with no viewer _BOARD_HOME for English, else the language's own; a viewer's own slot otherwise (all made on first use)."""
    if not who and _LINKS.get():      # drawn with session links: never in the slot the page every member shares is read from
        who = "\0admin"
    if not who and lang == "en":
        return _BOARD_HOME
    with _BOARD_GEN_LOCK:
        if not who:
            return _BOARD_HOME_OTHER.setdefault(lang, _new_slot())
        slot = _BOARD_HOME_VIEWERS.get((lang, who))
        if slot is None:
            while len(_BOARD_HOME_VIEWERS) >= _VIEWER_SLOTS_MAX:
                _BOARD_HOME_VIEWERS.popitem(last=False)
            slot = _BOARD_HOME_VIEWERS[(lang, who)] = _new_slot()
        else:
            _BOARD_HOME_VIEWERS.move_to_end((lang, who))
        return slot


# Held /render-stamp requests (the page's long poll, routes/board_pages.py): each waits on an asyncio.Event of its own loop and is woken from any thread by `_board_home_changed`. At most
# HOLD_MAX are held in this process, so open tabs cannot take every request slot; the next gets the plain stamp answer, no hold. The stop signal frees them (web/stopping.py, read by the route).
HOLD_MAX = 8
_HOLDS: "set[tuple[Any, Any]]" = set()          # (loop, event) of each held request
_HOLDS_LOCK = threading.Lock()


def _hold_enter(loop: Any, event: Any) -> bool:
    """Register a held request; False at HOLD_MAX: the caller answers without holding."""
    with _HOLDS_LOCK:
        if len(_HOLDS) >= HOLD_MAX:
            return False
        _HOLDS.add((loop, event))
        return True


def _hold_leave(loop: Any, event: Any) -> None:
    with _HOLDS_LOCK:
        _HOLDS.discard((loop, event))


_STREAMS: "set[tuple[Any, Any]]" = set()        # (loop, event) of each open page's stream (web/live.py): woken with the held requests, not counted against HOLD_MAX


def drops() -> int:
    """How often the kept home was dropped: web/home_rows.py keeps its rows against this count, so a read after a write takes neither the kept copy nor a draw begun before it."""
    return _BOARD_HOME["gen"]


def _board_home_changed() -> None:
    """Wake every held request: the kept home was dropped by a write, or a draw ended with a copy held. Safe from any thread."""
    with _HOLDS_LOCK:
        held = list(_HOLDS) + list(_STREAMS)
    for loop, event in held:
        try:
            loop.call_soon_threadsafe(event.set)
        except RuntimeError:                    # that loop is closed: nothing waits on it
            _hold_leave(loop, event)
            _STREAMS.discard((loop, event))


WAKE = threading.Event()      # set by a drop: a server that keeps the home ready (routes/board_pages.py keep_ready) draws the held copies again at once


def slots() -> list[dict[str, Any]]:
    """Every kept home there is now."""
    with _BOARD_GEN_LOCK:
        return [_BOARD_HOME, *_BOARD_HOME_OTHER.values(), *_BOARD_HOME_VIEWERS.values()]


def _board_home_drop(serve_behind: bool = False, writer: "str | None" = None) -> None:
    """The root home is drawn again on its next read (a write happened). A render that started before the drop is not kept. A recent failed draw still holds its back-off: a write
    does not make every request draw again.
    `serve_behind`: a copy held may still be handed to a reader, marked as not current, while it is drawn again (routes/board_pages.py). Without it the next read waits for its draw. `writer`: the person whose
    own write this is, as a viewer name ("" for one who reads the shared page): their copies are never handed over from before it."""
    with _BOARD_GEN_LOCK:
        keyed = [("", _BOARD_HOME), *(("", s) for s in _BOARD_HOME_OTHER.values()), *((who, s) for (_lang, who), s in _BOARD_HOME_VIEWERS.items())]
        for who, slot in keyed:
            slot["gen"] += 1
            slot["at"] = 0.0
            slot["changed"] = slot.get("changed") or time.time()      # the first change the held copy lacks: what its age behind counts from
            own = writer is not None and (who == writer or (not writer and who == "\0admin"))
            if own or not serve_behind:      # only a draw begun after this drop clears it
                slot["hard"] = True
    WAKE.set()
    _board_home_changed()                       # a held /render-stamp wakes, starts the draw the drop calls for and answers when it ends
