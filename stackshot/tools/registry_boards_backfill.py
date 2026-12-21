"""tools/registry_boards_backfill.py: fill in the kind and role of the registry's board links (stage 8 of the data model: boards are personal or shared, a personal board has one user, a shared board has an owner).

    uv run --extra server python -m stackshot.tools.registry_boards_backfill            DRY RUN (the default): reads the registry database and the boards' configs, writes nothing
    uv run --extra server python -m stackshot.tools.registry_boards_backfill --apply    writes `boards` and the kind and role of every member_boards row, in one transaction

It runs between migration 0003 (which adds the `boards` table and the nullable columns) and 0004 (which makes the kind required and adds the foreign keys):
    tools/registry_provision.py --migrate --through 3 ...   then this tool, dry run, then --apply   then   tools/registry_provision.py --migrate ...
The dry run also works before 0003 (it then has no `boards` table to read).

For each board name that member_boards or board_addresses holds:
  kind    the registry's own `boards` row when it has one (a second run changes nothing); else the board's own config (`[board] kind` of its folder under [board_create] boards_dir, and the home
          instance's through `config.board_kind`, named as the members file knows it: core/personal_boards.py `kinds_in`); else the board is `unmapped`.
  brain   a name ending in -brain (team-brain) is a board's brain access, not a board of its own: it takes its board's kind and roles, and is never counted as a personal board. A personal board's brain access may be held by that board's one user only; otherwise it counts among the personal boards with other than one user.
  role    a personal board's one user is its owner. On a shared board the user listed first in the registry (the lowest `members.ord`) is the owner and the others are members.
The table prints one line per board: board, kind, where the kind came from, the users with their role. A user's name is printed as the registry holds it, except a name that is an address (it is printed
as `member#<position>`): no address is printed, and never the database password. The last line is the summary:

    unmapped N, personal boards with other than one user M, users with other than one personal board K

`--apply` refuses unless all three are 0 (the line before it names the boards and users). It also refuses a database below schema 3, and takes the lock of `registry_state` so no writer runs beside it.
Exit: 0 done (dry run, or applied), 1 refused, 2 the database or the config cannot be read.
"""
from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass, field
from typing import Any

from stackshot.registry import connect as _connect
from stackshot.registry import store as _store


@dataclass
class BoardPlan:
    name: str
    kind: str | None = None                  # None: unmapped
    source: str = "unmapped"                 # "registry" | "board config" | "home instance" | "unmapped"
    users: list[tuple[str, int, str]] = field(default_factory=list)       # (member name, members.ord, role) in members.ord order


@dataclass
class Plan:
    boards: dict[str, BoardPlan]
    users: dict[str, int]                    # every member name -> members.ord
    unmapped: list[str] = field(default_factory=list)
    bad_personal: list[str] = field(default_factory=list)                 # personal boards with other than one user
    bad_users: list[str] = field(default_factory=list)                    # members with other than one personal board (a member's name, shown as `shown`)

    def clean(self) -> bool:
        return not (self.unmapped or self.bad_personal or self.bad_users)


def shown(name: str, ord_: int) -> str:
    """A member as the table says it: its name, or `member#<position>` for a name that is an address."""
    return f"member#{ord_}" if "@" in name else name


def plan(links: list[tuple[str, int, str]], members: dict[str, int], address_boards: list[str], registry_kinds: dict[str, str], config_kinds: dict[str, str], home: str) -> Plan:
    """The backfill the rows and the configs give. `links` is (member name, members.ord, board) of each member_boards row; `members` every member -> its position; `address_boards` the board names of
    board_addresses; `registry_kinds` what `boards` holds; `config_kinds` the boards' own configs' kinds; `home` the home instance's name in the members file."""
    names = sorted({b for _n, _o, b in links} | set(address_boards))
    boards = {b: BoardPlan(b) for b in names}
    for n, o, b in sorted(links, key=lambda x: (x[1], x[2])):
        boards[b].users.append((n, o, "member"))
    for b in sorted(boards, key=lambda x: _store.brain_stem(x) is not None):         # boards first, then their brains
        bp = boards[b]
        stem = _store.brain_stem(b)
        if b in registry_kinds:
            bp.kind, bp.source = registry_kinds[b], "registry"
        elif b in config_kinds:
            bp.kind, bp.source = config_kinds[b], "home instance" if b == home else "board config"
        elif stem is not None:                                      # a brain is no board of its own: it takes its board's kind
            sk = boards[stem].kind if stem in boards else registry_kinds.get(stem) or config_kinds.get(stem)
            if sk is not None:
                bp.kind, bp.source = sk, f"brain of {stem}"
        if bp.kind == "personal":
            bp.users = [(n, o, "owner") for n, o, _r in bp.users]
        elif bp.kind == "shared" and bp.users:
            sroles = {n: r for n, _o, r in boards[stem].users} if stem in boards else {}
            bp.users = [(n, o, sroles.get(n, "member")) for n, o, _r in bp.users]
            if not any(r == "owner" for _n, _o, r in bp.users):
                bp.users[0] = (bp.users[0][0], bp.users[0][1], "owner")
    out = Plan(boards, dict(members))
    out.unmapped = [b for b, bp in boards.items() if bp.kind is None]
    def bad(b: str, bp: BoardPlan) -> bool:
        stem = _store.brain_stem(b)
        if bp.kind != "personal":
            return False
        if stem is None:
            return len(bp.users) != 1
        own = boards[stem].users if stem in boards else []      # a brain access: nobody but its board's one user
        return len(bp.users) > 1 or bool(own and {n for n, _o, _r in bp.users} - {n for n, _o, _r in own})

    out.bad_personal = [b for b, bp in boards.items() if bad(b, bp)]
    held: dict[str, int] = {n: 0 for n in members}
    for b, bp in boards.items():
        if bp.kind == "personal" and _store.brain_stem(b) is None:
            for n, _o, _r in bp.users:
                held[n] = held.get(n, 0) + 1
    out.bad_users = [shown(n, members[n]) for n, c in held.items() if c != 1]
    return out


def render(p: Plan) -> list[str]:
    rows = [("board", "kind", "source", "users")]
    for b, bp in p.boards.items():
        rows.append((b, bp.kind or "-", bp.source, ", ".join(f"{shown(n, o)} ({r})" for n, o, r in bp.users) or "-"))
    width = [max(len(r[i]) for r in rows) for i in range(3)]
    out = ["  ".join(r[i].ljust(width[i]) for i in range(3)) + "  " + r[3] for r in rows]
    if p.unmapped:
        out.append("unmapped boards (no registry row and no config of their own): " + ", ".join(p.unmapped))
    if p.bad_personal:
        out.append("personal boards with other than one user: " + ", ".join(p.bad_personal))
    if held := [b for b in p.bad_personal if _store.brain_stem(b) is not None]:
        out.append("brain access of a personal board held by someone other than its user: " + ", ".join(held))
    if p.bad_users:
        out.append("users with other than one personal board: " + ", ".join(p.bad_users))
    out.append(f"unmapped {len(p.unmapped)}, personal boards with other than one user {len(p.bad_personal)}, users with other than one personal board {len(p.bad_users)}")
    return out


def home_name(cfg: dict[str, Any]) -> str:
    door = cfg.get("behind_frontdoor") if isinstance(cfg.get("behind_frontdoor"), dict) else {}
    name = door.get("board_name")
    if isinstance(name, str) and name.strip():
        return name.strip()
    from stackshot.core import boards as _boards
    return _boards.MAIN


def read_rows(conn) -> tuple[list[tuple[str, int, str]], dict[str, int], list[str], dict[str, str], int]:
    members = {n: o for n, o in conn.execute("SELECT name, ord FROM members").fetchall()}
    links = [(n, o, b) for n, o, b in conn.execute("SELECT m.name, m.ord, mb.board FROM member_boards mb JOIN members m ON m.id = mb.member_id").fetchall()]
    addresses = [b for (b,) in conn.execute("SELECT board FROM board_addresses").fetchall()]
    version = int(conn.execute("SELECT schema_version FROM registry_state WHERE id = 1").fetchone()[0])
    kinds = {n: k for n, k in conn.execute("SELECT name, kind FROM boards").fetchall()} if version >= _store.BOARDS_SCHEMA else {}
    return links, members, addresses, kinds, version


def apply(conn, p: Plan) -> int:
    """Write the plan in the transaction `conn` is in; the number of link rows changed."""
    n = 0
    for b, bp in p.boards.items():
        conn.execute("INSERT INTO boards (name, kind) VALUES (%s, %s) ON CONFLICT (name) DO NOTHING", (b, bp.kind))
        for name, _o, role in bp.users:
            cur = conn.execute("UPDATE member_boards SET kind = %s, role = %s WHERE board = %s AND member_id = (SELECT id FROM members WHERE name = %s)", (bp.kind, role, b, name))
            n += cur.rowcount
    return n


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Fill in the kind and role of the registry's board links (a dry run unless --apply).")
    ap.add_argument("--apply", action="store_true", help="write the kinds and roles (refused unless the summary line is all zeros)")
    a = ap.parse_args(argv)
    s = _connect.settings()
    if s is None:
        print("registry_boards_backfill: the config has no [registry_database] with a host and a password_file", file=sys.stderr)
        return 2
    from stackshot.core import config as _cfg
    try:
        with _connect.connect(s) as conn:
            with conn.transaction():
                if a.apply:
                    row = conn.execute("SELECT schema_version FROM registry_state WHERE id = 1 FOR UPDATE").fetchone()
                else:
                    conn.execute("SET TRANSACTION READ ONLY ISOLATION LEVEL REPEATABLE READ")
                    row = conn.execute("SELECT schema_version FROM registry_state WHERE id = 1").fetchone()
                links, members, addresses, kinds, version = read_rows(conn)
                p = plan(links, members, addresses, kinds, _store.config_kinds(), home_name(_cfg.CFG))
                for line in render(p):
                    print(line)
                if not a.apply:
                    print("dry run: nothing was written; --apply writes the kinds and roles in one transaction")
                    return 0
                if row is None or version < _store.BOARDS_SCHEMA:
                    print("registry_boards_backfill: the database is below schema 3: run tools/registry_provision.py --migrate --through 3 first", file=sys.stderr)
                    return 1
                if not p.clean():
                    print("registry_boards_backfill: refused, nothing was written: fix what the lines above name first", file=sys.stderr)
                    return 1
                n = apply(conn, p)
        print(f"applied: {len(p.boards)} boards, {n} member links; next: tools/registry_provision.py --migrate")
        return 0
    except Exception as e:      # noqa: BLE001  (an unreachable database, a bad password file, a missing driver, a rule the commit refused: the class, never a connection string)
        print(f"registry_boards_backfill: nothing was written ({_store.why(_store_rule(e) or e)})", file=sys.stderr)
        return 2


def _store_rule(e: BaseException) -> BaseException | None:
    said = _store._rule_text(e)
    return _store.RuleRefused(said) if said else None


if __name__ == "__main__":
    sys.exit(main())
