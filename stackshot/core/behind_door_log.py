"""behind_door_log.py: what a board behind a front door says on its standard error, and whether this process is the board server (read by `core/behind_door.py`, `core/behind_door_members.py`, `core/invites.py`).

State lives here and nowhere else: `_told` (the messages said so far) and `_SERVING`. Nothing here runs at import.
"""
from __future__ import annotations

import sys

_told: set[str] = set()
_SERVING = False      # set by serving(): this process is the board server (or its runner), where a members file that is not there is a real fault


def serving() -> None:
    """Say that this process serves the board (web/publish.serving calls it, from `stackshot server` and `stackshot minute`). A tool that only reads the config does not call it."""
    global _SERVING
    _SERVING = True
    from stackshot.core import registry_snapshot      # at call time: this module imports nothing of the package
    registry_snapshot.serving()      # a serving process keeps the last good copy of the registry files (core/registry_snapshot.py)


def is_serving() -> bool:
    """Whether this process serves the board (serving() was called)."""
    return _SERVING


def _tell(msg: str) -> None:
    """One line on standard error for each distinct message (a members file that stays unreadable is said once, not at every call)."""
    if msg not in _told and len(_told) < 50:
        _told.add(msg)
        print(f"board behind a front door: {msg}", file=sys.stderr, flush=True)
