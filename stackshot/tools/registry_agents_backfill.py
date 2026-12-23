"""tools/registry_agents_backfill.py: fill the registry's `agents` (migrations 0005, 0007) and `projects` (0006) tables from each board's project record.

    uv run --extra server python -m stackshot.tools.registry_agents_backfill            DRY RUN (the default): reads the database and the boards' files, writes nothing
    uv run --extra server python -m stackshot.tools.registry_agents_backfill --apply    inserts, updates and deletes rows of `agents` and `projects` in one transaction
    uv run --extra server python -m stackshot.tools.registry_agents_backfill --add NAME --board BOARD [--apply]    writes the row of a project-less agent
    uv run --extra server python -m stackshot.tools.registry_agents_backfill --remove NAME [--apply]               deletes that row

A project-less agent has a board and no project, so no record holds it: `--add` is how its row is written and `--remove` how it goes. Both are a dry run without `--apply`. `--add` refuses a name
a record lists on a project, a name that has a row already (in any case of letters) and a board with no `boards` row. The backfill itself never deletes or changes such a row.

Run it under the front door's config, the one with the [frontdoor] table, which reaches every other board under [board_create] boards_dir; any other config is refused. A row is an agent that the record of a board lists on a project
that is not archived: its name, that board (as `boards` names it: [behind_frontdoor] board_name, else `main`, or another board's folder), that project's id and, from migration 0007, the agent's role (front is
one), keeper flag and the sub-pages its `page_keepers` marks name. The table follows the
records, so a row no record gives is deleted. From migration 0006 every project of every record, archived ones too, gets a `projects` row on that record's board; a row of a board whose config was not read is left as it is, and a recorded name that differs only in case from such a row is a refusal.

The dry run also builds each board's roster.json and roles.json twice, in memory, in a process under that board's config: once from the records alone, then with each record's agents cut to
what the planned rows say, facts included. It compares board, project, role, front, keeper and surface of every agent, and prints how many cells differ. This is the proof that the rows hold what the
records say.

`--apply` refuses, and writes nothing, when: a board name has no `boards` row; a name is on two boards; an agent is on two projects (names are compared without case, as the table's index
does); one project id is in two boards' records; a board folder or record is missing or cannot be read; a cell differs; or the database has no `agents` table. Exit: 0 done (dry run, or applied), 1 refused, 2 the database or the config cannot be read.
The database password is never printed.
"""
from __future__ import annotations

import argparse
import contextlib
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

from stackshot import paths as _paths
from stackshot.core import boards as _boards
from stackshot.core import config as _cfg
from stackshot.registry import agents as _agents
from stackshot.registry.agents import Mark, Plan, Row, Source, add, agents_of, has_projects, has_table, marks_in, marks_of, name_of, overlay, plan, projects_of, remove, rows_of, write
from stackshot.registry import connect as _connect
from stackshot.registry import store as _store

VIEW_SECONDS = 300

class Refused(Exception):
    pass


def record_read(path: Path) -> tuple[list[tuple[str, str]], list[str], dict[str, Mark]]:
    """((name, project id) of each agent of a project that is not archived, every project id, {name: Mark} of those agents); `Refused` when the file is missing, cannot be read or is not valid: an empty answer here would delete the board's rows."""
    from stackshot.projects import project_registry as _pr
    try:
        entries = _pr.parse(json.loads(path.read_text(encoding="utf-8")))
    except FileNotFoundError:
        raise Refused(f"a board has no project record ({path})") from None
    except (OSError, ValueError) as e:
        raise Refused(f"{path} cannot be read ({e})") from None
    return agents_of(entries), list(entries), marks_of(entries)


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
        out.append(Source(name_of(b), str(_cfg.PATH) if b.main else b.config, *record_read(b.store / "project-record.json")))
    return out


def view(rows: dict[str, str] | None, marks: dict[str, list] | None = None) -> dict[str, dict[str, Any]]:
    """{agent: {cell: value}} of the roster.json and roles.json this process's board would publish, from the files alone (`rows` None) or with the planned rows laid over the record.
    Writes nothing; sala is not asked, so no entry says whether its session is live."""
    from stackshot.anchors import anchors as _anc
    from stackshot.projects import project_registry as _pr
    planned = {n: Mark(r, k, tuple(p)) for n, (r, k, p) in (marks or {}).items()}
    _agents.marked = lambda: planned          # never the copy on disk: the cells compared are the files' against the planned rows'
    if rows is not None:
        real = _pr.entries
        _pr.entries = lambda: overlay(real(), rows, marks=planned)
    ros = _pr.roster_build(table=False)
    roles = _anc.file_roles(_anc.registry(), None, {}, _pr.roster_build(others={}, renames={}, table=False), None)
    out: dict[str, dict[str, Any]] = {}
    for name, e in ros.to_json()["agents"].items():
        out[name] = {"roster board": e["board"], "roster front": e["front"], "roster surface": e["kind"],
                     "roster project": [(m["project"], m["id"], m["front"]) for m in e["projects"]],
                     "roster role": [(m["project"], [r for r in m["roles"] if r != "keeper"]) for m in e["projects"]],
                     "roster keeper": [m["project"] for m in e["projects"] if "keeper" in m["roles"]]}
    for name, e in roles.items():
        out.setdefault(name, {}).update({"roles role": e["role"], "roles project": e["project"], "roles keeper": e.get("keeper", False), "roles surface": e.get("surface", "")})
    return out


def view_of(source: Source, rows: dict[str, str] | None, marks: dict[str, Mark] | None = None) -> dict[str, dict[str, Any]]:
    """`view` in a process of its own under the board's config, whose paths are read at import. It runs with STACKSHOT_READ_ONLY=1, which refuses only a write that calls readonly.guard()."""
    env = {**os.environ, "STACKSHOT_CONFIG": source.config, "STACKSHOT_READ_ONLY": "1", "PYTHONDONTWRITEBYTECODE": "1",
           "PYTHONPATH": os.pathsep.join([str(_paths.ROOT), *filter(None, [os.environ.get("PYTHONPATH")])])}
    done = subprocess.run([sys.executable, "-m", "stackshot.tools.registry_agents_backfill", "--view"], input=json.dumps([rows, marks]), capture_output=True,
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
        before, after = view_of(s, None), view_of(s, mine, {n: m for n, m in s.marks.items() if n in mine})
        for name in sorted(set(before) | set(after)):
            a, b = before.get(name, {}), after.get(name, {})
            seen += 1
            if name not in rows:
                without.add(name)
            changed += [f"{s.board}: {name}: {cell}: {a.get(cell)!r} -> {b.get(cell)!r}" for cell in sorted(set(a) | set(b)) if a.get(cell) != b.get(cell)]
    return changed, seen, len(without)


def render(p: Plan) -> list[str]:
    out = [f"insert {n}: {b} {i}" for n, (b, i) in sorted(p.insert.items())]
    out += [f"update {n}: {b} {i}" for n, (b, i) in sorted(p.update.items())]
    out += [f"delete {n}" for n in sorted(p.delete)]
    out += [f"facts {n}: role {m.role or 'none'}, keeper {'yes' if m.keeper else 'no'}, pages {', '.join(m.pages) or 'none'}" for n, m in sorted(p.marks.items())]
    out += [f"project {i}: {b}" for i, b in sorted(p.projects.items())]
    out += [f"drop project {i}" for i in p.drop]
    out += [f"left as it is, its board was not read: {n}" for n in sorted(p.left)]
    out += [f"left as it is, a project-less row holds the name: {n}" for n in p.kept]
    return out + [f"refusal: {x}" for x in p.problems]


class _Undo(Exception):
    pass


def one_row(s: _connect.Settings, name: str, board: str, apply: bool) -> int:
    """--add (with a `board`) and --remove (with ""): the change is made in a transaction that is rolled back without --apply."""
    from stackshot.projects.project_verbs import NAME_RE
    if board:
        if not NAME_RE.fullmatch(name):
            raise Refused(f"{name!r} is no agent name")
        listed = [f"{x.board}/{i}" for x in sources() for n, i in x.agents if n.lower() == name.lower()]
        if listed:
            raise Refused(f"a record lists {name} on a project ({', '.join(listed)})")
    said = f"add {name}: {board}, no project" if board else f"remove {name}"
    with _connect.connect(s) as conn:
        with contextlib.suppress(_Undo), conn.transaction():
            conn.execute("SELECT 1 FROM registry_state WHERE id = 1 FOR UPDATE")
            if not has_table(conn):
                raise Refused("the database has no agents table: run tools/registry_provision.py --migrate first")
            why = add(conn, name, board) if board else remove(conn, name)
            if why:
                raise Refused(why)
            if not apply:
                raise _Undo
    print(said if apply else f"{said}\ndry run: nothing was written; --apply writes it")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Fill the registry's agents table from the boards' project records (a dry run unless --apply).")
    ap.add_argument("--apply", action="store_true", help="write the rows (refused on any refusal line or changed cell)")
    one = ap.add_mutually_exclusive_group()
    one.add_argument("--add", metavar="NAME", help="write the row of a project-less agent (with --board)")
    one.add_argument("--remove", metavar="NAME", help="delete the row of a project-less agent")
    ap.add_argument("--board", default="", help="the board of --add, as `boards` names it")
    ap.add_argument("--view", action="store_true", help=argparse.SUPPRESS)        # one board's cells, for `view_of`
    a = ap.parse_args(argv)
    if bool(a.board) != bool(a.add):
        ap.error("--add and --board go together")
    if a.view:
        print(json.dumps(view(*json.load(sys.stdin))))
        return 0
    why = _cfg.record_host_refusal("python3 ~/stackshot/stackshot/tools/registry_agents_backfill.py", sys.argv[1:] if argv is None else argv)
    if why:
        print(f"registry_agents_backfill: {why}", file=sys.stderr)
        return 1
    s = _connect.settings()
    if s is None:
        print("registry_agents_backfill: the config has no [registry_database] with a host and a password_file", file=sys.stderr)
        return 2
    try:
        if a.add or a.remove:
            return one_row(s, a.add or a.remove, a.board, a.apply)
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
                current = rows_of(conn) if table else {}
                boards = {n for n, in conn.execute("SELECT name FROM boards").fetchall()}
                projects = projects_of(conn) if has_projects(conn) else None
                marks = marks_in(conn) if table else None
                p = plan(found, current, boards, projects, marks)
                for line in render(p) + [f"changed: {c}" for c in changed]:
                    print(line)
                print(f"records: {len(found)} boards, {len(p.rows)} agents; {seen} agent views compared, {without} shown agents have no row")
                print(f"insert {len(p.insert)}, update {len(p.update)}, delete {len(p.delete)}, changed cells {len(changed)}, refusals {len(p.problems)}")
                print("the database has no projects table (migration 0006)" if projects is None else f"projects to write {len(p.projects)}, to drop {len(p.drop)}")
                print("the database has no role, keeper and pages columns (migration 0007)" if marks is None else f"agent facts to write {len(p.marks)}")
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
        print(f"applied: {len(p.insert)} inserted, {len(p.update)} updated, {len(p.delete)} deleted, facts of {len(p.marks)} written")
        return 0
    except Refused as e:
        print(f"registry_agents_backfill: nothing was written ({e})", file=sys.stderr)
        return 1
    except Exception as e:      # noqa: BLE001  (an unreachable database, a bad password file, a missing driver: the class, never a connection string)
        print(f"registry_agents_backfill: nothing was written ({_store.why(e)})", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
