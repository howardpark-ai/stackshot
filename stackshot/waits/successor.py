"""successor.py: open items left behind by a session that is gone reach their closest live successor.

When a project's last agent is retired (or any session that moves an open item goes), the item must not sit with a mover nobody can reach. The audit finds those items
(`orphans`) and hands each one to the closest live agent (`pick`); this module only decides, the server writes (service/handoff.py `orphan_handover`, through the hand-off path of the
minute pass) and the audit run reports (audit_run.orphan_stage). Pure functions of items and the registry: no server import, no clock, no write, so the same call gives the same
answer twice and a second run finds nothing left to do.

  agents_of(entry)                         a registry page's agents as (name, kind) pairs, closest first: its -main (kind "main"), its other front agents ("front"), its background agents, builder first
                                           ("back"); a page with a name line and no front agent has that one session as its front agent
  pick(project, reg, live, ...)            → Pick(name, reason, tier) | None: the closest LIVE session for an item of `project`, by closeness, the first that is live:
                                           1. own      the project's own agents (the page that lists any: the item's page, else the nearest page above it): -main, other front, background
                                           2. parent   the pages above that one, nearest first: their -main, then their other front agents
                                           3. hub      the hub page named by a `hub:` line: the same
                                           4. scope    the scope's general -main agent (anchors.general_main)
                                           None when nothing is live: the item stays and is reported, never given to a guess
                                           The board's front agent takes no item while the board's `back` field is set (anchors.past_door): its back session is the candidate in its place, at the same closeness
                                           An ALIVE item tries the project's background agents first (tier "back": the builder, then the others): the minute pass sends no notice to a front agent
                                           and never chases one, so a front agent takes an alive item only when no background agent is live (Pick.front, and the History line says so). A FRONT-ONLY project
                                           (anchors.front_only) has no builder to go to, so its new holder is told once (Pick.told, FRONT_TOLD: the server sends the hand-off notice, service/handoff.py `handoff_exec`).
                                           `pick` decides that once (`front_only`, default: judged from `reg`; the server passes the roster-first anchors.front_only) and the server sends by Pick.told, never by asking again
  orphans(items, derive, gone)             the open items whose session of record is gone: an alive item's mover, a waiting item's post-wake mover; never an item a human moves
  plan(items, reg, derive, gone, ...)      orphans(), each with its pick: a row {gid, project, state, from, gone, to, reason, why} with `to` "" when nothing is live

A session of record is "gone" when `gone(name)` answers a reason (the server's dead-pane rule); an item whose mover cannot be named at all is an orphan when its project has no live agent.
The owner (a human) is never a session of record to move: an item he moves, or waits on him, is left alone, and neither is a name that is no session (handoff.is_session_name: the server's, the cold call's, a script's label).
A HELD item (metadata.hold) is left alone: it waits on its wake. A parked item (no hold flag) whose post-wake mover is gone is moved. Stdlib plus anchors.py, handoff.py and model.py."""
from __future__ import annotations

import re
from typing import Any, Callable, NamedTuple

from stackshot.anchors import anchors as _anc
from stackshot.waits import handoff as _ho
from stackshot.model import model as _model
from stackshot.core import members as _members
from stackshot.model.item import is_open, meta_of

_BUILD = re.compile(r"\bbuild", re.I)
_MAINTAIN = re.compile(r"\b(?:builds?|builder|building|maintain\w*|merg\w*|engineer\w*)\b", re.I)      # router._BUILDER's words: the mandate that makes a background agent a builder


class Pick(NamedTuple):
    name: str            # the successor, as the registry spells it
    reason: str          # "closest because …": the sentence the item's History carries
    tier: str            # back | own | parent | hub | scope
    front: bool = False  # a user-facing agent: the minute pass pushes no notice to one, so its History line says so and the board shows the item
    told: bool = False   # a user-facing agent of a front-only project (no builder to hand the item to): the hand-over sends it the one hand-off notice, and its History line says so


def agents_of(entry: dict[str, Any] | None) -> list[tuple[str, str]]:
    """The agents a registry page lists as (name, kind), closest first: the -main agent ("main"), the other user-facing agents in the page's order ("front"), then the background agents, a builder before the rest
    ("back"). A page's `display-name:` line names the project, not an agent: it adds none."""
    e = entry if isinstance(entry, dict) else {}
    front = _anc.front_agents(e)
    main = _anc.main_of(e)
    one = _anc.scoped_agents({"": e})
    back = [str(k) for k in (e.get("back_agents") or {}) if str(k) not in front and str(k) not in one]
    mandate = lambda n: str((e.get("agents") or {}).get(n) or "")
    ranked = sorted(enumerate(back), key=lambda ib: (0 if _BUILD.search(mandate(ib[1])) else 1 if _MAINTAIN.search(mandate(ib[1])) else 2, ib[0]))
    out: list[tuple[str, str]] = ([(main, "main")] if main else []) + [(n, "front") for n in front if n != main] + [(ib[1], "back") for ib in ranked]
    return out


def _chain(project: str, reg: dict[str, dict[str, Any]]) -> list[str]:
    """The page keys from the item's page up to the top-level project page that the registry holds, nearest first (`projects/a/b/c` → c, b, a)."""
    parts = str(project or "").strip().strip("/").split("/")
    keys = ["/".join(parts[:n]) for n in range(len(parts), 1, -1)]
    return [k for k in keys if isinstance(reg.get(k), dict)]


_KIND_WORDS = {"main": "-main agent", "front": "front agent", "back": "background agent"}


def _taker(name: str, kind: str, reg: dict[str, dict[str, Any]]) -> tuple[str, str, bool]:
    """Who would take the item for the listed agent `name`: (the session, what it is in the reason's words, whether it is a user-facing agent). The agent itself, or its back session when it is the board's front agent and
    the board's `back` field is set (anchors.past_door): no item is handed to that front agent, and its back session is told as any session is."""
    to = _anc.past_door(name)
    if to == name:
        return name, f"{_KIND_WORDS[kind]} {name}", kind != "back"
    return to, f"back session {to} (it takes what would go to its {_KIND_WORDS[kind]} {name})", False


FRONT_NOTE = " (a front agent: no notice is sent to one, the item shows on the board)"
FRONT_TOLD = " (a front agent of a project with no builder: it is sent the one hand-off notice)"      # a front-only project has nobody else to hold the item, so its new holder is told, once


def pick(project: str, reg: dict[str, dict[str, Any]], live: Callable[[str], bool], general: Callable[[str, dict[str, dict[str, Any]]], tuple[str, str]] | None = None,
         alive: bool = False, back_of: Callable[[str], list[str]] | None = None, front_only: Callable[[str], bool] | None = None) -> Pick | None:
    """The closest live session for an item of `project`, or None when no candidate is live. `live(name)` says whether a session can take work now; `general(project, reg)` → (agent, page) is the scope's
    general -main agent (default anchors.general_main). The order is the module's table; the first live candidate wins, so the same registry and liveness always give the same session.
    `alive` (the item has a mover who works it): a user-facing agent is never sent a notice by the minute pass and never chased, so a mover who is a front agent would not hear of the item. The project's
    background agents come first (`back_of(project)`: the builder, then the others; default: the background agents of the item's page and the pages above it, the page's order, builder first), and a front
    agent takes the item only when no background agent is live; its Pick has `front` set and its reason says so. A waiting item's post-wake mover judges an arrival and is not pushed to either way, so
    its order is the table's."""
    reg = reg or {}
    chain = _chain(project, reg)
    if alive:
        backs = list(back_of(project)) if back_of else [n for k in chain for n, kd in agents_of(reg[k]) if kd == "back"]
        for name in dict.fromkeys(backs):
            if live(name):
                return Pick(name, f"closest live agent: the project's background agent {name} (an item with a mover goes to a session that is told of it)", "back")
    only = alive and (front_only(project) if front_only else _anc.front_only(project, reg))      #a front-only project: the front agent that takes an alive item is told (the notice is the only way it hears of the item)
    note = (FRONT_TOLD if only else FRONT_NOTE) if alive else ""
    own_key = next((k for k in chain if agents_of(reg[k])), "")
    if own_key:
        for name, kind in agents_of(reg[own_key]):
            to, words, fr = _taker(name, kind, reg)
            if live(to):
                return Pick(to, f"closest live agent: the project's own {words}" + (f" (listed on {own_key})" if own_key != chain[0] else "") + (note if fr else ""), "own", fr and alive and not only, fr and only)
    for k in chain[chain.index(own_key) + 1 if own_key else 0:]:
        for name, kind in agents_of(reg[k]):
            to, words, fr = _taker(name, kind, reg)
            if kind != "back" and live(to):
                return Pick(to, f"no live agent of the project itself; closest live agent: the parent project {k}'s {words}" + (note if fr else ""), "parent", fr and alive and not only, fr and only)
    hub = _anc.hub_of(project, reg)
    if hub and hub not in chain and isinstance(reg.get(hub), dict):
        for name, kind in agents_of(reg[hub]):
            to, words, fr = _taker(name, kind, reg)
            if kind != "back" and live(to):
                return Pick(to, f"no live agent of the project or its parents; closest live agent: the hub {hub}'s {words}" + (note if fr else ""), "hub", fr and alive and not only, fr and only)
    try:
        name, page = (general or _anc.general_main)(project, reg)
    except Exception:  # noqa: BLE001
        name, page = "", ""
    to, words, fr = _taker(name, "main", reg)
    if to and live(to):
        return Pick(to, f"no live agent of the project, its parents or its hub; closest live agent: the scope's general {words}" + (f" ({page})" if page else "") + (note if fr else ""), "scope", fr and alive and not only, fr and only)
    return None


def record_of(item: dict[str, Any], derive: Callable[[dict[str, Any]], Any]) -> tuple[str, str]:
    """(the item's state of record, the session it names) for an open item: ("alive", its effective mover) or ("waiting", the one who picks it up when the wait ends); ("", "") for a closed item, a HELD item (metadata.hold: it
    waits on a wake, and the server returns it then; a parked item, which waits with no hold flag, is not held and its gone post-wake mover is replaced) or one that cannot be read. The session may be "" (nobody
    can be named) or the owner."""
    if not isinstance(item, dict) or not is_open(item):
        return "", ""
    if meta_of(item).get("hold"):
        return "", ""             # a held item waits on its wake (the server releases it then); whoever it is held for is judged when it comes back, not now
    try:
        mod = derive(item)
    except Exception:  # noqa: BLE001
        return "", ""
    if mod.state == _model.ALIVE:
        return "alive", str(mod.mover or "").strip()
    if mod.state == _model.WAITING and mod.wait is not None:
        return "waiting", str(mod.wait.mover or "").strip()
    return "", ""


def orphans(items: dict[str, dict[str, Any]], derive: Callable[[dict[str, Any]], Any], gone: Callable[[str], str],
            no_agent: Callable[[str], bool] = lambda project: False) -> list[dict[str, Any]]:
    """The open items whose session of record cannot take them: {gid, project, state: alive | waiting, from: the session ("" when none is named), gone: why, in words}. `gone(name)` → "" when the session may be
    live, else the reason; `no_agent(project)` says the project has no live agent (an item with no named session is an orphan only then). Never an item the owner moves or waits on; sorted by item."""
    out: list[dict[str, Any]] = []
    for gid in sorted(items):
        it = items[gid]
        state, who = record_of(it, derive)
        if not state or (who and (_members.is_member(who) or not _ho.is_session_name(who))):
            continue                  # never the owner's, and never a name that is no session (the server's, the cold call's or a script's label)
        project = _anc.project_of(it)
        if who:
            why = gone(who)
            if not why:
                continue
        elif no_agent(project):
            why = "no session is named for it and its project has no live agent"
        else:
            continue
        out.append({"gid": gid, "project": project, "state": state, "from": who, "gone": why})
    return out


def plan(items: dict[str, dict[str, Any]], reg: dict[str, dict[str, Any]], derive: Callable[[dict[str, Any]], Any], gone: Callable[[str], str],
         label: Callable[[str], str] = str, general: Callable[[str, dict[str, dict[str, Any]]], tuple[str, str]] | None = None,
         back_of: Callable[[str], list[str]] | None = None, front_only: Callable[[str], bool] | None = None) -> list[dict[str, Any]]:
    """Each orphan with its successor: the orphan's row plus `to` (the session, "" when nothing is live), `tier`, `reason` and `why`, the sentence the item's History carries
    (`<session> is gone (<why>); closest live agent: …`). The candidates are asked for liveness once each."""
    memo: dict[str, bool] = {}

    def live(name: str) -> bool:
        if name not in memo:
            memo[name] = not gone(name)
        return memo[name]

    def no_agent(project: str) -> bool:
        return not any(live(n) for k in _chain(project, reg) for n, _kd in agents_of(reg[k]))

    rows = orphans(items, derive, gone, no_agent)
    picks: dict[tuple[str, bool], Pick | None] = {}
    for r in rows:
        key = (r["project"], r["state"] == "alive")
        if key not in picks:
            picks[key] = pick(r["project"], reg, live, general, alive=key[1], back_of=back_of, front_only=front_only)
        p = picks[key]
        who = label(r["from"]) if r["from"] else ""
        r.update(to=p.name if p else "", tier=p.tier if p else "", front=bool(p and p.front), told=bool(p and p.told), reason=p.reason if p else "no live agent of the project, its parents, its hub or its scope",
                 why=((f"{who} is gone ({r['gone']})" if who else r["gone"]) + (f"; {p.reason}" if p else "; no live successor was found")))
    return rows
