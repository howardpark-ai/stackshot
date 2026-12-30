"""renamed_agents.py — a session sala renamed keeps its old name as an alias, and nothing in stackshot may treat that old name as an agent.

See docs/fleet-modules.md, "renamed_agents.py": the two readers of an alias and the three pieces.

Stdlib only; projects.py is its one import.
"""
from __future__ import annotations

import sys
import time
from typing import Any, Callable

from stackshot.projects import projects as _prj


MIN_AGE = 10 * 60       # s: a pending entry registered more recently than this is left for the next sweep


def renames_of(rows: list[dict[str, Any]] | None) -> dict[str, str]:
    """{old name: the name its session has now} from the rows of `sala sessions --json` (anchors.sala_rows). Names compare case-folded. An alias counts when no row carries it as its
    name (a name taken again by a new session is that session's) and only one session lists it (two sessions claiming one old name, however they spell it, leave it unresolved).
    {} for no rows: when sala could not be read nothing is known, so nothing is renamed."""
    if not rows:
        return {}
    rows = [x for x in rows if isinstance(x, dict) and x.get("name")]
    current = {str(x["name"]).casefold() for x in rows}
    seen: dict[str, tuple[str, set[int], str]] = {}         # case-folded alias -> (the alias as written first, the rows that list it, the name of the first)
    for i, x in enumerate(rows):
        for a in x.get("aliases") or []:
            if a and isinstance(a, str) and a.casefold() not in current:
                alias, who, name = seen.get(a.casefold(), (a, set(), str(x["name"])))
                who.add(i); seen[a.casefold()] = (alias, who, name)
    return {alias: name for alias, who, name in sorted(seen.values(), key=lambda v: v[0]) if len(who) == 1}


def sweep(renames: dict[str, str], reg: dict[str, Any] | None = None, now: float | None = None, log: Callable[[str], Any] | None = None) -> list[tuple[str, str, dict[str, Any], str, str, str]]:
    """Settle the project record's pending entry of every old name in `renames` (see the module text), in whichever project holds it. `reg` = the page registry (the names pages list
    count as registered; None reads it). Each entry dropped or renamed is logged with `log` (default: a line on standard error, the server's log). → projects.settle_renamed_pending's list. A damaged id
    file raises ValueError and nothing is changed (the caller fails open). Cheap when there is nothing to do: one read of the id file under the record's lock."""
    if not renames:
        return []
    reg = _prj.registry() if reg is None else reg
    listed = {str(n) for e in reg.values() if isinstance(e, dict) for n in (e.get("agents") if isinstance(e.get("agents"), dict) else {})}
    done = _prj.settle_renamed_pending(renames, listed, time.time() if now is None else now, MIN_AGE)
    emit = log or (lambda m: print(m, file=sys.stderr, flush=True))
    for pid, name, e, how, new, why in done:
        if how == "kept":       # registered under ten minutes ago: left for the next sweep, nothing changed, nothing to log
            continue
        emit(f"renamed agent {name!r} -> {new!r} in {pid}: pending entry {how}{f' ({why})' if why else ''}"
             f" [role={e.get('role')!r} front={e.get('front')!r} mandate_line={e.get('mandate_line')!r} by={e.get('by')!r} at={e.get('at')!r}]")
    return done
