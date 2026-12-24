"""tools/page_agent_report.py — the daily audit's page agent lines check: which names on a project page's agent lines does sala no longer know, and which project page has items and no lead.

A project page names sessions in three places: the `agents:` map (user-facing and `background:` entries), a sub-page's own keeper mark and the page's `display-name:` line. Sessions get renamed and retired; the page does not follow
on its own, so a line goes on naming a session that is gone and a notice or a message to it goes nowhere. This lists those lines, each with the agent it is to go to (the page's -main agent, else the parent page's, the hub's and the
scope's general one: the router's own fallback, `anchors.fallback_main`), so the audit sends it there and that agent fixes the line or retires the name. Read only: it changes no page and sends nothing. Stdlib plus the repo's
modules, Python 3.11+. Beside tools/board_report.py, which it is modeled on.

What counts as a leftover (a page that is retired, done or moved is skipped; so is a line that holds an id and no name):
  agents line      a name of the `agents:` map (user-facing or background) or a sub-page's own keeper mark that is neither a live sala session nor an alias of one (an alias is the name a live session had before a rename:
                   it folds into the live one, so the line still reaches it)
  display-name     the `display-name:` line names the project, and its agents are named `<display-name>-<suffix>`. It is a leftover when no live session is named exactly that and no live session's own name
                   starts with `<display-name>-`. An alias does not excuse it: `<display-name>-` as the start of an alias only says the old name of a session outlives the project's own name (the page was not
                   renamed when its sessions were)
  no agents        a page that is `type: project`, not a sub-page and not retired, done or moved, with no front agent on its `agents:` map (no map at all, or only `background:` entries), (`projects.agent_gap`), and with board items
                   open or touched in the last `projects.LISTED_DAYS` days (a sub-page's items count for the page above it): and with no lead (`anchors.background_lead`: a live background agent of the project). The configured one front is the contact of every project, so a missing front agent alone is no finding. The line is `no agents map` or
                   `no lead`, the name is the item count. A one-session project lists its one session as its one front agent: a name line is no agent. When the board items cannot be read it says so on stderr and makes none

  session off the map   a live session that moves an open item of a project or holds an open step of one (its creator and its contact do not count) and that no board's roster lists (`anchors.off_map`, the rule
                   the write note uses too). One line for each project page: the name lists the sessions with their item counts. A session that any board lists, on any project, is not flagged; a board whose
                   roster cannot be read is named on stderr and lists nobody. The check reads the session list, so it is made only when the session check is

  configured front  `[front] agent` is set and neither an active page nor the board's own record (its roster) names it as a front agent (`anchors.sole_front` over the active pages answers ""): the projects that have no front of their own then refuse questions and contacts (a page move or a retired page can
                   cause it). One line, page `[front] agent`, the name is the configured value. Made with the other checks, so only when sala's session list is read

  agent on two boards  an agent of a project of this board that a project of another board lists too (`boards.agent_boards`, names matched without case), when at least one of the boards that lists it is shared: an agent
                   belongs to exactly one board. A personal board's user agent (`boards.user_agents`) is left out: it acts across boards. One line for each agent, page `[boards] agents`, the name is the agent; it goes to the
                   audit's builder, never to a page's agent. Each board's own run reports the agents it lists, so the agent is told on every board that holds it

  agent name off its board's convention  an agent on the `agents` map of a project of this board (not archived) whose name is not `<board name>-<suffix>` (the board's name: `boards.main_name`, its own `[behind_frontdoor] board_name` when set, else the address of its id `main`; a board with no name of its own
                   is not checked). Left out: `[board] name_exempt` (`boards.name_exempt`), a personal board's user agent (`boards.user_agents`) and an agent that another board's own roles (`roles-own.json`, `boards.other_roles_by_board`) hold: a board's record file can list agents of another board too, and that board's own run checks them. One line for each agent, page `[boards] agents`, the name is the agent; it goes to the audit's
                   builder, never to a page's agent. Each board's own run reports the agents it lists

When sala's session list cannot be read (no fleet store configured, no sala, a timeout, a failing call) or is empty, nothing that needs it is flagged and the report says it was not checked: every name would look stale.
The two board name findings (`agent on two boards`, `agent name off its board's convention`) need no session list and are kept. A name check that fails, or a board it cannot read, is named in `failed`.
A list that is cut short but not empty has the same effect on most names, so it is refused the same way: when `UNKNOWN_MIN` or more of the distinct names read are unknown and they are more than `UNKNOWN_SHARE` of all the distinct
names read, the same holds and the note says the list looks partial (a real run flags a few names of a few hundred).

  tools/page_agent_report.py                 the leftovers, one line each (page · line · name · who is told · what fixes it), then the counts
  tools/page_agent_report.py --line          the one line the audit carries ("Page agent lines: 3 line(s) on 2 page(s)" / "Page agent lines: not checked (sala's session list is not readable)")
  tools/page_agent_report.py --json          {"checked", "note", "sessions", "pages", "findings": [{page, line, name, to, fix}], "failed": [...]}
  tools/page_agent_report.py --sessions FILE read the sessions from FILE (a copy of `sala sessions --json`) instead of calling sala

The audit calls it through `audit.py page-agents` and sends the findings in its daily run (audit_run.py). Exit 0."""
from __future__ import annotations
import os as _os, sys as _sys
if not __package__:   # started as a script (python3 stackshot/<area>/<name>.py): the checkout must be importable
    _here = _os.path.dirname(_os.path.abspath(__file__))
    _sys.path[:] = [_os.path.dirname(_os.path.dirname(_here))] + [p for p in _sys.path if _os.path.abspath(p or ".") != _here]

import argparse
import json
import re
import sys
import time
from pathlib import Path
from typing import Any, Callable

HERE = Path(__file__).resolve().parents[2]
from stackshot.anchors import anchors as _anc  # noqa: E402
from stackshot.core import boards as _boards  # noqa: E402
from stackshot.core import passmemo as _pm  # noqa: E402
from stackshot.model import steps as _steps  # noqa: E402
from stackshot.projects import project_registry as _registry  # noqa: E402
from stackshot.projects import projects as _prj  # noqa: E402

CATEGORY = "page agent lines"
LINE_AGENTS = "agents line"
LINE_AGENT = "agent line"
LINE_DISPLAY = "display-name"
_ID_RX = _prj.SESSION_ID_RX       # a session id is no name to look up
FIX_AGENTS = "write the session's new name on the line, or take the line off the page (retire the name)"
FIX_DISPLAY = "write the project's name that its live sessions start with, or retire the name"
LINE_NO_AGENTS = "no agents map"
LINE_NO_FRONT = "no lead"
LINE_OFFMAP = "session off the map"
LINE_FRONT = "configured front"
PAGE_FRONT = "[front] agent"
LINE_BOARDS = "agent on two boards"
LINE_NAME = "agent name off its board's convention"
PAGE_BOARDS = "[boards] agents"
FIX_NAME = ("{name} is listed on {on}, and an agent of the board {board} is named {prefix}<suffix>. Fix: rename it (`agent-rename` on that board; the keeper mark follows), or retire it and start a session "
            "under a name that starts with {prefix}")
FIX_BOARDS = ("{name} is listed on {on}, and an agent belongs to exactly one board (only a personal board's user agent acts across boards). Fix: keep it on the board it works for and retire it on the others "
              "(`agent-retire` on that board), or give the other board a session of its own under another name")
OFFMAP_SHOWN = 4         # sessions named on a page's line; the rest are counted
FIX_OFFMAP = "the page's agents map has no line for it, so no agent knows it works here: add its line or move its items to a session on the map"
FIX_FRONT = ("the settings name {name} as the front for projects that have none, but no page lists it as a front agent, so questions and contacts for those projects go to nobody. A page move or a retired page can cause this. "
             "Fix: list it on an active page (client.py post project-agent <page> {name} --front ...), or change [front] agent")
FIX_NO_AGENTS = "its items have no lead to build them: list a live background agent that builds on its page, or move the items to a project that has one"

UNKNOWN_SHARE = 0.25     # more than this share of the distinct names read being unknown means sala's list is cut short, not that the pages are stale
UNKNOWN_MIN = 10         # the share applies only from this many unknown names: a handful of leftovers on a small registry is real

Sessions = tuple[set[str], set[str]]


def active(entry: dict[str, Any]) -> bool:
    """A page that is not retired, done or moved (its `status:` is none of the retired words, and its title does not start with "moved")."""
    return _prj.page_active(entry)


def is_display_name(entry: dict[str, Any]) -> bool:
    return bool(_prj.name_line(entry))


def display_ok(name: str, names: set[str], aliases: set[str]) -> bool:
    """Is a `display-name:` value known to sala: a live session named exactly so (a one-session project, which also takes an alias of it), or a live session whose own name starts with `<name>-`."""
    return _prj.session_live(name, names, aliases)


def item_counts(items: Any, reg: dict[str, dict[str, Any]], now: float | None = None) -> dict[str, dict[str, int]]:
    """key → {"open": open items, "recent": items (open or completed) touched within `projects.LISTED_DAYS` days} for the page an item names and for every page above it in the registry, or the one its
    `hub:` line names (a sub-page's items count for its project, as `projects.recent_items` has it). `items` is a list of item dicts, or a dict of them by id."""
    now = time.time() if now is None else now
    out: dict[str, dict[str, int]] = {}
    for t in (items.values() if isinstance(items, dict) else items or []):
        if not isinstance(t, dict):
            continue
        try:
            v = _anc.project_of(t).strip("/")
            ts = max(float(t.get("updated") or 0), float(t.get("state_updated") or 0))
        except (TypeError, ValueError, AttributeError):
            continue
        if v.endswith(".md"):
            v = v[:-3]
        if not v:
            continue
        parts = v.split("/")
        ks = [v] + [k for k in ("/".join(parts[:n]) for n in range(len(parts) - 1, 1, -1)) if k in reg]
        for k in list(ks):
            h = str((reg.get(k) or {}).get("hub") or "").strip() if isinstance(reg.get(k), dict) else ""
            if h and h in reg and h not in ks:
                ks.append(h)
        for k in ks:
            c = out.setdefault(k, {"open": 0, "recent": 0})
            if t.get("status") != "completed":
                c["open"] += 1
            if now - ts <= _prj.LISTED_DAYS * 86400:
                c["recent"] += 1
    return out


def agentless(key: str, e: dict[str, Any], reg: dict[str, dict[str, Any]], counts: dict[str, dict[str, int]] | None, live: set[str] | None = None) -> dict[str, str] | None:
    """The finding for a `type: project` page that has open or recently touched items and no lead to build them: `projects.agent_gap` says its agents map lists no front agent, and `anchors.background_lead` finds no
    live background agent for it (`live` = the names sala knows: a lead that is not live is no lead; None reads the roles' own retired mark). The configured one front (`anchors.sole_front`) is the contact of every
    project, so a project with no front agent of its own is no finding while it has a lead. None for any other page."""
    gap = _prj.agent_gap(key, e, reg)
    if not gap:
        return None
    c = (counts or {}).get(key) or {}
    if not c.get("open") and not c.get("recent"):
        return None
    if _anc.has_front(key, reg) or _anc.background_lead(key, reg, retired=(lambda n: n not in live) if live is not None else None):
        return None
    if c.get("open"):
        n = f"{c['open']} open item{'' if c['open'] == 1 else 's'}"
    else:
        n = f"{c['recent']} item{'' if c['recent'] == 1 else 's'} touched in {_prj.LISTED_DAYS} days"
    return {"page": key, "line": LINE_NO_FRONT if gap["kind"] == "no-front-agent" else LINE_NO_AGENTS, "name": n, "fix": FIX_NO_AGENTS}


def workers(meta: dict[str, Any]) -> set[str]:
    """The sessions that work on an open item: its mover (`metadata.mover`) and the actor of each of its open steps (the name that opens a `next` line, `steps.opener`, read from the checklist `steps.view` gives:
    a done or dropped step names no one, a bare sub-step belongs to the line above). The creator (`owner`) and the contact only asked for the item or follow it, so they are not in it."""
    out = {str(meta.get("mover") or "").strip()}
    for st in _steps.view(meta, keeper=str(meta.get("owner") or "")):
        if st["status"] == _steps.OPEN and not _steps.is_bare(st["text"]):
            out.add(_steps.opener(st["text"]).strip())
    return out - {""}


def every_roster() -> Any:
    """The roster of this board with every other board's agents in it. A board whose agents cannot be read lists nobody, so its sessions show as off the map; each such board is named on stderr."""
    unread: list[tuple[str, str]] = []
    others = _boards.other_roles_by_board(unreadable=unread)
    for board, why in unread:
        print(f"page_agent_report: the roster of board {board} was not read ({why}); its agents are reported as off the map", file=sys.stderr)
    return _registry.roster_build(others=others)


def offmap(items: Any, reg: dict[str, dict[str, Any]], sessions: Sessions, nm: dict[str, str] | None = None) -> list[dict[str, str]]:
    """The `session off the map` findings: for each active `type: project` page, the live sessions (`sessions` = sala's (names, aliases)) that move (`metadata.mover`) an open item of the project or hold an open step of it (`workers`; the item's creator and contact do not count) and that no board's roster lists (`anchors.off_map`). One finding for a page, the name = the sessions with their item counts (the first OFFMAP_SHOWN,
    most items first, then a count of the rest), keyed by the page that holds the map (the hub's, for a page with a `hub:` line)."""
    names, aliases = sessions
    live = names | aliases
    nm = _anc.names() if nm is None else nm
    roster = every_roster()
    per: dict[str, dict[str, set[str]]] = {}
    for gid, t in (items.items() if isinstance(items, dict) else enumerate(items or [])):
        if not isinstance(t, dict) or t.get("status") == "completed":
            continue
        try:
            v = _anc.project_of(t).strip("/")
        except (TypeError, AttributeError):
            continue
        v = v[:-3] if v.endswith(".md") else v
        root = "/".join(v.split("/")[:2])
        e = reg.get(root)
        if not v or not isinstance(e, dict) or str(e.get("type") or "").strip().lower() != "project" or not active(e):
            continue
        page = _anc.hub_of(root, reg)
        meta = t.get("metadata") if isinstance(t.get("metadata"), dict) else {}
        for s in workers(meta):
            who = _anc.off_map(s, root, nm, live, roster)
            if who:
                per.setdefault(page, {}).setdefault(who, set()).add(str(t.get("gid") or gid))
    out = []
    for page in sorted(per):
        ranked = sorted(per[page].items(), key=lambda kv: (-len(kv[1]), kv[0]))
        shown = [f"{w} ({len(g)} item{'' if len(g) == 1 else 's'})" for w, g in ranked[:OFFMAP_SHOWN]]
        more = len(ranked) - OFFMAP_SHOWN
        out.append({"page": page, "line": LINE_OFFMAP, "name": ", ".join(shown) + (f" and {more} more" if more > 0 else ""), "fix": FIX_OFFMAP})
    return out


def _failure(said: str, failed: list[str] | None) -> None:
    """A part of a board name check that was not made: said on stderr and added to `failed`, so a caller's record does not read as clean."""
    print(f"page_agent_report: {said}", file=sys.stderr)
    if failed is not None:
        failed.append(said)


def _not_checked(what: str, ex: Exception, failed: list[str] | None) -> list[dict[str, str]]:
    """A board name check that failed (`_failure`). → no findings."""
    _failure(f"{what} not checked ({type(ex).__name__}: {ex})", failed)
    return []


def _boards_unread(what: str, unread: list[tuple[str, str]], failed: list[str] | None) -> None:
    """A `_failure` for each board a name check could not read, once: such a board is not one with no agents."""
    for board, why in dict(unread).items():
        _failure(f"{what}: board {board} not read ({why})", failed)


def two_boards(failed: list[str] | None = None) -> list[dict[str, str]]:
    """The `agent on two boards` findings of this board (the main board of the process): each agent it lists that another board lists too, one of the boards being shared, and that is no personal board's user agent. A board
    that cannot be read is added to `failed`; the findings are those of the boards that can be read. Never raises: a failed read gives none and is added to `failed`."""
    try:
        boards, unread = _boards.listing()
        unread = list(unread)
        mine = next(b.name for b in boards if b.main)
        kind = {b.name: b.kind for b in boards}
        users = _boards.user_agents(boards)
        held: dict[str, dict[str, Any]] = {}
        for agent, where in _boards.agent_boards(boards, unread).items():
            h = held.setdefault(agent.casefold(), {"name": agent, "on": {}})
            for b, label in where:
                h["on"].setdefault(b, label)
    except Exception as ex:  # noqa: BLE001
        return _not_checked("agents on two boards", ex, failed)
    _boards_unread("agents on two boards", unread, failed)
    out = []
    for fold, h in sorted(held.items()):
        on = h["on"]
        if mine not in on or len(on) < 2 or fold in users or all(kind.get(b) == "personal" for b in on):
            continue
        where = " and ".join(f"{label} of the board {b}" for b, label in on.items())
        out.append({"page": PAGE_BOARDS, "line": LINE_BOARDS, "name": h["name"], "fix": FIX_BOARDS.format(name=h["name"], on=where)})
    return out


def off_names(of: _boards.Board | None = None, name: str | None = None, failed: list[str] | None = None) -> list[dict[str, str]]:
    """The `agent name off its board's convention` findings of this board (the main board of the process): each agent on the `agents` map of one of its projects (an archived project is skipped by `boards.agent_boards`)
    whose name does not start with `<board name>-` and that is neither in `[board] name_exempt` (`boards.name_exempt`) nor a personal board's user agent, and that no other board's own roles hold. A board with no name of its own is not checked. `of` and `name` give another board of the listing and the name its agents carry (tools/board_leftover_report.py asks each board in turn); the default is this board. A board that cannot be read is added to `failed`. Never raises: a failed read gives none and is added to `failed`."""
    try:
        boards = _boards.listing()[0]
        main = of or next(b for b in boards if b.main)
        board = _boards.main_name() if name is None else name
        users = _boards.user_agents(boards)
        exempt = _boards.name_exempt()
        own_key = _boards.roster_name_of(main) if of is not None and not of.main else None      # another board's run: its own roles are not "elsewhere"
        unread: list[tuple[str, str]] = []      # `other_roles_by_board` adds the board folders the listing skipped too
        elsewhere = {n.strip().casefold() for key, roles in _boards.other_roles_by_board(unreadable=unread).items() if key != own_key for n in roles}      # a record file can list another board's agents too: an agent another board's own roles hold is that board's, whose own run checks it
        held = _boards.agent_boards([main], unread) if board else {}
    except Exception as ex:  # noqa: BLE001
        return _not_checked("agent names", ex, failed)
    if board:
        _boards_unread("agent names", unread, failed)
    prefix = f"{board.casefold()}-"
    out = []
    for agent, where in sorted(held.items()):
        fold = agent.strip().casefold()
        if fold in exempt or fold in users or fold in elsewhere or (fold.startswith(prefix) and len(fold) > len(prefix)):
            continue
        on = " and ".join(f"project {label}" for label in dict.fromkeys(label for _, label in where))
        out.append({"page": PAGE_BOARDS, "line": LINE_NAME, "name": agent, "fix": FIX_NAME.format(name=agent, on=on, board=board, prefix=prefix)})
    return out


def scan(reg: dict[str, dict[str, Any]], sessions: Sessions | None, counts: dict[str, dict[str, int]] | None = None, off: list[dict[str, str]] | None = None, boards: list[dict[str, str]] | None = None) -> dict[str, Any]:
    """The leftovers of the registry `reg` against the live sessions `(names, aliases)` as `anchors.sala_sessions` gives them. → {"checked", "note", "sessions", "pages", "findings"}; each finding is
    {"page", "line", "name", "fix"} (the recipient is added by `route`). Only the `boards` findings are given when `sessions` is None or has no name (the list was not read), nor when the unknown names pass the cap
    (`UNKNOWN_SHARE`, from `UNKNOWN_MIN` names): the list looks cut short. `counts` is `item_counts`' answer: with it a `type: project` page with items and no front agent is a finding too (`agentless`)."""
    if sessions is None:
        return {"checked": False, "note": "sala's session list is not readable", "sessions": 0, "pages": 0, "findings": list(boards or [])}
    names, aliases = sessions
    if not names:
        return {"checked": False, "note": "sala lists no session", "sessions": 0, "pages": 0, "findings": list(boards or [])}
    known = names | aliases
    found: list[dict[str, str]] = []
    gaps: list[dict[str, str]] = []
    seen_pages = 0
    read_names: set[str] = set()                 # every distinct name looked up, known or not
    for key in sorted(reg):
        e = reg[key] if isinstance(reg[key], dict) else {}
        if not active(e):
            continue
        seen_pages += 1
        gap = agentless(key, e, reg, counts, known)
        if gap:
            gaps.append(gap)
        for n in dict.fromkeys(str(x) for x in (e.get("agents") or {})):
            if n and not _ID_RX.match(n):
                read_names.add(n)
            if n and not _ID_RX.match(n) and n not in known:
                found.append({"page": key, "line": LINE_AGENTS, "name": n, "fix": FIX_AGENTS})
        s = _prj.name_line(e)                                     # the page's `display-name:` line
        if s and not _ID_RX.match(s):
            read_names.add(s)
        line = str(e.get("session") or "").strip() if e.get("page_mark") else ""       # the sub-page's own keeper mark
        if line and not _ID_RX.match(line):
            read_names.add(line)
        if line and not _ID_RX.match(line) and line not in known and not any(f["page"] == key and f["name"] == line for f in found):   # a name the page's map already flagged is told once
            found.append({"page": key, "line": LINE_AGENT, "name": line, "fix": FIX_AGENTS})
        if is_display_name(e) and not _ID_RX.match(s) and not display_ok(s, names, aliases):
            found.append({"page": key, "line": LINE_DISPLAY, "name": s, "fix": FIX_DISPLAY})
    front = _anc.front_value()
    if front and not _anc.sole_front(_anc.LiveRegistry({k: v for k, v in reg.items() if isinstance(v, dict) and active(v)})):     # the configured front counts while an active page lists it as a front agent or the board's roster names it (the live lookup's answer; a retired page is left out)
        gaps.append({"page": PAGE_FRONT, "line": LINE_FRONT, "name": front, "fix": FIX_FRONT.format(name=front)})
    unknown = {f["name"] for f in found}
    if len(unknown) >= UNKNOWN_MIN and len(unknown) > UNKNOWN_SHARE * len(read_names):
        return {"checked": False, "note": f"sala's session list looks partial: {len(unknown)} of {len(read_names)} names unknown, over {round(UNKNOWN_SHARE * 100)}%", "sessions": len(names), "pages": seen_pages, "findings": list(boards or [])}
    return {"checked": True, "note": "", "sessions": len(names), "pages": seen_pages, "findings": found + gaps + list(off or []) + list(boards or [])}


def recipient(page: str, reg: dict[str, dict[str, Any]], live: set[str]) -> str:
    """The agent a page's leftovers go to: its own -main agent, else the router's fallback (the top-level page's, the hub's, the scope's general one), the first of them that sala knows (a -main agent that is
    itself a leftover is no one to tell). "" when none is live: the audit then uses its own -main agent."""
    root = _anc.pilot_root(page) or "/".join(page.split("/")[:2])
    cands = [_anc.main_of(reg.get(page) or {}), _anc.main_of(reg.get(root) or {}), _anc.main_of(reg.get(_anc.hub_of(root, reg)) or {}), _anc.general_main(root, reg)[0]]
    return next((c for c in dict.fromkeys(cands) if c and c in live), "")


def route(result: dict[str, Any], reg: dict[str, dict[str, Any]], sessions: Sessions | None) -> dict[str, Any]:
    """`scan`'s result with `to` on every finding: whom its message goes to ("" = none is live)."""
    live = (sessions[0] | sessions[1]) if sessions else set()
    for f in result["findings"]:
        f["to"] = "" if f["page"] == PAGE_BOARDS else recipient(f["page"], reg, live)      # a board's own matter: the audit's builder, whatever page the agent sits on
    return result


def read(reg: dict[str, dict[str, Any]] | None = None, sessions: Callable[[], Sessions | None] | None = None, items: Any = None, now: float | None = None) -> dict[str, Any]:
    """The whole check on live data (or on what is given): the registry, sala's sessions and the board items read once, the findings routed. `items` (a list or a dict of item dicts) is the board's items;
    None reads the store's. Items that cannot be read give no `no agents` finding, never an error. It is one pass (core/passmemo.py): the roster the front and lead lookups ask is built once, not once for each gap page."""
    with _pm.scope():
        return _read(reg, sessions, items, now)


def _read(reg: dict[str, dict[str, Any]] | None, sessions: Callable[[], Sessions | None] | None, items: Any, now: float | None) -> dict[str, Any]:
    reg = _anc.registry() if reg is None else reg
    got = (sessions or _anc.sala_sessions)()
    try:
        items = _anc.items() if items is None else items
        counts = item_counts(items, reg, now)
    except Exception as ex:  # noqa: BLE001
        counts, items = {}, []
        print(f"page_agent_report: the board items could not be read ({type(ex).__name__}: {ex}); no project page is checked for items and no agents", file=sys.stderr)
    off: list[dict[str, str]] = []
    if got is not None and got[0]:
        try:
            off = offmap(items, reg, got)
        except Exception as ex:  # noqa: BLE001
            print(f"page_agent_report: sessions off the map not checked ({type(ex).__name__}: {ex})", file=sys.stderr)
    failed: list[str] = []
    named = two_boards(failed) + off_names(failed=failed)
    return {**route(scan(reg, got, counts, off, named), reg, got), "failed": failed}


def line_of(f: dict[str, Any]) -> str:
    return f"{f['page']} · {f['line']} · {f['name']} · {f['fix']}"


def failed_text(res: dict[str, Any]) -> str:
    """The name checks that failed, as they follow a count line; "" when none did."""
    return "".join(f" · {x}" for x in res.get("failed") or [])


def summary_line(res: dict[str, Any]) -> str:
    if not res["checked"]:
        return f"Page agent lines: not checked ({res['note']})" + failed_text(res)
    fs = res["findings"]
    return f"Page agent lines: {len(fs)} line(s) on {len({f['page'] for f in fs})} page(s)" + failed_text(res)


def sessions_from_file(path: str) -> Sessions | None:
    """`sala sessions --json` saved to a file → (names, aliases); None when the file does not hold the sessions list."""
    try:
        rows = json.loads(Path(path).expanduser().read_text(encoding="utf-8")).get("sessions")
    except Exception:  # noqa: BLE001
        return None
    if not isinstance(rows, list):
        return None
    names: set[str] = set()
    aliases: set[str] = set()
    for x in rows:
        if isinstance(x, dict) and x.get("name"):
            names.add(str(x["name"]))
            aliases.update(str(a) for a in (x.get("aliases") or []) if a and isinstance(a, str))
    return names, aliases


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="audit.py page-agents", description="List the page agent lines that name a session sala no longer knows (read only: nothing is sent).")
    ap.add_argument("--line", action="store_true", help="print the one line the audit carries")
    ap.add_argument("--json", action="store_true", help="print the whole report as JSON")
    ap.add_argument("--sessions", help="read the sessions from this file (a copy of `sala sessions --json`) instead of calling sala")
    a = ap.parse_args(argv)
    from stackshot.core import config as _cfg  # noqa: PLC0415
    why = _cfg.record_host_refusal("python3 ~/stackshot/stackshot/tools/page_agent_report.py", argv)
    if why:
        print(f"page-agents: {why}", file=sys.stderr)
        return 1
    res = read(sessions=(lambda: sessions_from_file(a.sessions)) if a.sessions else None)
    if a.json:
        print(json.dumps(res, ensure_ascii=False, indent=1))
    elif a.line:
        print(summary_line(res))
    else:
        for f in res["findings"]:
            print(f"{line_of(f)} · tell {f['to'] or '(no live -main agent: the audit agent)'}")
        print(summary_line(res) + (f" · {res['sessions']} live session(s), {res['pages']} active page(s) read" if res["checked"] else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
