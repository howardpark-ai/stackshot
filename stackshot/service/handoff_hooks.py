"""handoff_hooks.py: what the hand-off passes reach in web/.

The hand-off record, its delivery, the minute pass, the cold call and the display live in service/handoff.py and service/handoff_cold.py. They call what sits in service/ and below on its owner module (the services that
import them back are imported at the call). Two things are the surface's, the publish and the session id of a name: a service module cannot import them, so they are reached through `Hooks`, which web/wiring.py fills once with
`install` (web/server.py calls it at its import). A hook is looked up on its owner module when it runs, so a suite that replaces one there reaches the passes.

Imports point down only: this module imports nothing of the package."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable


@dataclass(frozen=True)
class Hooks:
    """What the hand-off passes reach above the service layer, without the leading underscore of the owner's name. web/wiring.py builds one and gives it to `install`."""
    publish: Callable[..., Any]  # web.publish._publish
    session_id: Callable[..., Any]  # web.page_debts._session_id


_hooks_: Hooks | None = None


def install(hooks: Hooks) -> None:
    """web/wiring.py gives the hand-off passes what they reach in web/ (once, at the server's import)."""
    global _hooks_
    _hooks_ = hooks


def hooks() -> Hooks:
    if _hooks_ is None:
        raise RuntimeError("the hand-off passes have no hooks installed (web/wiring.py installs them, called from web/server.py at its import)")
    return _hooks_
