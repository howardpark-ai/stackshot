"""board_addresses.py: the one name of each board, the name in its web address (`/<name>/items/N`), the label in the my-boards list, the title of the header and the tab, and what a call's `board` argument may say.

A board has one name. Where it is not the board's id (the first board's id is `main`, its name is the first of the owner's two names) it is stored once, here; every place that shows or routes a board reads it from here. A name
the board used to have is not kept: its path is an unknown path. `one_name_problems` is the check that a config or a state holds no second name.

The backend id (`[[frontdoor.backends]] name`, `[behind_frontdoor] board_name`, a tool call's `board` argument, a members file's `boards` list, the board's folder and unit names)
never changes. The address is what a person sees and may change. A board's address is, first that of the small JSON file beside the members file (`board-addresses.json`, written
by `rename`), then the `address` key of its `[[frontdoor.backends]]` table, then its id: with neither set, nothing differs from before.

    resolve(...)           the address of one board
    Roster                 every board, the backend ids that are not boards, and the addresses as they stand; `refusal` says why a name cannot be an address
    default_for(member)    the address a person's board gets by default: their name as a slug, then `-2`, `-3` on a clash
    rename(...)            change one board's address under a lock, as one rename of the file; a member only for a board they are on
    plan_defaults(...)     the addresses the boards without one would get (a dry run; `apply_defaults` writes them)

Every address is one `board_names.valid` accepts and is unique, compared lower-case, among the addresses of all boards and the ids of all backends (a board's own id is free to it).
The file is `{"<board id>": "<address>"}`, read by its stamp (one stat per call), written under a lock as one rename, and never a part of it written. Nothing here runs at start-up:
the file is made by the first `rename` or `apply_defaults`. With a `[registry_database]` table the database holds the addresses and the file is not read: a change writes the database
first and the file is rewritten from it (`_under_database`).
"""
from __future__ import annotations

import contextlib
import json
import os
import re
import tempfile
import time
from urllib.parse import urlsplit
from dataclasses import dataclass, field
from typing import Any, Iterator

from stackshot.core import board_names as _names
from stackshot.core import frontdoor_files as _files
from stackshot.core import readonly as _ro
from stackshot.core import registry_snapshot as _snapshot
from stackshot.registry import connect as _regdb
from stackshot.registry import exchange as _regexchange
from stackshot.registry import store as _regstore

FILE = "board-addresses.json"
LOCK_SECONDS = 2.0
MAX_BYTES = 256 * 1024
FALLBACK = "board"                          # the default of a name that leaves no letter to make an address from


class AddressError(Exception):
    """The address cannot be set or the file cannot be read: the message is what the person is told. `holder` is the board that holds a name that is taken ("" otherwise)."""

    def __init__(self, message: str, holder: str = ""):
        super().__init__(message)
        self.holder = holder


def path_for(members_file: str) -> str:
    """The addresses file: beside the members file."""
    return os.path.join(os.path.dirname(os.path.realpath(os.path.expanduser(members_file))), FILE)


# ------------------------------------------------------------------------------------------------ reading

def _parse(text: str, where: str) -> dict[str, str]:
    try:
        doc = json.loads(text)
    except ValueError:
        raise AddressError(f"{where} is not valid JSON: fix or remove it") from None
    if not isinstance(doc, dict):
        raise AddressError(f"{where} is not a JSON object of board -> address: fix or remove it")
    out: dict[str, str] = {}
    for k, v in doc.items():
        if not isinstance(v, str) or _names.valid(v):
            raise AddressError(f"{where}: the address of {str(k)[:40]!r} is not a usable board address: fix or remove it")
        out[k] = v
    return out


def read_strict(members_file: str) -> dict[str, str]:
    """`{board id: address}` as the registry holds them now, with no copy standing in: what a command reads before it plans or shows a change. With a registry database, the database's, and
    AddressError when it cannot be read or is not loaded; without one, the file's (`read_file`)."""
    if not _regdb.configured():
        return read_file(members_file)
    from stackshot.registry import reader as _reader
    got = _reader.read()
    if got is None or got.state != "database":
        _snapshot.log.warning("registry: the board addresses cannot be read from the database now, and no copy stands in for this read: refused")
        raise AddressError("the registry database cannot be read, or is not loaded")
    return dict(got.addresses)


def read_file(members_file: str) -> dict[str, str]:
    """`{board id: address}` from the FILE, never the database (the registry of a config with no database, and what the import loads); {} when there is none. AddressError when it is there and
    wrong (a write never goes over a file it cannot read)."""
    p = path_for(members_file)
    try:
        with open(p, "rb") as f:
            raw = f.read(MAX_BYTES + 1)
    except FileNotFoundError:
        return {}
    except OSError as e:
        raise AddressError(f"{p} cannot be read: {e.strerror or type(e).__name__}") from None
    if len(raw) > MAX_BYTES:
        raise AddressError(f"{p} is larger than {MAX_BYTES} bytes: fix or remove it")
    try:
        text = raw.decode("utf-8")
    except UnicodeError:
        raise AddressError(f"{p} is not UTF-8 text: fix or remove it") from None
    return _parse(text, p)


_cache: dict[str, tuple[tuple[int, ...], dict[str, str]]] = {}


def _last_good(members_file: str) -> dict[str, str]:
    """The addresses of the last-good snapshot (`core/registry_snapshot.py`), {} when there is none, it is too old or it cannot be read."""
    got = _snapshot.last_good("addresses", path_for(members_file))
    if got is None:
        return {}
    try:
        return _parse(got[0], "the last good copy of the addresses file")
    except AddressError:
        return {}


def _database(members_file: str) -> dict[str, str] | None:
    """None when the config has no `[registry_database]` table. With one: the database's addresses, kept as their own last-good copy (kind "addresses-db", never the file's); that copy when the
    database cannot be read or is not loaded; {} when there is no usable copy (the boards keep their ids)."""
    from stackshot.registry import reader as _reader
    got = _reader.read()
    if got is None:
        return None
    p = path_for(members_file)
    if got.state == "database":
        _snapshot.database_answered("addresses", p, json.dumps(got.addresses, sort_keys=True))
        return dict(got.addresses)
    stood = _snapshot.stand_in("addresses", p, got.state, lambda text: _parse(text, "the last good copy of the registry database"), got.quiet)
    return stood[0] if stood else {}


def stored(members_file: str) -> dict[str, str]:
    """The addresses for showing and routing. With a registry database, `_database`; the file is not read. Without one, what `read_file` gives, read again only when the file's stamp changed
    (one stat per call). A file that is missing or cannot be read gives the last good copy of it when there is one that is not too old (`core/registry_snapshot.py`), else {} (the boards keep
    their ids), never a guess. Each good read, and each look at an unchanged file, keeps that copy."""
    if (db := _database(members_file)) is not None:
        return db
    p = path_for(members_file)
    try:
        st = os.stat(p)
    except OSError:
        _cache.pop(p, None)
        return _last_good(members_file)
    sig = (st.st_mtime_ns, st.st_ctime_ns, st.st_size, st.st_ino)
    have = _cache.get(p)
    if have is not None and have[0] == sig:
        _snapshot.keep("addresses", p, json.dumps(have[1], sort_keys=True))
        return have[1]
    try:
        data = read_file(members_file)
    except AddressError:
        return _last_good(members_file)
    _cache[p] = (sig, data)
    _snapshot.keep("addresses", p, json.dumps(data, sort_keys=True))
    return data


# ------------------------------------------------------------------------------------------------ the roster and the rule

def resolve(board: str, declared: str = "", file_value: str = "") -> str:
    """The address of `board`: the file's value, else the `address` key, else its id (each only when it is usable as an address)."""
    for v in (file_value, declared):
        if v and _names.valid(v) is None:
            return v
    return board


@dataclass(frozen=True)
class Roster:
    boards: tuple[str, ...]                                         # the ids of the boards
    other_ids: frozenset[str] = frozenset()                         # the ids of the backends that are no board (brains): names no address may take
    declared: dict[str, str] = field(default_factory=dict)          # board id -> its `[[frontdoor.backends]] address`
    file: dict[str, str] = field(default_factory=dict)              # board id -> its address in the addresses file

    def address(self, board: str) -> str:
        return resolve(board, self.declared.get(board, ""), self.file.get(board, ""))

    def addresses(self) -> dict[str, str]:
        return {b: self.address(b) for b in self.boards}

    def refusal(self, candidate: str, ignore: str = "") -> tuple[str, str] | None:
        """(why `candidate` cannot be `ignore`'s address, the board or backend that holds the name or "") or None when it can."""
        why = _names.valid(candidate)
        if why:
            return why, ""
        if why := _names.owner_refusal(candidate, ignore):
            return why, ""
        c = candidate.lower()
        if holder := _names.alias_holder(c):
            return f"the address {candidate!r} is an alias of the board {holder!r} (`[board] aliases`)", ""
        for b in self.boards:
            if b == ignore:
                continue
            if b.lower() == c:
                return f"the address {candidate!r} is the id of the board {b!r}", b
            if self.address(b).lower() == c:
                return f"the address {candidate!r} is already the address of the board {b!r}", b
        for o in self.other_ids:
            if o.lower() == c:
                return f"the address {candidate!r} is the name of the backend {o!r}", o
        if candidate != ignore and (why := _names.brain_refusal(candidate)):      # last, so a taken name still names its holder; a board that already has such an id keeps it
            return why, ""
        return None


def world(backends: Any, members_file: str = "") -> tuple[tuple[str, ...], frozenset[str], dict[str, str]]:
    """(the board ids, the ids of the backends that are no board, the declared addresses) from the front door's backends (`frontdoor_config.Settings.backends`) and the boards the members file lists
    that no backend names (a board seen from its own config, which has no `[frontdoor]` table). A members file that cannot be read adds none."""
    boards = [b.name for b in backends if b.kind == "board"]
    other = frozenset(b.name for b in backends if b.kind != "board")
    declared = {b.name: b.address for b in backends if b.kind == "board" and b.address}
    if members_file:
        try:
            for rec in _files.read_member_records(members_file).values():
                for n in rec.boards:
                    if n not in boards and n not in other:
                        boards.append(n)
        except _files.FileError:
            pass
    return tuple(boards), other, declared


def slug_of(text: str) -> str:
    """A member's name as a board address: lower-case, anything outside letters and digits one hyphen, trimmed to 32; `u` first when it starts with a digit; "board" when nothing is left."""
    t = text.strip().split("@", 1)[0] if "@" in text else text.strip()
    s = re.sub(r"[^a-z0-9]+", "-", t.lower()).strip("-")
    if s and s[0].isdigit():
        s = "u" + s
    s = s[:32].rstrip("-")
    return s if len(s) >= 2 else FALLBACK


def default_for(member: str, roster: Roster, ignore: str = "") -> str:
    """The address a board of `member` gets by default: their name as a slug, `-2`, `-3`, ... after it when the name is taken or reserved."""
    base = slug_of(member)
    n = 1
    while True:
        tail = "" if n == 1 else f"-{n}"
        cand = base[:32 - len(tail)].rstrip("-") + tail
        if roster.refusal(cand, ignore) is None:
            return cand
        n += 1


# ------------------------------------------------------------------------------------------------ writing

@contextlib.contextmanager
def _locked(real: str) -> Iterator[None]:
    import fcntl      # at the call: the puller's import chain reaches this module and loads on a machine with no fcntl
    fd = os.open(real + ".lock", os.O_RDWR | os.O_CREAT | getattr(os, "O_CLOEXEC", 0), 0o600)
    try:
        until = time.monotonic() + LOCK_SECONDS
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= until:
                    raise AddressError("the addresses file is being changed by someone else: try again in a moment") from None
                time.sleep(0.02)
        yield
    finally:
        os.close(fd)


def _write(real: str, data: dict[str, str]) -> None:
    """`data` in the place of the file, as one rename; the old file stays whole when anything fails before it."""
    text = (json.dumps(data, indent=2, sort_keys=True) + "\n").encode("utf-8")
    if len(text) > MAX_BYTES:
        raise AddressError(f"the addresses file would grow past {MAX_BYTES} bytes, so it is not changed")
    fd, part = tempfile.mkstemp(dir=os.path.dirname(real), prefix=".board-addresses-", suffix=".part")
    try:
        with os.fdopen(fd, "wb") as f:
            os.fchmod(f.fileno(), 0o644)
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(part, real)
    finally:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(part)


def _under_lock(members_file: str, edit: Any) -> Any:
    """Run `edit(current dict) -> (answer, new dict or None)` on the addresses read under the lock; a new dict is written. In the database where there is one (`_under_database`), else in the
    file. AddressError on a refusal, or on addresses that cannot be read or written."""
    if _ro.is_read_only():
        raise AddressError(_ro.REFUSAL)
    if _regdb.configured():
        return _under_database(members_file, edit)
    real = path_for(members_file)
    try:
        with _locked(real):
            answer, new = edit(read_file(members_file))
            if new is not None:
                _write(real, new)
            return answer
    except OSError as e:
        raise AddressError(f"{real} cannot be changed: {e.strerror or type(e).__name__}") from None


def _under_database(members_file: str, edit: Any) -> Any:
    """`_under_lock` with a registry database: `edit` runs on the addresses the registry database holds, under the lock of its state row, and the database is written first
    (one transaction); both files are rewritten from it afterwards, and a file that cannot be written is logged by its class and does not fail the change. AddressError on a refusal, or when the
    database cannot be read or written (naming its class)."""
    try:
        with _regstore.writing() as w:
            answer, new = edit(w.read().addresses)
            if new is not None:
                w.put_addresses(new)
    except AddressError:
        raise
    except Exception as e:      # noqa: BLE001  (the driver's errors, a password file, a database that is not loaded)
        raise AddressError(f"the registry database cannot be changed ({_regstore.why(e)}): nothing was written") from None
    if new is not None:
        _regexchange.export_quietly(members_file)
    return answer


def _roster(boards: tuple[str, ...], other_ids: frozenset[str], declared: dict[str, str], file: dict[str, str]) -> Roster:
    return Roster(tuple(boards), frozenset(other_ids), dict(declared), dict(file))


def rename(members_file: str, board: str, new: str, *, boards: tuple[str, ...], other_ids: frozenset[str] = frozenset(), declared: dict[str, str] | None = None,
           actor: str | None = None) -> str:
    """Make `new` (white space trimmed, lower-cased) the address of `board`; returns the address. `actor` is the sign-in address of the member who asks, who must be on the board: None is the owner's
    own command. The refusal of a name that is taken names the board that holds it only to the owner (a member is told only that it is taken). AddressError with the reason otherwise."""
    cand = (new or "").strip().lower()

    def edit(cur: dict[str, str]) -> tuple[str, dict[str, str] | None]:
        if actor is None and board not in boards:
            raise AddressError(f"no board {board!r}")
        if actor is not None:
            try:
                records = _files.read_member_records(members_file)
            except _files.FileError as e:
                raise AddressError(str(e)) from None
            who = _files.member_of_address(records, actor)
            if not who or board not in records[who].boards or board not in boards:
                raise AddressError("you are not a member of that board")
        roster = _roster(boards, other_ids, declared or {}, cur)
        r = roster.refusal(cand, board)
        if r:
            raise AddressError(r[0] if actor is None else (f"the address {cand!r} is taken" if r[1] else r[0]), r[1] if actor is None else "")
        if roster.address(board) == cand and cur.get(board) == cand:
            return cand, None
        out = dict(cur)
        out[board] = cand
        return cand, out

    return _under_lock(members_file, edit)


# ------------------------------------------------------------------------------------------------ the boards that have no address yet

@dataclass(frozen=True)
class Proposal:
    board: str
    address: str            # "" when no address could be made (see `why`)
    why: str


def plan_defaults(members_file: str, *, boards: tuple[str, ...], other_ids: frozenset[str] = frozenset(), declared: dict[str, str] | None = None,
                  file: dict[str, str] | None = None) -> list[Proposal]:
    """For each board with no address of its own (none in the file, none declared) whose id cannot be its name (a name the rule of board_names refuses): the address it would get. A board whose id
    is usable is not listed: its name is its id, one value. A board with exactly one member gets that member's name as a slug; one that no one person owns is reported with an empty address,
    never guessed. Reads the members file; writes nothing."""
    declared, file = dict(declared or {}), dict(file or {})
    try:
        records = _files.read_member_records(members_file)
    except _files.FileError as e:
        raise AddressError(str(e)) from None
    out: list[Proposal] = []
    cur = dict(file)
    for b in boards:
        if cur.get(b) or declared.get(b):
            continue
        roster = _roster(boards, other_ids, declared, cur)
        owners = [m for m, rec in records.items() if b in rec.boards]
        if roster.refusal(b, b) is None:
            continue                                    # its id is usable as its name: a board's name is its id unless that cannot be one
        elif len(owners) == 1:
            addr = default_for(owners[0], roster, b)
        else:
            out.append(Proposal(b, "", f"the id {b!r} cannot be a name and the board has {len(owners)} members: give it one with board-rename"))
            continue
        if addr == b:
            continue
        cur[b] = addr
        out.append(Proposal(b, addr, "" if not owners else f"from the member {owners[0]!r}"))
    return out


def apply_defaults(members_file: str, *, boards: tuple[str, ...], other_ids: frozenset[str] = frozenset(), declared: dict[str, str] | None = None) -> list[Proposal]:
    """Write what `plan_defaults` proposes, all in one rename, planned again under the lock from the file as it is then. Returns what it wrote (and what it reported)."""
    def edit(cur: dict[str, str]) -> tuple[list[Proposal], dict[str, str] | None]:
        props = plan_defaults(members_file, boards=boards, other_ids=other_ids, declared=declared, file=cur)
        made = {p.board: p.address for p in props if p.address}
        return props, ({**cur, **made} if made else None)
    return _under_lock(members_file, edit)


# ------------------------------------------------------------------------------------------------ the check: one name

def one_name_problems(backends: Any, file: dict[str, str] | None = None, *, path_prefix: str = "", board_url: str = "", own: str = "") -> list[str]:
    """The lines that say a board holds a second name: [] when each board has one name. `backends` are the front door's (`frontdoor_config.Settings.backends`), `file` the addresses file's content.

    A board has its id (the key everything internal uses) and its one name: the address of the file, else the `address` key, else the id. Two stored values for one board are a problem, and so
    is a stored address that differs from the id. Only the first board (`main`) is exempt, whose name is one of the owner's two names by the rule of board_names.OWNER_BOARD. When `own` names a board, its own config's `path_prefix` and the path of `board_url` (as written) are
    checked against its name the same way."""
    file = dict(file or {})
    out: list[str] = []
    for b in backends:
        if b.kind != "board":
            continue
        old: set[str] = set()
        name = resolve(b.name, b.address, file.get(b.name, ""))
        first = b.name == _names.OWNER_BOARD and name in _names.OWNER_NAMES
        old |= set(_names.aliases(name, b.name))        # the first board's other owner name is a built-in alias

        def two(where_a: str, a: str, where_b: str, bv: str) -> None:
            out.append(f"board {b.name!r} holds two names: {a!r} ({where_a}) and {bv!r} ({where_b}); a board has one name, so remove the second")

        if b.address and file.get(b.name) and b.address != file[b.name] and b.address.lower() not in old:
            two("[[frontdoor.backends]] address", b.address, FILE, file[b.name])
        if name != b.name and not first and b.name.lower() not in old:
            two("the board's id, [[frontdoor.backends]] name", b.name, "its address", name)
        if own == b.name:
            for where, v in (("[web] path_prefix", path_prefix.strip("/")), ("the path of [instance] board_url", (urlsplit(board_url).path if board_url else "").strip("/").split("/", 1)[0])):
                if v and v != name and v.lower() not in old:
                    two("the board's name", name, where, v)
    return out

