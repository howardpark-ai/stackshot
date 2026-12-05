"""exchange.py: the registry between its files and its database (stage 4).

    from_files(members_file)  the registry the two files hold, as a `store.Registry`, with the problems that keep it out of the database and the count of entries read with a change
    compare(files, db)        one `Line` per member and per board: new, same, differs (which parts) or only in the database; no address is in a line
    import_(members_file, write=False, replace=False, cfg=None)
                              the import command: a dry run (a diff and nothing written), or with `write` one transaction that loads the database from the files and sets `registry_state.loaded` as
                              its last statement. A database that is loaded and differs from the files is not overwritten without `replace` (after the switch the database is the source).
    export(members_file)      rewrite both files from the database, in one read of it, each as one rename; `export_quietly` is the writers' call: a failure is logged by its class and never raised

The members file the import reads is the file itself, never the database or the last-good copy; its members are what `read_member_records` makes of it (the rules of names and addresses that fold to
one), so the database holds the registry as a reader sees it, and each entry's other keys (`invited` and the like) are kept whole.
"""
from __future__ import annotations

import contextlib
import json
import logging
import os
import stat
import tempfile
import time
from dataclasses import dataclass
from typing import Any

from stackshot.registry import connect as _connect
from stackshot.registry import store as _store

log = logging.getLogger("stackshot.registry")

MEMBERS_MAX = 64 * 1024        # the members file's reading limit (core/frontdoor_files.py: MAX_BYTES)
ADDRESSES_MAX = 256 * 1024     # board_addresses.MAX_BYTES
LOCK_SECONDS = 2.0


# ------------------------------------------------------------------------------------------------ the files as a registry

def from_files(members_file: str) -> tuple[_store.Registry, list[str], int]:
    """(the registry the files hold, the problems that keep it out of the database, the entries read with a change). The problems and the changes are told without a name or an address in them.
    The addresses file is the one beside the members file. FileError / AddressError when a file cannot be used."""
    from stackshot.core import board_addresses as _ba, frontdoor_files as _files
    pairs = _files.file_pairs(members_file)
    notes: list[str] = []
    records = _files.member_records(pairs, notes)
    raw: dict[str, Any] = {}
    for k, v in pairs:
        raw.setdefault(k, v)
    members: _store.Pairs = []
    problems: list[str] = []
    changed = len(notes)
    for key, rec in records.items():
        _b, _a, _e, extra = _store.parts_of(raw.get(key))
        emails = [e for e in dict.fromkeys(x.strip().lower() for x in rec.emails) if "@" in e]
        if len(emails) != len(rec.emails):
            changed += 1
        members.append((key, _store.entry_of(list(rec.boards), list(rec.aliases), emails, extra)))
    if not members:
        problems.append("the members file holds no member: a database with none is not a source")
    addresses = _ba.read_strict(members_file, counted=False)
    seen: dict[str, str] = {}
    for board, address in addresses.items():
        if not board.strip() or address != address.strip().lower() or not address:
            problems.append(f"the address of board {board!r} is not trimmed lower case text, which the database holds: write it so in the addresses file")
        elif address in seen:
            problems.append(f"boards {seen[address]!r} and {board!r} hold one address, which the database refuses: change one in the addresses file")
        seen[address] = board
    return _store.Registry(members, addresses), problems, changed


# ------------------------------------------------------------------------------------------------ the diff

@dataclass(frozen=True)
class Line:
    kind: str          # "member" | "board"
    name: str
    status: str        # "new" | "same" | "differs" | "database only"
    detail: str = ""

    def text(self) -> str:
        return f"{self.kind} {self.name}: {self.status}" + (f" ({self.detail})" if self.detail else "")


def _count(entry: dict) -> str:
    b, a, e, x = _store.parts_of(entry)
    return f"{len(b)} boards, {len(a)} aliases, {len(e)} addresses" + (f", {len(x)} other fields" if x else "")


def _canon(entry: dict) -> tuple:
    b, a, e, x = _store.parts_of(entry)
    return b, a, e, json.dumps(x, sort_keys=True)


def compare(files: _store.Registry, db: _store.Registry) -> list[Line]:
    out: list[Line] = []
    mine, theirs = dict(files.members), dict(db.members)
    both_f = [n for n, _e in files.members if n in theirs]
    both_d = [n for n, _e in db.members if n in mine]
    moved = {n for i, n in enumerate(both_f) if both_d[i] != n}
    for name, entry in files.members:
        if name not in theirs:
            out.append(Line("member", name, "new", _count(entry)))
            continue
        a, b = _canon(entry), _canon(theirs[name])
        parts = [label for label, x, y in zip(("boards", "aliases", "addresses", "other fields"), a, b) if x != y] + (["position"] if name in moved else [])
        out.append(Line("member", name, "differs", ", ".join(parts)) if parts else Line("member", name, "same"))
    out += [Line("member", n, "database only") for n, _e in db.members if n not in mine]
    for board in files.addresses:
        have = db.addresses.get(board)
        out.append(Line("board", board, "new") if have is None else Line("board", board, "same") if have == files.addresses[board] else Line("board", board, "differs", "address"))
    out += [Line("board", b, "database only") for b in db.addresses if b not in files.addresses]
    return out


def clean(lines: list[Line]) -> bool:
    return all(x.status == "same" for x in lines)


# ------------------------------------------------------------------------------------------------ the import command

def import_(members_file: str, say, write: bool = False, replace: bool = False, cfg: dict[str, Any] | None = None) -> int:
    """Exit status: 0 done (a dry run, a load, or nothing to change), 1 refused or the files cannot be loaded, 2 the files or the database cannot be read."""
    from stackshot.core import board_addresses as _ba, frontdoor_files as _files
    s = _connect.settings(cfg)
    if s is None:
        say("registry import: [registry_database] needs host and password_file in the config")
        return 2
    try:
        files, problems, changed = from_files(members_file)
    except (_files.FileError, _ba.AddressError) as e:
        say(f"registry import: {e}")
        return 2
    try:
        if write and not problems:
            return _load(s, files, changed, say, replace)
        with _connect.connect(s) as conn, conn.transaction():
            conn.execute("SET TRANSACTION READ ONLY ISOLATION LEVEL REPEATABLE READ")
            st = _store.state(conn)
            if st is None or st[1] < _store.SCHEMA:
                say("registry import: the database is not at the migration this needs: run tools/registry_provision.py --migrate")
                return 2
            db = _store.read(conn)
        _report(files, db, changed, st[0], say)
    except Exception as e:      # noqa: BLE001  (an unreachable database, a bad password file, a missing driver: the class, never a connection string)
        say(f"registry import: the database cannot be read ({_store.why(e)})")
        return 2
    for p in problems:
        say(f"problem: {p}")
    if write:
        say("registry import: nothing was written: fix the problems above first")
        return 1
    say("dry run: nothing was written; --write loads the database from the files in one transaction")
    return 0


def _report(files: _store.Registry, db: _store.Registry, changed: int, loaded: bool, say) -> list[Line]:
    lines = compare(files, db)
    for ln in lines:
        say(ln.text())
    n = {k: sum(1 for x in lines if x.kind == "member" and x.status == k) for k in ("new", "differs", "database only", "same")}
    say(f"members: {len(files.members)} in the files, {len(db.members)} in the database ({n['new']} new, {n['differs']} differ, {n['database only']} only in the database)")
    say(f"board addresses: {len(files.addresses)} in the files, {len(db.addresses)} in the database")
    if changed:
        say(f"{changed} entries of the files are read with a change (a name or address another member has, a blank or an entry that is no object): the database holds them as a reader sees them")
    say(f"registry_state.loaded: {'true' if loaded else 'false'}; " + ("the files and the database are the same" if clean(lines) else "the files and the database differ"))
    return lines


def _load(s, files: _store.Registry, changed: int, say, replace: bool) -> int:
    try:
        with _store.writing(s, need_loaded=False) as w:
            db = w.read()
            lines = compare(files, db)
            loaded = _store.state(w.conn)[0]
            if loaded and not clean(lines) and not replace:
                _report(files, db, changed, loaded, say)
                say("registry import: the database is loaded and differs from the files: from the switch on the database is the source, so it is not overwritten; --replace does it")
                return 1
            if not (loaded and clean(lines)):
                w.put_members(files.members)
                w.put_addresses(files.addresses)
                w.mark_loaded()              # the last statement: a reader trusts the tables only from here
            else:
                lines = []
    except Exception as e:      # noqa: BLE001
        say(f"registry import: nothing was written ({_store.why(e)})")
        return 2
    if lines:
        for ln in lines:
            say(ln.text())
        say(f"registry import: loaded {len(files.members)} members and {len(files.addresses)} board addresses in one transaction; registry_state.loaded is true")
    else:
        say("registry import: nothing to change: the database is loaded and equals the files")
    return 0


# ------------------------------------------------------------------------------------------------ the export

@contextlib.contextmanager
def _locked(real: str):
    import fcntl
    fd = os.open(real + ".lock", os.O_RDWR | os.O_CREAT | getattr(os, "O_CLOEXEC", 0), 0o600)
    try:
        until = time.monotonic() + LOCK_SECONDS
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= until:
                    raise TimeoutError("the file is being changed by someone else") from None
                time.sleep(0.02)
        yield
    finally:
        os.close(fd)


def _replace(real: str, data: bytes, mode: int, limit: int) -> None:
    """`data` in the place of the file `real`, as one rename (the file's own mode when it exists)."""
    if len(data) > limit:
        raise ValueError("the export is larger than the file's reading limit")
    with contextlib.suppress(OSError):
        mode = stat.S_IMODE(os.stat(real).st_mode)
    fd, part = tempfile.mkstemp(dir=os.path.dirname(real), prefix=".registry-", suffix=".part")
    try:
        with os.fdopen(fd, "wb") as f:
            os.fchmod(f.fileno(), mode)
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(part, real)
    finally:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(part)


def members_text(pairs: _store.Pairs) -> str:
    return json.dumps(dict(pairs), indent=2, ensure_ascii=False) + "\n"


def addresses_text(addresses: dict[str, str]) -> str:
    return json.dumps(addresses, indent=2, sort_keys=True) + "\n"


def export(members_file: str, s: _connect.Settings | None = None) -> None:
    """Rewrite the members file and the addresses file beside it from the database, both from one read, each as one rename, under the members file's lock (the one the file writers take, so
    two exports never leave the older read in a file). Raises whatever fails; the database is not changed."""
    from stackshot.core import board_addresses as _ba
    s = s or _connect.settings()
    if s is None:
        raise _connect.PasswordError("[registry_database] needs host and password_file")
    real = os.path.realpath(os.path.expanduser(members_file))
    addr = _ba.path_for(members_file)
    with _locked(real):
        with _connect.connect(s) as conn, conn.transaction():
            conn.execute("SET TRANSACTION READ ONLY ISOLATION LEVEL REPEATABLE READ")
            reg = _store.read(conn)
        _replace(real, members_text(reg.members).encode("utf-8"), 0o600, MEMBERS_MAX)
        with _locked(addr):
            _replace(addr, addresses_text(reg.addresses).encode("utf-8"), 0o644, ADDRESSES_MAX)


def export_quietly(members_file: str) -> bool:
    """`export`, for a writer that has committed: a failure never fails the write (the database holds it) and is logged by its class only. Whether the files were rewritten."""
    try:
        export(members_file)
        return True
    except Exception as e:      # noqa: BLE001
        log.error("registry export failed (%s): the database holds the write, the files are as they were", type(e).__name__)
        return False
