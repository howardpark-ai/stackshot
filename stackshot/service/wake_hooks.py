"""wake_hooks.py: what the wake passes still reach in web/, and the one reader they cannot import yet.

The wake pass, the anchor pass, the waits' watchers, the event waits and the anchor release live in service/wakes.py, service/watching.py and service/event_waits.py. They import and call what sits in or below the
service layer. What sits above it (the renderer's answers, the publish, the time zone and the session ids) is reached through `Hooks`, which web/wiring.py fills once with `install` (web/server.py calls it at its import).
A hook is looked up on its owner module (by web/wiring.py) when it runs, so a suite that replaces one there reaches the passes; a suite that replaces a function of the passes sets it on the module that owns it.
`item_mover_model` is still a hook although it is service/'s: a direct import of service/client_reads.py would make a module cycle.

Imports point down only: this module imports nothing of the package."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable


@dataclass(frozen=True)
class Hooks:
    """What the wake passes still reach through web/wiring.py. web/wiring.py builds one and gives it to `install`. A hook that reads a value is a function with no argument."""
    item_mover_model: Callable[..., Any]  # service/client_reads._item_mover_model
    publish: Callable[..., Any]  # web.publish._publish
    rmod_confirmed_at: Callable[..., Any]  # server._rmod.confirmed_at
    rmod_needs_kind: Callable[..., Any]  # server._rmod.needs_kind
    rmod_options_of: Callable[..., Any]  # server._rmod.options_of
    rmod_parse_ask: Callable[..., Any]  # server._rmod.parse_ask
    rmod_whose: Callable[[], Any]  # server._rmod.WHOSE
    session_id: Callable[..., Any]  # server._session_id
    zone: Callable[[], Any]  # server.ZONE


_hooks_: Hooks | None = None


def install(hooks: Hooks) -> None:
    """Server.py gives the wake passes what they still reach there (once, at its import)."""
    global _hooks_
    _hooks_ = hooks


def hooks() -> Hooks:
    if _hooks_ is None:
        raise RuntimeError("the wake passes have no hooks installed (web/wiring.py installs them, called from web/server.py at its import)")
    return _hooks_
