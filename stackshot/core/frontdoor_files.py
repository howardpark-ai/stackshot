"""frontdoor_files.py: what the front door and a board behind it read: a secret file and the members.

    read_secret(path, ...)   -> the one value in a secret file, or FileError naming the path and the reason (never the content)
    read_members(path)       -> {member: [backend names]}, read at each call
    members_file_fault(path) -> why the members' source cannot be used as it should ("" when it can), whatever the last-good copy holds
    members_fallback_age(path) -> None when the source is read, else the age of the last-good copy that stands in for it
    read_member_records(path) -> {member: Member} the same members with each one's aliases and sign-in addresses, no name or address in two members

The members come from the registry database when the config has a `[registry_database]` table, and from the members file `path` when it has none (`registry/connect.py: configured`). With a
database, `path` only names which registry the last-good copy is of: the file is never opened.

A secret file is read through one opened descriptor, as a brain's `secret_file` is (`projects/brains.py: secret`): it must be a regular file, private
to its owner (a file group or others can read is refused, the one wording of `core/config.py: secret_mode_text`), at most MAX_BYTES, text whose first
non-empty line is the value, with no control character and at least `min_len` characters. Nothing it holds is ever put in a message or a log.

The readers are in core/ because both ends use them: the front door (`stackshot/frontdoor/config.py` re-exports them) and a board behind it
(`core/behind_door.py`: the board's copy of the signing secret, and its members read from the front door's members file).
"""
from __future__ import annotations

import errno
import json
import os
import stat
from dataclasses import dataclass

from stackshot.core import config as _cfg
from stackshot.core import members as _members
from stackshot.core import registry_snapshot as _snapshot
from stackshot.registry import connect as _regdb

MAX_BYTES = 64 * 1024            # a secret or a members file larger than this is refused unread (a secret is a few dozen bytes; a stray big file is no secret)
MIN_SECRET = 16                  # a signing secret, a bearer token or an OAuth client secret shorter than this is not used


class FileError(Exception):
    """A secret or members file cannot be used: the message names the path and the reason, never a value."""


def _read_text(path: str, what: str) -> str:
    p = os.path.expanduser(path)
    try:
        fd = os.open(p, os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_CLOEXEC", 0))      # O_NONBLOCK: a FIFO opens without waiting for a writer
    except OSError as e:
        raise FileError(f"{what} {p} cannot be read: {e.strerror or type(e).__name__}") from None
    try:
        st = os.fstat(fd)
        if stat.S_ISDIR(st.st_mode):
            raise FileError(f"{what} {p} cannot be read: {os.strerror(errno.EISDIR)}")
        if not stat.S_ISREG(st.st_mode):
            raise FileError(f"{what} {p} cannot be read: not a regular file")
        if what != "members_file":
            bad = _cfg.secret_mode_text(st.st_mode)
            if bad:
                raise FileError(f"{what} {p} {bad}")
        if st.st_size > MAX_BYTES:
            raise FileError(f"{what} {p} is larger than {MAX_BYTES} bytes, so it is not used")
        data = b""
        while len(data) <= MAX_BYTES:
            chunk = os.read(fd, MAX_BYTES + 1 - len(data))
            if not chunk:
                break
            data += chunk
    except OSError as e:
        raise FileError(f"{what} {p} cannot be read: {e.strerror or type(e).__name__}") from None
    finally:
        os.close(fd)
    if len(data) > MAX_BYTES:
        raise FileError(f"{what} {p} is larger than {MAX_BYTES} bytes, so it is not used")
    try:
        return data.decode("utf-8")
    except ValueError:
        raise FileError(f"{what} {p} cannot be read: not text") from None


def read_secret(path: str, what: str = "secret_file", min_len: int = MIN_SECRET) -> str:
    """The value in the secret file `path`; `what` names the key in a message. FileError when the file cannot be used."""
    raw = _read_text(path, what)
    v = next((ln.strip() for ln in raw.splitlines() if ln.strip()), "")
    if not v:
        raise FileError(f"{what} {os.path.expanduser(path)} is empty")
    if not v.isprintable():
        raise FileError(f"{what} {os.path.expanduser(path)} has an unusable value (a control or other non-printable character)")
    if len(v) < min_len:
        raise FileError(f"{what} {os.path.expanduser(path)} has an unusable value (shorter than {min_len} characters)")
    return v


def read_env_value(path: str, name: str, what: str) -> str:
    """The value of `name` in the env file `path`, a private file like a secret file (`export ` and a pair of quotes come off; the last line of a name counts). `what` names the key in a message.
    FileError when the file cannot be used or holds no usable value; the message holds nothing from the file."""
    value = ""
    for line in _read_text(path, what).splitlines():
        key, eq, rest = line.strip().removeprefix("export ").partition("=")
        if eq and key.strip() == name:
            value = rest.strip()
            if len(value) > 1 and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1]
    if not value or not value.isprintable() or any(c.isspace() for c in value):
        raise FileError(f"{what} {os.path.expanduser(path)} holds no usable {name}")
    return value


@dataclass(frozen=True)
class Member:
    """One member of the members file: the backends the member is on, the other names a line of a board's `next` may open with, and the sign-in addresses that are this member."""
    boards: tuple[str, ...] = ()
    aliases: tuple[str, ...] = ()
    emails: tuple[str, ...] = ()
    display_name: str = ""      # the name the pages show for this member (an object entry's `display_name`, white space collapsed); "" = none written
    unhosted: tuple[str, ...] = ()      # boards of `boards` recorded in the registry and hosted nowhere yet (an object entry's `unhosted`): no list shows them
    admin: bool = False      # an object entry's `"admin": true`, read by the sign-in question alone (`members.sign_in_list`)


def _names(v: object) -> tuple[str, ...]:
    """The strings of a JSON list, white space trimmed, none empty, no repeat; () for anything that is no list."""
    out: list[str] = []
    for x in v if isinstance(v, list) else ():
        if isinstance(x, str) and x.strip() and x.strip() not in out:
            out.append(x.strip())
    return tuple(out)


def _listed(v: object, what: str, said: list[str]) -> tuple[str, ...]:
    """`_names(v)`, with a line in `said` for each entry of the list that is dropped as blank or no text; `what` names such an entry in the line."""
    for x in v if isinstance(v, list) else ():
        if not isinstance(x, str) or not x.strip():
            said.append(f"members_file: {what} is {'blank' if isinstance(x, str) else 'not text'}, so it is not read")
    return _names(v)


def _fold(x: str) -> str:
    """What two names or addresses of the members file are compared by. A name: as a board looks a name up (`members._clean`: white space collapsed, casefolded), so two spellings the lookup reads as one
    name never belong to two members. Text with an `@` is an address: stripped and lower-cased only (casefold would make two distinct addresses one)."""
    return x.strip().lower() if "@" in x else _members._clean(x)


def read_member_records(path: str, notes: list[str] | None = None) -> dict[str, Member]:
    """The members file, `{member: value}`, as records. The key is the member's identity (the name the proxy sets the identity header to, and the name a board stores the person under). The value is
    either a list of backend names (the older form: `"alice@x": ["main", "side"]`, where the key is also the one sign-in address, as written) or an object
    `{"boards": ["main"], "aliases": ["PJ"], "emails": ["pat@x", "pat@y"]}` for a person who signs in with several addresses or is known by another name. The `emails` of an object are kept in lower case
    and each needs an `@`; an object with none and a key written like an address has the key as its address. A value that is neither a list nor an object is a member of nothing.

    No name or address belongs to two members (compared as `_fold` says). A key comes first: of two keys that fold to one only the first is a member. Then, in the file's order, an alias or address that
    another member's key or an earlier member already has is dropped from the later one. An entry on no board (empty `boards`) comes after every member who is on one: it takes no alias or address from
    them, by its key or by its lists. Each thing dropped, a blank alias or address or one that is no text included, is a line appended to `notes`, when one is given; so is a key with a character outside
    printable ASCII (U+0020 to U+007E), which the front door's headers cannot carry (the member cannot sign in through it; the entry is read like any other).
    Read at each call, from the registry database or from the file as the module's head says. When that source cannot be used, its last good copy stands in (`core/registry_snapshot.py`, up to its maximum age). FileError when neither can be used: the caller treats that as no one being a member."""
    return member_records(_members_object(path), notes)


def file_pairs(path: str) -> list[tuple[str, object]]:
    """The (key, value) pairs of the members FILE, as written and in its order: never the database and never the last-good copy (the import of the registry reads what the file says). FileError when it cannot be used."""
    return _members_pairs(_read_text(path, "members_file"), path)


def member_records(pairs: list[tuple[str, object]], notes: list[str] | None = None) -> dict[str, Member]:
    """`read_member_records` over pairs already read: the same rules, the same `notes`."""
    said = notes if notes is not None else []
    parsed: list[tuple[str, Member]] = []
    keys: dict[str, str] = {}                           # folded key -> the key as written, of the member that has it
    place: dict[str, int] = {}                          # key -> where it stands in the source, for a line that must not print it

    def named(key: str) -> str:
        """A key as a line says it: a key that is an address is never printed (the lines go to the log)."""
        return f"the address-keyed entry {place[key]}" if "@" in key else repr(key)

    for at, (key, v) in enumerate(pairs, 1):
        place.setdefault(key, at)
        if _fold(key) in keys:
            second = f"the address-keyed entry {at}" if "@" in key else repr(key)
            said.append(f"members_file lists {second} and {named(keys[_fold(key)])}: they are one name (case and spacing aside), so only the first is a member")
            continue
        keys[_fold(key)] = key
        if any(not " " <= c <= "~" for c in key):
            said.append(f"members_file: the key {named(key)} is not printable ASCII, which the front door's headers cannot carry, so that member cannot sign in through it: "
                        f"use an ASCII key and put the other spelling in aliases")
        if isinstance(v, dict):
            emails: list[str] = []
            for e in _listed(v.get("emails"), f"an entry of the emails of {named(key)}", said):
                if "@" in e:
                    emails.append(e.lower())
                else:
                    said.append(f"members_file: an entry of the emails of {named(key)} has no @, so it is not read")
            if not emails and "@" in key:
                emails = [key]
            aliases = _listed(v.get("aliases"), f"an alias of {named(key)}", said)
            shown = v.get("display_name")
            shown = " ".join(shown.split()) if isinstance(shown, str) else ""
            if shown and "@" in shown:
                said.append(f"members_file: the display_name of {named(key)} has an @, so it is not read (a name is never an address)")
                shown = ""
            parsed.append((key, Member(_names(v.get("boards")), aliases, tuple(dict.fromkeys(emails)), shown, _names(v.get("unhosted")), v.get("admin") is True)))
        else:
            parsed.append((key, Member(_names(v), (), (key,))))
    owner: dict[str, str] = {}                          # folded name or address -> the key of the member that has it

    def own(key: str, values: tuple[str, ...], what: str) -> tuple[str, ...]:
        kept = []
        for x in values:
            if owner.setdefault(_fold(x), key) == key:
                kept.append(x)
            else:
                said.append(f"members_file: {what} of {named(key)} is already {named(owner[_fold(x)])}'s, so it is not read for {named(key)}")
        return tuple(kept)

    done: dict[str, Member] = {}
    on_a_board = [(k, m) for k, m in parsed if m.boards]
    on_none = [(k, m) for k, m in parsed if not m.boards]
    for group in (on_a_board, on_none):                 # members on a board claim first, so an entry on no board takes nothing from them
        for key, _m in group:
            owner.setdefault(_fold(key), key)           # the keys of a group before any alias or address of it
        for key, m in group:
            done[key] = Member(m.boards, own(key, m.aliases, "an alias"), own(key, m.emails, "an address"), m.display_name, m.unhosted, m.admin)
    return {key: done[key] for key, _m in parsed}       # in the file's order


def _members_pairs(raw: str, path: str) -> list[tuple[str, object]]:
    try:
        d = json.loads(raw)
    except ValueError:
        raise FileError(f"members_file {os.path.expanduser(path)} is not valid JSON") from None
    if not isinstance(d, dict):
        raise FileError(f"members_file {os.path.expanduser(path)} is not a JSON object of member -> [boards]")
    return [(str(k).strip(), v) for k, v in d.items() if str(k).strip()]


def database_members(path: str) -> tuple[list[tuple[str, object]], float | None, str, bool] | None:
    """None when the config has no `[registry_database]` table. With one: (pairs, None, "database", whole) from a loaded database, or (pairs, age, "last-good", True) from the database's last good
    copy when it cannot be read or is not loaded. FileError when there is no usable copy. `whole` says each entry carries all its fields, an `invited` object included: a database below the
    migration that holds them is not whole, and such a read is not kept as the copy."""
    from stackshot.registry import reader as _reader
    got = _reader.read()
    if got is None:
        return None
    if got.state == "database":
        whole = got.extras is not None
        _snapshot.database_answered("members", path, json.dumps(dict(got.members)) if whole else None)
        return list(got.members), None, "database", whole
    stood = _snapshot.stand_in("members", path, got.state, lambda text: _members_pairs(text, path), got.quiet)
    if stood is None:
        why = "is not loaded" if got.state == "not-loaded" else "cannot be read"
        raise FileError(f"the registry database {why} and there is no usable last-good copy of it")
    return stood[0], stood[1], "last-good", True


def _members_loaded(path: str) -> tuple[list[tuple[str, object]], float | None, str]:
    """(the (key, value) pairs of the members, the age of the copy that stands in or None, the source: "database", "last-good" or "file"). With a registry database, `database_members`; the file
    is not read. Without one, the members file: a good read is kept as the last-good snapshot (`core/registry_snapshot.py`), and when the file is missing or unusable the snapshot instead:
    (its pairs, its age in seconds) while it is not older than the maximum age. FileError when nothing can be used."""
    db = database_members(path)
    if db is not None:
        return db[0], db[1], db[2]
    try:
        raw = _read_text(path, "members_file")
        pairs = _members_pairs(raw, path)
    except FileError as e:
        got = _snapshot.last_good("members", path)
        if got is None:
            raise
        try:
            return _members_pairs(got[0], path), got[1], "last-good"
        except FileError:
            raise e from None
    _snapshot.keep("members", path, raw)
    return pairs, None, "file"


def _members_object(path: str) -> list[tuple[str, object]]:
    """The (key, value) pairs of the members file in its order, a key trimmed and none empty. FileError as `read_member_records` says."""
    return _members_loaded(path)[0]


def member_pairs(path: str) -> list[tuple[str, object]]:
    """The (key, value) pairs of the members as they are kept now (the registry database where there is one, else the file; the last good copy when neither reads), as written and in order.
    Where `read_member_records` gives the records, this gives the entries' own fields (`invited` and the like). FileError as `read_member_records` says."""
    return _members_object(path)


def members_file_fault(path: str) -> str:
    """Why the members' source cannot be used as it should ("" when it can), whatever the last-good copy holds: what a doctor check says. The source is the registry database where there is one,
    else the members file. When the copy stands in, the line says so and for how long."""
    if _regdb.configured():
        try:
            age = members_fallback_age(path)
        except FileError as e:
            return str(e)
        return "" if age is None else f"the registry database cannot be read or is not loaded; its last-good copy stands in (age {int(age)}s, kept for {int(_snapshot.max_age())}s)"
    try:
        _members_pairs(_read_text(path, "members_file"), path)
        return ""
    except FileError as e:
        got = _snapshot.last_good("members", path)
        return f"{e}; the last-good copy stands in (age {int(got[1])}s, kept for {int(_snapshot.max_age())}s)" if got else str(e)


def members_fallback_age(path: str) -> float | None:
    """None when the members' source (the database, or the file) is read; the age in seconds of the last-good snapshot that stands in for it. FileError when neither can be used."""
    return _members_loaded(path)[1]


def members_source(path: str) -> tuple[str, float | None]:
    """Where the members are read from now: ("database", None), ("last-good", the copy's age in seconds) or ("file", None). FileError when none can be used."""
    _pairs, age, source = _members_loaded(path)
    return source, age


def read_members(path: str) -> dict[str, list[str]]:
    """{member: [backend names]}. The members file is a JSON object whose keys are the members' identities (as the proxy sets the identity header) and whose values are lists of backend names
    (`{"alice": ["a"], "bob": ["a", "b", "brain"]}`), or objects with a `boards` list (`read_member_records`); the registry database gives the same shape. Read at each call, so a change applies to the next request (a database read stands for its `cache_seconds`); the last good copy stands in for a source that cannot be used, as there. A member whose value is no list of
    names is a member of nothing. Every key as the source has it (the front door looks an identity up exactly). FileError when neither the source nor a copy can be used: the caller treats that as no one being a member."""
    return {k: list(_names(v.get("boards") if isinstance(v, dict) else v)) for k, v in _members_object(path)}


def member_of_address(records: dict[str, Member], address: str) -> str:
    """The member (the key of `records`) whose sign-in address is `address` (compared without regard to case), or "" when none has it or `address` is no address."""
    a = str(address or "").strip().lower()
    if "@" not in a:
        return ""
    for k, m in records.items():
        if a in (e.lower() for e in m.emails):
            return k
    return ""
