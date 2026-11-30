"""readonly.py: the read-only mode of a warm standby copy.

A second stackshot runs warm on another machine. Its board store is a copy of the live one, copied again every few minutes, so it
must never change anything of its own: a write there would fork the board. This module is the one place that knows whether this
process is that copy, and what a copy may not do:

  is_read_only()      the one answer, read from the environment once at start (below)
  REFUSAL             the one sentence every refusal carries
  ReadOnlyError       raised by guard() and by the backstop; a PermissionError, so code that tolerates an unwritable disk tolerates it too
  guard(what)         called at the top of a write: raises ReadOnlyError on the standby, does nothing on the live instance

The rest of what a copy does lives in two modules of its own, so an edit to one picks only the suites that read it, and both are
re-exported here (`readonly.banner`, `readonly.install_backstop` ...):

  readonly_backstop.py   install_backstop(): an audit hook that refuses any file write under the instance's own directories
                         (store, repo, brain, state ...) and every git command that writes
  readonly_standby.py    data_age(), healthz_line(), healthz_json(), banner(), with_banner(), standby_hook_server(): how old the
                         copy is, what /healthz and every page say on it, and anchor-hub's 503 port

Why an environment variable and not a key in stackshot.toml: the store and the config are copies of the live box's, so a key there
would travel with the copy and promote or demote the wrong machine. The switch must belong to the standby machine itself, so it is
set where only that machine's own files reach (a systemd drop-in: `[Service]` / `Environment=STACKSHOT_READ_ONLY=1`). Promotion is
removing the drop-in and restarting. docs/read-only-standby.md has the whole procedure.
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


# What moved out, so an edit to one part does not run every suite that reads the switch. Still reachable as readonly.<name>.
# The modules below import this one at the call, never at load, so this line at the foot is the only place the two meet.
from stackshot.core.readonly_backstop import (_ROOTS, _WRITE_EVENTS, _GIT_WRITE, _under, _is_write_open, _hook, install_backstop)  # noqa: E402,F401
from stackshot.core.readonly_standby import (MARKER, data_as_of, data_age, healthz_line, healthz_json, banner, with_banner, STANDBY_HOOK_BODY, standby_hook_server)  # noqa: E402,F401
