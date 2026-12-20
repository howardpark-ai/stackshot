"""wake_route.py: where a stall wake or a hand-over notice goes when the pane it is meant for does not take it.

A wake counts as taken only by a pane that is awake and working. `telling.tell_woken` asks `route` before it pushes a notice of a wake tag (`WAKE_TAGS`: the stall pass and the audit's stale wake send as
`stall`; a cold call's and a hand-over's notice as `handoff`; the green pass's notice of a pull request held on purpose and not lifted as `hold_pr`, its green, skipped and next-line notices as `green_pr`: each asks the mover to act, so none goes to a pane that is busy or asleep as plain input text). The answer is the session that has the line, by the fallback order of `fleet_events.wake_taker`: the session the wake is meant for, the board's operator,
the keeper of its project, the project's lead (never a front agent), the first that is awake (`fleet_events.awake`: the agent-state snapshot's pane word and the sessions index's sleeping mark). With none
awake the answer is "" and the caller records the wake undelivered on the item and tells nobody else. A notice of any other tag, and a read that fails, is sent as ever.

Imports the fleet events (and through them the domain) only; the telling reaches it through its hooks."""
from __future__ import annotations

import sys
import time
from typing import NamedTuple

WAKE_TAGS = ("stall", "handoff", "hold_pr", "green_pr")
ROUTED_GAP = 600.0      # the hand-off's one retry meets the same sleeping pane within seconds: the taker is not sent the same line twice
_ROUTED: dict[tuple[str, str, str], float] = {}


class Route(NamedTuple):
    to: str                 # the session that has the line: `owner` itself when it takes a wake, "" when none does
    tried: list[str]        # the rungs passed over, "<rung> <name>: <why>"
    fresh: bool             # False when the same line went to `to` within ROUTED_GAP: send nothing again


def route(gid: str, owner: str, tag: str, project: str) -> Route:
    """Who has the notice of `tag` about `gid` meant for `owner` (an item of `project`). Never raises: a read that fails leaves the line with `owner`."""
    if tag not in WAKE_TAGS:
        return Route(owner, [], True)
    try:
        from stackshot.service import fleet_events as _fe  # noqa: PLC0415 — fleet_events imports the telling, which reaches this module through its hooks
        who, tried = _fe.wake_taker(project, owner)
        if who == owner:
            return Route(owner, [], True)
        now, key = time.time(), (gid, str(owner), who)
        fresh = bool(who) and now - _ROUTED.get(key, 0.0) >= ROUTED_GAP
        if fresh:
            _ROUTED[key] = now
        return Route(who, tried, fresh if who else True)
    except Exception as e:  # noqa: BLE001
        print(f"{tag}: {gid} wake route not read ({e.__class__.__name__}: {e}); sent to {owner}", file=sys.stderr, flush=True)
        return Route(owner, [], True)
