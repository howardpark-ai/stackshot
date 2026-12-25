"""brain_marks.py: is every brain entry of a personal board marked `personal = true`, with exactly one member?

The front door holds a brain to its one member only when its `[[frontdoor.backends]]` entry says `personal = true` (frontdoor/provider.py, frontdoor/config.personal_faults): an entry of a
personal board that lacks the line is served as a shared brain and nothing else notices. This reads the config the server runs (`[frontdoor]`, the home board's own kind), the
`stackshot.toml` of each board of `[board_create] boards_dir` and the members file. It only reads. A source it cannot read is a problem of its own. An instance whose config has no
`[frontdoor]` table serves no brain and has nothing to check. A problem names a board and a backend, never a member or an address."""
from __future__ import annotations

import os

from stackshot.core import board_names as _names
from stackshot.core import boards as _boards
from stackshot.core import config as _cfg
from stackshot.core import frontdoor_config as _fc
from stackshot.core import frontdoor_files as _files


def _kinds() -> tuple[dict[str, str], list[tuple[str, str]]]:
    """({board: the kind its config declares}, [(subject, why it cannot be read)]). The declared `[board] kind`, not `config.board_kind`, which calls a personal board with a second member
    shared: that board's brain must still be held to one member."""
    kinds: dict[str, str] = {}
    unread: list[tuple[str, str]] = []
    folder = _boards.boards_dir()
    try:
        os.listdir(folder)
    except FileNotFoundError:
        pass
    except OSError:
        unread.append(("the boards folder", "it cannot be read, so the boards in it are not checked"))
    found, skipped = _boards.readable_in(folder)
    for name in sorted([b.name for b in found] + [n for n, _why in skipped]):      # a board skipped for its store still has a kind to read
        try:
            kinds[name] = _cfg.kind_of(_cfg.get("board", "kind", cfg=_cfg.read(folder / name / "stackshot.toml")))
        except (OSError, ValueError):
            unread.append((f"board {name}", "its config cannot be read, so its brain is not checked"))
    home = str(_cfg.get("behind_frontdoor", "board_name") or "").strip() or _boards.MAIN
    kinds[home] = _cfg.kind_of(_cfg.get("board", "kind"))
    return kinds, unread


def _problems() -> list[tuple[str, str]]:
    if _cfg.get("frontdoor") is None:
        return []
    door = _fc.parse()[0]
    if not door.backends:
        return [("the front door", "its list of backends cannot be read, so no brain is checked")]
    kinds, out = _kinds()
    unread = {subject for subject, _why in out}
    try:
        members = _files.read_members(door.members_file)
    except _files.FileError:
        members = None
        out.append(("the members file", "it cannot be read, so no brain's members are counted"))
    boards = {b.name: {b.name, b.address} - {""} for b in door.boards()}
    for name in set(kinds) - set(boards):
        boards[name] = {name}
    for name in sorted(boards):
        brains = [b for b in door.brains() if b.label in boards[name] or b.name == name + _names.BRAIN]
        said: list[str] = []
        if name not in kinds:
            open_ = [b.name for b in brains if not b.personal]
            if open_ and f"board {name}" not in unread:
                said.append(f"its kind cannot be read here, and brain {', '.join(open_)} is not marked personal = true")
        elif kinds[name] == "personal":
            for b in brains:
                if not b.personal:
                    said.append(f"brain {b.name} is not marked personal = true")
                if members is not None and (n := sum(b.name in names for names in members.values())) != 1:
                    said.append(f"brain {b.name} has {n} members in the members file, not exactly one")
        if said:
            out.append((f"board {name}", "; ".join(said)))
    return out


def problems() -> list[tuple[str, str]]:
    """[(what it is about, what is wrong)], [] when nothing is. Never raises: a check that could not run is itself a problem, so it is not read as a pass."""
    try:
        return _problems()
    except Exception as e:  # noqa: BLE001
        return [("the personal brain check", f"it did not run ({type(e).__name__})")]
