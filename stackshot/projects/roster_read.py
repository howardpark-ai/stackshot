"""roster_read.py (on the projects layer, with project_registry, which it loads the roster from): where a reader of "who is the front of this project" asks the roster (core/roster.py), and what it does when the roster does not answer.

S2a of the board-boundaries migration. The readers move onto `front_with_fallback` stage by stage; until then the page-list answer stays as the fallback. Every use of the fallback writes one line
to stderr, `roster fallback: <reader> <project key>` (with `: <exception class>` after the key when the roster path raised), so a later stage can see which cases the roster did not cover and
drop the page lists when no line has appeared for 3 days.

    load_roster()                                     the roster of the board this process serves, built in process (project_registry.roster_build)
    front_with_fallback(project_key, fallback, reader) front_of_project(key) when it is not empty, else fallback()'s answer and one stderr line; never raises for a roster fault

`emit` is the one function that writes the line; a test replaces it (or passes `emit=` to the call) to count the lines. Stdlib only apart from the loader's lazy import of the registry."""
from __future__ import annotations

import sys
from typing import Any, Callable


def emit(line: str) -> None:
    print(line, file=sys.stderr, flush=True)


def load_roster() -> Any:
    """The roster (core/roster.py Roster) of the board this process serves, built from the record, the pages and the other boards' roles. Raises what the builder raises."""
    from stackshot.projects import project_registry
    return project_registry.roster_build()


def front_with_fallback(project_key: str, fallback: Callable[[], Any], reader: str, *, load: Callable[[], Any] | None = None, emit: Callable[[str], None] | None = None) -> Any:
    """The sorted front agent names of `project_key` from the roster as a list; when that is empty or the roster path raises, `fallback()` (the caller's page-list answer) and one
    `roster fallback: <reader> <project key>` line (the exception class name appended after `: ` when one was raised). Only a fault of the roster is swallowed; `fallback`'s own errors reach the caller."""
    say = emit or globals()["emit"]
    why = ""
    try:
        got = list((load or load_roster)().front_of_project(project_key))
        if got:
            return got
    except Exception as e:  # noqa: BLE001 — any fault of the roster path means the roster did not answer
        why = f": {type(e).__name__}"
    try:
        say(f"roster fallback: {reader} {project_key}{why}")
    except Exception:  # noqa: BLE001 — a log line that cannot be written never costs the caller its answer
        pass
    return fallback()
