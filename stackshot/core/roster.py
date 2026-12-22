"""roster.py: the roster of a board's agents, one place that says which agents a board has, which of them are front, and what each does on which project.

Today agent membership sits in two stores that disagree: the project record (`projects.<prj_id>.agents` of `<store>/project-record.json`) and each page's `agents:` / `background:` lines. There is no
per-board list. This module reads both, and the other boards' `roles-own.json` (core/boards.py other_roles), and merges them (the union of the page and the record, except where the record rules: see the membership rule below): where the
stores differ the roster says so (a `Drift` line) instead of choosing one silently. It is S1 of the board-roster migration: the read side only. The readers named in the migration plan will move onto it, stage by stage; so far `projects/roster_read.py` (the loader and the
with-fallback calls), the `get roster` client verb, the writer of roles.json (projects/project_registry.py `_roles_sync`) and the front, lead and builder lookups of `anchors/anchors.py` read it. It is published as `<state>/roster.json` (projects/project_registry.py `_roster_sync`) and reported (tools/registry_report.py `--roster-drift`).

The data shape:

    Entry       name, board (the one board the agent is on), kind, front, projects (one Membership each), aliases (old names of the agent)
    Membership  project (the page key, else the permanent id of a pageless project), id, front (the agent is a front agent of that project), roles (any of lead, builder, keeper)
    kind        "surface"  the agent is not a sala session (the record names a surface other than sala: a Slack agent); never a "user" agent, whatever its front flag
                "user"     a front agent on some project: the one a person talks to
                "project"  every other agent: background on every project it is listed on
    front       the agent is front on at least one project, whichever store says so (front over back, as anchors.session_roles keeps one role per name)
    roles       `keeper` is the record's keeper flag or the page's keeper mark. `lead` and `builder` are read ONLY from the stored `role` of the record's agent entry (`front`, `lead` or `builder`, written by the record's own verbs and the
                one-time migration, tools/roles_migrate.py); an agent with no stored role has none and lead_of and builder_of pass over it. `lead_of` answers the stored `lead`, else the stored `builder` (a project's lead is its builder: the old lookups named one agent for both); the entry's roles stay as stored. They are never derived from mandate wording or from the order of the map

Drift kinds (each line names the agent, the board and what differs):

    page-only         the page lists the agent, the record's entry for that project does not (or the project has no record entry)
    front-differs     both list the agent and disagree on front or background; where the record's entry lists agents the record's flag stands, elsewhere the entry takes front
    keeper-differs    the record flags one agent as the keeper and the page marks another
    role-missing      the record's entry for the project lists the agent and stores no `role` for it (never guessed: the migration or `agent-role` stores it)
    board-conflict    the agent is on this board and on another board (each other board's `roles-own.json`); this board's entry stands, the first other board's otherwise

An agent the record lists and the page does not is no drift line: once the page's copy of the agents is gone that is the normal state (the record is the one store).

Membership rule (the one project_registry._overlay lays on the page rows, so the old lookup of a project's agents and the roster agree): a record entry that has an `agents` map (an empty one too, as when every
agent was retired and sits under `former_agents`) gives the project's members alone and each one's front or background flag, and the page's `agents:` line adds nobody and makes nobody front, whoever it names; it is still reported as `page-only` or `front-differs` drift. An entry with no `agents` map,
and a project with no entry, take the page's agents.

Project-less rule: an agent with a board and no project is in no list above; the caller hands its name in (`loose`) and it gets an entry on this board: background, on no project.

Board-membership rule: the agent the board's record names as its front (`fields["front"]`, core/board_fields.py) is a member of the board whatever the lists say. A record entry that lists agents does not shut it out where a page lists it (it is a member of that project with the page's front flag and keeper mark,
and the drift line still shows the record's entry lacks it), and with no list naming it anywhere it gets an entry of its own: front, a user agent, on no project.

A project with a record entry and no page (the page is "no page file") is not drift: there is nothing to differ from. A record entry whose status is archived, and the page of one, is left out.
Page-key rule (`Roster.projects`): the roster lists every non-retired page key of the page registry it is given, sub-pages and agentless pages included, each with exactly one board: this board for a page that lists this board's agents and has no record of its own, whatever another board's record says; else the board that holds the live (not retired) record of the key's top-level
project (the first two parts of the key: `projects/alpha` for `projects/alpha/notes`); where no board holds one, the board whose agent names the key or its top-level project in that board's own roles else this board. A key two boards hold live records of goes to this board, else to the first other board by name; a record that is retired is no board's. A key whose top-level project is retired (its record
on any board, or its page's status, with no live record anywhere), or whose own page is retired, is not listed (a page that lists this board's agents is kept even when another board's record of it or of its project is retired). A caller asking which board holds a page key looks it up exactly and walks no ancestors. The other boards' records come in as `other_records` (core/boards.py `other_records_by_board`).
Pure: the functions here read no file, no clock and no config; the caller hands the data over. Stdlib only."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping

from stackshot.core import board_fields as _bf

SCHEMA = 1
SALA = "sala"
LEAD, BUILDER, KEEPER = "lead", "builder", "keeper"
USER, PROJECT, SURFACE = "user", "project", "surface"

PAGE_ONLY, FRONT_DIFFERS, KEEPER_DIFFERS, BOARD_CONFLICT, ROLE_MISSING = "page-only", "front-differs", "keeper-differs", "board-conflict", "role-missing"
ROLES = ("front", LEAD, BUILDER)


@dataclass(frozen=True)
class Membership:
    project: str                 # the page key; the permanent id of a project with no page
    id: str                      # the permanent id, "" for a page the record has no entry for
    front: bool
    roles: tuple[str, ...] = ()


@dataclass(frozen=True)
class Entry:
    name: str
    board: str
    kind: str
    front: bool
    projects: tuple[Membership, ...] = ()
    aliases: tuple[str, ...] = ()


@dataclass(frozen=True)
class Drift:
    kind: str
    agent: str
    board: str
    detail: str

    def line(self) -> str:
        return f"{self.kind} · {self.agent} · {self.board} · {self.detail}"


@dataclass(frozen=True)
class Roster:
    board: str                                  # the board this roster was built on (its own entries carry it)
    entries: Mapping[str, Entry] = field(default_factory=dict)
    projects: Mapping[str, tuple[str, str]] = field(default_factory=dict)      # project key or id → (board, permanent id or "")
    drift: tuple[Drift, ...] = ()
    fields: Mapping[str, str] = field(default_factory=dict)                  # the agents the board itself names: front, audit_agent, builder (core/board_fields.py)

    # ---- the readers: every one answers from what is stored, None or () when nothing is
    def front_of(self, board: str) -> tuple[str, ...]:
        """The front agents of `board`, sorted (a surface agent is one: it is front for the gates that guard a front agent)."""
        return tuple(sorted(n for n, e in self.entries.items() if e.board == board and e.front))

    def front_of_project(self, key: str) -> tuple[str, ...]:
        """The front agents of the project with page key or permanent id `key`, sorted; () when the project lists none or is on no board. Only the agents of the project's own board count."""
        got = self.projects.get(str(key or ""))
        if got is None:
            return ()
        board, pid = got
        return tuple(sorted(n for n, e in self.entries.items() if e.board == board
                            and any(m.front and (m.project == key or (m.id and (m.id == key or m.id == pid))) for m in e.projects)))

    def agents_of(self, board: str) -> tuple[str, ...]:
        return tuple(sorted(n for n, e in self.entries.items() if e.board == board))

    def board_of(self, agent: str) -> str | None:
        e = self._entry(agent)
        return e.board if e else None

    def board_of_project(self, key: str) -> str | None:
        """The board of the project with page key or permanent id `key`."""
        got = self.projects.get(str(key or ""))
        return got[0] if got else None

    def lead_of(self, project: str) -> str | None:
        """The stored `lead`, else the stored `builder`: a project's lead is its builder (the old lookups named one agent for both)."""
        return self._holder(project, LEAD) or self._holder(project, BUILDER)

    def builder_of(self, project: str) -> str | None:
        return self._holder(project, BUILDER)

    def _entry(self, agent: str) -> Entry | None:
        e = self.entries.get(agent)
        if e is not None:
            return e
        return next((x for x in self.entries.values() if agent in x.aliases), None)

    def _holder(self, project: str, role: str) -> str | None:
        got = self.projects.get(str(project or ""))
        if got is None:
            return None
        for n in sorted(self.entries):
            for m in self.entries[n].projects:
                if role in m.roles and (m.project == project or (m.id and m.id == project) or (got[1] and m.id == got[1])):
                    return n
        return None

    def to_json(self) -> dict[str, Any]:
        """The published document without its stamp: {schema, board, agents: {name: {board, kind, front, projects, aliases}}, projects: {key or id: {board, id}}, drift: [lines]}."""
        return {
            "schema": SCHEMA,
            "board": self.board,
            "agents": {n: {"board": e.board, "kind": e.kind, "front": e.front, "aliases": list(e.aliases),
                           "projects": [{"project": m.project, "id": m.id, "front": m.front, "roles": list(m.roles)} for m in e.projects]}
                       for n, e in sorted(self.entries.items())},
            "projects": {k: {"board": b, "id": i} for k, (b, i) in sorted(self.projects.items())},
            "drift": [{"kind": d.kind, "agent": d.agent, "board": d.board, "detail": d.detail} for d in self.drift],
            "fields": dict(sorted(self.fields.items())),
        }


def empty(board: str) -> Roster:
    """The roster of a board with no agent: what a board made by `board-create` starts with."""
    return Roster(board)


def _page_key(x: Any) -> str:
    v = str(x or "").strip().strip("/")
    if v.endswith(".md"):
        v = v[:-3]
    return "" if (not v or "://" in v or re.search(r"\s", v)) else v


def _surface(a: Any) -> str:
    s = str(a.get("surface") or SALA) if isinstance(a, Mapping) else SALA
    return s if s != SALA else ""


def _page_agents(row: Mapping[str, Any]) -> dict[str, bool]:
    """{agent name: front} of a page's registry row: `agents` holds every agent, `back_agents` the background subset."""
    flat = row.get("agents") if isinstance(row.get("agents"), Mapping) else {}
    back = {str(k) for k in (row.get("back_agents") or {})}
    return {str(n): str(n) not in back for n in flat}


def _page_keeper(row: Mapping[str, Any], agents: Iterable[str]) -> str:
    s = str(row.get("session") or "")
    return s if row.get("role") == "mark" and s in set(agents) else ""


def _top(key: str) -> str:
    """The page key of the top-level project a page key belongs to: its first two parts (`projects/alpha` for `projects/alpha/design/notes`); a key of one part is its own."""
    return "/".join(key.split("/")[:2])


def _holders(board: str, record: Mapping[str, Mapping[str, Any]], others: Mapping[str, Mapping[str, Mapping[str, Any]]], gone: set[str]) -> tuple[dict[str, tuple[str, str]], set[str]]:
    """({page key: (board, permanent id)} of every page that has a live record, {page key} of every page whose record is retired) over this board's record and the other boards'. A page two boards hold live
    goes to this board, else to the first of the others by name: one board per key. A retired record is no board's; the key is left out of `live` for that board only."""
    live: dict[str, tuple[str, str]] = {}
    dead: set[str] = set()
    for b, recs in [(board, record), *((b, others[b]) for b in sorted(others) if b != board)]:
        for pid, e in sorted(recs.items()):
            key = _page_key(e.get("page")) if isinstance(e, Mapping) else ""
            if not key:
                continue
            if str(e.get("status") or "active").casefold() in gone:
                dead.add(key)
            else:
                live.setdefault(key, (b, str(pid)))
    return live, dead


class _Acc:
    """What the stores say of one agent, before it is an Entry."""
    def __init__(self) -> None:
        self.members: list[Membership] = []
        self.surface = ""


def build_roster(board: str, record: Mapping[str, Mapping[str, Any]], pages: Mapping[str, Mapping[str, Any]],
                 others: Mapping[str, Mapping[str, Mapping[str, Any]]] | None = None,
                 renames: Mapping[str, str] | None = None, retired: Iterable[str] = ("archived",), fields: Mapping[str, str] | None = None,
                 other_records: Mapping[str, Mapping[str, Mapping[str, Any]]] | None = None, loose: Iterable[str] = ()) -> Roster:
    """The roster of `board` from its project record (`record`: permanent id → entry, as project_registry.entries() holds it), the page registry as the pages alone give it (`pages`: page key → row, with
    `agents`, `back_agents`, and the keeper mark's `role` and `session`; projects.registry_raw()) and the other boards' own roles (`others`: board name → {agent name: roles entry}, boards.py
    other_roles_by_board). The page and the record are merged, the other boards' sessions added: where the record's entry lists agents it alone gives the members and each one's front flag, and the page's differences are reported as drift (see Drift and the membership rule in the module text); elsewhere the page and the record are unioned, and every disagreement is a drift line. `renames` = {old agent name: its name now}: the old name is an
    alias of the new one's entry. `retired` = the status words that leave a project out. `fields` = the board's own named agents (core/board_fields.py), carried as they are. `other_records` = the other boards' project records (board name → {permanent id: entry with `page`, `status` and, where it stores one, `roles`}, boards.py
    other_records_by_board): with `record` they say which board holds the live record of each top-level project, and so which board each page key answers to (see the page-key rule in the module text), and they give the stored lead and builder of the agents of those boards. `loose` = the board's project-less agents (the registry's `agents` rows with no project): each is a member of this board on no project, unless a list above already names it (in any case of letters). Nothing is read from a file, a session list or a clock."""
    gone = {str(s).casefold() for s in retired}
    record = _bf.lay_front_agent(record, fields or {})   # the front_agent object is the front's row on the project it serves, where that project's map omits it
    named = str((fields or {}).get("front") or "")      # the board's own front agent: a member of this board whichever list names it (see the board-membership rule in the module text)
    live, dead = _holders(board, record, other_records or {}, gone)
    drift: list[Drift] = []
    acc: dict[str, _Acc] = {}
    projects: dict[str, tuple[str, str]] = {}
    keys_seen: set[str] = set()

    def member(name: str, m: Membership, surface: str) -> None:
        a = acc.setdefault(name, _Acc())
        a.members.append(m)
        a.surface = a.surface or surface

    for pid, e in sorted(record.items()):
        if not isinstance(e, Mapping):
            continue
        key = _page_key(e.get("page"))
        if str(e.get("status") or "active").casefold() in gone:
            keys_seen.add(key)                  # the record's status wins over the page's: the page of a retired project is left out too
            continue
        proj = key or pid
        keys_seen.add(key)
        projects[pid] = (board, pid)
        if key:
            projects[key] = (board, pid)
        row = pages.get(key) if key else None
        row = row if isinstance(row, Mapping) else None
        rec = {str(n): a for n, a in (e.get("agents") or {}).items()} if isinstance(e.get("agents"), Mapping) else {}
        pg = _page_agents(row) if row else {}
        listed = isinstance(e.get("agents"), Mapping)      # the entry has an `agents` map, even an empty one: project_registry._overlay replaces the page's agents with it, so the record alone gives the members
        rec_keeper = next((n for n, a in rec.items() if isinstance(a, Mapping) and a.get("keeper") is True), "")
        pg_keeper = _page_keeper(row, pg) if row else ""
        if row and rec_keeper and pg_keeper and rec_keeper != pg_keeper:
            drift.append(Drift(KEEPER_DIFFERS, pg_keeper, board, f"{proj}: the record flags {rec_keeper} as keeper, the page marks {pg_keeper}"))
        for n in [*rec, *(n for n in pg if n not in rec)]:
            a = rec.get(n)
            in_rec, in_pg = n in rec, n in pg
            if in_pg and not in_rec and listed and n != named:        # the record lists the project's agents: it alone says who is a member, except the board's named front; the page's extra line is drift only
                if row:
                    drift.append(Drift(PAGE_ONLY, n, board, f"{proj}: the page lists it, the record's entry {pid} does not (the record rules: not a member)"))
                continue
            if in_pg and not in_rec:
                drift.append(Drift(PAGE_ONLY, n, board, f"{proj}: the page lists it, the record's entry {pid} does not"))
            stored = a.get("role") if isinstance(a, Mapping) else None
            front_r = (stored == "front") if isinstance(a, Mapping) else None      # the stored role says it, and none is background (project_registry.agent_is_front, which core/ cannot import)
            front_p = pg.get(n)
            if front_r is not None and front_p is not None and front_r != front_p:
                drift.append(Drift(FRONT_DIFFERS, n, board, f"{proj}: the record says {'front' if front_r else 'background'}, the page says {'front' if front_p else 'background'}"))
            front = front_r if (listed and front_r is not None) else (bool(front_r) or bool(front_p))      # the record rules where the entry lists agents: its stored role alone says front; the page's mark still shows as front-differs drift
            if in_rec and stored not in ROLES:
                drift.append(Drift(ROLE_MISSING, n, board, f"{proj}: the record lists it and stores no role (front, lead or builder) for it"))
            roles = tuple(r for r, on in ((LEAD, stored == LEAD), (BUILDER, stored == BUILDER),
                                          (KEEPER, n in (rec_keeper, pg_keeper) and n != "")) if on)
            member(n, Membership(proj, pid, front, roles), _surface(a))

    own_pages: set[str] = set()                           # pages with agents and no record entry: this board's own
    for key, row in sorted(pages.items()):
        if key in keys_seen or not isinstance(row, Mapping) or str(row.get("status") or "").casefold() in gone:
            continue
        pg = _page_agents(row)
        if not pg:
            continue
        keeper = _page_keeper(row, pg)
        own_pages.add(key)
        for n, front in pg.items():
            drift.append(Drift(PAGE_ONLY, n, board, f"{key}: the page lists it, the project has no record entry"))
            member(n, Membership(key, "", front, (KEEPER,) if n == keeper else ()), "")

    claimed: dict[str, str] = {}                          # a project another board's agent names, where no record is live anywhere: that board holds it (the agent's own roles-own.json is the evidence)
    for b in sorted(others or {}):
        for n, r in sorted(((others or {})[b] if isinstance((others or {})[b], Mapping) else {}).items()):
            if isinstance(r, Mapping) and r.get("project"):
                claimed.setdefault(str(r["project"]), b)
    for key, row in sorted(pages.items()):                # every non-retired page key answers to the board of its top-level project; the own record's key is already listed, with its id
        key = _page_key(key)
        top = _top(key)
        if not key or key in projects or (isinstance(row, Mapping) and str(row.get("status") or "").casefold() in gone):
            continue
        if key in own_pages:
            projects[key] = (board, "")                    # a page that lists this board's agents stays on this board, whatever another board's record of it or of its project says
            continue
        toprow = pages.get(top)
        if key not in live and (key in dead or (top not in live and (top in dead or (isinstance(toprow, Mapping) and str(toprow.get("status") or "").casefold() in gone)))):
            continue                                       # a retired project's pages are not listed, unless a board holds a live record of the page itself
        if key in live:
            projects[key] = live[key]
        elif top in live:
            projects[key] = (live[top][0], "")
        else:
            projects[key] = (claimed.get(key) or claimed.get(top) or board, "")

    if named and named not in acc:                        # the board's record names a front agent no list names: it is a member of the board all the same, on no project yet
        acc[named] = _Acc()
    have = {n.casefold() for n in acc}
    for n in loose:                                       # a name a list above holds keeps what that list says of it
        if n.casefold() not in have:
            have.add(n.casefold())
            acc[n] = _Acc()
    entries: dict[str, Entry] = {}
    for n, a in sorted(acc.items()):
        front = any(m.front for m in a.members) or (n == named and not a.members)
        kind = SURFACE if a.surface else (USER if front else PROJECT)
        entries[n] = Entry(n, board, kind, front, tuple(a.members))

    taken: dict[str, str] = {}
    for b in sorted(others or {}):
        sess = (others or {})[b]
        if not isinstance(sess, Mapping):
            continue
        for n, r in sorted(sess.items()):
            if not isinstance(r, Mapping):
                continue
            if n in entries or n in taken:
                drift.append(Drift(BOARD_CONFLICT, n, entries[n].board if n in entries else taken[n], f"also on board {b}: its roles-own.json lists it"))
                continue
            taken[n] = b
            proj = str(r.get("project") or "")
            front = r.get("role") == "front"
            surf = _surface(r)
            entries[n] = Entry(n, b, SURFACE if surf else (USER if front else PROJECT), front,
                               (Membership(proj, "", front, (KEEPER,) if r.get("keeper") is True else ()),) if proj else ())
            if proj:
                projects.setdefault(proj, (b, ""))

    # another board's stored lead and builder: its roles-own.json says who its agents are and names neither role, so both come from its record, for the pages that record holds
    for b, recs in sorted((other_records or {}).items()):
        for pid, e in sorted(recs.items()):
            key = _page_key(e.get("page")) if isinstance(e, Mapping) else ""
            if b == board or live.get(key) != (b, str(pid)) or projects.get(key, ("", ""))[0] != b:
                continue
            for n, role in sorted((e.get("roles") or {}).items()):
                got = entries.get(n)
                if got is None or got.board != b or got.kind == SURFACE or role not in (LEAD, BUILDER):
                    continue
                have = next((m for m in got.projects if m.project == key), None)
                stored = {role, *(have.roles if have else ())}
                m = Membership(key, str(pid), bool(have and have.front), tuple(r for r in (LEAD, BUILDER, KEEPER) if r in stored))
                entries[n] = Entry(got.name, got.board, got.kind, got.front, (*(x for x in got.projects if x is not have), m), got.aliases)

    for old, new in sorted((renames or {}).items()):
        e = entries.get(new)
        if e is not None and old != new and old not in e.aliases:
            entries[new] = Entry(e.name, e.board, e.kind, e.front, e.projects, tuple(sorted({*e.aliases, old})))

    return Roster(board, entries, projects, tuple(drift), dict(fields or {}))
