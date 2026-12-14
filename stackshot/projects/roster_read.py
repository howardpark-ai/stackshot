"""roster_read.py (on the projects layer, with project_registry, which it loads the roster from): where a reader of "who is the front, lead or builder of this project" asks the roster (core/roster.py), and what it does when the roster does not answer.

S2a of the board-boundaries migration. The readers move onto `front_with_fallback` and `role_with_fallback` stage by stage; until then the page-list answer stays as the fallback. A use of the fallback writes one line
to stderr, `roster fallback: <reader> <project key>` (with `: other-board`, `: hub`, or `: <exception class>` when the roster path raised, after the key), at most once an hour for each such line, so a later stage can see which cases the roster did not cover and
drop the page lists when no line has appeared for 3 days.

    load_roster()                                     the roster of the board this process serves, built in process (project_registry.roster_build)
    front_with_fallback(project_key, fallback, reader) front_of_project(key) when it is not empty, else fallback()'s answer and one stderr line; never raises for a roster fault
    role_with_fallback(project_key, role, fallback, reader, usable=)    the same for the lead or the builder
                                                      (both take `then=<hub key>`: a page that reads through a hub is asked for, then its hub)
    fell_back(reader, project_key, why)               the line alone, for a caller that does not ask the roster (a page that reads through a hub)
    roster_or_none(reader, load)                      the whole roster for a caller that asks it about many agents (the writer of roles.json), None and one line when there is none to ask

`emit` is the one function that writes the line; a test replaces it (or passes `emit=` to the call) to count the lines. Stdlib only apart from the loader's lazy import of the registry."""
from __future__ import annotations

import contextlib
import contextvars
import sys
import time
from typing import Any, Callable

EVERY_S = 3600.0      # a line is printed at most this often: a project the roster does not cover is looked up for every item on every tick
clock: Callable[[], float] = time.monotonic
_printed: dict[str, float] = {}      # line -> when it was last printed; one entry for each (reader, project, reason) this process has met
_muted: contextvars.ContextVar[bool] = contextvars.ContextVar("roster_read_muted", default=False)


@contextlib.contextmanager
def muted():
    """Inside the block a use of the fallback writes no line: a read that only simulates (a dry run) is no use of it by the server, so it must not count toward the 3 quiet days that retire the page lists."""
    tok = _muted.set(True)
    try:
        yield
    finally:
        _muted.reset(tok)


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


def roster_or_none(reader: str, load: Callable[[], Any], *, emit: Callable[[str], None] | None = None) -> Any:
    """load()'s roster when its board lists an agent; else None and one `roster fallback: <reader> *: <why>` line (`no-roster`, or the exception class when the roster path raised). Never raises for a roster fault."""
    try:
        ros = load()
        if any(e.board == ros.board for e in ros.entries.values()):
            return ros
        why = "no-roster"
    except Exception as e:  # noqa: BLE001 — any fault of the roster path means the roster did not answer
        why = type(e).__name__
    fell_back(reader, "*", why, emit)
    return None


def front_with_fallback(project_key: str, fallback: Callable[[], Any], reader: str, *, load: Callable[[], Any] | None = None, emit: Callable[[str], None] | None = None, sessions_only: bool = False, then: str = "") -> Any:
    """The sorted front agent names of `project_key` from the roster as a list; when that is empty, the roster places the project on another board, or the roster path raises, `fallback()` (the
    caller's page-list answer) and one `roster fallback: <reader> <project key>` line (`: other-board` or the exception class name appended after the key). Only a fault of the roster is swallowed;
    `fallback`'s own errors reach the caller.

    A project the roster places on a board other than the one this roster was built on is never answered from the roster at hand: the roster of that project's own board is not here, so the case
    reads as the fallback with the line naming it. `sessions_only`: an agent the roster kinds "surface" (a Slack agent) is left out, as it is nobody's keeper of an item.
    `then`: a page that reads through a hub names the hub's key; it is asked when `project_key`'s own answer is empty, and only when the roster places it on this board. The line still names `project_key`."""
    def ask(ros: Any) -> list[str]:
        for k in _keys(ros, project_key, then):
            got = list(ros.front_of_project(k))
            got = [n for n in got if not _surface(ros, n)] if sessions_only else got
            if got:
                return got
        return []
    return _with_fallback(project_key, ask, fallback, reader, load, emit)


def role_with_fallback(project_key: str, role: str, fallback: Callable[[], Any], reader: str, *, usable: Callable[[str], bool], load: Callable[[], Any] | None = None, emit: Callable[[str], None] | None = None, then: str = "") -> Any:
    """[name] of the roster's holder of `role` on `project_key` ("lead": Roster.lead_of; "builder": Roster.builder_of) when it stores one that is a sala session and `usable(name)`; else `fallback()` and the line,
    in the same cases and the same words as front_with_fallback, `then` included."""
    def ask(ros: Any) -> list[str]:
        for k in _keys(ros, project_key, then):
            n = ros.lead_of(k) if role == "lead" else ros.builder_of(k)
            if n and not _surface(ros, n) and usable(n):
                return [n]
        return []
    return _with_fallback(project_key, ask, fallback, reader, load, emit)


def fell_back(reader: str, project_key: str, why: str = "", emit: Callable[[str], None] | None = None) -> None:
    """Write the one line of a use of the fallback. `why` follows the key (`other-board`, `hub`, an exception class); "" for a roster with no answer."""
    if _muted.get():
        return
    try:
        (emit or globals()["emit"])(f"roster fallback: {reader} {project_key}" + (f": {why}" if why else ""))
    except Exception:  # noqa: BLE001 — a log line that cannot be written never costs the caller its answer
        pass


def _keys(ros: Any, project_key: str, then: str) -> list[str]:
    """The keys to ask the roster, in order: `project_key`, then `then` (a hub) when it is another key the roster places on this roster's board."""
    if not then or then == project_key or ros.board_of_project(then) not in (None, ros.board):
        return [project_key]
    return [project_key, then]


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
                return got
    except Exception as e:  # noqa: BLE001 — any fault of the roster path means the roster did not answer
        why = type(e).__name__
    fell_back(reader, project_key, why, emit)
    return fallback()
