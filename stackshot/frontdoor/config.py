"""config.py: what the front door reads from disk: its settings, the files of credentials and the members file.

    load(cfg=None)           → the Settings of the config (`core/frontdoor_config.py` parses and judges them), or ConfigError saying why the front door
                               cannot start (a backend's name that `core/board_names.py` refuses is one reason); a line for each smaller fault is left to the config notes (`notes()` in `core/config.py`) and printed at start
    read_secret(path, ...)   → the one value in a secret file, or FileError naming the path and the reason (never the content)
    read_members(path)       → {member: [backend names]} from the members file, read at each call
                               (both are `core/frontdoor_files.py`, shared with a board behind the front door, and are re-exported here)
    is_own_board(url)        → whether a url is this machine's own board: the loopback address on the port of `[server] port`
    own_boards(settings)     → the board backends that are this machine's own board
    unusable_files(settings) → why a file the front door reads at each request cannot be used now (`--check` says it)

A secret file is read through one opened descriptor, as a brain's `secret_file` is (`projects/brains.py: secret`): it must be a regular file, private
to its owner (a file group or others can read is refused, the one wording of `core/config.py: secret_mode_text`), at most MAX_BYTES, text whose first
non-empty line is the value, with no control character and at least `min_len` characters. Nothing it holds is ever put in a message or a log.
"""
from __future__ import annotations

from typing import Any

from stackshot.core import board_names as _names
from stackshot.core import config as _cfg
from stackshot.core import frontdoor_config as _fc
from stackshot.core.frontdoor_config import Backend, Settings, is_own_board, own_boards   # noqa: F401  (re-exported: the front door's own names for them)
from stackshot.core.frontdoor_files import FileError, MAX_BYTES, MIN_SECRET, _read_text, members_file_fault, read_members, read_secret   # noqa: F401  (re-exported: the front door's own names for them)


class ConfigError(Exception):
    """The front door cannot start: the message says what is missing, in words a person can act on."""


def load(cfg: dict[str, Any] | None = None) -> Settings:
    """The settings of `cfg` (the running config when None); ConfigError when the front door cannot serve with them."""
    settings, problems = _fc.parse(cfg)
    why = _fc.blocking(settings)
    why += [f"backend {b.name!r}: {r}" for b in settings.backends if (r := _names.valid(b.name))]      # a backend's name is a board's address segment (core/board_names.py)
    if why:
        raise ConfigError("the front door does not start: " + "; ".join(why) + ("\n" + "\n".join(problems) if problems else ""))
    return settings


def personal_faults(settings: Settings, members: dict[str, list[str]] | None = None) -> list[str]:
    """One line for each personal brain (`personal = true`) whose members are not exactly one person: the front door does not start with any (it must fail loud, never serve).
    `members` is {member: [backend names]}; None reads the members file now, and a file that cannot be read is left to `unusable_files` (nothing is judged without it)."""
    mine = [b for b in settings.brains() if b.personal]
    if not mine:
        return []
    if members is None:
        try:
            members = read_members(settings.members_file)
        except FileError:
            return []
    out = []
    for b in mine:
        who = sorted(m for m, names in members.items() if b.name in names)
        if len(who) != 1:
            out.append(f"personal brain {b.name!r} has {len(who)} members ({', '.join(who) or 'none'}): list exactly one member for it in the members file")
    return out


def member_rule_faults(settings: Settings, members: dict[str, list[str]] | None = None) -> list[str]:
    """One line for each `[frontdoor.members]` entry whose member the members file does not list (a misspelled key would hold nobody): the front door does not start with any.
    `members` as for `personal_faults`."""
    if not settings.members:
        return []
    if members is None:
        try:
            members = read_members(settings.members_file)
        except FileError:
            return []
    return [f"[frontdoor.members.{m!r}] is no member of the members file: write the member's key there exactly" for m in settings.members if m not in members]


def credentials(b: Backend) -> dict[str, str]:
    """The values of a backend's credential files, read now: {"token": ...} or {"client_id": ..., "client_secret": ..., "scopes": ...}. FileError when one cannot be used."""
    if b.oauth:
        return {"client_id": read_secret(b.client_id_file, "oauth client_id_file", 1), "client_secret": read_secret(b.client_secret_file, "oauth client_secret_file"),
                "scopes": b.scopes}
    return {"token": read_secret(b.token_file, "token_file")}


def _members_file_ok(path: str) -> None:
    """The members file as the doctor judges it: the file itself, not the last-good copy that stands in for it at a request (FileError says so)."""
    if why := members_file_fault(path):
        raise FileError(why)


def unusable_files(settings: Settings) -> list[str]:
    """Why a file the front door reads at each request cannot be used now ([] when all can): the identity secret (when one is named), the members file and every
    backend's credential files, each read as a request reads it. Every one is tried. The lines name paths and keys, never a value."""
    reads: list[tuple[str, Any]] = []
    if settings.identity_secret_file:
        reads.append(("", lambda: read_secret(settings.identity_secret_file, "identity_secret_file")))
    reads.append(("", lambda: _members_file_ok(settings.members_file)))
    reads += [(f"backend {b.name}: ", lambda b=b: credentials(b)) for b in settings.backends]
    out = []
    for label, read in reads:
        try:
            read()
        except FileError as e:
            out.append(f"{label}{e}")
    return out
