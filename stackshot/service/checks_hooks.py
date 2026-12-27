"""checks_hooks.py: what the done check, the release settle and the step proofs still reach in web/.

The done check and its pass live in service/checks.py, the readers of what is live in service/released_live.py, the release settle in service/released.py and the step proofs, with the hand-over they trigger, in
service/proofs.py. They call what sits at their own layer or below themselves. Three things they use are still the surface's: the page publish, the session id of a name, and the renderer's answer for whose move an
item waits on. They are reached through `Hooks`, which web/wiring.py fills once with `install` (web/server.py calls it at its import). A hook is looked up on its owner module (by web/wiring.py) when it runs, so a
suite that replaces one there reaches the passes; a suite that replaces a function of the passes sets it on the module that owns it.

Imports point down only: this module imports nothing of the package."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable


@dataclass(frozen=True)
class Hooks:
    """What the done check, the release settle and the step proofs still reach in web/, by the names they have there without the leading underscore. web/wiring.py builds one and gives it to `install`. A hook that reads a value is a function with no argument."""
    publish: Callable[..., Any]  # web.publish._publish
    rmod_needs_kind: Callable[..., Any]  # server._rmod.needs_kind
    session_id: Callable[..., Any]  # server._session_id


_hooks_: Hooks | None = None


def install(hooks: Hooks) -> None:
    """Server.py gives the done check, the release settle and the step proofs what they still reach in web/ (once, at its import)."""
    global _hooks_
    _hooks_ = hooks


def hooks() -> Hooks:
    if _hooks_ is None:
        raise RuntimeError("the done check, the release settle and the step proofs have no hooks installed (web/wiring.py installs them, called from web/server.py at its import)")
    return _hooks_
