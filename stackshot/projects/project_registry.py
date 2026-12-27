"""project_registry.py — the projects of the project record: one entry per permanent project id, and the one place the registry's readers resolve a project.

A project is defined on its own. Its entry in `<store>/project-record.json` (the section `projects`, keyed by the permanent id `prj_<8 hex>`) holds what the
project is; the knowledge-base page it points at is one optional field of it. The page's own lines (`display-name:`, `agents:`, `status:`, `hub:`) are what the
registry was derived from until now; with an entry, the entry is read first and the page line is the fallback. A project with no entry is read exactly as before.

An entry (every field optional unless said):

    name           the project's name, the prefix of its agents' names (`<name>-<role>`)
    title, type    what the registry shows ("project")
    scope          one of [project_scopes] order
    status         "active" | "archived" (default active)
    agents         {agent name: {"role": "front" | "lead" | "builder" (absent: a background agent with no role), "mandate_line": str, "keeper": true, "surface": str}} in the order the project lists them (the first builder listed is the builder). `keeper: true` marks the
                   project's keeper: at most one agent of the entry carries it (a second flag is ignored and reported, never an error); with none the keeper is derived (keeper.py).
                   `surface` is where a front agent talks with him: absent means "sala" (the session list), and "slack" is an agent that answers his Slack app messages. Only a value other than
                   "sala" is stored. A non-sala agent is a front agent for the gates that guard front agents, but it is never the keeper, never a background agent and never named -main, and no
                   picker of "the project's front agent" (the -main agent, the keeper, a successor, a recipient of a router or audit notice) chooses it.
                   `role` is the agent's stored role on the project, the one source of its side and of the board roster (core/roster.py): a front agent holds `front`, a background agent `lead` or `builder` (at most one
                   agent of the entry holds each) or no role at all (a plain background agent; the roster reports it as `role-missing` drift and never guesses a role). No writer stores a `front` flag any more.
                   Only the record's own verbs write the role. Not the name-derived `role` the views show (`<name>-<role>`): that one is never stored.
                   The side an entry is on is read through `agent_is_front`: front exactly when the role is `front`. An entry that stores no role is a background agent. A leftover `front` flag is not read: parse still accepts one that agrees with the role and refuses one that disagrees, and a flag true with no role reads as a background agent.
    page_keepers   {sub-page key: agent name}: the sub-pages under this project's page that carry a keeper mark of their own (keeper.py). The agent need not be on this project's map, only listed by some
                   project; a name nobody lists, or a key that is no page under the project, is ignored and reported on this project's row (`keeper_problems`), never an error. An empty name hands the
                   page back to the page above it (its keeper follows that page's)
    hub            the page key of the project this one belongs to ("" = none)
    page           the pointer to the project's knowledge-base page: a page key of this instance's page store, or any link to another knowledge base; absent = the project has none
    former_keys    page keys the project's page had before ("projects/old-name"), so a stored key still finds the project
    former_names   names the project had before
    former_agents  names of agents a retire or a rename took off the agents map (at most the last 50; a keeper mark that names one is reported as `keeper-retired`)
    made, retired  {"at": ISO time, "by": who, "how": "made" | "adopted" | "migrated"}; `retired` only once the status is archived. `made.revision` (adopted only) is the revision of the page the entry was read from

The section is versioned (`projects_schema`, 1) and sits beside the older tables of the file (`ids`, `pending_agents`, `marks`) whose schema stays 1: a code that
does not know the section keeps it untouched when it rewrites the file (projects.py `_read` keeps every other top-level field).

The read path, in one place:

    entries()       every entry by id, read from the file when it changed; {} when there is none or the section is damaged (the readers then fall back to the pages)
    resolve(x)      an id, a page key (a current page or one of a project's former keys), a bare slug or a former name → the project's view, or None
    page_key_of(i)  the page key of the project with id i, "" when it has none (or none that is a key)
    pageless(x)     the view of a project the record says has no page, else None
    apply(reg)      the page registry with the entries laid over it (title, type, name → session/role, status, hub, agents, scope), page lines where an entry has no field

The registry as the server reads it, and the two files it keeps (the helpers that more than one part of the server reads):

    _registry(name)       a registry file of the store ([registries]); `projects` has the record's entries laid over the pages' lines
    _roles_sync()         <state>/roles.json, every session's role, rewritten when the roles changed or the file is ROLES_EVERY old (`_roles_sync_safe` also keeps projects.json)
    _projects_sync()      <state>/projects.json, the project record's published file

Stdlib only at load: config.py, readonly.py, store.py (core/) and keeper.py (itself stdlib only at load) are its imports. projects.py, anchors.py and renamed_agents.py are imported inside the functions that need them, since they import this module;
so is the router (router_live, with the anchors and routing modules it reads): keeper.derive imports it lazily, the first time a row's keeper is derived (apply, for the rows an entry changes), never at load."""
from __future__ import annotations

import copy
import datetime as dt
import json
import os
import re
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable

from stackshot.core import board_fields as _bf
from stackshot.core import boards as _boards
from stackshot.core import config as _cfg
from stackshot.core import passmemo as _pm
from stackshot.core import readonly as _ro
from stackshot.core import store as _store
from stackshot.fleet import sessions_registry as _sr  # noqa: F401 — sets board_fields.NAME_OF, so whatever answers from the board's fields follows a renamed session
from stackshot.projects import keeper as _kp         # the keeper as a mark on one agent: stdlib only at load (its router import is lazy, in keeper.derive)

SCHEMA = 1
SECTION = "projects"                  # the top-level field of project-record.json that holds the entries
VERSION = "projects_schema"           # …and the field that holds their schema
ID_RE = re.compile(r"^prj_[0-9a-f]{8}$")
STATUSES = ("active", "archived")
HOWS = ("made", "adopted", "migrated")
_STR_FIELDS = ("name", "agent_prefix", "title", "type", "scope", "hub", "page", "language")
LANGUAGES = ("en", "ko")              # the codes an entry's `language` may hold (web/i18n.LANGS: the codes a person can pick); absent = no language set, the items read as they are written
FRONT = "front"
AGENT_ROLES = (FRONT, "lead", "builder")  # the stored role of an agent entry; a front agent holds `front`, a background agent `lead` or `builder`
SURFACES = ("sala", "slack")          # where a front agent talks with him; the first is the default, and an entry never stores it
DEFAULT_SURFACE = _kp.SALA
SURFACE_REFUSAL = f"a surface is {' or '.join(SURFACES)}"


def surface_of(a: Any) -> str:
    """The surface of an agent entry of the record (or of one agent's record): "sala" when it holds none."""
    return str(a.get("surface") or DEFAULT_SURFACE) if isinstance(a, dict) else DEFAULT_SURFACE


off_sala = _kp.off_sala                # is an agent entry one that is not a sala session (it holds a surface other than the default)


def agent_is_front(a: Any) -> bool:
    """Is the record agent entry `a` a front agent? The one reader of the side an entry is on: front exactly when its stored role is `front`. An entry that stores no role is a background agent, and so is anything
    that is no entry; a stray `front` flag is not read (parse still accepts one that agrees with the role). For an entry of the record (project_registry.entries()); a page-derived or pending dict, whose `role` is cut
    from a name, is not one."""
    return isinstance(a, dict) and a.get("role") == FRONT


def surface_problem(name: str, a: dict) -> str:
    """Why the agent entry `a` named `name` cannot hold the surface it holds, in words ("" when it can): a value that is not a surface, or a non-sala agent that is a background agent, the keeper, or a -main agent."""
    got = a.get("surface")
    if got is None:
        return ""
    if got not in SURFACES:
        return f"agent {name}: surface {got!r} is not known; {SURFACE_REFUSAL}"
    if got == DEFAULT_SURFACE:
        return ""
    why = ("is a background agent: a {s} agent is a front agent" if not agent_is_front(a) else
           "is the project's keeper: the keeper is a sala session, never a {s} agent" if a.get(_kp.KEY) is True else
           "is named -main: the -main agent is a sala session, never a {s} agent" if name.endswith("-main") else "")
    return f"agent {name} {why.format(s=got)}" if why else ""


def is_id(x: Any) -> bool:
    return bool(ID_RE.match(str(x or "").strip()))


def record_path() -> Path:
    return _pm.drawn("project_record_path", lambda: _cfg.path("paths", "store") / "project-record.json")      # asked at every lookup of a draw


# ---------------------------------------------------------------------------- reading
def parse(doc: Any) -> dict:
    """The entries of a parsed record file ({id: entry}); {} when it has no such section. Raises ValueError, naming the first problem, when the section
    or one entry is not valid: a reader then falls back to the pages, and nothing is written over it."""
    if not isinstance(doc, dict):
        raise ValueError("the record is not an object")
    if doc.get(VERSION, SCHEMA) != SCHEMA:
        raise ValueError(f"{VERSION} {doc.get(VERSION)!r}, this code reads {SCHEMA}")
    sec = doc.get(SECTION, {})
    if not isinstance(sec, dict):
        raise ValueError(f"{SECTION} is not an object")
    for i, e in sec.items():
        bad = lambda why, i=i: ValueError(f"{SECTION} entry {i!r}: {why}")
        if not is_id(i) or not isinstance(e, dict):
            raise bad("not an id with an object")
        for f in _STR_FIELDS:
            if f in e and not isinstance(e[f], str):
                raise bad(f"{f} is not a string")
        if e.get("language", "") not in ("", *LANGUAGES):
            raise bad(f"language {e.get('language')!r} (one of {', '.join(LANGUAGES)})")
        if e.get("status", "active") not in STATUSES:
            raise bad(f"status {e.get('status')!r}")
        if "agents" in e:
            ag = e["agents"]
            if not isinstance(ag, dict) or not all(isinstance(n, str) and n and isinstance(a, dict) and ("front" not in a or isinstance(a["front"], bool))
                                                   and isinstance(a.get("mandate_line", ""), str) for n, a in ag.items()):
                raise bad("agents")                      # an entry stores a role or none (a background agent); a leftover `front` flag is still accepted, so one stray key never hides the board's record, and it must be a bool
            for n, a in ag.items():
                if "role" in a and a["role"] not in AGENT_ROLES:
                    raise bad(f"agent {n} role {a['role']!r} (one of {', '.join(AGENT_ROLES)})")
                if "front" in a and "role" in a and a["front"] != (a["role"] == FRONT):
                    raise bad(f"agent {n} front {a['front']!r} conflicts with its role {a['role']!r}: a front agent holds the role {FRONT}, a background agent {' or '.join(AGENT_ROLES[1:])}")
                why = surface_problem(n, a)
                if why:
                    raise bad(why)
        for f in ("former_keys", "former_names", "former_agents"):
            if f in e and not (isinstance(e[f], list) and all(isinstance(x, str) and x for x in e[f])):
                raise bad(f"{f} is not a list of strings")
        if _kp.PAGES in e and not (isinstance(e[_kp.PAGES], dict) and all(isinstance(k, str) and k and isinstance(v, str) for k, v in e[_kp.PAGES].items())):
            raise bad(f"{_kp.PAGES} is not a map of page keys to agent names")
        for f in ("made", "retired"):
            if f in e:
                m = e[f]
                if not (isinstance(m, dict) and isinstance(m.get("at"), str) and isinstance(m.get("by"), str) and m.get("how") in HOWS):
                    raise bad(f"{f} needs at, by and how ({'|'.join(HOWS)})")
        if "retired" in e and e.get("status") != "archived":
            raise bad("retired is set on a project that is not archived")
    return sec


_CACHE: dict = {"sig": None, "entries": {}}
_WARNED: set = set()


def _sig(p: Path) -> Any:
    try:
        st = os.stat(p)
        return (str(p), st.st_mtime_ns, st.st_size, st.st_ino)
    except OSError:
        return (str(p), None)


def record_error() -> str:
    """"" when the record file is missing or reads (entries() would answer from it), else why it cannot be read. entries() hides this on purpose (the readers fall back to the
    pages); a caller that must not take the pages' lines for the record's, such as `projects fields` for a script, asks here first."""
    try:
        parse(json.loads(record_path().read_text(encoding="utf-8")))
    except FileNotFoundError:
        return ""
    except (OSError, ValueError) as e:
        return f"{record_path()} cannot be read ({e})"
    return ""


def entries() -> dict:
    """Every entry by id ({} when the file has none, is missing, or cannot be read: the readers fall back to the pages). Parsed again only when the file changed.
    The dict is shared: a caller never changes it (resolve and apply hand out copies)."""
    p = record_path(); sig = _sig(p)
    if _CACHE["sig"] == sig:
        return _CACHE["entries"]
    if sig[1] is None:
        try:
            os.stat(p)
        except FileNotFoundError:
            _CACHE.update(sig=sig, entries={})
            return {}
        except OSError:
            pass
    return _load(p, sig)


def _load(p: Path, sig: Any) -> dict:
    ents: dict = {}
    try:
        ents = parse(json.loads(p.read_text(encoding="utf-8")))
    except FileNotFoundError:
        pass
    except (OSError, ValueError) as e:
        if sig not in _WARNED:
            _WARNED.add(sig)
            print(f"project record: the project entries are not read, the pages answer ({e})", file=sys.stderr, flush=True)
    _CACHE.update(sig=sig, entries=ents)
    return ents


def page_key(e: dict | None) -> str:
    """An entry's page pointer as a key of this instance's page store ("" when absent, or when it is a link to another knowledge base)."""
    v = str((e or {}).get("page") or "").strip().strip("/")
    if v.endswith(".md"):
        v = v[:-3]
    return "" if (not v or "://" in v or re.search(r"\s", v)) else v


def _norm_key(x: Any) -> str:
    x = str(x or "").strip().strip("/")
    return x[:-3] if x.endswith(".md") else x


def view(pid: str, e: dict, via: str = "") -> dict:
    """The read model of one project: what every reader asks of it, so none reads the entry's fields itself. `has_page` is whether the record says the project
    has a page at all (a pointer that is a link elsewhere counts); `page_key` is that pointer as a key of this instance's page store, "" when it is not one."""
    return {"id": pid, "name": e.get("name", ""), "agent_prefix": e.get("agent_prefix", ""), "title": e.get("title", ""), "type": e.get("type") or "project", "scope": e.get("scope", ""),
            "status": e.get("status") or "active", "archived": (e.get("status") or "active") == "archived", "hub": e.get("hub", ""), "language": e.get("language", ""),
            "page": e.get("page", ""), "page_key": page_key(e), "has_page": bool(e.get("page")),
            "agents": copy.deepcopy(e.get("agents") or {}), "former_keys": list(e.get("former_keys") or []), "former_names": list(e.get("former_names") or []),
            "made": copy.deepcopy(e.get("made")), "retired": copy.deepcopy(e.get("retired")), "via": via}


def by_page(ents: dict | None = None) -> dict:
    """page key → id for the entries whose pointer is a key."""
    out: dict = {}
    for pid, e in sorted((entries() if ents is None else ents).items()):
        k = page_key(e)
        if k:
            out.setdefault(k, pid)
    return out


def by_former_key(ents: dict | None = None) -> dict:
    """a former page key → id (the first project listing it; a key that is a current page is that page's)."""
    out: dict = {}
    for pid, e in sorted((entries() if ents is None else ents).items()):
        for k in e.get("former_keys") or []:
            out.setdefault(_norm_key(k), pid)
    return out


_POINTERS: tuple = (None, {}, {})      # (the shared entries dict, its by_page, its by_former_key)


def pointers(ents: dict) -> tuple[dict, dict]:
    """(by_page(ents), by_former_key(ents)), for a caller that only looks keys up. Both sort every entry, and a draw asks for them for every row, so the pair for the shared dict of
    entries() is kept until the record file is parsed again; any other dict is worked out each time. Shared: never changed by a caller."""
    global _POINTERS
    kept = _POINTERS
    if ents is kept[0]:
        return kept[1], kept[2]
    cur, old = by_page(ents), by_former_key(ents)
    if ents is _CACHE["entries"]:
        _POINTERS = (ents, cur, old)
    return cur, old


def top_page(key: str, pages: dict, hub_of: Callable[[str], str] | None = None) -> str:
    """The page that owns the sub-page `key`: the nearest ancestor key that `pages` (a mapping with that key) holds, or the page a `hub:` line names (`hub_of(key)`). "" for a key that is no sub-page."""
    h = hub_of(key) if hub_of else ""
    if h:
        return h
    parts = key.split("/")
    for n in range(len(parts) - 1, 1, -1):
        up = "/".join(parts[:n])
        if up in pages:
            return up
    return ""


def resolve(x: Any, hub_of: Callable[[str], str] | None = None) -> dict | None:
    """The one lookup: an id, a page key, a bare slug (matched through [registries.projects] match, as projects.ref does), a former page key or a former
    name → the project's view (`via` says which), or None. A project with no page resolves by its id and its names only. A sub-page (a key under a project's page, or a page that
    `hub_of(key)` sends to one) is never a project: it resolves to the top-level project that owns it (`via` "sub_page"). Reads the entries; never the pages."""
    x = str(x or "").strip()
    ents = entries()
    if not x or not ents:
        return None
    if is_id(x):
        return view(x, ents[x], "id") if x in ents else None
    k = _norm_key(x)
    pats = (_cfg.CFG.get("registries", {}).get("projects", {}) or {}).get("match") or ["{value}"]
    cands = list(dict.fromkeys([k] + [p.format(value=k) for p in pats]))
    cur, old = pointers(ents)
    for c in cands:
        if c in cur:
            return view(cur[c], ents[cur[c]], "page")
    for c in cands:
        if c in old:
            return view(old[c], ents[old[c]], "former_key")
    for pid, e in sorted(ents.items()):
        if k and k in (e.get("former_names") or []):
            return view(pid, e, "former_name")
    for c in cands:
        up = top_page(c, {**cur, **old}, hub_of)
        if up:
            return view((cur.get(up) or old[up]), ents[cur.get(up) or old[up]], "sub_page")
    return None


_LANG_CACHE: dict = {"sig": None, "by_key": {}}


def language_of(x: Any) -> str:
    """The language the items of a project are written in: "ko" or "en", "" when none is set. `x` is a page key (the page an item is filed on) or a project id. The entry of the page itself answers
    first, then the entry of each page above it, the nearest first, so a project's own mark covers its sub-pages unless one of them sets its own. Read from the entries only (never the pages), and kept
    under the record file's stamp."""
    x = _norm_key(x)
    if not x:
        return ""
    ents = entries()
    if not ents:
        return ""
    sig = _CACHE["sig"]
    if _LANG_CACHE["sig"] != sig:
        _LANG_CACHE.update(sig=sig, by_key={})
    hit = _LANG_CACHE["by_key"].get(x)
    if hit is not None:
        return hit
    cur = pointers(ents)[0]
    if is_id(x):
        chain = [ents[x]] if x in ents else []
    else:
        parts = x.split("/")
        chain = [ents[cur[k]] for k in ("/".join(parts[:n]) for n in range(len(parts), 1, -1)) if k in cur]
    out = next((str(e["language"]) for e in chain if e.get("language")), "")
    _LANG_CACHE["by_key"][x] = out
    return out


def page_key_of(pid: str) -> str:
    """The page key of the project with this id, "" when there is no such project or it has none."""
    e = entries().get(str(pid or "").strip())
    return page_key(e) if e else ""


def pageless(x: Any) -> dict | None:
    """The view of the project `x` names when the record says it has no page (no pointer at all); None for any other case, a pointer that does not resolve included."""
    v = resolve(x)
    return v if v and not v["has_page"] else None


# ---------------------------------------------------------------------------- the overlay
def _retired_words() -> set:
    from stackshot.projects import projects as _p
    return _p.retired_statuses()


def _status_word(cur_word: str, status: str, retired: set) -> str:
    """The registry `status:` word for an entry's status: the page's own word when it already means the same (closed, done and archived all mean archived), else
    the canonical one."""
    cur = str(cur_word or "").strip()
    if status == "archived":
        return cur if cur.lower() in retired else ("archived" if "archived" in retired or not retired else sorted(retired)[0])
    return cur if cur.lower() not in retired else "active"


def _board_names() -> "frozenset[str]":
    """The names the board's `front` and `back` fields store (core/board_fields.py): agents of the board, listed on a project or not."""
    return frozenset(n for n in _bf.pair() if n)


def _overlay(cur: dict, e: dict, retired: set, board: "frozenset[str] | None" = None) -> dict:
    new = dict(cur)
    for f in ("title", "type", "scope"):
        if e.get(f):
            new[f] = e[f]
    if e.get("name"):
        new["name_line"] = e["name"]                             # the record's name for the project rules over the page's `display-name:`
    if e.get("agent_prefix"):
        new["agent_prefix"] = e["agent_prefix"]                  # the name its agents start with, when the record says it (else it is derived from the name line and the agents' names, projects._name_prefixes)
    mark, problems = _kp.record_mark(e.get("agents")) if "agents" in e else ("", [])
    listed = e["agents"] if "agents" in e else (cur.get("agents") or {})
    page_mark = _kp.row_mark(cur)
    board = _board_names() if board is None else board      # the board's own front and back are members wherever a page lists them (core/roster.py, the board-membership rule): their page mark stands though the record's list omits them
    if page_mark and page_mark not in listed and page_mark not in board:   # the record removed the agent the page marks: the visible `keeper:` line is not read, and the row says why
        problems = [*problems, f"`keeper: {page_mark}` on the page names an agent the project record does not list; the record's agents rule, so the line is ignored"]
    elif page_mark and _kp.off_sala(listed.get(page_mark)):      # a Slack agent is never the keeper: the line is read as a name the record does not list is
        problems = [*problems, f"`keeper: {page_mark}` on the page names a {surface_of(listed[page_mark])} agent, and the keeper is a sala session; the line is ignored"]
        page_mark = ""
    mark = mark or (page_mark if page_mark in listed or page_mark in board else "")    # the record's flag first, else the mark the page's own `keeper:` line gave
    if mark:                                                     # the marked agent is the row's keeper; the name line stays beside it
        new["session"] = mark; new["role"] = _kp.MARK
    elif cur.get("role") == _kp.MARK:                            # a page mark whose agent the record no longer lists: the page keeps no one by it
        new.pop("session", None); new.pop("role", None)
    if problems:
        new["keeper_problems"] = [*(cur.get("keeper_problems") or []), *problems]
    if "status" in e:
        new["status"] = _status_word(cur.get("status", ""), e["status"], retired)
    if "hub" in e:
        if e["hub"]:
            new["hub"] = e["hub"]
        else:
            new.pop("hub", None)
    if "agents" in e:
        ag = {n: str(a.get("mandate_line", "")) for n, a in e["agents"].items()}
        back = {n: ag[n] for n, a in e["agents"].items() if not agent_is_front(a)}
        off = {n: surface_of(a) for n, a in e["agents"].items() if off_sala(a)}      # only an agent that is not a sala session is named: a record with none lays the row it always laid
        roles = {n: str(a["role"]) for n, a in e["agents"].items() if a.get("role") and a["role"] != FRONT}  # the stored `lead` or `builder` of an agent, kept for the published record (a renamed agent keeps it); `front` only says the agent is a front one (`front: true`), the role stays the name's; a record that stores none lays the row it always laid
        one = {n: True for n, a in e["agents"].items() if a.get("scoped") is True}      # the record's mark of an agent scoped to its own item(s) (anchors.scoped_agents)
        for k, v in (("agents", ag), ("back_agents", back), ("surface_agents", off), ("role_agents", roles), ("scoped_agents", one)):
            if v:
                new[k] = v
            else:
                new.pop(k, None)
    return new


def _differs(a: dict, b: dict) -> bool:
    return a != b or any(list(a.get(k) or {}) != list(b.get(k) or {}) for k in ("agents", "back_agents"))


def _top(key: str) -> str:
    return "/".join(key.split("/")[:2])


def _inherit_marks(out: dict, tops: set) -> None:
    """The sub-pages under the pages of `tops` that take a mark from above (an unnamed one: role "inherited", or no role and no session at all) take it as their `session` with the role "inherited",
    and one that no longer has a mark above it keeps no one by it. Rows are copied before they change."""
    for k in sorted(out, key=lambda x: x.count("/")):
        row = out[k]
        if _top(k) not in tops or not isinstance(row, dict):
            continue
        unnamed = row.get("role") == "inherited" or (not row.get("role") and not row.get("session"))
        if not unnamed:
            continue
        up = _kp.above(k, out); m = ""
        while up and not m:
            r = out[up]
            m = str(r.get("session") or "") if r.get("role") == _kp.MARK else ""
            up = _kp.above(up, out) if r.get("role") == "inherited" and not m else ""
        if m and (row.get("session") != m or row.get("role") != "inherited"):
            row = out[k] = dict(row); row["session"] = m; row["role"] = "inherited"
        elif not m and row.get("role") == "inherited":
            row = out[k] = dict(row); row.pop("session", None); row.pop("role", None)


def _listed_agents(rows: dict, ents: dict, sala_only: bool = False) -> set:
    """Every agent name some project lists: on the agents map of a row of `rows` (the entries are laid over it) or of an entry of `ents`. `sala_only` leaves out the names a project lists only
    as agents that are not sala sessions (a Slack agent: a row's `surface_agents`, an entry's `surface`): none of them keeps a page."""
    out: set = set()
    for src in (*rows.values(), *ents.values()):
        if isinstance(src, dict) and isinstance(src.get("agents"), dict):
            off = src.get("surface_agents") or {}
            out.update(str(n) for n, a in src["agents"].items() if not (sala_only and (n in off or _kp.off_sala(a))))
    return out


def _lay_page_keepers(base: dict, ents: dict) -> dict:
    """The registry `base` with the sub-page marks of the entries laid over it (`page_keepers`, keeper.py). A sub-page whose name is an agent some project lists keeps the role it had and gets
    `session` = that agent, role "agent" and `page_mark: true`, and `keeper.fields` says "mark". The sub-pages under it do
    not inherit from it (a page an agent keeps never passed its keeper down). An empty name marks nothing: the page follows the keeper above it, as a page with no entry does. A mark that cannot be read (a key that is no page under the project, a page with a `keeper:` line of its own, a name no
    project lists) is ignored and said on the project's row (`keeper_problems`): the page's own lines answer, as before. Rows are copied before they change; `base` itself is never changed."""
    jobs = [(e, page_key(e)) for _pid, e in sorted(ents.items()) if isinstance(e.get(_kp.PAGES), dict) and e[_kp.PAGES] and page_key(e) in base]
    if not jobs:
        return base
    out = dict(base); said: dict = {}; marked: list = []; known: set | None = None; claimed: dict = {}
    tops = sorted({page_key(x) for x in ents.values() if page_key(x)})
    for e, top in jobs:
        for raw_key, who in sorted(e[_kp.PAGES].items()):
            k = _norm_key(raw_key); row = out.get(k); why = ""
            near = max((t for t in tops if k.startswith(t + "/")), key=len, default="")
            if not k.startswith(top + "/") or not isinstance(row, dict):
                why = "is no page under the project"
            elif near != top:
                why = f"is held on the entry of {top}, but the nearest project above it is {near} (a page's mark lives on that entry)"
            elif k in claimed:
                why = f"is marked twice (the entry of {claimed[k]} holds a mark for it too, and that one rules)"
            elif row.get("role") == _kp.MARK:
                why = "has a `keeper:` line of its own, which rules"
            elif who:
                known = _listed_agents(out, ents, True) | _board_names() if known is None else known
                if who not in known:
                    why = f"{who} is not an agent any project lists" if who not in _listed_agents(out, ents) else f"{who} is not a sala session (the project lists it as a Slack agent, which never keeps a page)"
            else:
                continue                                   # an empty name marks nothing: the page follows the page above it already
            if why:
                said.setdefault(top, []).append(f"page keeper of {k}: {why}; ignored, the page's own lines answer")
                continue
            new = out[k] = dict(row); claimed[k] = top
            new["session"] = who; new["role"] = "agent"; new[_kp.PAGE_MARK] = True
            marked.append(k)
    for top, lines in said.items():
        out[top] = dict(out[top]); out[top]["keeper_problems"] = [*(out[top].get("keeper_problems") or []), *lines]
    for k in marked:
        if "keeper_source" in out[k]:
            out[k].update(_kp.fields(k, out))
    if marked:                                            # a page that was split off a page whose mark moved follows it, and so does a page under that one: read its keeper again (asked of `base` too: a page just marked may have been the split page its children read through)
        for k, r in list(out.items()):
            if isinstance(r, dict) and "keeper_source" in r and k not in marked and (_kp.reads_split(k, out) or _kp.reads_split(k, base)):
                out[k] = dict(r)
                out[k].update(_kp.fields(k, out))
    return out


def page_marks_naming(ents: dict, name: str) -> list:
    """[(entry id, page key)] of every sub-page mark in `ents` that names the agent `name` (case-folded), sorted."""
    n = str(name or "").casefold()
    return sorted((pid, k) for pid, e in ents.items() if isinstance(e.get(_kp.PAGES), dict) for k, v in e[_kp.PAGES].items() if n and str(v).casefold() == n)


def rename_page_marks(ents: dict, old: str, new: str) -> list:
    """Rewrite every sub-page mark of `ents` that names the agent `old` so that it names `new`, in place; → the page keys. The caller decides that `old` is gone (see agent_gone)."""
    done = []
    for pid, k in page_marks_naming(ents, old):
        ents[pid][_kp.PAGES][k] = new; done.append(k)
    return done


def clear_page_marks(ents: dict, name: str) -> list:
    """Remove every sub-page mark of `ents` that names the agent `name`, in place; → the page keys (those pages follow the keeper above them again)."""
    done = []
    for pid, k in page_marks_naming(ents, name):
        del ents[pid][_kp.PAGES][k]; done.append(k)
        if not ents[pid][_kp.PAGES]:
            del ents[pid][_kp.PAGES]
    return done


def rekey_page_marks(e: dict, old: str, new: str) -> list:
    """The project's page moved from `old` to `new`: the marks of the entry `e` for the pages under `old` now name the same pages under `new`, in place; → the new keys."""
    m = e.get(_kp.PAGES)
    if not isinstance(m, dict):
        return []
    done = []
    for k in sorted(m):
        nk = _norm_key(k)
        if nk.startswith(old + "/"):
            m[new + nk[len(old):]] = m.pop(k); done.append(new + nk[len(old):])
    return done


def agent_gone(raw: dict, ents: dict, name: str) -> bool:
    """Whether no project lists the agent `name` any more, read from the pages `raw` with the entries `ents` laid over them (the page lines of a project with an entry are the entry's). The board's front and back agents are never gone this way."""
    n = str(name or "").casefold()
    return n not in {x.casefold() for x in {*_listed_agents(apply(raw, ents), ents), *_board_names()}}


def _lay_entries(reg: dict, ents: dict) -> dict:
    retired = _retired_words()
    board = _board_names()      # one read of the board's fields for every entry
    out: dict | None = None; changed = []; tops = set()
    for pid, e in sorted(ents.items()):
        k = page_key(e); cur = reg.get(k) if k else None
        if not isinstance(cur, dict):
            continue
        new = _overlay(cur, e, retired, board)
        if not _differs(new, cur):
            continue
        if out is None:
            out = dict(reg)
        out[k] = new; changed.append(k)
        if (_kp.MARK in (cur.get("role"), new.get("role"))
                or cur.get("status") != new.get("status") or cur.get("hub") != new.get("hub")      # a retired or re-hubbed project: the pages under it read their keeper again
                or list((cur.get("agents") or {}).items()) != list((new.get("agents") or {}).items())
                or list((cur.get("back_agents") or {}).items()) != list((new.get("back_agents") or {}).items())
                or (cur.get("surface_agents") or {}) != (new.get("surface_agents") or {})):
            tops.add(_top(k))
    if out is None:
        return _lay_page_keepers(reg, ents)
    from stackshot.projects import projects as _p
    _inherit_marks(out, tops)
    for k in changed:
        if "agent_records" in out[k]:                  # the records name each agent's role from the project's name: after every entry is laid
            out[k]["agent_records"] = _p.agent_records(k, out[k], out)
    laid = set(changed)      # asked once a page below: the list would be walked for each
    hubbed = [x for x in out if _top(x) not in tops and x not in laid and isinstance(out.get(_top(x)), dict)       # a page that names no agents and falls to its hub's: its derived keeper follows the hub's agents
              and _top(str(out[_top(x)].get("hub") or "")) in tops]
    splits = [x for x, r in out.items() if isinstance(r, dict) and x not in laid and _top(x) not in tops and (_kp.reads_split(x, out) or _kp.reads_split(x, reg))]      # a page that was split off another follows its keeper, which may sit in a project that changed, and so does a page under that one; asked of the rows before the change too, because a change can end the split page's reading (a mark laid on it, a hand-back) while the pages under it still hold the old keeper
    from stackshot.anchors import anchors as _anc      # it imports this module
    with _anc.scoped_held(out):
        for k in [*changed, *(x for x in out if _top(x) in tops and x not in laid), *hubbed, *splits]:
            if "keeper_source" in out[k]:              # a registry file written before the keeper fields has none to refresh: the published record reads them itself
                if out[k] is reg.get(k):
                    out[k] = dict(out[k])
                out[k].update(_kp.fields(k, out))
    return _lay_page_keepers(out, ents)


def apply(reg: dict, ents: dict | None = None) -> dict:
    """The page registry with the project entries laid over it: for each entry whose page pointer is a key of `reg`, the entry's fields replace the page's (see
    the module text), a field the entry does not hold stays the page's. `reg` itself is never changed; with no entries (or none that differs) it is returned as it is.
    A project with no page has no row in a registry keyed by page: it is reached by resolve(). The keeper follows the entry: a flagged agent is the row's keeper and the
    sub-pages under it inherit it; `keeper_agent` and `keeper_source` are read again for the pages an entry changes (and, when it changes a project's agents or marks one,
    for the whole project). `ents` = the entries to lay (default: the record's own, `entries()`, with the sub-page marks the registry's table holds): a verb's dry run lays the entries a change would write, to read what it would do. Never raises."""
    try:
        if ents is None:
            from stackshot.registry import agents as _agents
            ents = _agents.lay_pages(entries(), _agents.marked())
        ents = _bf.laid(ents)      # the board's front_agent stands for the front's line where the project's map omits it
        if not ents or not isinstance(reg, dict) or not reg:
            return reg
        return _lay_entries(reg, ents)
    except Exception as e:  # noqa: BLE001
        print(f"project record: the entries are not laid over the registry ({type(e).__name__}: {e})", file=sys.stderr, flush=True)
        return reg


# ---------------------------------------------------------------------------- writing
def update(fn) -> dict:
    """Change the entries under the record's lock: `fn(entries)` mutates a copy, which is validated and written (atomically, with the rest of the file as it is).
    → the entries now. Raises ValueError when the file or the section is damaged, or `fn` leaves an invalid entry: nothing is written then."""
    from stackshot.projects import projects as _p
    with _p.locked():
        d = _p._read()
        cur = parse({SECTION: d["extra"].get(SECTION, {}), VERSION: d["extra"].get(VERSION, SCHEMA)})
        new = copy.deepcopy(cur)
        fn(new)
        parse({SECTION: new})
        if json.dumps(new) == json.dumps(cur):       # not sorted: the agents' order is part of an entry
            return new
        if new:
            d["extra"][SECTION] = new; d["extra"][VERSION] = SCHEMA
        else:
            d["extra"].pop(SECTION, None); d["extra"].pop(VERSION, None)
        _p._write(d)
    return new


def moved(section: Any, old_key: str, new_key: str, oid: str, nid: str | None = None) -> None:
    """A page moved (projects.rename): in the raw section `section`, the project `oid` now points at `new_key` and lists `old_key` among its former keys; when the new key was
    held by another project `nid` (the swap), that one takes `old_key`. An entry whose pointer is not the key it was moving from is left alone. No-op for anything that is not
    a section of entries."""
    if not isinstance(section, dict):
        return
    for pid, was, now in ((oid, old_key, new_key), (nid, new_key, old_key)):
        e = section.get(pid) if pid else None
        if not isinstance(e, dict) or page_key(e) != was:
            continue
        e["page"] = now
        fk = [k for k in (e.get("former_keys") or []) if _norm_key(k) != now]
        if was not in fk:
            fk.append(was)
        e["former_keys"] = fk


# ---------------------------------------------------------------------------- the registry as the server reads it, and the files it publishes
# A registry file of the store ([registries]), read by the project areas and the client API; `projects` has the project record's entries laid over the pages' lines.
def _registry(name: str) -> dict[str, Any]:
    from stackshot.projects import projects as _prj      # projects.py imports this module
    r = _cfg.CFG["registries"][name]
    try:
        with open(_store.STORE / f"{name}.json", encoding="utf-8") as f:
            data = json.load(f)
        data = data[r["key"]] if r.get("key") else data
        return _prj.with_record(data) if name == "projects" else data      # the project record's entries first, the page lines for the rest
    except Exception:
        return {}


# every session's role, as a file the server keeps (<state>/roles.json) and the client API serves (`roles`), so a box's
# hooks can tell a front agent without parsing the registry. Written at start, after each registry rebuild (publish, the
# create gate's rebuild) and from the runner's fleet pass (every 60 s), when the roles changed or the file is ROLES_EVERY old: a
# reader treats a file over an hour old as stale, so a live server keeps it fresh even when nothing changes.
ROLES = _cfg.state("roles.json")
ROLES_OWN = _cfg.state("roles-own.json")       # this board's own entries, none merged in: what the other boards read (core/boards.py ROLES_FILE), so a name a board dropped is not carried round by the merge
ROLES_EVERY = 30 * 60
_ROLES_LOCK = threading.Lock()


def _roles_sync(now: float | None = None, rows_of: Any = None) -> bool:
    """Rewrite roles.json ({"generated": <UTC ISO Z>, "sessions": anchors.file_roles()}) atomically when the roles changed or
    the file is ROLES_EVERY old. Front, back and the project come from the rosters: this board's own, and for an agent of another
    board that board's roster.json (core/boards.py other_rosters; anchors._session_roles_body says which agents stay when one cannot
    be read). When this board's roster cannot be built nothing is written, with one line to stderr: the file ages and its readers
    see it as stale. The server's own gates keep session_roles. Each entry also says whether sala lists the name as a session (`"live"`, one
    `sala sessions --json` read per build: anchors.sala_live; the field is left out when sala cannot be read), and the session's conversation id (`"id"`, anchors.ids_of from the same rows; left out likewise), and a change in who is listed rewrites the file. An empty registry (none yet, or unreadable) writes nothing: a stale file is the reader's cue,
    an empty one would say nobody is front. → True when written."""
    from stackshot.anchors import anchors as _anc        # anchors.py imports this module
    from stackshot.fleet import renamed_agents as _renamed      # renamed_agents.py imports projects.py
    now = time.time() if now is None else now
    reg = _anc.registry()
    if not reg:
        return False
    rows = rows_of() if rows_of else _anc.sala_rows()      # sala is read once per build (`rows_of`: the start's read, begun earlier: anchors.sala_rows_later); `live` on every entry, or on none when sala cannot be read
    renames = _renamed.renames_of(rows)                    # old name → new name of the sessions sala renamed: an alias reads live, but names nobody
    try:
        _renamed.sweep(renames, reg, now)                  # a pending agent under an old name is no agent: dropped (the new name is registered) or renamed (it is not), before the roles read it
    except ValueError:                                     # a damaged id file: nothing is dropped, and the roles are built from the record as it stands
        pass
    except Exception as e:  # noqa: BLE001 — a record write that failed (a full disk, a lock file): the next tick sweeps again; the roles are rebuilt now all the same
        print(f"renamed agents: the sweep failed ({e!r}); roles.json is built from the record as it stands", file=sys.stderr, flush=True)
    live = None if rows is None else set().union(*_anc.sessions_of(rows))
    try:
        roster = roster_build(others={}, renames=renames)      # this board's own agents only: another board's come from its own roster.json
    except Exception as e:  # noqa: BLE001
        print(f"roles.json: not rewritten, the roster cannot be built ({type(e).__name__})", file=sys.stderr, flush=True)
        return False
    sessions = _anc.file_roles(reg, live, renames, roster, _anc.ids_of(rows), _boards.other_rosters(now))      # each entry also carries the session's conversation id (`"id"`), from the same rows
    ids = _anc.role_ids(sessions)          # step B: beside each name its permanent id where the registry resolves it (an extra top-level key; the keys of `sessions` stay names)
    try:
        theirs, their_ids = _boards.other_roles(now)      # an agent that sits only on another board keeps its entry (one board each): the other boards' files are read, this board's own entry wins a name both hold
    except Exception as e:  # noqa: BLE001 — another board's file must never stop this board's roles
        print(f"roles.json: the other boards' roles were not read ({e!r})", file=sys.stderr, flush=True)
        theirs, their_ids = {}, {}
    own_sessions, own_ids = sessions, ids
    ids = {**{n: i for n, i in their_ids.items() if n not in sessions}, **ids}        # a name this board holds keeps its entry and its id (or none) as it has them
    sessions = {**theirs, **sessions}
    with _ROLES_LOCK:
        try:
            old = json.loads(ROLES.read_text(encoding="utf-8"))
            age = now - dt.datetime.fromisoformat(str(old["generated"]).replace("Z", "+00:00")).timestamp()
        except Exception:
            old, age = {}, float("inf")
        if old.get("sessions") == sessions and (old.get("ids") or {}) == ids and 0 <= age < ROLES_EVERY and ROLES_OWN.exists():
            return False
        gen = dt.datetime.fromtimestamp(now, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        ROLES.parent.mkdir(parents=True, exist_ok=True)
        tmp = ROLES.with_name(".roles.json.tmp")
        tmp.write_text(json.dumps({"generated": gen, "sessions": sessions, **({"ids": ids} if ids else {})}, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
        os.replace(tmp, ROLES)
        tmp = ROLES_OWN.with_name(".roles-own.json.tmp")      # written with the merged file, so its age is the merged file's: a board whose server stopped leaves a file the others stop reading
        tmp.write_text(json.dumps({"generated": gen, "sessions": own_sessions, **({"ids": own_ids} if own_ids else {})}, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
        os.replace(tmp, ROLES_OWN)
    return True


def _roles_sync_safe(now: float | None = None, rows_of: Any = None) -> None:
    if _ro.is_read_only():                  # roles.json and projects.json are files the standby does not write
        return
    try:
        _roles_sync(now, rows_of)
    except Exception as e:
        print(f"roles.json: {e}", file=sys.stderr, flush=True)
    _projects_sync_safe(now)                # phase A: projects.json beside it, on the same calls (start, publish, the create gate's rebuild, the 20-s pass)
    _roster_sync_safe(now)                  # S1 of the board roster: roster.json beside them, on the same calls; read by `get roster` and projects/roster_read, the stage-by-stage readers come later


# phase A: the project record's published file, <state>/projects.json ({schema, generated, projects: {<id>: {id, key, keeper,
# agents}}, by_key}), kept as roles.json is: rewritten when a record changed and at least every projects.EVERY (3 min) seconds, so a
# reader treats a file over 10 minutes old as stale. Ids are minted in <store>/project-record.json (projects.py), once and for good.
# <state>/projects-own.json is written beside it: this board's own entries only, none merged in, which the other boards read for their projects.json.
PROJECTS = _cfg.state("projects.json")


def _projects_sync(now: float | None = None, force: bool = False) -> bool:
    from stackshot.projects import projects as _prj      # projects.py imports this module
    return _prj.sync(now=now, force=force, path=PROJECTS)


def _projects_sync_safe(now: float | None = None, force: bool = False) -> None:
    try:
        _projects_sync(now, force)
    except Exception as e:
        print(f"projects.json: {e}", file=sys.stderr, flush=True)


# S1 of the board-roster migration: <state>/roster.json, the roster of core/roster.py built from the project record, the pages' own agent lines and the other boards' roles-own.json,
# kept as projects.json is (rewritten when it changed and at least every ROLES_EVERY seconds, on the same calls). The `get roster` verb (service/client_reads.py) and projects/roster_read.py read it, and the drift report; the readers of front, lead and builder move onto it stage by stage.
ROSTER = _cfg.state("roster.json")
_ROSTER_LOCK = threading.Lock()


def own_board_name() -> str:
    """The name this board goes by in the roster: its address (core/board_addresses.py, the name in its web address, which `boards.roster_name_of` also gives it when another board's roster lists it), else
    `[behind_frontdoor] board_name`, else its address prefix, else "main"."""
    v = _cfg.get("behind_frontdoor", "board_name")
    v = v.strip() if isinstance(v, str) else ""
    if v:
        return _boards.address_of(v) or v
    return _cfg.path_prefix().strip("/") or _boards.MAIN


def _own_renames() -> dict[str, str]:
    """{old name: new name} from the `renamed_to` fields of this board's own roles file; {} when it cannot be read."""
    try:
        sess = json.loads(ROLES_OWN.read_text(encoding="utf-8"))["sessions"]
        return {n: e["renamed_to"] for n, e in sess.items() if isinstance(e, dict) and isinstance(e.get("renamed_to"), str)}
    except Exception:  # noqa: BLE001
        return {}


def roster_build(ents: dict | None = None, pages: dict | None = None, others: dict | None = None, renames: dict | None = None, board: str | None = None, fields: dict | None = None, records: dict | None = None, table: bool = True) -> Any:
    """The roster (core/roster.py Roster) of this board from what is on disk, or from the arguments given (the record's entries, the page registry as the pages alone give it, the other boards' roles by board, the other boards' records by board).
    This board's own agents take board, project, role and keeper flag from the registry's table (registry/agents.py), the project-less ones too; `table` False builds from the record alone, as a given `ents` does its entries."""
    from stackshot.core import roster as _roster
    from stackshot.registry import agents as _agents
    rows, loose, away = _agents.laid() if table and board is None else ({}, [], [])     # a roster built for another board takes neither
    if ents is None:
        ents = entries()
        if rows:
            ents = _agents.overlay(ents, rows, _agents.unheld(ents, rows, loose, away), _agents.marked())
    from stackshot.projects import projects as _prj      # projects.py imports this module
    return _roster.build_roster(board or own_board_name(), ents, _prj.registry_raw() if pages is None else pages,
                                _boards.other_roles_by_board() if others is None else others, _own_renames() if renames is None else renames, retired=_retired_words() | {"archived"},
                                fields=_bf.fields() if fields is None else fields,
                                other_records=_boards.other_records_by_board() if records is None else records,
                                loose=loose)


def _roster_sync(now: float | None = None) -> bool:
    """Rewrite roster.json atomically when the roster changed or the file is ROLES_EVERY old. A record with no entry and no page writes nothing (a stale file is the reader's cue). → True when written."""
    from stackshot.projects import projects as _prj
    from stackshot.registry import agents as _agents
    now = time.time() if now is None else now
    ros = roster_build()
    _agents.check(_prj.record_path(), lambda f: parse(json.loads(f.read_text(encoding="utf-8"))))      # the registry's agents rows: held against the record and copied for the next build; not waited for
    if not ros.entries and not ros.projects:
        return False
    body = ros.to_json()
    with _ROSTER_LOCK:
        try:
            old = json.loads(ROSTER.read_text(encoding="utf-8"))
            age = now - dt.datetime.fromisoformat(str(old["generated"]).replace("Z", "+00:00")).timestamp()
        except Exception:
            old, age = {}, float("inf")
        if {k: v for k, v in old.items() if k != "generated"} == body and 0 <= age < ROLES_EVERY:
            return False
        gen = dt.datetime.fromtimestamp(now, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        ROSTER.parent.mkdir(parents=True, exist_ok=True)
        tmp = ROSTER.with_name(".roster.json.tmp")
        try:
            tmp.write_text(json.dumps({"generated": gen, **body}, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
            os.replace(tmp, ROSTER)
        except BaseException:
            tmp.unlink(missing_ok=True)      # a failed write leaves the old file whole and no temp file beside it
            raise
    return True


def _roster_sync_safe(now: float | None = None) -> None:
    if _ro.is_read_only():                  # roster.json is a file the standby does not write, as roles.json and projects.json are not
        return
    try:
        _roster_sync(now)
    except Exception as e:  # noqa: BLE001 — a roster that cannot be built never stops roles.json or projects.json
        print(f"roster.json: {e}", file=sys.stderr, flush=True)
