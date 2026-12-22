"""tools/registry_agents_backfill.py: fill the registry's `agents` table (migration 0005) from each board's project record.

    uv run --extra server python -m stackshot.tools.registry_agents_backfill            DRY RUN (the default): reads the database and the boards' files, writes nothing
    uv run --extra server python -m stackshot.tools.registry_agents_backfill --apply    inserts, updates and deletes rows of `agents` in one transaction

Run it under the front door's config, the one with the [frontdoor] table, which reaches every other board under [board_create] boards_dir; any other config is refused. A row is an agent that the record of a board lists on a project
that is not archived: its name, that board (as `boards` names it: [behind_frontdoor] board_name, else `main`, and each other board by its folder) and that project's id. The table follows the
records, so a row no record gives is deleted; a row of a board whose config was not read is left as it is, and a recorded name that differs only in case from such a row is a refusal.

The dry run also builds each board's roster.json and roles.json twice, in memory, in a process under that board's config: once from the records alone, then with each record's agents cut to
what the planned rows say. It compares board, project, role, front, keeper and surface of every agent, and prints how many cells differ. Nothing reads the table yet, so this is the proof
that the rows hold what the records say.

`--apply` refuses, and writes nothing, when: a board name has no `boards` row; a name is on two boards; an agent is on two projects (names are compared without case, as the table's index
does); a board folder or record is missing or cannot be read; a cell differs; or the database has no `agents` table. Exit: 0 done (dry run, or applied), 1 refused, 2 the database or the config cannot be read.
The database password is never printed.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from stackshot import paths as _paths
from stackshot.core import boards as _boards
from stackshot.core import config as _cfg
from stackshot.registry import connect as _connect
from stackshot.registry import store as _store
from stackshot.tools.registry_boards_backfill import home_name

VIEW_SECONDS = 300

Row = tuple[str, str | None]                 # (board, project)


class Refused(Exception):
    pass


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


def record_agents(path: Path) -> list[tuple[str, str]]:
    """(name, project id) of each agent of a project that is not archived; `Refused` when the file is missing, cannot be read or is not valid: an empty answer here would delete the board's rows."""
    from stackshot.projects import project_registry as _pr
    try:
        entries = _pr.parse(json.loads(path.read_text(encoding="utf-8")))
    except FileNotFoundError:
        raise Refused(f"a board has no project record ({path})") from None
    except (OSError, ValueError) as e:
        raise Refused(f"{path} cannot be read ({e})") from None
    return [(n, i) for i, e in entries.items() if e.get("status", "active") != "archived" for n in (e.get("agents") or {})]


def sources() -> list[Source]:
    """The home board and every board of [board_create] boards_dir, each with its record's agents."""
    another = str(_cfg.get("board_create", "main_state") or "").strip() and _boards.main_state_board() is not None
    if another or not isinstance(_cfg.get("frontdoor"), dict):
        # under a board's own config that board reads as the home one, so its rows would move and the rest be deleted
        raise Refused("this is not the front door's config (it has no [frontdoor] table, or [board_create] main_state names another board): run it under the front door's config")
    listed, skipped = _boards.listing()
    if skipped:
        raise Refused("a board cannot be read: " + "; ".join(f"{n}: {why}" for n, why in skipped))
    out = []
    for b in listed:
        name = home_name(_cfg.CFG) if b.main else b.name
        out.append(Source(name, str(_cfg.PATH) if b.main else b.config, record_agents(b.store / "project-record.json")))
    return out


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


def overlay(entries: dict, rows: dict[str, str]) -> dict:
    """The record's entries with each agents map cut to the agents the planned rows place there (`rows`: name -> project id, of one board). An archived entry, or one with no agents map,
    is as it is: the roster reads the first as gone and takes the second's agents from its page."""
    out = {}
    for i, e in entries.items():
        if "agents" not in e or e.get("status", "active") == "archived":
            out[i] = e
            continue
        kept = {n: a for n, a in e["agents"].items() if rows.get(n) == i}
        kept.update({n: {} for n, project in rows.items() if project == i and n not in kept})
        out[i] = {**e, "agents": kept}
    return out


def view(rows: dict[str, str] | None) -> dict[str, dict[str, Any]]:
    """{agent: {cell: value}} of the roster.json and roles.json this process's board would publish, from the files alone (`rows` None) or with the planned rows laid over the record.
    Writes nothing; sala is not asked, so no entry says whether its session is live."""
    from stackshot.anchors import anchors as _anc
    from stackshot.projects import project_registry as _pr
    if rows is not None:
        real = _pr.entries
        _pr.entries = lambda: overlay(real(), rows)
    ros = _pr.roster_build()
    roles = _anc.file_roles(_anc.registry(), None, {}, _pr.roster_build(others={}, renames={}), None)
    out: dict[str, dict[str, Any]] = {}
    for name, e in ros.to_json()["agents"].items():
        out[name] = {"roster board": e["board"], "roster front": e["front"], "roster surface": e["kind"],
                     "roster project": [(m["project"], m["id"], m["front"]) for m in e["projects"]],
                     "roster role": [(m["project"], [r for r in m["roles"] if r != "keeper"]) for m in e["projects"]],
                     "roster keeper": [m["project"] for m in e["projects"] if "keeper" in m["roles"]]}
    for name, e in roles.items():
        out.setdefault(name, {}).update({"roles role": e["role"], "roles project": e["project"], "roles keeper": e.get("keeper", False), "roles surface": e.get("surface", "")})
    return out


def view_of(source: Source, rows: dict[str, str] | None) -> dict[str, dict[str, Any]]:
    """`view` in a process of its own under the board's config, whose paths are read at import. It runs with STACKSHOT_READ_ONLY=1, which refuses only a write that calls readonly.guard()."""
    env = {**os.environ, "STACKSHOT_CONFIG": source.config, "STACKSHOT_READ_ONLY": "1", "PYTHONDONTWRITEBYTECODE": "1",
           "PYTHONPATH": os.pathsep.join([str(_paths.ROOT), *filter(None, [os.environ.get("PYTHONPATH")])])}
    done = subprocess.run([sys.executable, "-m", "stackshot.tools.registry_agents_backfill", "--view"], input=json.dumps(rows), capture_output=True,
                          text=True, env=env, cwd=str(_paths.ROOT), timeout=VIEW_SECONDS)
    if done.returncode != 0:
        raise Refused(f"the roster and roles of board {source.board!r} cannot be built: {done.stderr.strip()[-500:]}")
    return json.loads(done.stdout.splitlines()[-1])


def compare(found: list[Source], rows: dict[str, Row]) -> tuple[list[str], int, int]:
    """(one line per cell that differs, the agents compared, the agents shown with no row), over every board."""
    changed: list[str] = []
    seen = 0
    without: set[str] = set()
    for s in found:
        mine = {n: project for n, (board, project) in rows.items() if board == s.board and project is not None}
        before, after = view_of(s, None), view_of(s, mine)
        for name in sorted(set(before) | set(after)):
            a, b = before.get(name, {}), after.get(name, {})
            seen += 1
            if name not in rows:
                without.add(name)
            changed += [f"{s.board}: {name}: {cell}: {a.get(cell)!r} -> {b.get(cell)!r}" for cell in sorted(set(a) | set(b)) if a.get(cell) != b.get(cell)]
    return changed, seen, len(without)


def has_table(conn) -> bool:
    return conn.execute("SELECT to_regclass('public.agents')").fetchone()[0] is not None


def write(conn, p: Plan) -> None:
    """The plan's rows, in the transaction `conn` is in. What changes is deleted first, so a name that differs only in case from the row it replaces is no clash."""
    for name in [*p.delete, *p.update]:
        conn.execute("DELETE FROM agents WHERE name = %s", (name,))
    for name, (board, project) in [*p.insert.items(), *p.update.items()]:
        conn.execute("INSERT INTO agents (name, board, project) VALUES (%s, %s, %s)", (name, board, project))


def render(p: Plan) -> list[str]:
    out = [f"insert {n}: {b} {i}" for n, (b, i) in sorted(p.insert.items())]
    out += [f"update {n}: {b} {i}" for n, (b, i) in sorted(p.update.items())]
    out += [f"delete {n}" for n in sorted(p.delete)]
    out += [f"left as it is, its board was not read: {n}" for n in sorted(p.left)]
    return out + [f"refusal: {x}" for x in p.problems]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Fill the registry's agents table from the boards' project records (a dry run unless --apply).")
    ap.add_argument("--apply", action="store_true", help="write the rows (refused on any refusal line or changed cell)")
    ap.add_argument("--view", action="store_true", help=argparse.SUPPRESS)        # one board's cells, for `view_of`
    a = ap.parse_args(argv)
    if a.view:
        print(json.dumps(view(json.load(sys.stdin))))
        return 0
    s = _connect.settings()
    if s is None:
        print("registry_agents_backfill: the config has no [registry_database] with a host and a password_file", file=sys.stderr)
        return 2
    try:
        found = sources()
        # built before the transaction: a registry writer waits for the state row only as long as the rows take to write
        changed, seen, without = compare(found, plan(found, {}, set()).rows)
        with _connect.connect(s) as conn:
            with conn.transaction():
                if a.apply:
                    conn.execute("SELECT 1 FROM registry_state WHERE id = 1 FOR UPDATE")
                else:
                    conn.execute("SET TRANSACTION READ ONLY ISOLATION LEVEL REPEATABLE READ")
                table = has_table(conn)
                current = {n: (b, i) for n, b, i in conn.execute("SELECT name, board, project FROM agents").fetchall()} if table else {}
                boards = {n for n, in conn.execute("SELECT name FROM boards").fetchall()}
                p = plan(found, current, boards)
                for line in render(p) + [f"changed: {c}" for c in changed]:
                    print(line)
                print(f"records: {len(found)} boards, {len(p.rows)} agents; {seen} agent views compared, {without} shown agents have no row")
                print(f"insert {len(p.insert)}, update {len(p.update)}, delete {len(p.delete)}, changed cells {len(changed)}, refusals {len(p.problems)}")
                if not a.apply:
                    if not table:
                        print("the database has no agents table yet: run tools/registry_provision.py --migrate before --apply")
                    print("dry run: nothing was written; --apply writes the rows in one transaction")
                    return 0
                if not table:
                    print("registry_agents_backfill: the database has no agents table: run tools/registry_provision.py --migrate first", file=sys.stderr)
                    return 1
                if p.problems or changed:
                    print("registry_agents_backfill: refused, nothing was written: fix what the lines above name first", file=sys.stderr)
                    return 1
                write(conn, p)
        print(f"applied: {len(p.insert)} inserted, {len(p.update)} updated, {len(p.delete)} deleted")
        return 0
    except Refused as e:
        print(f"registry_agents_backfill: nothing was written ({e})", file=sys.stderr)
        return 1
    except Exception as e:      # noqa: BLE001  (an unreachable database, a bad password file, a missing driver: the class, never a connection string)
        print(f"registry_agents_backfill: nothing was written ({_store.why(e)})", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
