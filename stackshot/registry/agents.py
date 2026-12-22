"""agents.py: the rows of the registry's `agents` table (migration 0005): the one rule that derives them from a project record, and the two writers of them.

    agents_of(entries)     (name, project id) of each agent of a project that is not archived
    plan(found, current, boards)
                           the change from the table's rows to what the records of `found` give; write(conn, plan) makes it in the caller's transaction
    mirror(board, entries) what a board's record save does (projects/projects.py write_atomic): that board's rows are made what its record gives, in one transaction

The backfill (tools/registry_agents_backfill.py) takes every board at once and refuses as a whole on any conflict. The mirror takes one board and never touches another board's row: a name another
board holds, or one the record lists on two projects, is left as the table has it and named in one log line. It never raises and never holds the save longer than WAIT_SECONDS; a failure is one log
line, and `python -m stackshot.tools.registry_agents_backfill --apply` repairs the table.
"""
from __future__ import annotations

import dataclasses
import logging
import threading
from dataclasses import dataclass, field
from typing import Any, Callable

from stackshot.core import boards as _boards
from stackshot.core import config as _cfg
from stackshot.registry import connect as _connect
from stackshot.registry import store as _store

log = logging.getLogger("stackshot.registry")

DATABASE_SECONDS = 2.0      # the longest the mirror waits for a connection, a statement or a lock
WAIT_SECONDS = 3.0          # the longest a record save waits for the mirror, a stalled socket included
REPAIR = "run `python -m stackshot.tools.registry_agents_backfill --apply` to repair the table"

Row = tuple[str, str | None]                 # (board, project)


@dataclass
class Source:
    board: str                               # as `boards` names it
    config: str                              # the toml the board runs with
    agents: list[tuple[str, str]]            # (name, project id) in the record's order


@dataclass
class Plan:
    rows: dict[str, Row]                     # what the records give: name -> (board, project)
    insert: dict[str, Row] = field(default_factory=dict)
    update: dict[str, Row] = field(default_factory=dict)
    delete: list[str] = field(default_factory=list)
    left: list[str] = field(default_factory=list)          # rows of a board that was not read
    problems: list[str] = field(default_factory=list)


def agents_of(entries: dict) -> list[tuple[str, str]]:
    """(name, project id) of each agent of a project that is not archived, from the record's parsed project entries."""
    return [(n, i) for i, e in entries.items() if e.get("status", "active") != "archived" for n in (e.get("agents") or {})]


def plan(found: list[Source], current: dict[str, Row], boards: set[str]) -> Plan:
    """The change from `current` (the table's rows) to what `found` gives; `boards` are the names `boards` holds."""
    p = Plan({})
    held: dict[str, list[tuple[str, str, str]]] = {}            # folded name -> (name, board, project) of each place a record lists it
    for s in found:
        if s.agents and s.board not in boards:
            p.problems.append(f"board {s.board!r} has agents and no row in `boards`")
        for name, project in s.agents:
            held.setdefault(name.lower(), []).append((name, s.board, project))
    for places in held.values():
        name, board, project = places[0]
        p.rows[name] = (board, project)
        said = ", ".join(f"{n} on {b}/{i}" for n, b, i in places)
        if len({b for _n, b, _i in places}) > 1:
            p.problems.append(f"a name on two boards: {said}")
        elif len({i for _n, _b, i in places}) > 1:
            p.problems.append(f"an agent on two projects: {said}")
        elif len(places) > 1 or name != name.strip() or not name:
            p.problems.append(f"a name the table cannot hold once: {said!r}")
    read = {s.board for s in found}
    for name, row in current.items():
        if row[0] not in read and name not in p.rows:
            p.left.append(name)
            if name.lower() in held:
                p.problems.append(f"a name the table cannot hold once: {held[name.lower()][0][0]} is recorded and {name} is a row of board {row[0]!r}, which was not read")
        elif name not in p.rows:
            p.delete.append(name)
    for name, row in p.rows.items():
        if name not in current:
            p.insert[name] = row
        elif current[name] != row:
            p.update[name] = row
    return p


def has_table(conn) -> bool:
    return conn.execute("SELECT to_regclass('public.agents')").fetchone()[0] is not None


def rows_of(conn) -> dict[str, Row]:
    return {n: (b, i) for n, b, i in conn.execute("SELECT name, board, project FROM agents").fetchall()}


def write(conn, p: Plan) -> None:
    """The plan's rows, in the transaction `conn` is in. What changes is deleted first, so a name that differs only in case from the row it replaces is no clash."""
    for name in [*p.delete, *p.update]:
        conn.execute("DELETE FROM agents WHERE name = %s", (name,))
    for name, (board, project) in [*p.insert.items(), *p.update.items()]:
        conn.execute("INSERT INTO agents (name, board, project) VALUES (%s, %s, %s)", (name, board, project))


def own_board() -> str | None:
    """The name `boards` has for the board of the running config: [behind_frontdoor] board_name, else `main` under the front door's config. None for any other config: nothing says which board it is."""
    name = _cfg.get("behind_frontdoor", "board_name")
    if isinstance(name, str) and name.strip():
        return name.strip()
    return _boards.MAIN if isinstance(_cfg.get("frontdoor"), dict) else None


def sync_board(conn, board: str, entries: Callable[[], dict]) -> list[str]:
    """Make `board`'s rows what its record gives, in one transaction; → the names left as they are. Below migration 0005 nothing is done.
    `entries` is called under the lock of the `registry_state` row, so of two saves the one that commits last has read the newer record."""
    if not has_table(conn):
        return []
    with conn.transaction():
        conn.execute("SELECT 1 FROM registry_state WHERE id = 1 FOR UPDATE")
        agents = agents_of(entries())
        current = rows_of(conn)
        elsewhere = {n.lower() for n, (b, _i) in current.items() if b != board}
        listed = [n.lower() for n, _i in agents]
        skip = elsewhere | {n.lower() for n, _i in agents if listed.count(n.lower()) > 1 or n != n.strip() or not n}
        mine = {n: row for n, row in current.items() if row[0] == board and n.lower() not in skip}
        if not conn.execute("SELECT 1 FROM boards WHERE name = %s", (board,)).fetchone():
            if agents:
                raise _store.NotReady(f"board {board!r} has no row in `boards`")
            return []
        write(conn, plan([Source(board, "", [(n, i) for n, i in agents if n.lower() not in skip])], mine, {board}))
        return sorted({n for n, _i in agents if n.lower() in skip})


def mirror(entries: Callable[[], dict]) -> None:
    """What a record save calls (see the head). Without a usable [registry_database] table nothing is done."""
    try:
        s = _connect.settings()
        if s is None:
            return
        board = own_board()
        if board is None:
            log.warning("registry agents not mirrored: this config names no board ([behind_frontdoor] board_name)")
            return
        s = dataclasses.replace(s, timeout=min(s.timeout, DATABASE_SECONDS))
        worker = threading.Thread(target=_run, args=(s, board, entries), name="registry-agents", daemon=True)
        worker.start()
        worker.join(WAIT_SECONDS)
        if worker.is_alive():
            log.error("registry agents mirror of board %r is not done after %s s: %s if it does not finish", board, WAIT_SECONDS, REPAIR)
    except Exception as e:      # noqa: BLE001  (the record is saved: nothing here may fail the save)
        log.error("registry agents mirror failed (%s): %s", type(e).__name__, REPAIR)


def _run(s: _connect.Settings, board: str, entries: Callable[[], dict]) -> None:
    try:
        with _connect.connect(s) as conn:
            left = sync_board(conn, board, entries)
        if left:
            log.warning("registry agents of board %r left as they are (on another board, or listed twice): %s", board, ", ".join(left))
    except Exception as e:      # noqa: BLE001  (the class only: a driver's text can hold the connection string)
        log.error("registry agents mirror of board %r failed (%s): %s", board, _store.why(e), REPAIR)
