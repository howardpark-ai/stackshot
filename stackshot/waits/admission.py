"""admission.py: which builder of a project takes an item handed over to the project's builder (pure; the server's reads are service/admission.py).

Every hand-over of an item to a project's builder goes to the least-loaded eligible builder of the project from the first item on: the lead is one builder among equals, and no builder is filled while another
holds fewer open items. The load of a builder is its count of open items on an agent (audit/hand_idle.py `busy_movers`: a hold and a stored wait are not counted).

    key = (load, is_lead, last_assigned, index)      the smallest wins: fewer open items first; on a tie the one that is not the lead; then the one handed an item the longest ago (never handed one: first);
                                                     then the project's own order of builders

Eligible: a builder with a pane (`dead` says why not), that is no front agent, and is not in `tried` (a builder the item was already moved off; the balancer's own list, so admission and the balancer never ping-pong).
A builder whose agent state cannot be read (stale snapshot, missing from it, not read) is skipped ONLY while a readable builder exists; when none is readable (the snapshot is gone) the pick is by load alone, so an outage
never skips everyone. Each skipped builder comes back with its reason, and the pick says when it was made blind.

Capacity (`[handoff] builder_capacity`, 3 by default) never limits spreading. It only says when EVERY eligible builder holds that many open items or more: then `Pick.full` is set and the caller may ask for one more
builder; the least-loaded builder takes the item whatever the answer."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable

from stackshot.core import config as _cfg

DEFAULT_CAPACITY = 3
NO_PANE = "no pane"
UNREADABLE = "agent state unreadable"
BLIND_NOTE = "no builder's agent state readable: picked by load alone"


@dataclass(frozen=True)
class Cand:
    """One builder of the project as the server read it."""
    name: str
    index: int                   # the project's own order of builders (the lead is the first)
    load: int = 0                # open items on an agent
    lead: bool = False
    assigned_at: float = 0.0     # when it was last handed an item through admission (0.0: never)
    dead: str = ""               # why it has no pane ("" when it may have one)
    front: bool = False          # a front agent: never a builder to hand to
    state: str = "unknown"       # the agent-state snapshot's word: "busy", "idle" or "unknown"
    why: str = ""                # why the state is unknown


@dataclass
class Pick:
    name: str = ""
    skipped: list[tuple[str, str]] = field(default_factory=list)      # (builder, reason) of the builders left out for a reason a reader should see
    blind: bool = False          # no builder's state was readable: picked by load alone
    full: bool = False           # every eligible builder holds `capacity` open items or more

    def notes(self) -> list[str]:
        """The History line's words, "" free: why a builder was skipped, and that the pick was blind."""
        out = [f"{n} skipped ({why})" for n, why in self.skipped]
        if self.blind:
            out.append(BLIND_NOTE)
        return out


def capacity() -> int:
    """`[handoff] builder_capacity`: 3 by default; a value that is no whole number above 0 reads as the default. Read at use."""
    raw = _cfg.get("handoff", "builder_capacity", default=DEFAULT_CAPACITY)
    return raw if isinstance(raw, int) and not isinstance(raw, bool) and raw > 0 else DEFAULT_CAPACITY


def key(c: Cand) -> tuple[int, int, float, int]:
    return (c.load, 1 if c.lead else 0, c.assigned_at, c.index)


def pick_builder(cands: Iterable[Cand], tried: Iterable[str] = (), cap: int | None = None, same=lambda a, b: a == b) -> Pick:
    """The least-loaded eligible builder of `cands` (see the module doc). `same(a, b)`: do two names stand for one session. A Pick with no name when nobody is eligible."""
    tried = [t for t in tried if t]
    cap = capacity() if cap is None else cap
    out = Pick()
    live: list[Cand] = []
    for c in cands:
        if not c.name or c.front or any(same(c.name, t) for t in tried):
            continue
        if c.dead:
            out.skipped.append((c.name, f"{NO_PANE}: {c.dead}" if c.dead != NO_PANE else NO_PANE))
            continue
        live.append(c)
    readable = [c for c in live if c.state in ("busy", "idle")]
    if readable:
        out.skipped += [(c.name, f"{UNREADABLE}: {c.why}" if c.why else UNREADABLE) for c in live if c.state not in ("busy", "idle")]
        pool = readable
    else:
        pool = live
        out.blind = bool(live)
    if not pool:
        return out
    best = min(pool, key=key)
    out.name = best.name
    out.full = all(c.load >= cap for c in pool)
    return out


def rank(cands: Iterable[Cand]) -> list[str]:
    """The names of `cands` in admission order (the pick first), for a picker that has its own eligibility test and only needs the order."""
    return [c.name for c in sorted(cands, key=key)]
