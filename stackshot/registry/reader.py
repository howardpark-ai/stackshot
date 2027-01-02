"""reader.py: the registry as the database holds it, for the readers of the members and the board addresses.

    read()    a `Read`: `state` is "database" (the database is loaded and holds members: `members` and `addresses` are its content), "not-loaded" (it answers, but is empty or not loaded) or
              "down" (it cannot be reached or read). For the last two the last-good copy of the database's content stands in, and without a usable copy the read is refused; no registry file is
              read. None when the config has no `[registry_database]` table: the files are the registry, which one log line says
    reset()   forget the cached read (a test, or a reload of the config)

One read takes one short connection (`connect.py`) and one read-only transaction, so members and addresses are of one moment. The result,
a success is cached for `cache_seconds` (default 5), so a busy sign-in makes at most one connection per window. A failure is cached for at least 30 s (`FAILURE_WINDOW`), so a dead or
stalled database costs its bounded wait once per 30 s, not once per request. Every statement and lock wait is ended by the server after the connect timeout (default 2 s), and the whole read runs in a
worker thread the reader gives twice the connect seconds (default 4 s): a read that has not returned by then (a dead socket) counts as "down" and the thread is left to end on its own. A failure is logged once when it starts (the class of the error, never a password or a connection string) and once when it ends; a password file that does not exist, on a box that is not the server host, is no failure worth a line (the read is "down" all the same).
"""
from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass, field

from stackshot.core import timing as _timing
from stackshot.core import registry_snapshot as _snapshot
from stackshot.registry import connect as _connect
from stackshot.registry import outside_agents as _outside
from stackshot.registry.store import BOARDS_SCHEMA, boards_of, entry_of

log = logging.getLogger("stackshot.registry")

Pairs = list[tuple[str, dict]]


@dataclass(frozen=True)
class Read:
    state: str                                   # "database" | "not-loaded" | "down"
    members: Pairs = field(default_factory=list)  # (member, entry) in the file's order, an entry shaped as `store.entry_of` shapes it (boards, then aliases and emails when not empty, then the member's other keys from `members.extra`)
    addresses: dict[str, str] = field(default_factory=dict)
    extras: dict[str, dict] | None = None        # member -> the other fields of its entry (an `invited` object), whole; None when the database is below the migration that holds them
    kinds: dict[str, str] | None = None          # board -> "personal" | "shared" from `boards`; None when the database is below schema 3 (the migration that holds them)
    roles: dict[tuple[str, str], str] | None = None   # (member, board) -> "owner" | "member"; None as `kinds`
    outside: dict[str, _outside.Entry] | None = None      # name -> the outside agent a member registered; None when the database has no such table (migration 0011) or it cannot be read, and for a last-good copy, which holds none
    quiet: bool = False                          # "down" in a way that is expected on this box (`_quiet`): a tool that does not serve says it below the warning level


_lock = threading.Lock()
_cached: tuple[float, Read] | None = None
_failing = False
_outside_failing = False
_now = time.monotonic


def reset() -> None:
    global _cached, _failing
    with _lock:
        _cached, _failing = None, False


def _outside_agents(conn) -> dict[str, _outside.Entry] | None:
    """The record of outside agents, None without one. Read in a savepoint: a table that cannot be read costs its own record only, never the members' sign-in."""
    global _outside_failing
    try:
        with conn.transaction():
            got = _outside.table(conn) if _outside.has_table(conn) else None
    except Exception as e:      # noqa: BLE001
        if not _outside_failing:
            log.warning("registry database: the record of outside agents is not readable (%s): every name in it counts as unregistered", type(e).__name__)
        _outside_failing = True
        return None
    _outside_failing = False
    return got


def _load(conn) -> Read:
    with conn.transaction():
        conn.execute("SET TRANSACTION READ ONLY ISOLATION LEVEL REPEATABLE READ")
        row = conn.execute("SELECT loaded, schema_version FROM registry_state WHERE id = 1").fetchone()
        if row is None or row[0] is not True:
            return Read("not-loaded")
        has_extra = row[1] is not None and int(row[1]) >= 2         # the migration that adds members.extra; below it the column is not there to read
        members = conn.execute(f"SELECT id, name, {'extra' if has_extra else 'NULL'} FROM members ORDER BY ord").fetchall()
        if not members:
            return Read("not-loaded")       # a loaded flag over no member is a mistake, never a reason to lock everyone out
        lists: dict[int, dict[str, list[str]]] = {i: {"boards": [], "aliases": [], "emails": []} for i, _n, _x in members}
        for key, table, col in (("boards", "member_boards", "board"), ("aliases", "member_aliases", "alias"), ("emails", "member_emails", "email")):
            for mid, val in conn.execute(f"SELECT member_id, {col} FROM {table} ORDER BY member_id, ord").fetchall():
                lists[mid][key].append(val)
        addresses = {b: a for b, a in conn.execute("SELECT board, address FROM board_addresses").fetchall()}
        extras = {n: dict(x or {}) for _i, n, x in members} if has_extra else None
        has_boards = row[1] is not None and int(row[1]) >= BOARDS_SCHEMA
        kinds, roles = boards_of(conn) if has_boards else (None, None)
        return Read("database", [(n, entry_of(lists[i]["boards"], lists[i]["aliases"], lists[i]["emails"], dict(x or {}))) for i, n, x in members], addresses, extras, kinds, roles, _outside_agents(conn))


def kind_notes(config_kinds: list[tuple[str, str]], registry_kinds: dict[str, str] | None) -> list[str]:
    """One line per board whose kind the registry holds and whose own config says another: a warning, never a failure (the registry's kind is the one the model keeps, the config's the fallback).
    `config_kinds` is `personal_boards.kinds_in`'s (board, kind) pairs; a board the registry does not hold is no difference."""
    return [f"board {b!r}: the registry says it is {registry_kinds[b]}, its config says {k}: bring the config's [board] kind in line, or change the registry's"
            for b, k in config_kinds if registry_kinds and b in registry_kinds and registry_kinds[b] != k]


def kind_check() -> list[str]:
    """`kind_notes` for this instance's boards against the registry database it reads. Empty with no registry table, a database that does not answer or one below schema 3. Never raises."""
    try:
        if not _connect.configured():
            return []
        got = read()
        if got is None or got.state != "database" or not got.kinds:
            return []
        from stackshot.core import boards as _boards, config as _cfg, personal_boards as _pb
        return kind_notes(_pb.kinds_in(str(_boards.boards_dir()), _cfg.CFG), got.kinds)
    except Exception:       # noqa: BLE001  (a warning that cannot be worked out is no warning)
        return []


def _bounded(s: _connect.Settings) -> Read:
    """`_load` over a fresh connection in a daemon thread, waited for at most twice the connect seconds. Raises what the load raised, or TimeoutError."""
    box: dict = {}
    def work() -> None:
        try:
            with _connect.connect(s) as conn:
                box["got"] = _load(conn)
        except BaseException as e:      # noqa: BLE001  (handed to the waiting thread)
            box["err"] = e
    th = threading.Thread(target=work, name="registry-read", daemon=True)
    th.start()
    th.join(2 * _connect.connect_seconds(s))
    if th.is_alive():
        raise TimeoutError("registry read did not finish")
    if "err" in box:
        raise box["err"]
    return box["got"]


def _quiet(e: Exception) -> bool:
    """A password file that is not there on a box that is not the server host: a shared config names a file only the server host keeps, so the failure is expected and is no warning."""
    if not isinstance(e, _connect.PasswordFileMissing):
        return False
    try:
        return bool(_connect._cfg.server_host_refusal())
    except Exception:       # noqa: BLE001  (a check that cannot run keeps the warning)
        return False


def _fetch() -> Read:
    global _failing
    try:
        s = _connect.settings()
        if s is None:
            raise _connect.PasswordError("[registry_database] needs host and password_file")
        got = _bounded(s)
    except Exception as e:      # noqa: BLE001  (a refusal, a timeout, a missing driver, a bad password file, a missing table: all "down")
        quiet = _quiet(e)
        if not _failing and not quiet:
            if isinstance(e, ImportError):       # the interpreter has no database driver (the system python, not the `server` extra's environment)
                why = ("the database driver is not installed for this python" + (f" (module {e.name})" if e.name else "")
                       ) + '; run the tool through "uv run --project <checkout> --extra server python <tool>"'
            else:
                why = str(e) if isinstance(e, _connect.PasswordError) else type(e).__name__
            log.warning("registry database: not readable (%s); its last-good copy stands in, and without one the read is refused", why)
        _failing = True
        return Read("down", quiet=quiet)
    if _failing:
        log.warning("registry database: readable again")
    _failing = False
    return got


def read() -> Read | None:
    global _cached
    if not _connect.configured():
        _snapshot.say_once(logging.WARNING if _snapshot.is_serving() else logging.INFO, "registry: the config has no [registry_database] table, so the registry files are the registry")
        return None
    if off := _connect.switched_off_note():
        _snapshot.say_once(logging.WARNING, f"registry: {off}")
    s = _connect.settings()
    ttl = s.cache if s else _connect.DEFAULT_CACHE
    with _timing.phase("registrydb"), _lock:
        if _cached is not None:
            window = max(ttl, _connect.FAILURE_WINDOW) if _cached[1].state == "down" else ttl
            if 0 <= _now() - _cached[0] < window:
                return _cached[1]
        got = _fetch()
        _cached = (_now(), got)
        return got
