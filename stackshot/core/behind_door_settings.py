"""behind_door_settings.py: the `[behind_frontdoor]` table of a board's config, read into settings (the part of `core/behind_door.py` that parses it).

`settings(cfg)` says what a board behind a front door is told to do (check the signed identity of every call, read its members from the front door's file, offer the sign-in service's token
check); `parse` also says what is wrong; `notes` is those problems as the config notes' lines. The keys of the table are described in `core/behind_door.py`.

Absent table: `settings()` is all off. A key that is present but wrong is not read as absent: a board that was told to check identities and cannot read its secret refuses every call, and a board
that was told to read its members and cannot refuses everyone (never the other way: an unreadable file lets nobody in). Reads the config; nothing here runs at import.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any

from stackshot.core import board_names as _names
from stackshot.core import config as _cfg
from stackshot.core import frontdoor_identity as _ident
from stackshot.core import text as _textlib

TABLE = "behind_frontdoor"
MAX_AGE_LIMIT = 3600.0


@dataclass(frozen=True)
class Settings:
    identity: bool = False          # check the signed identity of every call (the key identity_secret_file is present, whatever its value)
    secret_file: str = ""
    max_age: float = _ident.MAX_AGE
    members: bool = False           # read the members from the front door's file (the key members_file is present, whatever its value)
    members_file: str = ""
    board: str = ""
    verify: bool = False            # offer the token check to the sign-in service (the key verify_secret_file is present, whatever its value)
    verify_file: str = ""
    brains: frozenset[str] = frozenset()    # the ids of the front door's brain backends (`brains`): names in the members file that are no board (a board has no backend list of its own to say so)


@dataclass(frozen=True)
class Check:
    who: str = ""                   # the identity the call is for ("" when refused)
    refusal: str = ""               # the text the caller is told ("" when accepted)


def name_ok(board: str) -> bool:
    """Whether `board` is written as a backend's name (the front door's rule). Asked only where a members file is read, so the rule is not named by the code every board runs."""
    from stackshot.core.frontdoor_config import NAME
    return NAME.fullmatch(board) is not None


def parse(cfg: dict[str, Any] | None = None, files: bool = False) -> tuple[Settings, list[str]]:
    """(the settings, the problems) of the config `cfg` (the running one when None). Never raises. `files`: also stat the secret file for the problems (the notes do; a call never does)."""
    t = _cfg.get(TABLE, cfg=cfg)
    if t is None:
        return Settings(), []
    if not isinstance(t, dict):
        return Settings(identity=True, members=True, verify=True), [f"[{TABLE}] is not a table, so this board accepts no call, answers no token check and has no members until it is fixed: write [{TABLE}] with identity_secret_file, members_file and board_name"]
    out: list[str] = []
    identity, secret_file = "identity_secret_file" in t, _textlib.text_or_empty(t.get("identity_secret_file"))
    if identity:
        if not secret_file:
            out.append(f"[{TABLE}] identity_secret_file is not a path, so this board accepts no call until it is fixed: set it to the file that holds the secret the front door signs with")
        elif files:
            bad = _cfg.secret_file_mode_problem(os.path.expanduser(secret_file))
            if bad:
                out.append(f"[{TABLE}] identity_secret_file {os.path.expanduser(secret_file)} {bad}")
    verify, verify_file = "verify_secret_file" in t, _textlib.text_or_empty(t.get("verify_secret_file"))
    if verify:
        if not verify_file:
            out.append(f"[{TABLE}] verify_secret_file is not a path, so this board answers no token check until it is fixed: set it to the file that holds the secret the sign-in service signs a check with")
        elif files:
            bad = _cfg.secret_file_mode_problem(os.path.expanduser(verify_file))
            if bad:
                out.append(f"[{TABLE}] verify_secret_file {os.path.expanduser(verify_file)} {bad}")
    age = t.get("identity_max_age_seconds", _ident.MAX_AGE)
    if isinstance(age, bool) or not isinstance(age, (int, float)) or not 1 <= age <= MAX_AGE_LIMIT or age != age:
        out.append(f"[{TABLE}] identity_max_age_seconds = {str(age)[:60]!r} is not a number from 1 to {MAX_AGE_LIMIT:g}, so {_ident.MAX_AGE:g} is used")
        age = _ident.MAX_AGE
    members, members_file = "members_file" in t, _textlib.text_or_empty(t.get("members_file"))
    board = _textlib.text_or_empty(t.get("board_name"))
    if members:
        if not members_file:
            out.append(f"[{TABLE}] members_file is not a path, so this board has no members until it is fixed: set it to the front door's members file")
        if board and name_ok(board) and (why := _names.valid(board)):
            out.append(f"[{TABLE}] board_name: {why}, so this board has no members until it is fixed: set it to this board's name in the front door's [[frontdoor.backends]]")
            board = ""      # a name the rule refuses names no board: the same fail-closed state as a missing one
        elif not name_ok(board):
            out.append(f"[{TABLE}] board_name is {'missing' if not board else repr(board[:40])}, so this board has no members until it is fixed: set it to this board's name in the front door's "
                       f"[[frontdoor.backends]] (letters, digits, '.', '_' and '-')")
        if _cfg.get("members", cfg=cfg) is not None:
            out.append(f"[[members]] is not read while [{TABLE}] members_file is set: the front door's list is the board's one list of members (the older "
                       f"single-person keys of [instance] and [auth] name nobody to sign in either)")
    elif "board_name" in t:
        out.append(f"[{TABLE}] board_name is used only with members_file, which is not set")
    raw = t.get("brains")
    if raw is not None and not (isinstance(raw, list) and all(isinstance(x, str) for x in raw)):
        out.append(f"[{TABLE}] brains is not a list of names, so it is read as empty: a brain the members file lists would show as a board until it is fixed")
        raw = None
    brains = frozenset(x.strip() for x in raw or () if x.strip())
    return Settings(identity, secret_file, float(age), members, members_file, board, verify, verify_file, brains), out


def settings(cfg: dict[str, Any] | None = None) -> Settings:
    return parse(cfg)[0]


def notes(cfg: dict[str, Any] | None = None) -> list[str]:
    """The `[behind_frontdoor]` lines of the config notes: [] when the config has no such table."""
    return parse(cfg, files=True)[1]
