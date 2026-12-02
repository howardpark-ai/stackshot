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

A write replaces the half it touches whole (delete, then insert in the new order), so the rows are what the caller passed, in its order, and never a merge. The driver is imported at the call
(the base install has none), and a password never reaches a message: a failure is reported by its class.
"""
from __future__ import annotations

import contextlib
from dataclasses import dataclass, field
from typing import Any, Iterator

from stackshot.registry import connect as _connect

SCHEMA = 2                      # the migration that holds `members.extra`: a database below it cannot be written
WRITE_SECONDS = 5.0             # a write waits this long for a connection, a statement or the lock of another writer

Pairs = list[tuple[str, dict]]
PARTS = ("boards", "aliases", "emails")


class NotReady(Exception):
    """The database cannot take a write now; the message says what to do (it never holds a password or an address)."""


@dataclass
class Registry:
    members: Pairs = field(default_factory=list)
    addresses: dict[str, str] = field(default_factory=dict)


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
    return Registry(pairs, {b: a for b, a in conn.execute("SELECT board, address FROM board_addresses ORDER BY board").fetchall()})


def state(conn) -> tuple[bool, int] | None:
    """(`registry_state.loaded`, its `schema_version`), None when there is no such row."""
    row = conn.execute("SELECT loaded, schema_version FROM registry_state WHERE id = 1").fetchone()
    return None if row is None else (row[0] is True, int(row[1]))


class Writer:
    def __init__(self, conn):
        self.conn = conn

    def read(self) -> Registry:
        return read(self.conn)

    def put_members(self, pairs: Pairs) -> None:
        from psycopg.types.json import Jsonb
        c = self.conn
        c.execute("DELETE FROM members")                                # the three lists go with it (ON DELETE CASCADE)
        for ord_, (name, entry) in enumerate(pairs):
            boards, aliases, emails, extra = parts_of(entry)
            mid = c.execute("INSERT INTO members (name, ord, extra) VALUES (%s, %s, %s) RETURNING id", (name, ord_, Jsonb(extra))).fetchone()[0]
            for table, col, vals in (("member_boards", "board", boards), ("member_aliases", "alias", aliases), ("member_emails", "email", emails)):
                for i, v in enumerate(vals):
                    c.execute(f"INSERT INTO {table} (member_id, {col}, ord) VALUES (%s, %s, %s)", (mid, v, i))

    def put_addresses(self, addresses: dict[str, str]) -> None:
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
    with _connect.connect(s, statement_timeout=WRITE_SECONDS) as conn:
        with conn.transaction():
            row = conn.execute("SELECT loaded, schema_version FROM registry_state WHERE id = 1 FOR UPDATE").fetchone()
            if row is None or int(row[1]) < SCHEMA:
                raise NotReady("the registry database lacks the migration that holds a member's other fields: run tools/registry_provision.py --migrate")
            if need_loaded and row[0] is not True:
                raise NotReady("the registry database is not loaded: run `stackshot registry import --write` first")
            yield Writer(conn)


def why(e: BaseException) -> str:
    """What may be said of a failure: its class, and the text of one of ours (a refusal that names no password, address or row)."""
    return str(e) if isinstance(e, (NotReady, _connect.PasswordError)) else type(e).__name__
