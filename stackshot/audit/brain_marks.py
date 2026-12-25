"""brain_marks.py: is every brain entry of a personal board marked `personal = true`, with exactly one member?

The front door holds a brain to its one member only when its `[[frontdoor.backends]]` entry says `personal = true` (frontdoor/provider.py, frontdoor/config.personal_faults): an entry of a
personal board that lacks the line is served as a shared brain and nothing else notices. This reads the config the server runs (`[frontdoor]`, the home board's own kind), the
`stackshot.toml` of each board of `[board_create] boards_dir` and the members file. It only reads. A source it cannot read is a problem of its own, and each problem carries the fix that is right for it. An instance whose config has no
`[frontdoor]` table serves no brain and has nothing to check. A problem names a board and a backend, never a member or an address."""
from __future__ import annotations

import os

from stackshot.core import board_names as _names
from stackshot.core import boards as _boards
from stackshot.core import config as _cfg
from stackshot.core import frontdoor_config as _fc
from stackshot.core import frontdoor_files as _files

FIX_MARK = "mark that brain's [[frontdoor.backends]] entry personal = true, list one member for it, restart the front door"
FIX_UNREAD = "make what this names readable and valid; change no brain's mark on this finding's account"
FIX_NO_CONFIG = "read that board's [board] kind where its config is; mark its brain personal = true only if the kind is personal"
FIX_FAILED = "find why the check raises this error; change no brain's mark on this finding's account"


def _kinds() -> tuple[dict[str, str], list[tuple[str, str, str]]]:
    """({board: the kind its config declares}, [(subject, why it cannot be read, fix)]). The declared `[board] kind`, not `config.board_kind`, which calls a personal board with a second member
    shared: that board's brain must still be held to one member."""
    kinds: dict[str, str] = {}
    unread: list[tuple[str, str, str]] = []
    folder = _boards.boards_dir()
    try:
        os.listdir(folder)
    except FileNotFoundError:
        pass
    except OSError:
        unread.append(("the boards folder", "it cannot be read, so the boards in it are not checked", FIX_UNREAD))
    found, skipped = _boards.readable_in(folder)
    for name in sorted([b.name for b in found] + [n for n, _why in skipped]):      # a board skipped for its store still has a kind to read
        try:
            kinds[name] = _cfg.kind_of(_cfg.get("board", "kind", cfg=_cfg.read(folder / name / "stackshot.toml")))
        except (OSError, ValueError):
            unread.append((f"board {name}", "its config cannot be read, so its brain is not checked", FIX_UNREAD))
    home = str(_cfg.get("behind_frontdoor", "board_name") or "").strip() or _boards.MAIN
    kinds[home] = _cfg.kind_of(_cfg.get("board", "kind"))
    return kinds, unread


def _problems() -> list[tuple[str, str, str]]:
    if _cfg.get("frontdoor") is None:
        return []
    door = _fc.parse()[0]
    if not door.backends:
        return [("the front door", "its list of backends cannot be read, so no brain is checked", FIX_UNREAD)]
    kinds, out = _kinds()
    unread = {subject for subject, _why, _fix in out}
    try:
        members = _files.read_members(door.members_file)
    except _files.FileError:
        members = None
        out.append(("the members file", "it cannot be read, so no brain's members are counted", FIX_UNREAD))
    else:
        if _files.members_file_fault(door.members_file):      # read_members answers from the last good copy; the fault's own words hold a host path, so they are not repeated
            out.append(("the members file", "it cannot be read as it should, so members are counted from the last good copy", FIX_UNREAD))
    boards = {b.name: {b.name, b.address} - {""} for b in door.boards()}
    for name in set(kinds) - set(boards):
        boards[name] = {name}
    for name in sorted(boards):
        brains = [b for b in door.brains() if b.label in boards[name] or b.name == name + _names.BRAIN]
        said: list[str] = []
        fix = FIX_MARK
        if name not in kinds:
            open_ = [b.name for b in brains if not b.personal]
            if open_ and f"board {name}" not in unread:
                said.append(f"its kind cannot be read here, and brain {', '.join(open_)} is not marked personal = true")
                fix = FIX_NO_CONFIG
        elif kinds[name] == "personal":
            for b in brains:
                if not b.personal:
                    said.append(f"brain {b.name} is not marked personal = true")
                if members is not None and (n := sum(b.name in names for names in members.values())) != 1:
                    said.append(f"brain {b.name} has {n} members in the members file, not exactly one")
        if said:
            out.append((f"board {name}", "; ".join(said), fix))
    return out


def problems() -> list[tuple[str, str, str]]:
    """[(what it is about, what is wrong, how to put it right)], [] when nothing is. Never raises: a check that could not run is itself a problem, so it is not read as a pass."""
    try:
        return _problems()
    except Exception as e:  # noqa: BLE001
        return [("the personal brain check", f"it did not run ({type(e).__name__})", FIX_FAILED)]
