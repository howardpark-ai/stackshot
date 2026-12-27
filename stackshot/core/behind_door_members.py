"""behind_door_members.py: the members of a board behind a front door, read from the front door's registry: its database where the config has one, else its members file (the part of `core/behind_door.py` that reads them).

`people(cfg)` is the members the file lists for this board, `members(cfg)` their names, `boards_of(address, cfg)` the boards one member is on, `members_file_absent(cfg)` whether
nothing at all is at the file's path. Which file, and which board's name to read it under, come from `behind_door_settings.settings`; what is said in the log goes through `behind_door_log._tell`, and
`behind_door_log._SERVING` says whether this process is the board server. `core/members.py` turns `people` into the board's people. Nothing here runs at import.
"""
from __future__ import annotations

import os
import time
from typing import Any

from stackshot.core import behind_door_log as _log
from stackshot.core import behind_door_settings as _door
from stackshot.core import board_addresses as _addresses
from stackshot.core import board_names as _names
from stackshot.core import config as _cfg
from stackshot.core import frontdoor_files as _files
from stackshot.core import passmemo as _passmemo
from stackshot.registry import connect as _regdb

RACY_SECONDS = 2.0                           # a members file younger than this when it was read is read again next time, whatever its stamp says (a rewrite inside the clock's tick)


# ------------------------------------------------------------------------------------------------ the members

_cache: dict[str, tuple[tuple[int, int, int, int], bool, dict[str, _files.Member]]] = {}
failed_reads = 0      # how often the members could not be read, so that a caller can tell that "nobody" from one who is not listed


def _nothing_at(p: str) -> bool:
    """Whether nothing at all is at this path (a link that leads nowhere, a folder or a path that cannot be looked at is not nothing)."""
    try:
        os.lstat(p)
    except FileNotFoundError:
        return True
    except (OSError, ValueError):
        return False
    return False


def _read_members(path: str) -> dict[str, _files.Member]:
    """The front door's members, `{member: Member}` (`frontdoor_files.read_member_records`). A members file is read again only when its stamp changed (one stat per call), and always when it was
    written within RACY_SECONDS of being read. With a registry database nothing is kept here: the file's stamp says nothing about the database, whose reader keeps its own read for
    `cache_seconds`, so a member removed there is gone from the next read of it.
    Members that cannot be read are nobody (said once in the log), never everybody."""
    p = os.path.expanduser(path)
    st, sig = None, (0, 0, 0, 0)
    if not _regdb.configured():
        try:
            st = os.stat(p)
            sig = (st.st_mtime_ns, st.st_ctime_ns, st.st_size, st.st_ino)
        except OSError:
            pass
    global failed_reads
    have = _cache.get(p)
    if have is not None and st is not None and have[0] == sig and have[1]:
        return have[2]
    try:
        said: list[str] = []
        data = _files.read_member_records(p, said)
        for line in said:
            _log._tell(line)
    except _files.FileError as e:
        if _log._SERVING or not _nothing_at(p):      # a reading-only tool on a machine that never held the file has nothing to say; a file that is there and fails says so everywhere
            _log._tell(str(e))
        _cache.pop(p, None)
        failed_reads += 1
        return {}
    if st is not None:
        _cache[p] = (sig, time.time() - st.st_mtime > RACY_SECONDS, data)
    return data


def people(cfg: dict[str, Any] | None = None) -> tuple[tuple[str, tuple[str, ...], tuple[str, ...]], ...] | None:
    """The members the front door's members file lists for this board, in the file's order, each as (name, aliases, sign-in addresses); () when it lists none or cannot be read; None when this board does not
    read its members from a front door. The name is the member's key in the file, which is also the identity the front door signs for the member's calls."""
    s = _door.settings(cfg)
    if not s.members:
        return None
    if not s.members_file or not _door.name_ok(s.board):
        return ()
    return tuple((m, rec.aliases, rec.emails) for m, rec in _read_members(s.members_file).items() if s.board in rec.boards)


def everyone(cfg: dict[str, Any] | None = None) -> dict[str, _files.Member]:
    """Every member of the front door's members file, on this board or not: {member: Member}; {} when this board reads no members file, or it cannot be read."""
    s = _door.settings(cfg)
    return _read_members(s.members_file) if s.members and s.members_file else {}


def records_for_sign_in(cfg: dict[str, Any] | None = None) -> dict[str, _files.Member] | None:
    """This board's members for the question whether an address may sign in (service/sign_in_check.py): {member: Member}; None when this board does not read its members from a front door.
    Raises when they cannot be read, where `people` answers nobody: a no from a list nobody read would end sign-ins that are good. The last good copy stands in as everywhere."""
    s = _door.settings(cfg)
    if not s.members:
        return None
    if not s.members_file or not _door.name_ok(s.board):
        raise _files.FileError("[behind_frontdoor] names no usable members_file and board_name")
    p = os.path.expanduser(s.members_file)
    db = _files.database_members(p)
    if db is not None and not db[3]:
        raise _files.FileError("the registry database does not hold the entry fields, so no admin mark can be read")
    records = _files.member_records(db[0]) if db is not None else _files.read_member_records(p)
    return {m: rec for m, rec in records.items() if s.board in rec.boards}


def members_file_absent(cfg: dict[str, Any] | None = None) -> bool:
    """Whether this board reads its members from a front door's file (`[behind_frontdoor]` members_file and board_name, both usable) and nothing at all is at that
    path: a machine that only reads the board's text and never held the file. A file that is there and cannot be read or is not valid, a link that leads nowhere, a
    folder, or a path that cannot be looked at is not absent. Where the config names a registry database the file is no source and its absence says nothing: the members are the
    database's (or its last-good copy's, or nobody), so this is False. For naming only (`members.naming`): who is a member and who may sign in never asks this."""
    s = _door.settings(cfg)
    if not s.members or not s.members_file or not _door.name_ok(s.board) or _regdb.configured(cfg):
        return False
    try:
        os.lstat(os.path.expanduser(s.members_file))
    except FileNotFoundError:
        return True
    except (OSError, ValueError):
        return False
    return False


def registry_elsewhere(cfg: dict[str, Any] | None = None) -> bool:
    """Whether the config names a registry database that this box does not hold: nothing is at its password file and the box is not the server host. For naming
    only (`members.naming` and `members.prose_name`): who is a member and who may sign in never asks this."""
    s = _regdb.settings(cfg) if _regdb.configured(cfg) else None
    return s is not None and _nothing_at(s.password_file) and bool(_cfg.server_host_refusal(cfg))


def members(cfg: dict[str, Any] | None = None) -> tuple[str, ...] | None:
    """The identities the front door's members file lists for this board, in the file's order; () when it lists none or cannot be read; None when this board does not read its members from a front door."""
    p = people(cfg)
    return None if p is None else tuple(name for name, _a, _e in p)


def own_address(cfg: dict[str, Any] | None = None) -> str:
    """The address this board has been given ("" when none): the entry of `board-addresses.json` beside the members file, else the `address` of this board's `[[frontdoor.backends]]` table in this
    config. A board with neither (or one that reads no members file) has none, so it keeps the root address: its id alone is never turned into one. Never raises.
    A page draw asks it for every row: inside a memo scope (core/passmemo.py) it is worked out once for the running config."""
    if cfg is None:
        return _passmemo.once("own-address", lambda: _own_address(None))
    return _own_address(cfg)


def _own_address(cfg: dict[str, Any] | None) -> str:
    try:
        from stackshot.core import frontdoor_config as _fc
        s = _door.settings(cfg)
        if not s.members or not s.members_file or not s.board:
            return ""
        declared = next((b.address for b in _fc.parse(cfg)[0].backends if b.name == s.board and b.kind == "board"), "")
        got = _addresses.stored(s.members_file).get(s.board, "") or declared
        return got if got and not _names.valid(got) else ""
    except Exception:
        return ""


SITE_PREFIX = "stackshot: "                  # the words before a board's name in its header and its tab; the installed app's own name stays "stackshot"


def own_name(cfg: dict[str, Any] | None = None) -> str:
    """The one name this board is shown under ("" when there is no record to read it from): its address (`own_address`: the name in its web address), else its id. No title of its own: a second
    label is a second name. "" for a board that reads no members file (no front door) or has no usable id. Never raises."""
    try:
        s = _door.settings(cfg)
        if not s.members or not s.members_file or not s.board:
            return ""
        return own_address(cfg) or s.board
    except Exception:
        return ""


def site_title(cfg: dict[str, Any] | None = None) -> str:
    """The title of the board's header and tab: `stackshot: <own_name>`; "" when the board has no record to read it from (the caller then uses the config's `[instance] title`)."""
    n = own_name(cfg)
    return SITE_PREFIX + n if n else ""


def listed(address: str, cfg: dict[str, Any] | None = None) -> bool:
    """Whether the front door's members file still has this sign-in address on at least one board (a brain counts: it is listed, though it is no board of the list). False for an address the file does not
    have, an entry that lists no board (a person taken off their last board, which the invitations keep only to refuse their account), a file that cannot be read, and a board that reads no such file."""
    s = _door.settings(cfg)
    if not s.members or not s.members_file:
        return False
    records = _read_members(s.members_file)
    who = _files.member_of_address(records, address)
    return bool(who and records[who].boards)


def boards_of(address: str, cfg: dict[str, Any] | None = None) -> tuple[tuple[str, str], ...] | None:
    """The boards the member whose sign-in address is `address` is on, each as (name, label), in the file's order; () when the file has no member with that address (or cannot be read); None when this
    board does not read its members from a front door's file. The file is read as `people` reads it (by stamp, at each call), so a member taken off a board is gone from the next call. The label is the name again: a board has no
    second name to show. A brain (a backend of kind brain, a name of `brains`, or a name ending in `-brain`), a name that cannot be an address, and a board recorded but hosted nowhere (`unhosted`, unless the front door has a backend for it) are not boards of the list."""
    got = board_ids_of(address, cfg)
    return None if got is None else tuple((shown, shown) for _i, shown in got)


def primary_email_of(address: str, cfg: dict[str, Any] | None = None) -> str:
    """The first sign-in address of the member of the front door's file who has `address` (a member is listed on every board of theirs, this one or not); "" when the file has no such member, cannot be read,
    or this board reads no file."""
    s = _door.settings(cfg)
    if not s.members or not s.members_file or not address:
        return ""
    return next((rec.emails[0] for rec in _read_members(s.members_file).values() if address in rec.emails and rec.emails), "")


def display_name_of(address: str, cfg: dict[str, Any] | None = None) -> str:
    """The name to show for the member of the front door's file who has `address`: the entry's `display_name`, else the member's key when it is a name (a key with an `@` is an address and is never shown);
    "" when the file has no such member, cannot be read, or holds no name for them. The caller says what to show then."""
    s = _door.settings(cfg)
    if not s.members or not s.members_file or not address:
        return ""
    records = _read_members(s.members_file)
    who = _files.member_of_address(records, address)
    if not who:
        return ""
    shown = records[who].display_name or " ".join(who.split())
    return "" if "@" in shown else shown


def board_ids_of(address: str, cfg: dict[str, Any] | None = None) -> tuple[tuple[str, str], ...] | None:
    """`boards_of` with each board's id (the key machines use: the members file's, the backend's) beside its shown name: ((id, name), ...) in the file's order; the same () and None."""
    from stackshot.core import frontdoor_config as _fc
    s = _door.settings(cfg)
    if not s.members or not s.members_file:
        return None
    records = _read_members(s.members_file)
    who = _files.member_of_address(records, address)
    if not who:
        return ()
    known = {b.name: b for b in _fc.parse(cfg)[0].backends}
    file = _addresses.stored(s.members_file)
    out = []
    for name in records[who].boards:
        b = known.get(name)
        if (b is not None and b.kind != "board") or name in s.brains or name.endswith(_names.BRAIN) or _names.valid(name) or (b is None and name in records[who].unhosted):
            continue
        out.append((name, _addresses.resolve(name, b.address if b is not None else "", file.get(name, ""))))
    return tuple(out)


def rights_of(address: str, cfg: dict[str, Any] | None = None) -> tuple[Any, ...]:
    """What the members say of the member who signs in as `address` that decides what may be shown to them (() for none): the key, the boards, the addresses and the admin mark. web/kept_rows.py serves a copy only while this is as it was."""
    s = _door.settings(cfg)
    if not s.members or not s.members_file:
        return ()
    records = _read_members(s.members_file)
    who = _files.member_of_address(records, address)
    if not who:
        return ()
    r = records[who]
    return who, r.boards, r.emails, r.admin, r.unhosted


def member_key_of(address: str, cfg: dict[str, Any] | None = None) -> str:
    """The member's key in the members file for the sign-in address `address` ("" for none): the identity the front door signs for that member's calls."""
    s = _door.settings(cfg)
    if not s.members or not s.members_file:
        return ""
    return _files.member_of_address(_read_members(s.members_file), address) or ""
