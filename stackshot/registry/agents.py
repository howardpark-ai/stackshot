"""agents.py: the rows of the registry's `agents` (migrations 0005, 0007) and `projects` (0006) tables: the one rule that derives them from a project record, their two writers and the roster's reader.

    agents_of(entries)     (name, project id) of each agent of a project that is not archived
    marks_of(entries)      {name: Mark} of those agents: role, keeper flag, the sub-pages kept
    plan(found, current, boards, projects, marks)
                           the change from the tables' rows to what the records of `found` give; write(conn, plan) makes it in the caller's transaction
    add(conn, name, board), remove(conn, name)
                           the writer of a project-less row (tools/registry_agents_backfill.py --add, --remove)
    laid()                 (this board's rows, its project-less agents, the names other boards' rows hold) from the local copy of the table, for the next roster
    marked()               {name: Mark} of this board's written rows, from the same copy
    overlay(entries, rows) the record's entries with each agents map made what `rows` place there, with the facts of `marks`
    lay_pages(entries, marks)  the record's entries with each `page_keepers` map made what `marks` say
    loose_refusal(name)    why a verb must not list `name` on this board: another board holds it as a project-less agent
    name_of(b)             the name `boards` has for a board, for both writers
    mirror(record, read)   what a board's record save does (projects/projects.py write_atomic): that board's rows are made what its record gives, in one transaction
    check(record, read)    what a publish of the roster does (projects/project_registry.py _roster_sync): that board's rows are read and held against its record

The backfill (tools/registry_agents_backfill.py) takes every board at once and refuses as a whole on any conflict. The mirror takes one board and never touches a row another board holds: a name another
board holds, or one the record lists on two projects, is left as the table has it. A record with no project entries changes nothing. A project-less row (`project` NULL) comes from no record: neither writer deletes or changes it, whatever a record lists. A name that leaves this board's record goes to the one other board whose record lists it (that board's own save left it
alone while this one held the row). It never raises and never holds the save longer than WAIT_SECONDS. A name left as it is, and a failure, is one log line and one `registry_agents_mirror` line in the
access log (core/access_log.py), and `python -m stackshot.tools.registry_agents_backfill --apply` repairs the table.

`projects` holds every project of every record, archived ones too, with the board whose record holds it; a foreign key keeps an agent's project on the agent's board. A project another board's row holds is
left as the table has it, and so are its agents.

The roster and roles files take each agent's board and project from the table, and from migration 0007 its role (front is one), keeper flag and kept sub-pages; surface and mandate line stay the record's, as do the
project records' agent lists, which the writers read. A row whose facts no writer has written (`keeper` NULL) leaves them to the record. No build asks the database: the mirror and the reader keep this
board's rows, its project-less agents and the names other boards' rows hold in `<state>/registry-agents.json`, and a build reads that copy. A recorded name with no row on any board stays where the record has it.
The record answers alone when there is no copy of this board, when it holds no row on a project,
when it is older than `[registry_snapshot] max_age_seconds` (the database unreadable that long; 0 turns the copy off), and while it is marked `behind`: a save marks it before it writes the rows, and the mark
stays after a failed mirror or a name left as it was, until a mirror succeeds or the reader finds the table and the record agree. A store copied or pulled without a save makes no mark, so there the
table answers until the next save or backfill; the difference is logged. The reader runs beside the publish (never waited for), so a publish never waits on the database. A difference, or a failed
read, that two passes in a row find the same is one log line and one `registry_agents_check` line.
"""
from __future__ import annotations

import contextlib
import dataclasses
import fcntl
import json
import logging
import os
import socket
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, NamedTuple

from stackshot.core import access_log as _access
from stackshot.core import boards as _boards
from stackshot.core import config as _cfg
from stackshot.core import registry_snapshot as _snapshot
from stackshot.registry import connect as _connect
from stackshot.registry import store as _store

log = logging.getLogger("stackshot.registry")

DATABASE_SECONDS = 2.0      # the longest the mirror waits for a connection, a statement or a lock
WAIT_SECONDS = 3.0          # the longest a record save waits for the mirror, a stalled socket included
READ_SECONDS = 10.0         # the longest the reader's connection stays open: after it the socket is cut, so a stalled server never holds the next check
COPY_FILE = "registry-agents.json"
REPAIR = "run `python -m stackshot.tools.registry_agents_backfill --apply` to repair the table"

Row = tuple[str, str | None]                 # (board, project)


class Mark(NamedTuple):
    role: str | None                         # front, lead, builder, or none
    keeper: bool                             # the project's keeper flag
    pages: tuple[str, ...]                   # the sub-pages whose `page_keepers` mark names the agent, sorted


@dataclass
class Source:
    board: str                               # as `boards` names it
    config: str                              # the toml the board runs with
    agents: list[tuple[str, str]]            # (name, project id) in the record's order
    projects: list[str] = field(default_factory=list)      # every project id of the record
    marks: dict[str, Mark] = field(default_factory=dict)


@dataclass
class Plan:
    rows: dict[str, Row]                     # what the records give: name -> (board, project)
    insert: dict[str, Row] = field(default_factory=dict)
    update: dict[str, Row] = field(default_factory=dict)
    delete: list[str] = field(default_factory=list)
    left: list[str] = field(default_factory=list)          # rows of a board that was not read
    problems: list[str] = field(default_factory=list)
    kept: list[str] = field(default_factory=list)          # recorded names a project-less row holds
    projects: dict[str, str] = field(default_factory=dict)  # project id -> board, new or moved rows of `projects`
    drop: list[str] = field(default_factory=list)          # project rows of a board that was read, which no record holds
    marks: dict[str, Mark] = field(default_factory=dict)   # the rows whose role, keeper or pages are to be written


def agents_of(entries: dict) -> list[tuple[str, str]]:
    """(name, project id) of each agent of a project that is not archived, from the record's parsed project entries."""
    return [(n, i) for i, e in entries.items() if e.get("status", "active") != "archived" for n in (e.get("agents") or {})]


def _flags(agent: dict) -> tuple[str | None, bool]:
    return agent.get("role") or None, agent.get("keeper") is True


def marks_of(entries: dict) -> dict[str, Mark]:
    """{name: Mark} of the agents `agents_of` lists, from the record's parsed project entries."""
    pages: dict[str, set[str]] = {}
    for e in entries.values():
        for page, name in (e.get("page_keepers") or {}).items():
            pages.setdefault(name, set()).add(page)
    return {n: Mark(*_flags(entries[i]["agents"][n]), tuple(sorted(pages.get(n, ())))) for n, i in agents_of(entries)}


def _marked_as(agent: dict, mark: Mark | None) -> dict:
    """The record's `agent` with the role and keeper flag of `mark`; itself where they agree, so a record's own wording of a flag stands."""
    if mark is None or _flags(agent) == (mark.role, mark.keeper):
        return agent
    out = {k: v for k, v in agent.items() if k not in ("role", "keeper", "front")}
    if mark.role:
        out["role"] = mark.role
    if mark.keeper:
        out["keeper"] = True
    return out


def lay_pages(entries: dict, marks: dict[str, Mark]) -> dict:
    """The record's entries with each `page_keepers` value made what `marks` say: a page goes to the written agent that keeps it, and leaves a written agent that does not. `entries` itself when nothing differs.
    A page no record entry names stays unmarked: the table does not say which entry holds it."""
    holder = {page: n for n, m in marks.items() for page in m.pages}
    out, changed = {}, False
    for i, e in entries.items():
        held = e.get("page_keepers") or {}
        new = {}
        for page, name in held.items():
            if name not in marks or page not in marks[name].pages:
                name = holder.get(page, None if name in marks else name)
            if name is not None:
                new[page] = name
        if new != held:
            e, changed = {**e, "page_keepers": new}, True
        out[i] = e
    return out if changed else entries


def overlay(entries: dict, rows: dict[str, str], kept: frozenset[str] = frozenset(), marks: dict[str, Mark] | None = None) -> dict:
    """The record's entries with each agents map cut to the agents `rows` place there (name -> project id, of one board) and those `rows` add; a name in `kept` stays where the record has it. An
    archived entry, or one with no agents map, is as it is: the roster reads the first as gone and takes the second's agents from its page."""
    out = {}
    for i, e in entries.items():
        if "agents" not in e or e.get("status", "active") == "archived":
            out[i] = e
            continue
        agents = {n: a for n, a in e["agents"].items() if rows.get(n) == i or n in kept}
        agents.update({n: {} for n, project in rows.items() if project == i and n not in agents})
        agents = {n: a if n in kept else _marked_as(a, (marks or {}).get(n)) for n, a in agents.items()}
        out[i] = {**e, "agents": agents}
    return out


def unheld(entries: dict, rows: dict[str, str], loose: list[str], away: list[str]) -> frozenset[str]:
    """The recorded names the table cannot place on a project: one with no row on any board (`rows` of this board, `away` the names other boards hold: a lost row is no removal, which a save writes to both),
    one with a project-less row, one listed twice, a padded or empty one."""
    listed = [n for n, _i in agents_of(entries)]
    folded = [n.lower() for n in listed]
    lone = {n.lower() for n in loose}
    held = lone | {n.lower() for n in rows} | {n.lower() for n in away}
    return frozenset(n for n in listed if n.lower() not in held or n.lower() in lone or folded.count(n.lower()) > 1 or n != n.strip() or not n)


def plan(found: list[Source], current: dict[str, Row], boards: set[str], projects: dict[str, str] | None = None, marks: dict[str, Mark] | None = None) -> Plan:
    """The change from `current` (the rows of `agents`), `projects` ({id: board}, None below migration 0006) and `marks` ({name: Mark} of the written rows, None below 0007) to what `found` gives; `boards`
    are the names `boards` holds."""
    p = Plan({})
    held: dict[str, list[tuple[str, str, str]]] = {}            # folded name -> (name, board, project) of each place a record lists it
    for s in found:
        if (s.agents or (projects is not None and s.projects)) and s.board not in boards:
            p.problems.append(f"board {s.board!r} has {'agents' if s.agents else 'projects'} and no row in `boards`")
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
    if marks is not None:
        given = {n: m for s in found for n, m in s.marks.items()}
        p.marks = {n: m for n, m in given.items() if n.lower() not in without and (n in p.insert or n in p.update or marks.get(n) != m)}      # a changed row is deleted and inserted again
    if projects is not None:
        _plan_projects(p, found, projects, {current[n][1] for n in p.left})
    return p


def _plan_projects(p: Plan, found: list[Source], current: dict[str, str], stuck: set) -> None:
    on: dict[str, list[str]] = {}
    for s in found:
        for i in s.projects:
            on.setdefault(i, []).append(s.board)
    read = {s.board for s in found}
    for i, at in on.items():
        held = current.get(i)
        if len(set(at)) > 1 or (i in stuck and held not in read and held != at[0]):
            p.problems.append(f"a project on two boards: {i} on {', '.join(sorted({*at, *([held] if held else [])}))}")
        elif held != at[0]:
            p.projects[i] = at[0]
    p.drop = sorted(i for i, board in current.items() if board in read and i not in on)


def has_table(conn) -> bool:
    return conn.execute("SELECT to_regclass('public.agents')").fetchone()[0] is not None


def rows_of(conn) -> dict[str, Row]:
    return {n: (b, i) for n, b, i in conn.execute("SELECT name, board, project FROM agents").fetchall()}


def has_marks(conn) -> bool:
    return conn.execute("SELECT 1 FROM pg_attribute WHERE attrelid = to_regclass('public.agents') AND attname = 'keeper_pages' AND NOT attisdropped").fetchone() is not None


def marks_in(conn) -> dict[str, Mark] | None:
    """{name: Mark} of the rows a writer has written; None below migration 0007."""
    if not has_marks(conn):
        return None
    return {n: Mark(r, k, tuple(sorted(p))) for n, r, k, p in conn.execute("SELECT name, role, keeper, keeper_pages FROM agents WHERE keeper IS NOT NULL").fetchall()}


def has_projects(conn) -> bool:
    return conn.execute("SELECT to_regclass('public.projects')").fetchone()[0] is not None


def projects_of(conn) -> dict[str, str]:
    return dict(conn.execute("SELECT id, board FROM projects").fetchall())


def write(conn, p: Plan) -> None:
    """The plan's rows, in the transaction `conn` is in. What changes is deleted first, so a name that differs only in case from the row it replaces is no clash."""
    for name in [*p.delete, *p.update]:
        conn.execute("DELETE FROM agents WHERE name = %s", (name,))
    for i in p.drop:                                        # a row left as it was keeps its project's row
        conn.execute("DELETE FROM projects WHERE id = %s AND NOT EXISTS (SELECT 1 FROM agents WHERE project = %s)", (i, i))
    for i, board in p.projects.items():
        conn.execute("INSERT INTO projects (id, board) VALUES (%s, %s) ON CONFLICT (id) DO UPDATE SET board = EXCLUDED.board", (i, board))
    for name, (board, project) in [*p.insert.items(), *p.update.items()]:
        conn.execute("INSERT INTO agents (name, board, project) VALUES (%s, %s, %s)", (name, board, project))
    for name, m in p.marks.items():
        conn.execute("UPDATE agents SET role = %s, keeper = %s, keeper_pages = %s WHERE name = %s", (m.role, m.keeper, list(m.pages), name))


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
        held = projects_of(conn) if has_projects(conn) else None
        if board not in boards:
            if agents or (held is not None and entries):
                raise _store.NotReady(f"board {board!r} has no row in `boards`")
            return []
        if not entries:                         # a lost record file, then a save that only mints ids: not the removal of every agent
            return ["the record has no project entries, so no row is deleted"] if any(b == board and i for b, i in current.values()) else []
        elsewhere = {n.lower() for n, (b, i) in current.items() if b != board or i is None}
        listed = [n.lower() for n, _i in agents]
        skip = elsewhere | {n.lower() for n, _i in agents if listed.count(n.lower()) > 1 or n != n.strip() or not n}
        foreign = {i: b for i, b in (held or {}).items() if i in entries and b != board}
        skip |= {n.lower() for n, i in agents if i in foreign}
        mine = {n: row for n, row in current.items() if row[0] == board and n.lower() not in skip}
        undone = [f"{n} is left as it is (on another board, listed twice, held by a project-less row, or on a project of another board)" for n in sorted({n for n, _i in agents if n.lower() in skip})]
        undone += [f"project {i} is on board {b}, not on this one: {REPAIR}" for i, b in sorted(foreign.items())]
        given = {n: m for n, m in marks_of(entries).items() if n.lower() not in skip}
        p = plan([Source(board, "", [(n, i) for n, i in agents if n.lower() not in skip], [i for i in entries if i not in foreign], given)], mine, {board},
                 None if held is None else {i: b for i, b in held.items() if b == board}, marks_in(conn))
        gone = {n.lower() for n in mine if n.lower() not in listed}
        if gone:
            found, unread = listed_elsewhere(gone, read)
            for low in sorted(gone):
                places = found.get(low, [])
                if len(places) == 1 and places[0][1] in boards and places[0][0] == places[0][0].strip():
                    name, other, project = places[0]
                    if held is not None and held.get(project, other) != other:
                        undone.append(f"{low} has no row (project {project} of board {other} is on board {held[project]})")
                        continue
                    p.insert[name] = (other, project)
                    if held is not None and project not in held:
                        p.projects[project] = other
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
        with contextlib.suppress(OSError):
            _mark(board)                # the record is newer than the copy until the rows are written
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
            before = _text()
            if not undone and has_table(conn):
                if not _keep(board, before, *_of(rows_of(conn), board, marks_in(conn)), agreed=True):
                    _mark(board)        # another writer was here: which rows are newer is not known
            else:
                _mark(board)
        if undone:
            _report("refused", board, "left", "; ".join(undone), f"registry agents of board {board!r}: {'; '.join(undone)}")
    except Exception as e:      # noqa: BLE001  (the class only: a driver's text can hold the connection string)
        with contextlib.suppress(OSError):
            _mark(board)                # a save beside this one may have cleared this save's mark
        _report("error", board, "failed", _store.why(e), f"registry agents mirror of board {board!r} failed ({_store.why(e)}): {REPAIR}")


def differences(rows: dict[str, Row], board: str, entries: dict, marks: dict[str, Mark] | None = None) -> list[str]:
    """One phrase for each agent whose board or project in the table (`rows`), or whose written role, keeper flag or pages (`marks`), is not what `board`'s record (`entries`) gives; [] when they agree."""
    said = lambda row: "no row" if row is None else f"{row[0]}/{row[1]}"
    recorded = {n: (board, i) for n, i in agents_of(entries)}
    held = {n for n, (b, i) in rows.items() if b == board and (i is not None or n in recorded)}
    placed = [f"{n}: record {said(recorded.get(n)) if n in recorded else 'does not list it'}, table {said(rows.get(n))}"
              for n in sorted(held | set(recorded)) if recorded.get(n) != rows.get(n)]
    given = marks_of(entries)
    facts = lambda m: f"role {m.role or 'none'}, keeper {'yes' if m.keeper else 'no'}, pages {', '.join(m.pages) or 'none'}"
    return placed + [f"{n}: record {facts(given[n])}, table {facts(m)}" for n, m in sorted((marks or {}).items()) if n in given and recorded[n] == rows.get(n) and given[n] != m]


def _text() -> str:
    try:
        return _cfg.state(COPY_FILE).read_text(encoding="utf-8")
    except (OSError, ValueError):
        return ""


def _doc(text: str, board: str | None) -> dict:
    """The copy `text` holds when it is one of `board`, else {}."""
    try:
        doc = json.loads(text)
        return doc if doc["board"] == board and all(isinstance(n, str) for n in doc["agents"]) else {}
    except (ValueError, KeyError, TypeError):
        return {}


def laid() -> tuple[dict[str, str], list[str], list[str]]:
    """({name: project id} of this board's rows, the names of its project-less agents, the names other boards' rows hold) from the copy. The rows are {} wherever the record answers alone (see the head); without a usable
    [registry_database], or with no copy of this board, all are empty."""
    try:
        if _connect.settings() is None:
            return {}, [], []
        doc = _doc(_text(), own_board())
        if not doc:
            return {}, [], []
        rows = doc.get("rows")
        usable = rows and not doc.get("behind") and time.time() - float(doc["saved_at"]) <= _snapshot.max_age()
        return ({n: i for n, i in rows.items() if isinstance(i, str)} if usable else {}), list(doc["agents"]), list(doc.get("away", []))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {}, [], []


def marked() -> dict[str, Mark]:
    """{name: Mark} of this board's written rows from the copy; {} wherever the record answers alone (`laid`)."""
    rows = laid()[0]
    if not rows:
        return {}
    try:
        return {n: Mark(r, k, tuple(p)) for n, (r, k, p) in _doc(_text(), own_board()).get("marks", {}).items() if n in rows}
    except (ValueError, TypeError, AttributeError):
        return {}


def loose_refusal(name: str) -> str:
    """The refusal text for listing `name` on a project of this board when another board holds it as a project-less agent, which no record shows (`boards.one_board_refusal` reads records), else "". Read from the copy, never the
    database; a copy older than the maximum age says nothing. A personal board's user agent is never refused."""
    try:
        if _connect.settings() is None:
            return ""
        doc = _doc(_text(), own_board())
        if not doc or time.time() - float(doc["saved_at"]) > _snapshot.max_age():
            return ""
        at = next((b for n, b in doc.get("far", {}).items() if n.lower() == name.strip().lower()), "")
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return ""
    if not at or name.strip().casefold() in _boards.user_agents():
        return ""
    return (f"{name} is an agent of the board {at} with no project (a row of the registry), and an agent's project is on its own board: remove that row first "
            f"(`registry_agents_backfill --remove {name} --apply` under the front door's config), or pick another name")


@contextlib.contextmanager
def _locked():
    """The copy's path, held against another writer: only file work is done under it, never a wait for the database."""
    path = _cfg.state(COPY_FILE)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path.with_name(f".{COPY_FILE}.lock"), "a", encoding="utf-8") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield path


def _put(path: Path, doc: dict) -> None:
    tmp = path.with_name(f".{COPY_FILE}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        tmp.write_text(json.dumps(doc), encoding="utf-8")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def _mark(board: str) -> None:
    """Mark the copy behind the record; the stamp is new each time, so a writer that read before it sees a change."""
    with _locked() as path:
        doc = _doc(_text(), board) or {"board": board, "agents": []}
        _put(path, {**doc, "behind": time.time_ns()})


def _of(rows: dict[str, Row], board: str, marks: dict[str, Mark] | None) -> tuple[dict[str, str], list[str], list[str], dict[str, str], dict[str, list]]:
    """(the rows of `board` on a project, its project-less names, the names other boards' rows hold, {name: board} of the project-less among those, the facts of its written rows)."""
    mine = {n: i for n, (b, i) in rows.items() if b == board and i is not None}
    return (mine, sorted(n for n, (b, i) in rows.items() if b == board and i is None),
            sorted(n for n, (b, _i) in rows.items() if b != board),
            {n: b for n, (b, i) in rows.items() if b != board and i is None},
            {n: [m.role, m.keeper, list(m.pages)] for n, m in (marks or {}).items() if n in mine})


def _keep(board: str, before: str, rows: dict[str, str], loose: list[str], away: list[str], far: dict[str, str], marks: dict[str, list], agreed: bool) -> bool:
    """Write the copy of `board` unless it changed since `before` was read (→ False). `agreed` clears the behind mark. A board with nothing to hold gets no file."""
    with _locked() as path:
        if _text() != before:
            return False
        old = _doc(before, board)
        doc = {"board": board, "agents": loose, "rows": rows, "away": away, "far": far, "marks": marks, "saved_at": time.time()}
        if not agreed and old.get("behind"):
            doc["behind"] = old["behind"]
        same = old and {**old, "saved_at": None} == {**doc, "saved_at": None} and 0 <= doc["saved_at"] - float(old.get("saved_at") or 0) < _snapshot.RESTAMP_SECONDS
        if not same and (before or rows or loose):
            _put(path, doc)
        return True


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


def _read_rows(s: _connect.Settings) -> tuple[dict[str, Row], dict[str, Mark] | None] | None:
    """The table's rows and written facts (None below migration 0005), over a connection that is cut after READ_SECONDS: the server's statement_timeout does not end a wait for a server that stopped answering."""
    with _connect.connect(s) as conn:
        with socket.socket(fileno=os.dup(conn.fileno())) as sock:
            timer = threading.Timer(READ_SECONDS, _cut, (sock,))
            timer.daemon = True
            timer.start()
            try:
                return (rows_of(conn), marks_in(conn)) if has_table(conn) else None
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
        before = _text()                    # a save that writes the copy while this reads wins
        read_table = _read_rows(s)
        if read_table is None:              # below migration 0005: the record answers
            _keep(board, before, {}, _doc(before, board).get("agents", []), [], {}, {}, agreed=False)
            return
        rows, marks = read_table
        of = _of(rows, board, marks)
        current = _keep(board, before, *of, agreed=False)
        before = _text()
        try:
            entries = read(record)
        except FileNotFoundError:           # a board that has no record yet records no agent
            entries = {}
        found = differences(rows, board, entries, {n: m for n, m in (marks or {}).items() if n in of[0]})
        if current and not found:
            _keep(board, before, *of, agreed=True)
    except Exception as e:      # noqa: BLE001  (the class only, as in `_run`)
        _twice(_failed, [f"not read ({_store.why(e)})"], board, "error", "failed")
        return
    _failed = _Said()
    _twice(_differs, found, board, "refused", "differs")
