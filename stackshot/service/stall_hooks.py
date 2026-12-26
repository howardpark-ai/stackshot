"""stall_hooks.py: what the stall pass and the one ladder reach above the service layer.

The stall state and its steps, the one ladder and the pass itself live in service/stall.py, service/ladder.py and service/stall_tick.py. What they use of the domain and of the services beside them they import and call.
A few things sit above: the publish, the session ids, the time zone and the words for a time are the surface's (web/), and the open items' reader and the activity clock and step status are tools/ and audit/, which sit
outside the layers, so no service module imports them. They are reached through `Hooks`, which web/wiring.py fills once with `install` (web/server.py calls it at its import). A hook is looked up on its owner module (by
web/wiring.py) when it runs, so a suite that replaces one there reaches the passes; a suite that replaces a function of the passes sets it on the module that owns it. tests/layers_scenario.py keeps the table to what is above.

Imports point down only: this module imports nothing of the package."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable


@dataclass(frozen=True)
class Hooks:
    """What the stall pass and the one ladder reach above service/, by the names they have there without the leading underscore. web/wiring.py builds one and gives it to `install`. A hook that reads a value is a function with no argument."""
    next_report_all: Callable[..., Any]  # tools/next_report.load_all
    publish: Callable[..., Any]  # web.publish._publish
    session_id: Callable[..., Any]  # server._session_id
    silence_clock: Callable[..., Any]  # audit/silence.clock
    silence_minutes: Callable[..., Any]  # audit/silence.minutes
    silence_subagent_running: Callable[..., Any]  # audit/silence.subagent_running
    when_words: Callable[..., Any]  # web/render.when_words
    zone: Callable[[], Any]  # server.ZONE


_hooks_: Hooks | None = None


def install(hooks: Hooks) -> None:
    """Server.py gives the stall pass and the one ladder what they reach above service/ (once, at its import)."""
    global _hooks_
    _hooks_ = hooks


def hooks() -> Hooks:
    if _hooks_ is None:
        raise RuntimeError("the stall pass has no hooks installed (web/wiring.py installs them, called from web/server.py at its import)")
    return _hooks_
