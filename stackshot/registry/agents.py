"""agents.py: the rows of the registry's `agents` table (migration 0005): the one rule that derives them from a project record, the two writers of them and the roster's reader.

    agents_of(entries)     (name, project id) of each agent of a project that is not archived
    plan(found, current, boards)
                           the change from the table's rows to what the records of `found` give; write(conn, plan) makes it in the caller's transaction
    add(conn, name, board), remove(conn, name)
                           the writer of a project-less row (tools/registry_agents_backfill.py --add, --remove)
    loose()                the project-less agents of this board, as the reader last read them, for the next roster
    name_of(b)             the name `boards` has for a board, for both writers
    mirror(record, read)   what a board's record save does (projects/projects.py write_atomic): that board's rows are made what its record gives, in one transaction
    check(record, read)    what a publish of the roster does (projects/project_registry.py _roster_sync): that board's rows are read and held against its record

The backfill (tools/registry_agents_backfill.py) takes every board at once and refuses as a whole on any conflict. The mirror takes one board and never touches a row another board holds: a name another
board holds, or one the record lists on two projects, is left as the table has it. A record with no project entries changes nothing. A project-less row (`project` NULL) comes from no record: neither writer deletes or changes it, whatever a record lists. A name that leaves this board's record goes to the one other board whose record lists it (that board's own save left it
alone while this one held the row). It never raises and never holds the save longer than WAIT_SECONDS. A name left as it is, and a failure, is one log line and one `registry_agents_mirror` line in the
access log (core/access_log.py), and `python -m stackshot.tools.registry_agents_backfill --apply` repairs the table.

For an agent on a project the roster and roles files are built from the record, which answers wherever the table differs, since a store copied or pulled without a save leaves the table behind.
A project-less agent is in no record, so the reader keeps this board's in `<state>/registry-agents.json` and the next roster lists them. It runs beside the publish (never waited for), so a
publish never waits on the database and a failed read leaves the file as it is. A difference, or a failed read, that two passes in a row find the same is one log line and one
`registry_agents_check` line.
"""
from __future__ import annotations

import contextlib
import dataclasses
import json
import logging
import os
import socket
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from stackshot.core import access_log as _access
from stackshot.core import boards as _boards
from stackshot.core import config as _cfg
from stackshot.registry import connect as _connect
from stackshot.registry import store as _store

log = logging.getLogger("stackshot.registry")

DATABASE_SECONDS = 2.0      # the longest the mirror waits for a connection, a statement or a lock
WAIT_SECONDS = 3.0          # the longest a record save waits for the mirror, a stalled socket included
READ_SECONDS = 10.0         # the longest the reader's connection stays open: after it the socket is cut, so a stalled server never holds the next check
LOOSE_FILE = "registry-agents.json"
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
    kept: list[str] = field(default_factory=list)          # recorded names a project-less row holds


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
    without = {n.lower() for n, (_b, i) in current.items() if i is None}
    current = {n: row for n, row in current.items() if row[1] is not None}
    p.kept = sorted(n for n in p.rows if n.lower() in without)
    for name, row in current.items():
        if row[0] not in read and name not in p.rows:
            p.left.append(name)
            if name.lower() in held:
                p.problems.append(f"a name the table cannot hold once: {held[name.lower()][0][0]} is recorded and {name} is a row of board {row[0]!r}, which was not read")
        elif name not in p.rows:
            p.delete.append(name)
    for name, row in p.rows.items():
        if name.lower() in without:
            continue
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


def add(conn, name: str, board: str) -> str:
    """Write the project-less row of `name` on `board`, in the transaction `conn` is in; → why it was not written, or ""."""
    held = conn.execute("SELECT name, board, project FROM agents WHERE lower(name) = lower(%s)", (name,)).fetchone()
    if held:
        return f"{held[0]} already has a row ({held[1]}/{held[2] or 'no project'})"
    if not conn.execute("SELECT 1 FROM boards WHERE name = %s", (board,)).fetchone():
        return f"board {board!r} has no row in `boards`"
    conn.execute("INSERT INTO agents (name, board, project) VALUES (%s, %s, NULL)", (name, board))
    return ""


def remove(conn, name: str) -> str:
    """Delete the project-less row of `name`, in the transaction `conn` is in; → why nothing was deleted, or ""."""
    done = conn.execute("DELETE FROM agents WHERE name = %s AND project IS NULL", (name,))
    return "" if done.rowcount else f"{name} has no project-less row"


def own_board() -> str | None:
    """The name `boards` has for the board of the running config: [behind_frontdoor] board_name, else `main` under the front door's config, else the board's folder under boards_dir.
    None for any other config: nothing says which board it is."""
    name = _cfg.get("behind_frontdoor", "board_name")
    if isinstance(name, str) and name.strip():
        return name.strip()
    if isinstance(_cfg.get("frontdoor"), dict):
        return _boards.MAIN
    folder = Path(_cfg.PATH).parent
    return folder.name if os.path.realpath(folder.parent) == os.path.realpath(_boards.boards_dir()) else None


def name_of(b: _boards.Board) -> str:
    """The name `boards` has for board `b` of `boards.listing()`: its [behind_frontdoor] board_name, else its folder (the running config's board: `own_board`)."""
    return _boards.board_name_of(b) if b.config else own_board() or b.name


Place = tuple[str, str, str]                 # (name, board, project) where a record lists a name


def listed_elsewhere(names: set[str], read: Callable[[Path], dict]) -> tuple[dict[str, list[Place]], list[str]]:
    """({folded name: each place another board's record lists it}, the boards whose record could not be read) for the folded `names`."""
    listed, skipped = _boards.listing()
    others = [b for b in listed if not b.main]
    home = None if isinstance(_cfg.get("frontdoor"), dict) else _boards.home_beside()
    found: dict[str, list[Place]] = {}
    unread = [n for n, _why in skipped]
    for b in others + ([home] if home else []):
        try:
            agents = agents_of(read(b.store / _boards.RECORD_FILE))
        except FileNotFoundError:
            continue
        except (OSError, ValueError):
            unread.append(name_of(b))
            continue
        for name, project in agents:
            if name.lower() in names:
                found.setdefault(name.lower(), []).append((name, name_of(b), project))
    return found, unread


def sync_board(conn, board: str, record: Path, read: Callable[[Path], dict]) -> list[str]:
    """Make `board`'s rows what the record file `record` gives, in one transaction; → what was left undone, one phrase per name. Below migration 0005 nothing is done.
    The records are read under the lock of the `registry_state` row, so of two saves the one that commits last has read the newer record."""
    if not has_table(conn):
        return []
    with conn.transaction():
        conn.execute("SELECT 1 FROM registry_state WHERE id = 1 FOR UPDATE")
        entries = read(record)
        agents = agents_of(entries)
        current = rows_of(conn)
        boards = {n for n, in conn.execute("SELECT name FROM boards").fetchall()}
        if board not in boards:
            if agents:
                raise _store.NotReady(f"board {board!r} has no row in `boards`")
            return []
        if not entries:                         # a lost record file, then a save that only mints ids: not the removal of every agent
            return ["the record has no project entries, so no row is deleted"] if any(b == board and i for b, i in current.values()) else []
        elsewhere = {n.lower() for n, (b, i) in current.items() if b != board or i is None}
        listed = [n.lower() for n, _i in agents]
        skip = elsewhere | {n.lower() for n, _i in agents if listed.count(n.lower()) > 1 or n != n.strip() or not n}
        mine = {n: row for n, row in current.items() if row[0] == board and n.lower() not in skip}
        undone = [f"{n} is left as it is (on another board, listed twice, or held by a project-less row)" for n in sorted({n for n, _i in agents if n.lower() in skip})]
        p = plan([Source(board, "", [(n, i) for n, i in agents if n.lower() not in skip])], mine, {board})
        gone = {n.lower() for n in mine if n.lower() not in listed}
        if gone:
            found, unread = listed_elsewhere(gone, read)
            for low in sorted(gone):
                places = found.get(low, [])
                if len(places) == 1 and places[0][1] in boards and places[0][0] == places[0][0].strip():
                    name, other, project = places[0]
                    p.insert[name] = (other, project)
                elif places:
                    undone.append(f"{low} has no row (listed by {', '.join(f'{b}/{i}' for _n, b, i in places)})")
                elif unread:
                    undone.append(f"{low} has no row (not read: {', '.join(unread)})")
        write(conn, p)
        return undone


def _report(outcome: str, board: str, reason: str, why: str, line: str, event: str = "registry_agents_mirror") -> None:
    """One log line and one access-log line: a record save of another process drops its stderr, the access log stays."""
    log.error("%s", line)
    _access.event(event, outcome, board=board, reason=reason, detail={"why": why})


def mirror(record: Path, read: Callable[[Path], dict]) -> None:
    """What a record save calls (see the head): `read` gives the project entries of a record file. Without a usable [registry_database] table nothing is done."""
    board = ""
    try:
        s = _connect.settings()
        if s is None:
            return
        board = own_board() or ""
        if not board:
            why = "this config names no board ([behind_frontdoor] board_name)"
            _report("error", board, "no_board_name", why, f"registry agents not mirrored: {why}")
            return
        s = dataclasses.replace(s, timeout=min(s.timeout, DATABASE_SECONDS))
        worker = threading.Thread(target=_run, args=(s, board, record, read), name="registry-agents", daemon=True)
        worker.start()
        worker.join(WAIT_SECONDS)
        if worker.is_alive():
            _report("error", board, "timeout", f"not done after {WAIT_SECONDS} s", f"registry agents mirror of board {board!r} is not done after {WAIT_SECONDS} s: {REPAIR} if it does not finish")
    except Exception as e:      # noqa: BLE001  (the record is saved: nothing here may fail the save)
        _report("error", board, "failed", type(e).__name__, f"registry agents mirror failed ({type(e).__name__}): {REPAIR}")


def _run(s: _connect.Settings, board: str, record: Path, read: Callable[[Path], dict]) -> None:
    try:
        with _connect.connect(s) as conn:
            undone = sync_board(conn, board, record, read)
        if undone:
            _report("refused", board, "left", "; ".join(undone), f"registry agents of board {board!r}: {'; '.join(undone)}")
    except Exception as e:      # noqa: BLE001  (the class only: a driver's text can hold the connection string)
        _report("error", board, "failed", _store.why(e), f"registry agents mirror of board {board!r} failed ({_store.why(e)}): {REPAIR}")


def differences(rows: dict[str, Row], board: str, entries: dict) -> list[str]:
    """One phrase for each agent whose board or project in the table (`rows`) is not what `board`'s record (`entries`) gives; [] when they agree."""
    said = lambda row: "no row" if row is None else f"{row[0]}/{row[1]}"
    recorded = {n: (board, i) for n, i in agents_of(entries)}
    held = {n for n, (b, i) in rows.items() if b == board and (i is not None or n in recorded)}
    return [f"{n}: record {said(recorded.get(n)) if n in recorded else 'does not list it'}, table {said(rows.get(n))}"
            for n in sorted(held | set(recorded)) if recorded.get(n) != rows.get(n)]


def loose() -> list[str]:
    """The names of this board's project-less agents, from the reader's file; [] without a usable [registry_database], under a config that names no board, or with no file of this board."""
    try:
        if _connect.settings() is None:
            return []
        doc = json.loads(_cfg.state(LOOSE_FILE).read_text(encoding="utf-8"))
        return [n for n in doc["agents"] if isinstance(n, str)] if doc["board"] == own_board() else []
    except (OSError, ValueError, KeyError, TypeError):
        return []


def _keep(board: str, names: list[str]) -> None:
    """Make the reader's file say `names` for `board`; a board that never had a project-less agent gets no file."""
    path = _cfg.state(LOOSE_FILE)
    body = json.dumps({"board": board, "agents": names})
    try:
        old = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        old = ""
    if old == body or (not old and not names):
        return
    tmp = path.with_name(f".{LOOSE_FILE}.{os.getpid()}.tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(body, encoding="utf-8")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


_reader: threading.Thread | None = None
_starting = threading.Lock()                             # of two publishes at once, one starts the reader


@dataclass
class _Said:
    found: tuple[str, ...] = ()             # what the last pass of this kind found
    written: bool = False                   # and whether it is written down


_differs, _failed = _Said(), _Said()        # apart, so that a failed read does not forget that a difference is already written down


def check(record: Path, read: Callable[[Path], dict]) -> threading.Thread | None:
    """What a publish of the roster calls (see the head). Returns the thread that reads; None without a usable [registry_database], under a config that names no board, or while the last read still runs."""
    global _reader
    try:
        s = _connect.settings()
        board = own_board() if s else None
        if not board:
            return None
        s = dataclasses.replace(s, timeout=min(s.timeout, DATABASE_SECONDS))
        with _starting:
            if _reader is not None and _reader.is_alive():
                return None
            _reader = threading.Thread(target=_compare, args=(s, board, record, read), name="registry-agents-check", daemon=True)
            _reader.start()
            return _reader
    except Exception as e:      # noqa: BLE001  (nothing here may stop a publish)
        log.error("registry agents were not checked (%s)", type(e).__name__)
        return None


def _cut(sock: socket.socket) -> None:
    with contextlib.suppress(OSError):
        sock.shutdown(socket.SHUT_RDWR)


def _read_rows(s: _connect.Settings) -> dict[str, Row] | None:
    """The table's rows (None below migration 0005), over a connection that is cut after READ_SECONDS: the server's statement_timeout does not end a wait for a server that stopped answering."""
    with _connect.connect(s) as conn:
        with socket.socket(fileno=os.dup(conn.fileno())) as sock:
            timer = threading.Timer(READ_SECONDS, _cut, (sock,))
            timer.daemon = True
            timer.start()
            try:
                return rows_of(conn) if has_table(conn) else None
            finally:
                timer.cancel()
                timer.join()


def _twice(said: _Said, found: list[str], board: str, outcome: str, reason: str) -> None:
    """Write `found` down once a second pass in a row agrees: a save that is between its record and its rows is no difference."""
    again = tuple(found) == said.found
    if found and again and not said.written:
        why = "; ".join(found)
        _report(outcome, board, reason, why, f"registry agents of board {board!r}: {why}", event="registry_agents_check")
    said.found, said.written = tuple(found), bool(found) and again


def _compare(s: _connect.Settings, board: str, record: Path, read: Callable[[Path], dict]) -> None:
    global _failed
    try:
        rows = _read_rows(s)
        if rows is None:
            return
        _keep(board, sorted(n for n, (b, i) in rows.items() if b == board and i is None))
        try:
            entries = read(record)
        except FileNotFoundError:           # a board that has no record yet records no agent
            entries = {}
        found = differences(rows, board, entries)
    except Exception as e:      # noqa: BLE001  (the class only, as in `_run`)
        _twice(_failed, [f"not read ({_store.why(e)})"], board, "error", "failed")
        return
    _failed = _Said()
    _twice(_differs, found, board, "refused", "differs")
