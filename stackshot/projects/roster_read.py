"""roster_read.py (on the projects layer, with project_registry, which it loads the roster from): where a reader of "who is the front, lead or builder of this project" asks the roster (core/roster.py), and what it does when the roster does not answer.

The front, lead and builder lookups and the writer of roles.json answer from the roster alone (`front_of`, `role_of`): a project the roster lists no front session for, or places on another board, has none, and a roster that cannot
be read gives the same empty answer and one `roster unread: <reader> <project key>: <exception class>` line. A project whose stub page here holds another
board's agents (anchors.laid_from_other_board) is the exception: the page answers where the roster does not. The item readers not yet moved off the page lists still fall
back to them (`front_with_fallback`): a use writes one line to stderr, `roster fallback: <reader> <project key>` (with `: other-board`, `: hub`, or `: <exception class>` after the
key). Each such line is written at most once an hour. Every call of `front_with_fallback`, answered by the roster or not, is also one line of `<paths.state>/roster-reads.jsonl` ({"t", "reader", "project", "fell", "why"?}), so a
reader with no fallback can be told from a reader that did not run.

    load_roster()                                     the roster of the board this process serves, built in process (project_registry.roster_build)
    front_of(project_key, dry_pages, reader)          front_of_project(key), else []; `dry_pages()` only inside `dry_run()` or for another board's agents
    front_with_fallback(project_key, fallback, reader) front_of_project(key) when it is not empty, else fallback()'s answer and one stderr line; never raises for a roster fault
    role_of(project_key, role, reader, usable=)       the stored lead or builder, else []
                                                      (all take `then=<hub key>`: a page that reads through a hub is asked for, then its hub)
    fell_back(reader, project_key, why)               the line alone, for a caller that does not ask the roster (a page that reads through a hub)

`emit` is the one function that writes a line; a test replaces it (or passes `emit=` to the call) to count the lines. Stdlib only apart from the lazy imports of the registry (the loader) and the config (the count's path)."""
from __future__ import annotations

import contextlib
import contextvars
import json
import sys
import time
from typing import Any, Callable

READS_FILE = "roster-reads.jsonl"
EVERY_S = 3600.0      # a line is printed at most this often: a project the roster does not cover is looked up for every item on every tick
clock: Callable[[], float] = time.monotonic
_printed: dict[str, float] = {}      # line -> when it was last printed; one entry for each (reader, project, reason) this process has met
_dry: contextvars.ContextVar[bool] = contextvars.ContextVar("roster_read_dry_run", default=False)


@contextlib.contextmanager
def dry_run():
    """Inside the block the caller only simulates a change the roster does not hold yet (projects/keeper_mark.py): no line is written, and where the roster lists no front agent `front_of` answers from the
    pages the caller hands it, which hold the pending change."""
    tok = _dry.set(True)
    try:
        yield
    finally:
        _dry.reset(tok)


def emit(line: str) -> None:
    """Print `line` (it names the reader, the project and the reason) unless this process printed it within the last hour."""
    now, last = clock(), _printed.get(line)
    if last is not None and now - last < EVERY_S:
        return
    _printed[line] = now
    print(line, file=sys.stderr, flush=True)


def load_roster() -> Any:
    """The roster (core/roster.py Roster) of the board this process serves, built from the record, the pages and the other boards' roles. Raises what the builder raises."""
    from stackshot.projects import project_registry
    return project_registry.roster_build()


def front_of(project_key: str, dry_pages: Callable[[], list[str]], reader: str, *, load: Callable[[], Any] | None = None, emit: Callable[[str], None] | None = None, then: str | list[str] = "", other_board: bool = False) -> list[str]:
    """The sorted front sessions of `project_key` from the roster alone (a surface agent, a Slack one, is left out): [] when it lists none or places the project on another board, and [] with one
    `roster unread: <reader> <project key>: <exception class>` line when the roster cannot be read. `then`: as in front_with_fallback, or several keys asked in order. Inside `dry_run()`, and with `other_board` (the project's agents are
    laid over from another board's record, anchors.laid_from_other_board), an empty answer is `dry_pages()`'s instead."""
    try:
        ros = (load or load_roster)()
        if ros.board_of_project(project_key) in (None, ros.board):
            got = _fronts(ros, project_key, then, True)
            if got:
                return got
    except Exception as e:  # noqa: BLE001 — a roster fault never costs the caller an exception
        _say(f"roster unread: {reader} {project_key}: {type(e).__name__}", emit)
    return dry_pages() if other_board or _dry.get() else []


def front_with_fallback(project_key: str, fallback: Callable[[], Any], reader: str, *, load: Callable[[], Any] | None = None, emit: Callable[[str], None] | None = None, sessions_only: bool = False, then: str = "") -> Any:
    """The sorted front agent names of `project_key` from the roster as a list; when that is empty, the roster places the project on another board, or the roster path raises, `fallback()` (the
    caller's page-list answer) and one `roster fallback: <reader> <project key>` line (`: other-board` or the exception class name appended after the key). Only a fault of the roster is swallowed;
    `fallback`'s own errors reach the caller.

    A project the roster places on a board other than the one this roster was built on is never answered from the roster at hand: the roster of that project's own board is not here, so the case
    reads as the fallback with the line naming it. `sessions_only`: an agent the roster kinds "surface" (a Slack agent) is left out, as it is nobody's keeper of an item.
    `then`: a page that reads through a hub names the hub's key; it is asked when `project_key`'s own answer is empty, and only when the roster places it on this board. The line still names `project_key`."""
    return _with_fallback(project_key, lambda ros: _fronts(ros, project_key, then, sessions_only), fallback, reader, load, emit)


def role_of(project_key: str, role: str, reader: str, *, usable: Callable[[str], bool], load: Callable[[], Any] | None = None, emit: Callable[[str], None] | None = None, then: str = "") -> list[str]:
    """[name] of the roster's holder of `role` on `project_key` ("lead": Roster.lead_of; "builder": Roster.builder_of) when it stores one that is a sala session and `usable(name)` (for a lead, else the key's builder on the same test), else the same of `then` (the hub
    the page reads through, on whichever board holds it), else []. A roster that cannot be read gives [] and one `roster unread:` line, as front_of does."""
    try:
        ros = (load or load_roster)()
        for k in dict.fromkeys(k for k in (project_key, then) if k):
            for n in (ros.lead_of(k), ros.builder_of(k)) if role == "lead" else (ros.builder_of(k),):      # a lead that cannot be named leaves the same key's builder
                if n and not _surface(ros, n) and usable(n):
                    return [n]
    except Exception as e:  # noqa: BLE001
        _say(f"roster unread: {reader} {project_key}: {type(e).__name__}", emit)
    return []


def fell_back(reader: str, project_key: str, why: str = "", emit: Callable[[str], None] | None = None) -> None:
    """Write the one line of a use of the fallback. `why` follows the key (`other-board`, `hub`, an exception class); "" for a roster with no answer."""
    _say(f"roster fallback: {reader} {project_key}" + (f": {why}" if why else ""), emit)


def _count(reader: str, project_key: str, fell: bool, why: str) -> None:
    """Append the line of one call of the fallback's path, never rate-limited: a count of zero fallbacks means something only beside the count of calls."""
    if _dry.get():
        return
    try:
        from stackshot.core import config as _cfg
        row = {"t": int(time.time()), "reader": reader, "project": project_key, "fell": fell, **({"why": why} if why else {})}
        path = _cfg.state(READS_FILE)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")
    except Exception:  # noqa: BLE001 — a count that cannot be written never costs the caller its answer
        pass


def _say(line: str, emit: Callable[[str], None] | None) -> None:
    if _dry.get():
        return
    try:
        (emit or globals()["emit"])(line)
    except Exception:  # noqa: BLE001 — a log line that cannot be written never costs the caller its answer
        pass


def _fronts(ros: Any, project_key: str, then: str | list[str], sessions_only: bool) -> list[str]:
    for k in _keys(ros, project_key, then):
        got = list(ros.front_of_project(k))
        got = [n for n in got if not _surface(ros, n)] if sessions_only else got
        if got:
            return got
    return []


def _keys(ros: Any, project_key: str, then: str | list[str]) -> list[str]:
    """The keys to ask the roster, in order: `project_key`, then each key of `then` (a hub, or several keys) that is another key the roster places on this roster's board."""
    more = [then] if isinstance(then, str) else then
    return list(dict.fromkeys([project_key, *(k for k in more if k and ros.board_of_project(k) in (None, ros.board))]))


def _surface(ros: Any, name: str) -> bool:
    return getattr(ros.entries.get(name), "kind", "") == "surface"


def _with_fallback(project_key: str, ask: Callable[[Any], list[str]], fallback: Callable[[], Any], reader: str, load: Callable[[], Any] | None, emit: Callable[[str], None] | None) -> Any:
    why = ""
    try:
        ros = (load or load_roster)()
        board = ros.board_of_project(project_key)
        if board is not None and board != ros.board:
            why = "other-board"
        else:
            got = ask(ros)
            if got:
                _count(reader, project_key, False, "")
                return got
    except Exception as e:  # noqa: BLE001 — any fault of the roster path means the roster did not answer
        why = type(e).__name__
    _count(reader, project_key, True, why)
    fell_back(reader, project_key, why, emit)
    return fallback()
