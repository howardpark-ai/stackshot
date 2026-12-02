"""reader.py: the registry as the database holds it, for the readers of the members and the board addresses (stage 3: nothing loads the tables yet).

    read()    a `Read`: `state` is "database" (the database is loaded and holds members: `members` and `addresses` are its content), "not-loaded" (it answers, but is empty or not loaded: no source,
              the files are the registry) or "down" (it cannot be reached or read: the last-good copy of the database's content stands in, then the files); None when the switch is off
    reset()   forget the cached read (a test, or a reload of the config)

Only when `[registry_database] read_from_database` is true. One read takes one short connection (`connect.py`) and one read-only transaction, so members and addresses are of one moment. The result,
a failure too, is cached for `cache_seconds` (default 5), so a busy sign-in makes at most one connection per window and a dead database costs its connect timeout (default 2 s) once per window, not
once per request. A failure is logged once when it starts (the class of the error, never a password or a connection string) and once when it ends.
"""
from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field

from stackshot.registry import connect as _connect

log = logging.getLogger("stackshot.registry")

Pairs = list[tuple[str, dict]]


@dataclass(frozen=True)
class Read:
    state: str                                   # "database" | "not-loaded" | "down"
    members: Pairs = field(default_factory=list)  # (member, {"boards": [...], "aliases": [...], "emails": [...]}) in the file's order
    addresses: dict[str, str] = field(default_factory=dict)


_lock = threading.Lock()
_cached: tuple[float, Read] | None = None
_failing = False
_now = time.monotonic


def reset() -> None:
    global _cached, _failing
    with _lock:
        _cached, _failing = None, False


def _load(conn) -> Read:
    with conn.transaction():
        conn.execute("SET TRANSACTION READ ONLY ISOLATION LEVEL REPEATABLE READ")
        row = conn.execute("SELECT loaded FROM registry_state WHERE id = 1").fetchone()
        if row is None or row[0] is not True:
            return Read("not-loaded")
        members = conn.execute("SELECT id, name FROM members ORDER BY ord").fetchall()
        if not members:
            return Read("not-loaded")       # a loaded flag over no member is a mistake, never a reason to lock everyone out
        lists: dict[int, dict[str, list[str]]] = {i: {"boards": [], "aliases": [], "emails": []} for i, _n in members}
        for key, table, col in (("boards", "member_boards", "board"), ("aliases", "member_aliases", "alias"), ("emails", "member_emails", "email")):
            for mid, val in conn.execute(f"SELECT member_id, {col} FROM {table} ORDER BY member_id, ord").fetchall():
                lists[mid][key].append(val)
        addresses = {b: a for b, a in conn.execute("SELECT board, address FROM board_addresses").fetchall()}
        return Read("database", [(n, lists[i]) for i, n in members], addresses)


def _fetch() -> Read:
    global _failing
    try:
        s = _connect.settings()
        if s is None:
            raise _connect.PasswordError("[registry_database] needs host and password_file")
        with _connect.connect(s) as conn:
            got = _load(conn)
    except Exception as e:      # noqa: BLE001  (a refusal, a timeout, a missing driver, a bad password file, a missing table: all "down")
        if not _failing:
            log.warning("registry database: not readable (%s); the last-good copy, then the files, stand in",
                        str(e) if isinstance(e, _connect.PasswordError) else type(e).__name__)
        _failing = True
        return Read("down")
    if _failing:
        log.warning("registry database: readable again")
    _failing = False
    return got


def read() -> Read | None:
    global _cached
    if not _connect.enabled():
        return None
    s = _connect.settings()
    ttl = s.cache if s else _connect.DEFAULT_CACHE
    with _lock:
        if _cached is not None and 0 <= _now() - _cached[0] < ttl:
            return _cached[1]
        got = _fetch()
        _cached = (_now(), got)
        return got
