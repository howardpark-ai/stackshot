"""sessions.py: the `sessions` tool: the sessions of the fleet, by machine and role."""
from __future__ import annotations

import datetime as dt
import json
import time

from stackshot.anchors import anchors as _anc
from stackshot.core import cloud as _cloud, config as _cfg
from stackshot.fleet import clients as _clients, fleet as _fleet, liveness as _lv, sessions_registry as _sr
from stackshot.fleet.sessions_registry import _sessions_index
from stackshot.service import member_scope as _scope, session_state as _state, telling as _telling
from stackshot.web.auth import admin as _admin, oauth as _oauth
from stackshot.web.tools.text import ZONE, _lead, load_text, _READS

_fleet_names = None      # set by register: the server's own, looked up at each call


OPERATOR = str(_cfg.get("fleet", "operator_label") or "operator session")
_T = load_text("sessions", {"OPERATOR": OPERATOR})


def _machine_states() -> dict[str, str]:
    """letter → "live" | "offline since …", as the board shows it (pack-notes.sh, refreshed on every publish)."""
    try:
        pk = json.load(open(_cfg.state("site", "versions.json"), encoding="utf-8")).get("packages") or []
        return dict(next((p.get("machine_state") or {} for p in pk if isinstance(p.get("machines"), dict)), {}))
    except Exception:
        return {}


def _report(vm: dict | None, name: str, now: float, running: bool) -> str:
    """The end of a session's row on a VM that reports (service/session_state.py), "" for a row on any other machine; `name` is case-folded. A session the newest report leaves out reads "no report", and an old report
    says only that there is no newer one: neither ever says an earlier state. A row that reads not running gets no state."""
    if vm is None:
        return ""
    def when(at: float) -> str:
        return f"{dt.datetime.fromtimestamp(at, ZONE):%m-%d %H:%M %Z}"
    said = vm["sessions"].get(name)
    if said is None or (now - vm["at"] > _state.STALE_S and not running):
        return " · no report"
    if now - vm["at"] > _state.STALE_S:
        return f" · no report since {when(vm['at'])}"
    since = "since unknown" if said["since"] is None else f"since {when(said['since'])}"
    return f" · VM reports {said['activity']} ({since}), mode {said['mode']}, window {said['window']}"


def stackshot_sessions(name: str = "") -> str:
    who = _oauth._who()
    held = _scope.restricted(who)
    if held:
        _admin.log_refusal(who, "sessions")
    return _sessions_listing(name.strip().lower(), only=_scope.own_names() if held else None, links=not _scope.held_member(who),
                             reports=_state.reported() if _state.read_by(who) else None)


_ROLE_LABEL = {"front": "front agent", "back": "background agent"}


def _sessions_listing(q: str = "", now: float | None = None, only: frozenset[str] | None = None, links: bool = True, reports: dict | None = None) -> str:
    """The sessions tool's answer. A session the view holds as gone is listed while it is still expected back (gone for less
    than the grace, "not running now") or while an open board item names it as mover ("not running", kept for its items); a
    session the fleet tool marks asleep (no process, its pane stays, a message wakes it) is listed as "sleeping" for as long as it is;
    a retired session nobody's item names is left out, though its identity stays in the view for the board (the owner
    identity apart from presence). On a shared board only that board's own agents are listed (the sessions its project record lists, and the movers of its open items), and the operator is left out; the
    personal board lists the whole fleet. `only` (a member who is no admin of the instance, member_scope): the names of this board's own sessions, and nothing else is
    listed, on any board: no operator, no cloud mover (no roster says whose it is), no "Machines:" block and no machine on a session's row. `links` False (a member who is no admin): each name with no link. `reports`
    (the board's owner alone, service/session_state.py): with it, a name with a running session has no row for a gone one, a session on a VM that reports ends its row with what the newest report says of it; a name in a fresh report, and a board agent the server records a VM for, has a row whether or not a puller reports it
    (its row is not "not running", and a name with no row gets one here alone, which makes nothing). `now` is for tests."""
    states = _machine_states() if only is None else {}
    names = _fleet_names()
    shared = only is not None or _cfg.board_kind() != "personal"        # a shared board's agents belong to it alone: it lists no other board's session, only the personal board lists the whole fleet
    out = ["Machines:"] if only is None else []
    for L in _fleet.drawn_letters() if only is None else ():      # the fleet's boxes: a retired box's folder is not listed
        st = states.get(L) or "state unknown"
        m = _fleet.read(L, "machine")
        line = f"- {names[L]}: {'online' if st == 'live' else st} · Claude Code {m.get('claude') or '?'}"
        if not shared and (m.get("master") or m.get("master_session")):
            # the operator ([fleet] operator_session: the session that runs the fleet; the former fleet master is retired): a cloud or Cowork session relays a recycle /
            # CLI-update cue to it with message(to=<name>) — it cannot ssh — and finds it here, and the operator queues it as a
            # fleet operation through the fleet tool; live = the session is running on that box right now. The machine keys
            # (master, master_session) keep their names.
            row = _fleet.read(L, "sessions").get(str(m.get("master_session") or "")) or {}
            nm = m.get("master") or row.get("name") or str(m.get("master_session"))[:8]
            live = _lv.idle_live(row)    # a gone row is held as last known through a relaunch, not running now
            line += f" · {OPERATOR}: {nm} ({'live, ' + (row.get('url') or 'no link now') if live else 'sleeping' if _lv.sleeping(row) else 'not running'})"
        out.append(line)
    try:
        roles = _anc.file_roles()                    # each session's role and the project it holds it in, as roles.json has it: a one-session project's only session reads front; the gates keep session_roles()
    except Exception:
        roles = {}
    def role(*keys: str) -> str:
        k = next((k for k in keys if k in roles), None)
        r = roles[k] if k else None
        if not r:
            return ""
        label = f"{r['surface']} agent" if r.get("surface") else _ROLE_LABEL.get(r['role'], r['role'])      # a front agent that is not a sala session says where it talks
        kept = _anc.keeper_pages(k) if r.get('keeper') else []
        of = r['project'] or "the board"      # a board agent no project lists
        if kept and r['project'] not in kept:       # a marked agent whose best role is on another project than the one it keeps: both are said
            return f" · {label} of {of}, and keeper of {' and '.join(kept)}"
        if len(kept) > 1:                           # a marked agent that keeps several projects (its role's own among them): every one is named
            return f" · {label} and keeper of {' and '.join(kept)}"
        return f" · {label}{' and keeper' if r.get('keeper') else ''} of {of}"      # a marked keeper agent: front or background, and the project's keeper
    rows = []
    seen = set(); owners = set()                     # cloud movers of open items are listed; pane movers of open items keep a gone session listed
    for t in _anc.items():
        m = t.get("metadata") or {}
        if t.get("status") not in ("open", "on_hold"): continue
        o = _telling.holder({**t, "status": "open"})
        owners.update(x for x in (o, str(m.get("owner_name") or "")) if x)
        if only is not None or not o.startswith("cse_") or o in seen: continue
        seen.add(o); ci = _cloud.info(o); nm = ci["title"] or m.get("owner_name") or o
        if not q or q in nm.lower():
            rows.append((nm.lower(), f"- {nm} — {ci['url']} · {'claude.ai chat' if ci['chat'] else 'cloud'}{role(o, str(nm))}"))
    for o in [x for x in owners if _sr.is_perm_id(x)]:        # a mover stored as a permanent id is its session's transcripts and names too
        owners.update(_sr.transcripts(o)); owners.update(_sr.names_of(o))
    now = time.time() if now is None else now
    carries = reports is not None                  # every rule of one row per session is for who is shown reports: any other answer is one row per heartbeat row
    known = _state.known_vms() if carries else {}
    reports = {**{L: {"at": 0.0, "sessions": {}} for _, L in known.values()}, **(reports or {})}      # a VM with no report yet says nothing of any session
    # (machine, case-folded name) of every session a fresh report lists and this view may show → the name as reported
    fresh = {(L, n): s["name"] for L, vm in reports.items() if now - vm["at"] <= _state.STALE_S
             for n, s in vm["sessions"].items() if (not q or q in n) and (only is None or s["name"] in only)}
    index = list(_sessions_index().items())
    marked = [(sid, v, sid in owners or v["name"] in owners) for sid, v in index if v.get("name")]      # the mover of an open item of this board
    # with reports, a mover's name and not only the transcript the item stores: the running session of that name is the one listed
    kept = {v["name"] for _, v, mover in marked if mover} if carries else set()
    found = []
    for sid, v, mover in marked:
        if (q and q not in v["name"].lower()) or (only is not None and (v["name"] not in only or not _scope.own(sid))):
            continue
        key = (v.get("machine"), v["name"].casefold())
        held, said = mover or v["name"] in kept, key in fresh          # said: in its VM's fresh report
        if shared and not (role(v["name"], sid) or held or said):      # on a shared board: an agent this board's project record lists, or the mover of one of its open items
            continue
        if _lv.sleeping(v):                       # no process, its pane stays: a message wakes it
            at = _lv.ts(_lv.sleeping(v))
            tag = f" · sleeping{f' since {dt.datetime.fromtimestamp(at, ZONE):%m-%d %H:%M %Z}' if at else ''} (asleep until a message wakes it)"
        elif _lv.running(v) or said:
            tag = ""
        elif _lv.present(v, now):                 # gone for less than the grace: a pane being relaunched, or just retired
            tag = " · not running now (relaunching, or retired; shown as last known)"
        elif held or (key[0] in reports and role(v["name"], sid)):   # an identity record the board still needs, or its agent on a reporting VM: say so, with its last sign of life
            tag = f" · not running (last seen {dt.datetime.fromtimestamp(_clients._ts(v.get('seen')), ZONE):%m-%d %H:%M %Z}{'; kept as the mover of open items' if held else ''})"
        else:
            continue
        found.append((_lv.running(v), said, _clients._ts(v.get("seen")), key, sid, v, tag))
    running = {key[1] for up, _, _, key, *_ in found if up}
    reported_names = {n for _, n in fresh}
    placed: set = set()                            # (machine, name) and name of the rows made
    for up, said, _, key, sid, v, tag in sorted(found, key=lambda f: f[:3], reverse=True):      # running first, then reported, then latest seen
        if carries and not up and (key[1] in running or (key in placed if said else key[1] in placed or key[1] in reported_names)):
            continue
        placed.update((key, key[1]))
        box = f" · {names.get(v.get('machine', ''), v.get('machine', ''))}" if only is None else ""
        link = f" — {v.get('url') or '(no link now)'}" if links else ""      # a member opens no session: the name alone
        rows.append((v["name"].lower(), f"- {v['name']}{link}{box}{role(v['name'], sid)}{tag}{_report(reports.get(key[0] if up or key[1] not in known else known[key[1]][1]), key[1], now, up)}"))
    for key, name in fresh.items():               # a session only its VM's report knows: a row of this listing and nothing else
        if key in placed or key[1] in running:
            continue
        box = f" · {names.get(key[0], key[0])}" if only is None else ""
        link = " — (no link now)" if links else ""
        rows.append((key[1], f"- {name}{link}{box}{role(name)}{_report(reports[key[0]], key[1], now, True)}"))
    listed = running | {n for n in placed if isinstance(n, str)} | {n for _, n in fresh}
    for folded, (name, L) in known.items():       # a board agent with a known VM and no row: listed all the same, never missing
        if folded in listed or (q and q not in folded) or (only is not None and name not in only) or not role(name):
            continue
        box = f" · {names.get(L, L)}" if only is None else ""
        link = " — (no link now)" if links else ""
        rows.append((folded, f"- {name}{link}{box}{role(name)}{_report(reports[L], folded, now, True)}"))
    out.append(f"Board kind: {_cfg.board_kind()}")
    out.append("Sessions listed: this board's agents only (an agent belongs to one board)" if shared else "Sessions listed: the whole fleet (the personal board's agent acts across boards)")
    out.append(f"Sessions ({len(rows)}):")
    out += [r for _, r in sorted(rows)]
    return "\n".join(out)


def register(mcp, *, fleet_names) -> None:
    """Adds the tool of this module to `mcp`, and takes the server's callables the bodies use."""
    global _fleet_names
    _fleet_names = fleet_names
    mcp.tool(name="sessions", description=_lead(_T.description("sessions")), annotations=_READS)(stackshot_sessions)
