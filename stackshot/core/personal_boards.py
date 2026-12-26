"""personal_boards.py: which members of the members file still lack a personal board, and the settings of the verb that makes one (`stackshot board-personal`, cli.py).

A person's own board (`[board] kind = "personal"`, the person its only member) is made by the owner running that verb, never on a request path: signing in only notes in the access log that a board is
due (`personal_board_due`, core/invites.py). This module decides who is due and which port a new board takes. It makes nothing: the board itself is made by core/board_create.py, the one creation path.

The choices that are the owner's are settings of `[board_create]`, each with a default that makes nothing appear by itself:

    personal_port_base   the port numbers above it are the ones a personal board takes (unset: the verb refuses and says so)
    personal_accounts    "signed_in" (the default): a member counts once an account has signed in with their address; "registered": every registered address counts, even before the first sign-in
    personal_job         true: the fixed job `stackshot personal-boards` (core/personal_job.py) makes them with no hand step (unset: it makes nothing)
    personal_spend_cap_usd_per_day, personal_backup_destination
                         that job's daily spend cap (default 10) and backup destination (a short name, in the board's brain record)

`missing` reads the members as the members file holds them (`frontdoor_files.member_pairs`) and the boards as (name, kind) pairs (`kinds_in`): nothing else."""
from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from stackshot.core import boards as _boards
from stackshot.core import config as _cfg
from stackshot.core import frontdoor_files as _files

SIGNED_IN, REGISTERED = "signed_in", "registered"
ACCOUNTS = (SIGNED_IN, REGISTERED)
_PIN, _FORMER = "google_sub", "former_subs"      # the keys of an entry's `invited` (core/invites.py PIN, FORMER: not imported, that module reads the request's settings)
NOT_MEMBERS = ("agent", "machine")      # the `kind` an entry of the members file may carry to say it is no person


@dataclass(frozen=True)
class Settings:
    port_base: int = 0                  # 0 = unset
    accounts: str = SIGNED_IN
    job: bool = False                   # `stackshot personal-boards` makes boards only when this is true
    cap: float = 10.0                   # its boards' daily spend cap, in dollars
    backup: str = ""                    # its boards' backup destination


def settings_of(cfg: dict[str, Any]) -> Settings:
    """The verb's settings from the owner's parsed config. `accounts` is returned as written when it is not one of ACCOUNTS, so the caller can refuse it by name."""
    t = cfg.get("board_create") if isinstance(cfg.get("board_create"), dict) else {}
    base = t.get("personal_port_base")
    cap = t.get("personal_spend_cap_usd_per_day", 10)
    return Settings(base if isinstance(base, int) and not isinstance(base, bool) and 0 < base < 65535 else 0, str(t.get("personal_accounts") or SIGNED_IN), t.get("personal_job") is True,
                    float(cap) if isinstance(cap, (int, float)) and not isinstance(cap, bool) and cap > 0 else 0.0, str(t.get("personal_backup_destination") or ""))


def kinds_in(boards_dir: str, cfg: dict[str, Any] | None = None) -> list[tuple[str, str]]:
    """(name, [board] kind) of each board of `boards_dir`, by name: the boards `boards.readable_in` lists, and, for a folder it cannot read as a board (a store not made yet), the kind its stackshot.toml says,
    since a board that is not read still holds its member's place. A folder with no stackshot.toml that parses has no kind to count and is not listed.
    With `cfg` (the front door's parsed config) the home instance is listed too, under the name the members file knows it by (`[behind_frontdoor] board_name`, else `main`) and the kind `config.board_kind` gives it:
    it is no folder of `boards_dir`, yet a member alone on it holds a personal board."""
    folder = Path(os.path.expanduser(boards_dir))
    found, skipped = _boards.readable_in(folder)
    out = {b.name: b.kind for b in found}
    for name, _why in skipped:
        try:
            doc = tomllib.loads((folder / name / "stackshot.toml").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        board = doc.get("board")
        out[name] = _cfg.kind_of(board.get("kind") if isinstance(board, dict) else None)
    if cfg is not None:
        door = cfg.get("behind_frontdoor") if isinstance(cfg.get("behind_frontdoor"), dict) else {}
        home = door.get("board_name")
        out[home.strip() if isinstance(home, str) and home.strip() else _boards.MAIN] = _cfg.board_kind(cfg)
    return sorted(out.items())


def _due(key: str, value: Any, emails: tuple[str, ...], registered: bool) -> bool:
    """Whether the entry `key` (as written: `value`) is a person with an address who has signed in (or, with `registered`, has only been registered)."""
    if not emails:
        return False
    if isinstance(value, dict):
        if value.get("agent") or str(value.get("kind") or "").lower() in NOT_MEMBERS:
            return False
        if "invited" not in value:
            return True                         # written by hand, with its addresses: the owner's own entry
        got = value["invited"]
        pin = got.get(_PIN) if isinstance(got, dict) else None
        if not isinstance(pin, str):
            return False
        if pin:
            return True
        return registered and not (isinstance(got, dict) and got.get(_FORMER))
    return True                                 # the older list form: a key written as an address, written by hand



def held_by(records: dict[str, _files.Member], boards: list[tuple[str, str]]) -> dict[str, tuple[str, ...]]:
    """{member: the boards of `boards` that are their personal board}: kind "personal" and the members file lists exactly that member on it."""
    by_board: dict[str, set[str]] = {}
    for key, m in records.items():
        for b in m.boards:
            by_board.setdefault(b, set()).add(key)
    out: dict[str, tuple[str, ...]] = {}
    for name, kind in boards:
        if kind == "personal" and len(who := by_board.get(name, set())) == 1:
            key = next(iter(who))
            out[key] = (*out.get(key, ()), name)
    return out


def missing(pairs: list[tuple[str, Any]], boards: list[tuple[str, str]], registered: bool = False) -> list[tuple[str, str]]:
    """(member, address) of each member of `pairs` (the members file's entries, as `frontdoor_files.member_pairs` gives them) who is due a personal board and holds none, in the file's order.

    Due: a person with an address and a recorded sign-in (`invited.google_sub` set; with `registered`, also one not signed in yet), or an entry written by hand. Never: an agent (`agent` or a `kind` of
    agent or machine), an entry with no address (a machine identity), one on no board, one whose `invited` is unreadable or whose only trace of an account is `former_subs`.
    A member holds a personal board as `held_by` says; a shared board, or a personal one of two members, does not count.
    One member is one board however many addresses they have: the address is their first."""
    records = _files.member_records(pairs)
    holders = set(held_by(records, boards))
    holders |= {key for key, m in records.items() if m.unhosted}      # a personal board recorded and not hosted yet (`board-personal --record`)
    raw = dict(pairs)
    return [(key, m.emails[0]) for key, m in records.items()
            if m.boards and key not in holders and "@" in (m.emails[0] if m.emails else "") and _due(key, raw.get(key), m.emails, registered)]


def next_port(base: int, taken: Callable[[int], bool], used: set[int], brain: bool) -> int:
    """The first port above `base` that no board holds (`taken(port)`) and that this run has not handed out (`used`); with `brain` its neighbour, the board's own brain, must be free too.
    The port and, with `brain`, the one above it are added to `used`. ValueError when the numbers run out."""
    port = base + 1
    while port + (1 if brain else 0) < 65536:
        span = (port, port + 1) if brain else (port,)
        if not any(p in used or taken(p) for p in span):
            used.update(span)
            return port
        port += 1
    raise ValueError(f"no free port above {base}")
