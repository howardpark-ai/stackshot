"""store.py: the registry's rows, read and written (stage 4: the database as the write target).

The data shape. A registry is `Registry(members, addresses)`:

    members     [(name, entry)] in the members file's order. An entry is the object the file holds for a member, in one canonical form:
                {"boards": [...], "aliases": [...] (only when there are some), "emails": [...] (only when there are some), **extra}
                where `extra` is every other key of the entry (an `invited` object, for one the board registered), kept whole as JSON.
    addresses   {board id: address}, as board-addresses.json holds it.

    read(conn)                the registry as the rows hold it (one consistent read when the connection is in a transaction)
    entry_of(...)             the canonical entry of its parts;  parts_of(entry) its parts back, cleaned as the rows need them
    writing(s=None, need_loaded=True)
                              a context manager: one connection, one transaction, the `registry_state` row locked for its length (so two writers wait for one another, and a reader is never
                              blocked), yielding a `Writer`. The transaction commits when the block ends and rolls back when it raises. `NotReady` when the tables lack the stage 4 migration, or (with
                              `need_loaded`) when the database is not loaded: a write into a database nobody loaded would export a registry of one entry over the files.
    Writer.read()             the registry, under the lock;  put_members(pairs) and put_addresses(map) replace one half;  mark_loaded() sets `registry_state.loaded`

Boards and roles (schema 3, stage 8). From migration 0003 on, `boards` holds each board's kind ("personal" or "shared") and each member_boards row its kind and role ("owner" or "member"). `Registry.kinds`
({board: kind}) and `Registry.roles` ({(member, board): role}) carry them; the files hold neither, so the comparison with the files (exchange.py) is still about what the files hold. A write keeps the roles the
rows had and the kind a board has; a board the registry does not know yet takes the kind its own config gives (`plan_boards`), and is refused when no config says. A shared board with members always has an owner (a new
board's first listed member is it), a personal board has one user and a user has one personal board: a change that breaks one of them raises `RuleRefused`, whose text is plain, before a row is written.
Until the backfill has run (a link with no kind, `backfilled`) the writer asks no config: a board with no `boards` row gets no kind, no role and no row, and no rule, so the same write gives the same rows under any board's config.
Below schema 3 the writer works as it did.

A write replaces the half it touches whole (delete, then insert in the new order), so the rows are what the caller passed, in its order, and never a merge. The driver is imported at the call
(the base install has none), and a password never reaches a message: a failure is reported by its class.
"""
from __future__ import annotations

import contextlib
from dataclasses import dataclass, field
from typing import Any, Callable, Iterator

from stackshot.core import board_names as _board_names
from stackshot.registry import connect as _connect

SCHEMA = 2                      # the migration that holds `members.extra`: a database below it cannot be written
BOARDS_SCHEMA = 3               # the migration that holds `boards` and the kind and role of a member_boards row: from it on the writer and the reader keep them
WRITE_SECONDS = 5.0             # a write waits this long for a connection, a statement or the lock of another writer

Pairs = list[tuple[str, dict]]
PARTS = ("boards", "aliases", "emails")


class NotReady(Exception):
    """The database cannot take a write now; the message says what to do (it never holds a password or an address)."""


class RuleRefused(Exception):
    """A change the board rules refuse (a shared board left with no owner, a second user on a personal board, a second personal board for a user); the text is plain and holds no address."""


@dataclass
class Registry:
    members: Pairs = field(default_factory=list)
    addresses: dict[str, str] = field(default_factory=dict)
    kinds: dict[str, str] = field(default_factory=dict)                         # {board: kind}; empty below schema 3
    roles: dict[tuple[str, str], str] = field(default_factory=dict)             # {(member, board): role}; empty below schema 3


def _texts(v: Any, lower: bool = False) -> list[str]:
    """The strings of a list, white space trimmed, none empty, no repeat (lower case when asked)."""
    out: list[str] = []
    for x in v if isinstance(v, list) else ():
        if isinstance(x, str) and x.strip():
            t = x.strip().lower() if lower else x.strip()
            if t not in out:
                out.append(t)
    return out


def parts_of(entry: Any) -> tuple[list[str], list[str], list[str], dict[str, Any]]:
    """(boards, aliases, emails, extra) of a members entry, as the rows hold them: the lists cleaned (an address is lower case and has an @), `extra` every other key. An entry that is no object has none."""
    if not isinstance(entry, dict):
        return [], [], [], {}
    emails = [e for e in _texts(entry.get("emails"), lower=True) if "@" in e]
    return _texts(entry.get("boards")), _texts(entry.get("aliases")), emails, {k: v for k, v in entry.items() if k not in PARTS}


def entry_of(boards: list[str], aliases: list[str], emails: list[str], extra: dict[str, Any]) -> dict[str, Any]:
    e: dict[str, Any] = {"boards": list(boards)}
    if aliases:
        e["aliases"] = list(aliases)
    if emails:
        e["emails"] = list(emails)
    e.update(extra)
    return e


def read(conn) -> Registry:
    members = conn.execute("SELECT id, name, extra FROM members ORDER BY ord").fetchall()
    lists: dict[int, dict[str, list[str]]] = {i: {k: [] for k in PARTS} for i, _n, _x in members}
    for key, table, col in (("boards", "member_boards", "board"), ("aliases", "member_aliases", "alias"), ("emails", "member_emails", "email")):
        for mid, val in conn.execute(f"SELECT member_id, {col} FROM {table} ORDER BY member_id, ord").fetchall():
            lists[mid][key].append(val)
    pairs: Pairs = [(n, entry_of(lists[i]["boards"], lists[i]["aliases"], lists[i]["emails"], dict(x or {}))) for i, n, x in members]
    kinds, roles = boards_of(conn)
    return Registry(pairs, {b: a for b, a in conn.execute("SELECT board, address FROM board_addresses ORDER BY board").fetchall()}, kinds, roles)


def boards_of(conn) -> tuple[dict[str, str], dict[tuple[str, str], str]]:
    """({board: kind}, {(member, board): role}) the rows hold; both empty when the database is below schema 3."""
    st = state(conn)
    if st is None or st[1] < BOARDS_SCHEMA:
        return {}, {}
    kinds = {n: k for n, k in conn.execute("SELECT name, kind FROM boards").fetchall()}
    roles = {(n, b): r for n, b, r in conn.execute("SELECT m.name, mb.board, mb.role FROM member_boards mb JOIN members m ON m.id = mb.member_id WHERE mb.kind IS NOT NULL").fetchall()}   # a row not backfilled yet (between 0003 and 0004) holds no role to keep
    return kinds, roles


def config_kinds() -> dict[str, str]:
    """{board: kind} from the boards' own configs and the home instance's (`personal_boards.kinds_in`): the answer for a board the registry does not know. Empty when the config cannot be read."""
    try:
        from stackshot.core import boards as _boards, config as _cfg, personal_boards as _pb
        return dict(_pb.kinds_in(str(_boards.boards_dir()), _cfg.CFG))
    except Exception:       # noqa: BLE001  (no config, no boards folder: the kind is then not known, and `new_kind` refuses)
        return {}


BRAIN = _board_names.BRAIN


def brain_stem(name: str) -> str | None:
    """The board a brain access name belongs to (`team-brain` -> `team`), None for a name that is no brain's. A brain is not a board of its own: it takes its board's kind and roles
    and is never counted as a personal board (the same `-brain` ending the unique indexes of migration 0003 leave out)."""
    return name[:-len(BRAIN)] if name.endswith(BRAIN) and len(name) > len(BRAIN) else None


def backfilled(conn) -> bool:
    """Whether every link the registry holds has its kind: False on the rows migration 0003 leaves until tools/registry_boards_backfill.py --apply has written them."""
    return conn.execute("SELECT 1 FROM member_boards WHERE kind IS NULL LIMIT 1").fetchone() is None


def new_kind(board: str, config: dict[str, str]) -> str:
    """The kind of a board `boards` does not hold, from the boards' configs; `RuleRefused` when none says it, since a row once written is never rewritten by a later write."""
    kind = config.get(board) or config.get(brain_stem(board) or board)
    if kind is None:
        raise RuleRefused(f"the kind of board {board!r} is not known here: the registry has no row for it and no board config says it")
    return kind


def plan_boards(pairs: Pairs, known: dict[str, str], config: Callable[[], dict[str, str]], roles: dict[tuple[str, str], str], had: set[str], filled: bool = True) -> tuple[dict[str, str], dict[tuple[str, str], str]]:
    """({board: kind}, {(member, board): role}) for the boards `pairs` list, or `RuleRefused`.

    kind: the one `known` (the registry's) holds, else `new_kind` of what `config()` gives. Before the backfill (`filled` False) no config is asked, because the same write must give the same rows
    whatever board's config the writer runs under: a board with no row then gets no kind, no entry here and no rule. role: a personal board's one user is its owner; on a shared board a link keeps the role it had (`roles`),
    a new link is a member, and a board that had no members before (`had` lists the boards that had some) takes its first listed member as owner. A board that had members and would be left with none of
    them an owner is refused, as is a personal board with two users, its brain access held by anyone but its user, and a user with two personal boards."""
    users: dict[str, list[str]] = {}
    for name, entry in pairs:
        for b in parts_of(entry)[0]:
            users.setdefault(b, []).append(name)
    kinds: dict[str, str] = {}
    out: dict[tuple[str, str], str] = {}
    cfg_kinds: dict[str, str] | None = None
    personal: dict[str, list[str]] = {}

    def kind_of(b: str) -> str | None:
        nonlocal cfg_kinds
        if b in known:
            return known[b]
        if not filled:
            return None
        if cfg_kinds is None:
            cfg_kinds = config()
        return new_kind(b, cfg_kinds)

    for b in sorted(users, key=lambda x: brain_stem(x) is not None):        # boards first, then their brains
        who = users[b]
        stem = brain_stem(b)
        k = known.get(b) or (kinds[stem] if stem in kinds else kind_of(stem if stem else b))
        if k is None:
            continue
        kinds[b] = k
        if k == "personal":
            if stem is None and len(who) > 1:
                raise RuleRefused(f"personal board {b!r} would have {len(who)} users: a personal board has one user")
            if stem is not None and (len(who) > 1 or set(who) - set(users.get(stem, who))):
                raise RuleRefused(f"{b!r} is the brain access of the personal board {stem!r}: only that board's one user may hold it")
            for n in who:
                out[(n, b)] = "owner"
            if stem is None:
                personal.setdefault(who[0], []).append(b)
            continue
        mine = {n: (out.get((n, stem)) if stem and (n, stem) in out else roles.get((n, b), "member")) for n in who}
        if "owner" not in mine.values():
            if b in had and stem is None:      # a brain's roles are its board's: with no board owner on it, its first user holds the owner row
                raise RuleRefused(f"shared board {b!r} would be left with members and no owner: make one of them its owner first")
            mine[who[0]] = "owner"
        out.update({(n, b): r for n, r in mine.items()})
    for n, bs in personal.items():
        if len(bs) > 1:
            raise RuleRefused(f"{n!r} would have {len(bs)} personal boards: a user has one")
    return kinds, out


def state(conn) -> tuple[bool, int] | None:
    """(`registry_state.loaded`, its `schema_version`), None when there is no such row."""
    row = conn.execute("SELECT loaded, schema_version FROM registry_state WHERE id = 1").fetchone()
    return None if row is None else (row[0] is True, int(row[1]))


class Writer:
    def __init__(self, conn, version: int = SCHEMA, kinds: Callable[[], dict[str, str]] | None = None):
        self.conn = conn
        self.version = version                  # `registry_state.schema_version`: from BOARDS_SCHEMA on the boards and roles are written
        self.kinds = kinds or config_kinds      # the kind of a board the registry does not know yet

    def read(self) -> Registry:
        return read(self.conn)

    def add_board(self, name: str, kind: str) -> None:
        """A new `boards` row the caller knows the kind of (a board recorded before it is hosted). `RuleRefused` when the registry has the name already, or no boards table yet."""
        if self.version < BOARDS_SCHEMA:
            raise RuleRefused("the registry database has no boards table yet: run tools/registry_provision.py --migrate --through 3")
        if self.conn.execute("SELECT 1 FROM boards WHERE name = %s UNION SELECT 1 FROM member_boards WHERE board = %s", (name, name)).fetchone():
            raise RuleRefused(f"the registry already has a board {name!r}")
        self.conn.execute("INSERT INTO boards (name, kind) VALUES (%s, %s)", (name, kind))

    def put_members(self, pairs: Pairs) -> None:
        from psycopg.types.json import Jsonb
        c = self.conn
        kinds: dict[str, str] = {}
        roles: dict[tuple[str, str], str] = {}
        if self.version >= BOARDS_SCHEMA:
            known, had_roles = boards_of(c)
            kinds, roles = plan_boards(pairs, known, self.kinds, had_roles, {b for _n, b in had_roles}, backfilled(c))
            for b, k in kinds.items():
                c.execute("INSERT INTO boards (name, kind) VALUES (%s, %s) ON CONFLICT (name) DO NOTHING", (b, k))      # a board row is never deleted: addresses and links refer to it
        c.execute("DELETE FROM members")                                # the three lists go with it (ON DELETE CASCADE)
        for ord_, (name, entry) in enumerate(pairs):
            boards, aliases, emails, extra = parts_of(entry)
            mid = c.execute("INSERT INTO members (name, ord, extra) VALUES (%s, %s, %s) RETURNING id", (name, ord_, Jsonb(extra))).fetchone()[0]
            for table, col, vals in (("member_boards", "board", boards), ("member_aliases", "alias", aliases), ("member_emails", "email", emails)):
                for i, v in enumerate(vals):
                    if table == "member_boards" and self.version >= BOARDS_SCHEMA:
                        c.execute("INSERT INTO member_boards (member_id, board, ord, kind, role) VALUES (%s, %s, %s, %s, %s)", (mid, v, i, kinds.get(v), roles.get((name, v), "member")))
                    else:
                        c.execute(f"INSERT INTO {table} (member_id, {col}, ord) VALUES (%s, %s, %s)", (mid, v, i))

    def put_addresses(self, addresses: dict[str, str]) -> None:
        if self.version >= BOARDS_SCHEMA and backfilled(self.conn):
            known = {n for n, in self.conn.execute("SELECT name FROM boards").fetchall()}
            if new := sorted(set(addresses) - known):
                config = self.kinds()
                for board in new:
                    self.conn.execute("INSERT INTO boards (name, kind) VALUES (%s, %s)", (board, new_kind(board, config)))
        self.conn.execute("DELETE FROM board_addresses")
        for board, address in sorted(addresses.items()):
            self.conn.execute("INSERT INTO board_addresses (board, address) VALUES (%s, %s)", (board, address))

    def mark_loaded(self) -> None:
        self.conn.execute("UPDATE registry_state SET loaded = true WHERE id = 1")


@contextlib.contextmanager
def writing(s: _connect.Settings | None = None, need_loaded: bool = True) -> Iterator[Writer]:
    """See the head. Raises `connect.PasswordError`, the driver's errors and `NotReady`."""
    s = s or _connect.settings()
    if s is None:
        raise _connect.PasswordError("[registry_database] needs host and password_file")
    try:
        with _connect.connect(s, statement_timeout=WRITE_SECONDS) as conn:
            with conn.transaction():
                row = conn.execute("SELECT loaded, schema_version FROM registry_state WHERE id = 1 FOR UPDATE").fetchone()
                if row is None or int(row[1]) < SCHEMA:
                    raise NotReady("the registry database lacks the migration that holds a member's other fields: run tools/registry_provision.py --migrate")
                if need_loaded and row[0] is not True:
                    raise NotReady("the registry database is not loaded: run `stackshot registry import --write` first")
                yield Writer(conn, int(row[1]))
    except Exception as e:      # noqa: BLE001  (a board rule the database enforced at the commit is told in plain words; anything else goes on)
        said = _rule_text(e)
        if said is None:
            raise
        raise RuleRefused(said) from None


_RULES = {
    "member_boards_shared_has_owner": "a shared board would be left with members and no owner: make one of them its owner first",
    "member_boards_one_personal_per_user": "a user would have two personal boards: a user has one",
    "member_boards_one_user_per_personal_board": "a personal board would have two users: a personal board has one user",
    "member_boards_personal_brain_user": "only the one user of a personal board may hold its brain access",
    "member_boards_personal_owner": "the user of a personal board has to be its owner",
    "member_boards_board_kind_fk": "a board is not in the boards table with that kind",
    "board_addresses_board_fk": "an address names a board that is not in the boards table",
}


def _rule_text(e: BaseException) -> str | None:
    """The plain text for a board rule the database refused (by the constraint's name), None for any other error."""
    try:
        from psycopg import errors as _pe
    except ImportError:
        return None
    if isinstance(e, (_pe.CheckViolation, _pe.UniqueViolation, _pe.ForeignKeyViolation, _pe.NotNullViolation)):
        return _RULES.get(getattr(e.diag, "constraint_name", None) or "")
    return None


def why(e: BaseException) -> str:
    """What may be said of a failure: its class, and the text of one of ours (a refusal that names no password, address or row)."""
    return str(e) if isinstance(e, (NotReady, RuleRefused, _connect.PasswordError)) else type(e).__name__
