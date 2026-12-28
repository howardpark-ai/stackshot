"""readonly.py: the read-only mode of a warm standby copy.

See docs/core-modules.md, "readonly.py": the other two modules and why the switch is an environment variable.

A write on a standby copy would fork the board: call `guard(what)` at the top of a write.
"""
from __future__ import annotations

import os

REFUSAL = "stackshot here is a read-only standby copy (STACKSHOT_READ_ONLY); writes go to the live board."


def _env_on() -> bool:
    return os.environ.get("STACKSHOT_READ_ONLY") == "1"      # exactly "1" is on; "0", unset, empty or anything else is off


_RO: bool = _env_on()           # read once, at import (start); the one source of is_read_only()


def is_read_only() -> bool:
    """True on the standby copy (STACKSHOT_READ_ONLY=1 in the environment at start), False on the live instance."""
    return _RO


def _reload_for_test(value: bool | None = None) -> bool:
    """Tests only: set the switch (or re-read the environment). The server never calls this."""
    global _RO
    _RO = _env_on() if value is None else bool(value)
    return _RO


class ReadOnlyError(PermissionError):
    """A write attempted on the standby copy. A PermissionError (an OSError) on purpose: code written to survive an unwritable
    disk (the state files' best-effort writes) survives this too, and nothing it was about to write is written."""

    def __init__(self, what: str = "") -> None:
        super().__init__(REFUSAL if not what else f"{REFUSAL} ({what})")


def guard(what: str = "") -> None:
    """Raise ReadOnlyError on the standby; the first line of every function that writes the store or sends something out."""
    if _RO:
        raise ReadOnlyError(what)
