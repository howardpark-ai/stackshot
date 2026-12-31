"""agent_state.py: is a registered agent busy or idle, as the session manager of the machine it runs on last told the server (service/agent_state.py, `POST /client/agent-state`).

The module note is in docs/audit-modules.md. Warning: fail closed. A snapshot, an agent or a state that cannot be read, or is old, is `unknown`, never `idle`.
"""
from __future__ import annotations

import sys
from typing import Any, Iterable, NamedTuple

from stackshot.service import agent_state as _svc
from stackshot.core import nums as _nums
from stackshot.fleet import clients as _clients
from stackshot.fleet import fleet as _fleet
from stackshot.fleet import liveness as _lv
from stackshot.fleet import owners as _owners
from stackshot.fleet import sessions_registry as _sr
from stackshot.fleet import vm_sessions as _vm

MAX_AGE_S = 15 * 60.0        # a snapshot written longer ago than this says nothing: every agent reads unknown
SKEW_S = 300.0               # a snapshot dated this far ahead of the clock is a skew of clocks, still read; dated further ahead it is no snapshot
BUSY, IDLE, UNKNOWN = "busy", "idle", "unknown"
NO_PANE = "no live pane of this session on this box"      # the sender's own `why` for a session it lists with no pane (salamander lib/agentstate.py): the pane runs a shell and claude is gone
TURN = "turn"                # the snapshot's word for a pane in a turn
NUMBER_MAX = 1e12            # a time is epoch seconds: a number past this, or not finite, is no time (a hand-edited file may hold -Infinity or a huge integer; reading one never raises)
_UNSET: Any = object()
FEED_NONE = "the fleet's session manager has sent no agent state the server can read"      # the four reasons the whole feed is quiet (`feed_why`): the same words reach every agent's `why`
FEED_NO_TIME = "the agent-state snapshot has no time"
FEED_OLD_HEAD, FEED_OLD_TAIL = "the agent-state snapshot is ", " minutes old (over "
FEED_AHEAD = "the agent-state snapshot is dated ahead of the clock"
MACHINE_QUIET = "the agent's machine sends no current agent state"      # one sender is quiet while another is not: not a fault of the whole feed
MACHINE_NONE = "the machine the agent runs on has sent no agent state"
MACHINE_UNPLACED = "more than one machine sends agent state and which one the agent runs on is not known"
MACHINE_TWICE = "the agent is reported on more than one machine"
MACHINE_UNREAD = "which machine the agent runs on could not be read"


class AgentState(NamedTuple):
    state: str                       # busy | idle | unknown
    why: str                         # one line: the sender's own, or why the reader could not tell
    pane: str                        # the snapshot's pane word (turn, idle, shell, sleeping), "" when unknown
    since: float                     # the epoch second the sender says the state began, 0.0 when unknown
    subagents: tuple[dict[str, Any], ...]      # a busy agent's listed subagents


def snapshot() -> dict[str, Any] | None:
    """The stored snapshot as the route wrote it; when this board has none that reads, the shared one (`[agent_state] shared_path`, off by default: service/agent_state.py `load_shared`). None when neither reads. Only a MISSING or unreadable own snapshot falls back: an own snapshot that reads is the one judged, old or not, and the shared one is judged by `state_of` like any other (older than `MAX_AGE_S` is unknown, never idle)."""
    return _svc.load() or _svc.load_shared()


def read_at(snap: Any = _UNSET) -> float | None:
    """The epoch second the stored snapshot was read: the server's own clock at the push (`received`), else the sender's (`written`); None when there is no snapshot or neither is a time. With several senders, the oldest of those
    within `MAX_AGE_S` of the newest. What a refusal that rests on the snapshot's subagent list tells the mover (service/gates.py `gate_busy_hold`)."""
    if snap is _UNSET:
        snap = snapshot()
    times = []
    for s in _svc.by_machine(snap).values():
        for k in ("received", "written"):
            t = _nums.finite_or_none(s.get(k), NUMBER_MAX)
            if t is not None:
                times.append(t)
                break
    return min(t for t in times if max(times) - t <= MAX_AGE_S) if times else None


def _unknown(why: str) -> AgentState:
    return AgentState(UNKNOWN, why, "", 0.0, ())


def _find(agents: dict[str, Any], names: Iterable[str]) -> Any:
    """The entry of the first of `names` the snapshot holds, by its name as written and then in any case; None when it holds none."""
    for n in names:
        n = str(n or "").strip()
        if not n:
            continue
        if n in agents:
            return agents[n]
        low = n.casefold()
        for k, v in agents.items():
            if isinstance(k, str) and k.casefold() == low:
                return v
    return None


def _why_of(now: float, snap: Any) -> str:
    """Why one machine's snapshot says nothing at `now`, "" when it is current: the one place the four feed-level reasons are written (`feed_fault` knows them again)."""
    if not isinstance(snap, dict) or not isinstance(snap.get("agents"), dict):
        return FEED_NONE
    written = _nums.finite_or_none(snap.get("written"), NUMBER_MAX)
    if written is None:
        return FEED_NO_TIME
    age = now - written
    if age > MAX_AGE_S:
        return f"{FEED_OLD_HEAD}{int(age // 60)}{FEED_OLD_TAIL}{int(MAX_AGE_S // 60)})"
    if age < -SKEW_S:
        return FEED_AHEAD
    return ""


def feed_why(now: float, snap: Any = _UNSET) -> str:
    """Why the snapshot (`snap`, read from the file when not given) says nothing about ANY agent at `now`: "" when at least one sender's is readable, has a time and is neither older than `MAX_AGE_S` nor dated ahead of the clock by more
    than `SKEW_S`; else the reason for the last push, in the words `state_of` gives every agent."""
    if snap is _UNSET:
        snap = snapshot()
    if any(not _why_of(now, s) for s in _svc.by_machine(snap).values()):
        return ""
    return _why_of(now, snap)


def feed_fault(why: str) -> bool:
    """True when `why` is one of the four reasons of `feed_why`: the push as a whole is quiet, which is the feed's fault and no one agent's (an agent the snapshot does not name, or whose state was not read, is not)."""
    why = str(why or "").strip()
    return why in (FEED_NONE, FEED_NO_TIME, FEED_AHEAD) or (why.startswith(FEED_OLD_HEAD) and FEED_OLD_TAIL in why)


def _letter(machine: str, known: dict[str, Any], table: dict[str, tuple[str, str]]) -> str:
    """The letter of the machine a token is named after, "" when the server knows none for it."""
    return str((known.get(machine) or {}).get("letter") or table.get(machine.lower(), ("", ""))[1])


def _runs_on(names: list[str]) -> tuple[set[str], str]:
    """(the letters of the machines the agent runs on, the token name of its owner record or ""). The heartbeats say where it runs: its awake rows, else its sleeping ones. With none running, its owner record
    stands, else the machine whose row went last. Both empty: nothing places it (an index that cannot be read places nothing either)."""
    try:
        index = _sr._sessions_index()
    except Exception as e:  # noqa: BLE001  — a lone sender still stands; with several the agent is unknown
        print(f"agent-state: the fleet index could not be read ({e.__class__.__name__}: {e})", file=sys.stderr, flush=True)
        index = {}
    low = {n.casefold() for n in names}
    rows = [r for r in index.values() if isinstance(r, dict) and str(r.get("name") or "").casefold() in low]
    for n in names:
        row = index.get(n) or index.get(_sr.resolve(n) or n)
        if isinstance(row, dict):
            rows.append(row)
    owner = next((o for o in map(_owners.owner, names) if o), "")
    running = [r for r in rows if _lv.running(r)]
    at = [r for r in running if not _lv.sleeping(r)] or running
    if not at and rows and not owner:
        at = [max(rows, key=lambda r: str(r.get("gone") or ""))]
    return {str(r["machine"]) for r in at if r.get("machine")}, owner


def _sender(senders: dict[str, dict[str, Any]], names: list[str]) -> tuple[dict[str, Any] | None, str]:
    """(the snapshot of the machine the agent runs on, "") or (None, why none can be taken). A lone sender stands for an agent nothing places, and for one whose sender's machine the server has no letter for."""
    letters, owner = _runs_on(names)
    only = next(iter(senders.values())) if len(senders) == 1 else None
    if not letters and not owner:
        return (only, "") if only is not None else (None, MACHINE_UNPLACED)
    known, table = _clients.load()["machines"], _clients.names_table()
    owned = _letter(owner, known, table) if owner else ""
    if len(letters) > 1:
        if owned in letters:
            letters = {owned}
        else:
            letters = {x for x in letters if _lv.machine_online_ok(_fleet.read(x, "machine"))} or letters
        if len(letters) > 1:
            return None, MACHINE_TWICE
    if not letters:
        letters = {owned} - {""}
    hits = [s for m, s in senders.items() if (_letter(m, known, table) in letters) or (not letters and m == owner)]
    if hits:
        return max(hits, key=lambda s: _nums.finite_or_none(s.get("written"), NUMBER_MAX) or 0.0), ""      # two tokens of one machine: the newer word
    if only is not None and not _letter(next(iter(senders)), known, table):
        return only, ""
    return None, MACHINE_NONE


def state_of(name: str, now: float, snap: Any = _UNSET, aliases: Iterable[str] = ()) -> AgentState:
    """The state of the registered agent `name` at `now` (epoch seconds) by the last snapshot of the machine it runs on (`snap`, the stored snapshots, read from the file when not given). `aliases` are other names of the same agent, tried when `name` is not in
    the snapshot. Unknown, with the reason, for everything the module doc lists; busy or idle only for a fresh snapshot whose entry for the agent was read and says so."""
    if snap is _UNSET:
        snap = snapshot()
    why = feed_why(now, snap)
    if why:
        return _unknown(why)
    if not _svc.board_client():      # a board with its own machine holds that one's snapshot alone
        names = [n for n in (str(x or "").strip() for x in (name, *aliases)) if n]
        try:
            snap, why = _sender(_svc.by_machine(snap), names)
        except Exception as e:  # noqa: BLE001  — fail closed: an agent that cannot be placed is unknown
            print(f"agent-state: the machine of {name} could not be read ({e.__class__.__name__}: {e})", file=sys.stderr, flush=True)
            return _unknown(MACHINE_UNREAD)
        if snap is None:
            return _unknown(why)
        why = _why_of(now, snap)
        if why:
            return _unknown(f"{MACHINE_QUIET} ({why})")
    a = _find(snap["agents"], (name, *aliases))
    if a is None:
        return _unknown("the agent is not in the agent-state snapshot")
    if not isinstance(a, dict) or a.get("read") is not True:
        return _unknown("the agent's state was not read" + (f": {a['why']}" if isinstance(a, dict) and a.get("why") else ""))
    st = a.get("state")
    if st not in (BUSY, IDLE):
        return _unknown("the agent's state is unknown" + (f": {a['why']}" if a.get("why") else ""))
    subs = a.get("subagents")
    since = a.get("since", 0)
    if _nums.finite_or_none(since, NUMBER_MAX) is None:
        return _unknown("the agent's entry holds a since that is no time")
    return AgentState(st, str(a.get("why") or ""), str(a.get("pane") or ""), _nums.finite_or_none(since, NUMBER_MAX) or 0.0,
                      tuple(s for s in subs if isinstance(s, dict)) if st == BUSY and isinstance(subs, list) else ())


class VmRead(NamedTuple):
    st: AgentState       # busy, idle or unknown, from the VM's report alone
    known: bool          # both the state and the running helpers are told
    gone: bool           # a retired session its VM no longer lists: it is handled as any retired one
    asleep: bool = False      # the report says `asleep`: it is no free builder

    @property
    def blind(self) -> bool:
        """Nothing is moved from or to it, nothing is sent to wake it and no idle claim is written."""
        return not self.known and not self.gone


def vm_read(name: str, now: float, aliases: Iterable[str] = (), strict: bool = False) -> VmRead | None:
    """The reading of a session the server places on a VM (fleet/vm_sessions.py `of`), from that VM's report and never from the agent-state snapshot; None for a session on no VM, which `state_of` reads. `working` is busy;
    `idle` or `asleep` is busy with a helper running and idle with none; no fresh report, activity unknown, or idle or asleep with no `helpers` told is unknown. A `working` session with no `helpers` is busy but not `known`."""
    v = next((v for n in (name, *aliases) if (v := _vm.of(n, now, strict=strict))), None)
    if v is None:
        return None
    gone = v.state == "gone"
    entry = _vm.report_of(v, now) if v.state == "live" else {}
    if not entry:
        return VmRead(_unknown("its VM has no fresh report of it"), False, gone)
    activity, helpers = entry.get("activity"), entry.get("helpers")
    count = helpers.get("count") if isinstance(helpers, dict) else None
    count = count if type(count) is int and count >= 0 else None
    since = _nums.finite_or_none(entry.get("since"), NUMBER_MAX) or 0.0
    asleep = activity == "asleep"
    if activity == "working":
        state, pane = BUSY, TURN
    elif activity not in ("idle", "asleep"):
        return VmRead(_unknown("its VM does not know what it is doing"), False, gone)
    elif count is None:
        return VmRead(_unknown("its VM does not report its helpers"), False, gone, asleep)
    elif count:
        state, pane = BUSY, "shell"      # its turn is over and helpers run
    else:
        state, pane = IDLE, "idle" if activity == "idle" else "sleeping"
    subs: list[dict[str, Any]] = []
    if count:
        ids = [str(i) for i in helpers.get("items") or []]      # an id ties its helper to the item as a description that names it does (audit/subagent_tie.py)
        subs = [{"id": i, "description": i} for i in ids] + [{"description": ""} for _ in range(count - len(ids))]
    why = "its VM does not report its helpers" if count is None else ""
    return VmRead(AgentState(state, why, pane, since, tuple(subs)), count is not None, gone, asleep)


def pane_of(st: AgentState) -> str:
    """The pane word of the hourly line: "busy" for a pane in a turn, the pane's own word (idle, shell, sleeping) otherwise, "" for an unknown state (nothing is verified by it)."""
    if st.state == UNKNOWN:
        return ""
    return "busy" if st.pane == TURN else st.pane


def subagents_of(st: AgentState) -> list[dict[str, Any]]:
    """The subagents of a busy agent as the audit ties them (`text` is the description and the brief together); [] for an idle one. Raises ValueError for an unknown state: nothing can be said of it."""
    if st.state == UNKNOWN:
        raise ValueError(st.why)
    out = []
    for s in st.subagents:
        d, b = str(s.get("description") or ""), str(s.get("brief") or "")
        e: dict[str, Any] = {"id": str(s.get("id") or ""), "description": d, "brief": b, "text": f"{d}\n{b}", "at": _nums.finite_or_none(s.get("at"), NUMBER_MAX) or 0.0}
        if s.get("quiet") is True:
            e["quiet"] = True
        if s.get("unreadable") is True:
            e["unreadable"] = True
        out.append(e)
    return out
