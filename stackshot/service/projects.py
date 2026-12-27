"""service/projects.py: the calls of the fleet tool's New session form that make and list projects and register their agents: `get projects` (`_projects_list`), `get agent-name` (`_agent_name`, the register's name checks as a read), `post project` (`_new_project`),
`post project-list` (`_project_list`), `post project-agent` (`_project_agent`, `_project_agent_locked`), `post project-agent-mandate` (`_project_agent_mandate`), and the reads and the writes of
`post project-agent-rename` and `post project-agent-retire`, with the key check that decides whether a caller is the form (`caller_pass.form_pass_ok`),
the one lock the writes share (`_PROJECT_LOCK`, with `_RENAMING`, the page keys a rename or retire has in flight) and the page store they write through (`_page_io`, `PAGE_IO`).

The rules are not here: the shape of each body, who may ask, the name rules and the words of every refusal and answer are in projects/project_verbs.py (the section "the New session form's checks"), which reads
nothing. This module reads the project record, the registry, the fleet's session names, the config and the clock, hands them to those rules, and writes: the record and the page's mirror through the verbs of
projects/project_verbs.py, the project files (projects.json) after each write. The wrappers of the rename and of the retire (`_project_agent_rename`, `_project_agent_retire`) are here too: each takes
`_PROJECT_LOCK` and `_RENAMING`, runs the checks, then the write outside the lock and ends in `_contact_after_agent` (service/contacts.py), which moves the items' contacts. `_PROJECT_LOCK` and
`_RENAMING` are mutated in place, never rebound. `PAGE_IO` is the one name a suite sets that `_page_io` reads: it is read and set on this module (`projects_svc.PAGE_IO = ...`), and the server's own reads of
the page store go through `_page_io`."""
from __future__ import annotations

import datetime as dt
import json
import logging
import os
import subprocess
import sys
import threading
from typing import Any

from stackshot.anchors import anchors as _anc
from stackshot import paths as _paths
from stackshot.core import boards as _boards
from stackshot.core import config as _cfg
from stackshot.core import interp as _interp
from stackshot.fleet import clients as _clients
from stackshot.projects import brains as _brains
from stackshot.projects import project_archive as _archive
from stackshot.projects import project_registry as _pr
from stackshot.projects import project_verbs as _verbs
from stackshot.projects import projects as _prj
from stackshot.projects.project_registry import _projects_sync_safe, _registry
from stackshot.router import page_debt as _page_debt
from stackshot.service import anchor_offers as _anchor_offers
from stackshot.service import caller_pass as _caller_pass
from stackshot.service import front_turn as _front_turn
from stackshot.service import member_scope as _scope
from stackshot.service import contacts as _contacts


log = logging.getLogger(__name__)
_front_turn.install_door()  # the page and board verbs refuse the front agent a background place while the board's `back` field is set
PASS_NOT_FORM = ("refused: a pass opens only the New session form's calls: `sender` must be the key's label, or start with it and a `-`; "
                 "a caller that is not the form has no use for a pass")


def _name_clash(name: str, key: str, pid: str, prefixes: list[str], reg: dict[str, Any], board: str = "") -> str:
    """A name belongs to one project (every path, the form's too): the 409 text, or "" when the name is free for the project `key` (id `pid`) (project_verbs.name_clash,
    given the record's entries, the pending agents and the id-to-key lookup). Shared by `post project-agent` and `post project-agent-rename`."""
    return _verbs.name_clash(name, key, pid, prefixes, reg, _pr.entries(), _prj._pending_all(), lambda pid2: _prj.id_to_key(pid2, reg), board)


def _recs_of(project: str, reg: dict[str, Any]) -> list[dict[str, Any]]:
    """The records a project reference names: the pages' (an id, a page key or a bare slug), else the one a project with no page is."""
    return _prj.refs(project, reg) or [r for r in [_verbs.pageless_rec(project)] if r]


def _project_agent(machine: str, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    """The whole of `post project-agent` under _PROJECT_LOCK, so that the check of who may register and the write of the pending agent are one
    step: two parallel first-agent calls cannot both pass (see _project_agent_locked). The record is written under the lock; the page's mirror lines are written after it
    (a slow page store stalls nobody), and a mirror that fails is told in the answer, the record being right already."""
    pages = _verbs.preread(str(body.get("project") or "").strip(), _page_io())          # the page of a project with no entry yet is read BEFORE the lock: no page-store call waits inside _PROJECT_LOCK
    with _PROJECT_LOCK:
        status, out = _project_agent_locked(machine, body, pages)
    pid = out.pop("_mirror", "") if isinstance(out, dict) else ""
    if pid:
        m = _verbs.mirror(pid, _page_io())
        out["mirror"] = m
        tail = _verbs.agent_mirror_tail(m)
        if tail:
            out["note"] = f"{out.get('note', '')}{tail}"
    return status, out


def _project_agent_locked(machine: str, body: dict[str, Any], pages: dict | None = None) -> tuple[int, dict[str, Any]]:
    """`client.py post project-agent <project> <name> --role R (--front|--back) [--surface S] --mandate "…"`: list an agent in a
    project's record. A background agent listed on a project with no builder is stored as its builder. `surface` is "sala" (the default) or "slack": a Slack agent is a front agent that answers his Slack app messages (role `slack` stands for it), never the keeper, a background agent or -main (400). Allowed to the project's keeper and to its front agents, as the record lists them (an agent a leftover pending
    entry holds, its page line still owed, does not count). `sender` must be the asking session's id, a transcript id (what
    $CLAUDE_CODE_SESSION_ID holds) or a cse_ id, never a bare name: a name anyone can type; an id has to resolve through the fleet's
    heartbeat to a name that is the keeper or a listed front agent (a cloud session whose own cse_ id is the keeper or the listed name
    matches as it is). The token proves the machine and the id is the session's own word: that is as far as the client API can tell
    who asks. The record is the authority: the agent is written to the project's agents map in <store>/project-record.json
    (project_verbs.agent_add; a project with no entry yet gets one from its page first, its pending agents folded in), and no page's `agents:` block is
    read or written. No line is left owing, so the reply carries `page_owed` false and an empty `page_yaml`,
    and a `mirror` {state, key, note}. A page edit to a listed agent is not read; the next mirror write restores the page. A name already listed with the same side
    and mandate changes nothing; with another it is a 409 (retire or rename it first).
    The agents map lives on a hub page, so a sub-page, or a page with a `hub:` line, is refused with the page to use.
    Two exceptions, for the fleet tool's New session form (which has no session), both by a label as sender, never a name anyone can type for a session:
    (1) the first agent of a project made or listed again on purpose (`post project`, `post project-list`): the project lists no agent, its
    keeper is no present session (the fleet's present-only lookup, not the retired names), the mark was made or renewed within the last hour
    and its `by` is the sender; (2) further agents while every agent of the project is one a leftover pending entry holds and all were
    registered by that same label. Once the page carries an agents map only the keeper and a front agent may, with one more exception:
    (3) a form call (a live pass of an approved key whose label covers `sender`, service/caller_pass.py form_pass_ok)
    may register a new pending agent on any LISTED project, whether or not it has agents (a hidden project, or a note page, is a 403 telling the
    caller to list it again first with `post project-list`). Every other check still applies: validation, the project-name prefix, a name already
    on the page ("already listed"), a name already pending by another sender (409). A form call never edits or removes an agent that is on the page
    and never changes another sender's pending agent. The same label without the key's pass, or a machine token that is not a key, gets the rules above.
    The fleet tool's timer, which lists a background agent for a project whose want is open (service/background_want.py), is a form call with its own key.
    A name belongs to one project, on every path: a name that is already an agent of another project (its page map or its pending list), or that starts
    with the longer name prefix of another project (team-alpha-docs-main under projects/alpha, when projects/alpha-docs is named team-alpha-docs), is a
    409. Names compare case-folded here and for "already listed" and the pending 409.     The reply carries `page_yaml` (empty: the
    page is written from the record, so there is nothing for the form to show), `page_owed` false, the `mirror` and a `note` that says the record has the agent.
    """
    fields, bad = _verbs.agent_fields(body)
    if bad: return bad
    project, name, role, mandate, sender, front = fields
    who = f"{_scope.MACHINE}{machine}"      # a member's token or key (member_scope): its own sender, no running session of another board, no agent that is not theirs and no held name listed
    member = ""
    if _caller_pass.is_pass(machine) and not _caller_pass.label_covers(machine, sender):       # a pass is the New session form's and nothing else: the other branches take a session id as the proof of who asks
        return 403, {"error": PASS_NOT_FORM}
    if _scope.restricted(who):
        if not _scope.may_send_as(who, sender):
            return 403, {"error": "sender must be your own session or an agent listed as yours"}
        if _scope.foreign(name) and not _scope.reports_alone(who, name):
            return 409, {"error": f"{name!r} is a session that is not this board's, so it is not listed here"}
        if _scope.anothers_agent(who, name):
            return 409, {"error": f"{name!r} is an agent of this board that is not yours, so it is not listed here"}
        if _scope.lists_held(who, name):
            return 409, {"error": f"{name!r} is a name an open item holds (your own items count too), so it is not listed here: take the name off that item (give it another mover and drop its steps that name it), or ask the board's owner to; "
                                  "then list the agent, and name it in a step of the item again"}
        member = _scope.agent_member_of(who)
    surface, bad = _verbs.agent_surface(body, role, front)         # "" for sala, the default; a slack agent is a front agent that answers his Slack app messages
    if bad: return bad
    scoped = body.get("scoped", False)
    if not isinstance(scoped, bool): return 400, {"error": "scoped is true or false"}
    reg = _prj.with_made(_registry("projects"))        # a project just made through `post project` is here before the pages checkout has read its page
    rec, bad = _verbs.pick_project(project, _recs_of(project, reg))
    if bad: return bad
    key = rec["key"]; entry = reg.get(key) or {}
    bad = _verbs.hub_refusal(rec, entry, "list the agent there")
    if bad: return bad
    where = key or rec["id"]                                # how an answer names the project: its page, else its id
    nm = _anc.names()
    # The label path (see the docstring). The mark's time is the last make or re-list (`at`, else `on_purpose`); the keeper counts as live only
    # when the fleet holds a present session of that name (by_name is present-only: a retired name resolves to nothing).
    mark = _prj.marks().get(rec["id"]) or {}
    owed = _prj._pending_all().get(rec["id"], {})
    age = _verbs.mark_age(mark, dt.datetime.now(dt.timezone.utc))
    keeper_live = bool(rec["keeper"]) and rec["keeper"] in getattr(nm, "by_name", {})
    listed_by = (_pr.entries().get(rec["id"]) or {}).get("agents") or {}          # the agents the record lists, with who listed each (a migrated agent names nobody)
    first, more = _verbs.label_paths(rec, mark, owed, listed_by, keeper_live, sender, age)
    form = _caller_pass.form_pass_ok(machine, sender)         # the New session form: a live pass of an approved key whose label covers `sender`
    bad = _verbs.agent_caller_refusal(rec, key, form, first, more, sender, _anc.is_id(sender), nm.get)
    if bad: return bad
    prefixes = _verbs.project_prefixes(rec, entry, reg)      # the name, else the page's slug: an agent is always <project>-<role>
    board = _verbs.board_name()
    bad = _verbs.prefix_refusal(name, prefixes + _verbs.sub_page_prefixes(key, reg), where, board)
    if bad: return bad
    new = {"front": front, "role": role, "mandate_line": mandate, **({"surface": surface} if surface else {}), **({"scoped": True} if scoped else {})}
    clash = _name_clash(name, key, rec["id"], prefixes, reg, board)
    if clash:
        return 409, {"error": clash}
    name, bad = _verbs.listed_answer(rec, key, where, name, front, mandate, surface, scoped)
    if bad: return bad
    name = _verbs.pending_name(_prj._pending_all().get(rec["id"], {}), name)     # a pending entry under another spelling is the same agent
    pend = _prj.pending_entry(rec["id"], name)
    bad = _verbs.pending_refusal(pend, sender, name, where, front, role, mandate)
    if bad: return bad
    try:
        res = _verbs.agent_add(rec["id"], name, front, mandate, surface=surface, by=sender, io=_page_io(), mirror_now=False, pages=pages if pages is not None else {}, default_builder=True, scoped=scoped, member=member)       # the record first; the page's mirror follows, outside the lock
    except _verbs.VerbError as e:
        return e.status, {"error": e.message}
    except ValueError as e:
        return 503, {"error": _verbs.unwritable(e)}
    _projects_sync_safe(force=True)
    return _verbs.agent_added(rec, key, where, res, new)


def _project_agent_mandate(machine: str, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    """`client.py post project-agent-mandate <project> <name> --mandate "…" [--sender <session id>]`: change the mandate line of an agent already on the project's agents map (the record,
    project_verbs.agent_mandate), and no page's `agents:` block is read or written: the record is the
    authority. Who: the agent marked as the project's keeper and its front agents, as `post project-agent` (`sender` is the asking session's id, never a name; no label
    path: the New session form lists agents, it does not rewrite their lines). The agent keeps its side (front or background), its place in the map and who listed it.
    Answers: 200 {project, key, agent: {name: {front, role, mandate_line}}, previous, mirror, note} (the same line again: 200, "nothing changed") · 400 a missing field, a bad name, a backslash in the line, an empty
    or over-long mandate, a control character or a backslash in it, an ambiguous slug, a page that is not a hub · 403 a name as sender, or a session that is neither the keeper mark's agent nor a front agent · 404 unknown
    project, or `name` not listed on it (list it first with `post project-agent`) · 503 the record cannot be written. A mirror that cannot be written is told in the answer: the record is right."""
    fields, bad = _verbs.mandate_fields(body)
    if bad: return bad
    project, name, mandate, sender = fields
    pages = _verbs.preread(project, _page_io())          # the page of a project with no entry yet is read BEFORE the lock, as `post project-agent` does
    with _PROJECT_LOCK:
        reg = _prj.with_made(_registry("projects"))
        rec, bad = _verbs.pick_project(project, _recs_of(project, reg))
        if bad: return bad
        key = rec["key"]; entry = reg.get(key) or {}
        bad = _verbs.hub_refusal(rec, entry, "change the line there")
        if bad: return bad
        where = key or rec["id"]
        bad = _verbs.front_caller_refusal(sender, _anc.is_id(sender), _anc.names().get, rec, where, "changes an agent's mandate line")
        if bad: return bad
        try:
            res = _verbs.agent_mandate(rec["id"], name, mandate, by=sender, io=_page_io(), mirror_now=False, pages=pages)
        except _verbs.VerbError as e:
            return e.status, {"error": e.message}
        except ValueError as e:
            return 503, {"error": _verbs.unwritable(e)}
    _projects_sync_safe(force=True)
    m = _verbs.mirror(rec["id"], _page_io()) if key else {"state": "none", "key": "", "note": ""}
    role = _prj.agent_role(res["name"], _prj.stored_role(_pr.entries().get(rec["id"]), res["name"]), _verbs.project_prefixes(rec, entry, reg))
    return _verbs.mandate_answer(rec, key, where, res, m, role)


_RENAMING: set[str] = set()     # page keys a `post project-agent-rename` is working on right now (its gbrain calls run outside the lock); read and changed under _PROJECT_LOCK only


def _project_agent_rename_checks(machine: str, body: dict[str, Any]) -> Any:   # -> (status, JSON) to answer, or (rec, old, new, prefixes, reg) to go on with
    """`client.py post project-agent-rename <project> <OLD> <NEW> [--sender <label>]`: rename an agent's entry in the `agents:` map of the project's
    record, in place (project_verbs.agent_rename); no page's `agents:` block is read or written. A session's own rename is the fleet tool's; this keeps the project in step with it.
    Who: the New session form's caller only (a live pass of an approved key whose label covers `sender`), else 403.
    The record is changed first, atomically (the entry's place in the map, front or `background:` and the mandate stay as they are; a pending entry of the old name is
    dropped), then the page's mirror lines (`display-name:` and `status:`) are written from it: the page is read from the page store with its revision and put back with that revision (a
    stale one is refused and read again), then read back. A mirror that cannot be written is told in the answer; the record is right already and the next
    change to the project writes the page again.
    Answers: 200 {result: "renamed", ...} · 200 {result: "already renamed", note: "already renamed"} when OLD is no longer listed and NEW is (a
    retry after a lost reply: there is no stored OLD to compare, so that is taken as done) · 409 "<NEW> is already listed on <page>" while OLD is
    still listed too · 404 "<OLD> is not listed on <page>" · 409 for a NEW that belongs to another project (as project-agent) or is registered here
    as a pending agent whose page line is owed · 400 a bad body or name, a sub-page (or a page with a `hub:` line) whose own record entry lists neither OLD nor NEW, OLD and NEW the same name · 403 not the form · 404 unknown
    project · 502 gbrain did not give the page, refused the write or
    the read back does not show it · 409 "a rename of <page> is in progress; try again" while another rename of the same page is inside gbrain. Every refusal
    changes nothing. Pending agents and other agents are never touched; no session is renamed.
    `check_only: true` in the body (a JSON bool, else 400) runs all of the above and writes nothing: 200 {ok: true, checked: true, renamed: false}, or the same refusal."""
    fields, bad = _verbs.rename_fields(machine, body, _caller_pass.form_pass_ok)
    if bad: return bad
    return _rename_target(*fields)


def _rename_target(project: str, old: str, new: str, sender: str, session: bool = False) -> Any:   # -> (status, JSON) to answer, or (rec, old, new, prefixes, reg, sender)
    """The project and the name checks of a rename, once the gate and the names are settled. `session`: the registry saw the session rename itself (`follow_session_rename`), so the
    form's rule that a new name starts with the project's name or the board's is not asked: the session's name is the user's, and the entry follows it."""
    reg = _prj.with_made(_registry("projects"))
    rec, bad = _verbs.pick_project(project, _recs_of(project, reg))
    if bad: return bad
    key = rec["key"]; entry = reg.get(key) or {}
    bad = _verbs.hub_refusal(rec, entry, "rename the agent there", _verbs.holds_agent(_pr.entries().get(rec["id"]), old, new))   # a sub-page whose own record entry lists OLD (or NEW, a retry) is renamed on that entry
    if bad: return bad
    prefixes = _verbs.project_prefixes(rec, entry, reg)
    board = _verbs.board_name()
    bad = None if session else _verbs.prefix_refusal(new, prefixes + _verbs.sub_page_prefixes(key, reg), key or rec["id"], board)
    if bad: return bad
    clash = _name_clash(new, key, rec["id"], prefixes, reg, board)
    if clash:
        return 409, {"error": clash}
    return rec, old, new, prefixes, reg, sender


def _project_agent_rename_write(rec: dict[str, Any], old: str, new: str, prefixes: list[str], reg: dict[str, Any], sender: str = "", check_only: bool = False) -> tuple[int, dict[str, Any]]:
    """The second half of `post project-agent-rename`, outside _PROJECT_LOCK with the page key in _RENAMING: the verb renames the entry in the project's agents map
    (the record, atomically), then writes the page's mirror lines (project_verbs.agent_rename; see _project_agent_rename_checks's docstring for the answers). A mirror that
    cannot be written is told in the answer (`mirror`, and the note): the record is right and the next change to the project writes the page again.
    `check_only` (the body's `check_only: true`) runs every refusal of this function and of the verb and stops before anything is written: 200 `_verbs.CHECKED_RENAME` when none refuses."""
    key = rec["key"]; where = key or rec["id"]
    bad = _verbs.rename_pending_refusal(_prj._pending_all().get(rec["id"], {}), rec, where, old, new)
    if bad: return bad
    try:
        res = _verbs.agent_rename(rec["id"], old, new, by=sender, io=_page_io(), check=check_only)
    except _verbs.VerbError as e:
        return e.status, {"error": e.message}
    except ValueError as e:
        return 503, {"error": _verbs.unwritable(e)}
    if check_only:
        return 200, dict(res)
    _projects_sync_safe(force=True)
    return _verbs.rename_answer(rec, key, where, res, old, new, prefixes)


def _project_agent_retire_checks(machine: str, body: dict[str, Any]) -> Any:   # -> (status, JSON) to answer, or (rec, name, sender) to go on with
    """The gate, the names and the project of `post project-agent-retire` (see _project_agent_retire)."""
    fields, bad = _verbs.retire_fields(machine, body, _caller_pass.form_pass_ok)
    if bad: return bad
    project, name, sender = fields
    reg = _prj.with_made(_registry("projects"))
    rec, bad = _verbs.pick_project(project, _recs_of(project, reg))
    if bad: return bad
    bad = _verbs.hub_refusal(rec, reg.get(rec["key"]) or {}, "retire the agent there")
    if bad: return bad
    return rec, name, sender


def _project_agent_retire_write(rec: dict[str, Any], name: str, sender: str) -> tuple[int, dict[str, Any]]:
    """The second half of `post project-agent-retire`, outside _PROJECT_LOCK with the page key in _RENAMING: the verb takes the agent off the project's agents map (the record,
    atomically; a pending entry of the name goes with it), then writes the page's mirror lines and the timeline line (project_verbs.agent_retire), and the archive rule is applied
    (see _project_agent_retire). A mirror that cannot be written is told in the answer: the record is right already."""
    key = rec["key"]; where = key or rec["id"]
    io = _page_io()
    try:
        res = _verbs.agent_retire(rec["id"], name, by=sender, io=io)
    except _verbs.VerbError as e:
        return e.status, {"error": e.message}
    except ValueError as e:
        return 503, {"error": _verbs.unwritable(e)}
    _projects_sync_safe(force=True)
    today = dt.datetime.now(_cfg.tz()).strftime("%Y-%m-%d")
    extra = {} if res["result"] == "not listed" else _archive_after(io, rec, None, today, sender)
    return _verbs.retire_answer(rec, key, where, res, name, extra)


def _archive_after(io: Any, rec: dict[str, Any], content: str | None, today: str, sender: str) -> dict[str, Any]:
    """The last step of `post project-agent-retire` for an agent that was on the page or pending: when the project has no agent left and no open item its
    page is archived (project_archive.after_retire) → {"archived", "archive_note"} for the answer. A failure here never fails the retire, which has
    already been written: it is told in the note."""
    try:
        left = len(_prj._pending_all().get(rec["id"], {}))
        return _archive.after_retire(io, rec, content, today, sender, left, _prj.with_made(_registry("projects")))
    except Exception as e:  # noqa: BLE001 — the retire is done; tools/archive_empty_projects.py finds a project this step missed
        return {"archived": False, "archive_note": f"not archived: {type(e).__name__}: {str(e)[:120]}"}


# ----------------------------------------------------------------------------- the project picker (the fleet tool's "New session" form)
# `get projects` lists the projects of a scope, `post project` makes a new one with its page, `post project-list` lists a hidden one again,
# and `post project-agent` (above) adds the form's new agent. Scope, listed/hidden and the rest are projects.py's; a scope set on purpose and
# the "listed on purpose" mark live in <store>/project-record.json (the page registry is rebuilt from the pages and could not keep them).
_PROJECT_LOCK = threading.Lock()
PAGE_IO: Any = None             # tests put an object here with get(slug) -> (content, revision) and create(slug, content) -> (state, note); None = the instance's own (page_debt.page_io: the page files, or gbrain's CLI)


def _page_io() -> Any:
    return PAGE_IO if PAGE_IO is not None else _page_debt.page_io()


def _page_store() -> str:
    """Who a refusal names as the page store: gbrain, or the pages checkout under `[pages] flavor = "plain"`."""
    return "gbrain" if _cfg.page_flavor() == "gbrain" else "the pages checkout"


def _projects_list(params: dict[str, str]) -> tuple[int, str, str]:
    """`get projects?scope=<scope name|all>[&q=<text>]` (the New session form): the listed projects of the scope, then, only with `q`, the
    hidden ones whose key, name or title holds it (case-insensitive), marked `hidden: true`. A sub-page and a retired project are never in it. →
    {"scope", "q", "generated", "scopes", "projects": [{id, key, title, name, scope, listed, hidden, listed_by, keeper, main, agents, items_30d, status, retired}]}.
    A bad scope is a 400, so a typo is not read as "no projects"."""
    parsed, bad = _verbs.list_params(params, _prj.scopes())
    if bad: return bad
    scope, q = parsed
    try:
        rows = _prj.list_projects(scope, q, _registry("projects"))
    except ValueError as e:         # the id file is damaged and a page has no id in the registry: nothing is minted, the reader tries again
        return 503, "text/plain", f"the project record cannot be read right now: {e}"
    out = {"scope": scope or "all", "q": q, "generated": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "scopes": _prj.scopes(), "projects": rows}
    return 200, "application/json", json.dumps(out, ensure_ascii=False)


def _agent_name(params: dict[str, str]) -> tuple[int, str, str]:
    """`get agent-name?key=<project>&names=<a,b,c>[&board=<name>]` (or one `name=`): would `post project-agent` take each name as a new agent of the project? A pure read: no sender, no lock, nothing written.
    The checks are project_verbs.name_verdict's, which are the register's own. → {project, key, board, results: [{name, valid, code, reason}], first_free, prefixes}; `board` is the board whose record
    answered. 400 a bad `key` or a bad `names` (none, or more than project_verbs.NAME_LIMIT), 404 an unknown project, 400 an ambiguous one, 503 the project record cannot be read. A hub page, a hidden
    project and a retired one are answered 200, with that code for every name. A key this board holds only as an ARCHIVED record, while exactly one other board of this machine holds a live record of it,
    is answered from that live record (that board's own checks, run as that board: `board` names it); both boards live, or none, answer as before. `board` in the query names the board the caller means:
    it is answered from this board's record whatever other boards hold (the command line sends it for --board). A caller held to this board's own rows (service/member_scope.py) is always answered from it."""
    parsed, bad = _verbs.name_params(params)
    if bad: return bad
    project, names = parsed
    try:
        reg = _prj.with_made(_registry("projects"))
        rec, refusal = _verbs.pick_project(project, _recs_of(project, reg))
    except ValueError as e:         # the id file is damaged and a page has no id in the registry: nothing is minted, the reader tries again
        return 503, "text/plain", f"the project record cannot be read right now: {e}"
    if refusal: return refusal[0], "text/plain", refusal[1]["error"]
    if rec["retired"] and rec["key"] and not str(params.get("board") or "").strip() and not _scope.restricted(_scope.CALLER.get()):
        live = _agent_name_elsewhere(rec["key"], names)
        if live: return 200, "application/json", live
    out = _verbs.name_verdicts(names, rec, reg.get(rec["key"]) or {}, reg, _pr.entries(), _prj._pending_all(), lambda pid: _prj.id_to_key(pid, reg))
    return 200, "application/json", json.dumps({**out, "board": _verbs.board_name() or _boards.MAIN}, ensure_ascii=False)


AS_BOARD_TIMEOUT = 60      # s: the child process that answers a name check as another board


def _agent_name_elsewhere(key: str, names: list[str]) -> str:
    """The JSON body of `get agent-name` for `key` from the live record of the one other board that holds it, or "" when no board does, more than one does, or that board cannot answer (the caller then
    answers from its own record as ever). The board's checks need its own record, registry and pending agents, which a process holds fixed at import: they are run by a child process of that board's
    config (`python -m stackshot.service.projects agent-name`, as the anchor hub reads another board's routes). Never raises."""
    try:
        held = _boards.live_holders([key])
        if len(held) != 1 or not held[0][0].config:
            return ""
        b = held[0][0]
        r = subprocess.run(_interp.resilient([sys.executable, "-m", "stackshot.service.projects", "agent-name", held[0][1], ",".join(names)]), capture_output=True, text=True,
                           timeout=AS_BOARD_TIMEOUT, cwd=str(_paths.ROOT), env={**os.environ, "STACKSHOT_CONFIG": b.config})
        d = json.loads(r.stdout) if r.returncode == 0 else None
        if not isinstance(d, dict) or not isinstance(d.get("results"), list) or d.get("key") != held[0][1]:
            raise RuntimeError(((r.stderr.strip().splitlines() or r.stdout.strip().splitlines() or [""])[-1] or f"exit {r.returncode}")[:160])
        return json.dumps({**d, "board": _boards.board_name_of(b)}, ensure_ascii=False)
    except Exception as e:  # noqa: BLE001 — a board that cannot answer leaves the answer to this board's own record
        log.warning("agent-name: the live record of %s on another board was not read (%r); answered from this board's record", key, e)
        return ""


def _one_project(project: str) -> tuple[dict[str, Any] | None, tuple[int, dict[str, Any]] | None]:
    """A project named by id, key or bare slug → (its record, None), or (None, the refusal)."""
    try:
        recs = _prj.refs(project, _registry("projects"))
    except ValueError as e:
        return None, (503, {"error": f"the project record cannot be read right now, nothing was changed: {e}"})
    recs = recs or [r for r in [_verbs.pageless_rec(project)] if r]          # a project with no page is the record's alone
    return _verbs.pick_project(project, recs)


def _new_project(machine: str, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    """`client.py post project --scope <s> [--name <n>] [--key <page dir>/<slug>] [--page <key or link>] [--make-page] [--title <t>] [--sender <label>]`: make a project
    (project_verbs.create): its entry in the project record first (a new permanent id, the name, the scope, listed on purpose), then, when the project has a page of this
    instance's page store, the page's lines. The page is optional: with neither `key` nor `page` the project has no page and none is made. `key` is the form's own parameter
    (a project page, made from the template of projects/example, Part 2, unless `make_page` is false); `page` is a pointer (a page key of this instance, or a link to another
    knowledge base) that makes a page only with `make_page` true. The name is `name`, else the page's slug (the prefix of the project's agents' names). A page that already
    exists (or has sub-pages, or some project points at it) is a 409 that names `post project-list`; a key outside the page dirs, with a sub-path or a slug that is not lowercase
    letters, digits and dashes (when a page is made) is a 400. The record is right as soon as the call returns: a page that could not be written is told in `page.state` and the
    note, and the project's next change writes it again. The first agent is added with `post project-agent` (allowed on a project made this way until it has one).
    → (status, {project, created, page, note})."""
    f, bad = _verbs.new_project_fields(machine, body, _prj.scopes(), _cfg.page_dirs())
    if bad: return bad
    make_page, scope, title, name, sender, key = f["make_page"], f["scope"], f["title"], f["name"], f["sender"], f["key"]
    page = f["page"]
    if key:
        title = title or _prj.slug_title(key)
        name = name or _prj.page_front(key, title, scope)["display_name"]
    exists = _verbs.exists_text(key)
    if key and make_page:
        try:
            reg = _prj.with_made(_registry("projects"))
        except ValueError as e:
            return 503, {"error": _verbs.unwritable(e, "made")}
        if key in reg or any(k.startswith(key + "/") for k in reg):
            return 409, {"error": exists}
        kb = _brains.for_key(key)       # the copy of the brain that will hold the page ([[brains]]); a second brain that cannot be read is not looked at here
        brain = _cfg.path("paths", "brain") if kb.default else kb.path
        if (kb.default or not _brains.problem(kb)) and ((brain / f"{key}.md").exists() or (brain / key).exists()):
            return 409, {"error": exists}
    try:
        res = _verbs.create(name, scope, page, make_page=make_page, title=title, by=sender, io=_page_io() if key else None)
    except _verbs.VerbError as e:
        return e.status, {"error": _verbs.create_refusal(e.status, e.message, key, exists, _page_store())}
    except ValueError as e:
        return 503, {"error": _verbs.unwritable(e, "made")}
    pid = res["project"]; m = res["mirror"]
    _projects_sync_safe(force=True)
    rec, bad = _one_project(pid)
    if bad: return bad
    status, answer = _verbs.new_project_answer(rec, name, scope, pid, key, make_page, m, _page_store())
    if status == 200 and key and make_page and (answer.get("page") or {}).get("state") == "ok":      # a new project's page: one offer of the ready anchors call (the anchors tool refuses a project with no page)
        answer["note"] = str(answer.get("note") or "") + _anchor_offers.project_line(key)
    return status, answer


def _project_list(machine: str, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    """`client.py post project-list --key <id | key | slug> [--scope <s>] [--sender <label>]`: list a hidden project again (it keeps its page, agents
    and history; it was never deleted). Marks it listed on purpose, and sets its scope when `scope` is given. Said again it changes nothing.
    A sub-page is refused (400), with the page above it to list. → (status, {project, changed, note})."""
    fields, bad = _verbs.list_fields(machine, body, _prj.scopes())
    if bad: return bad
    project, scope, sender = fields
    rec, bad = _one_project(project)
    if bad: return bad
    up = ""
    if rec["sub_page"]:
        e = _registry("projects").get(rec["key"]) or {}
        parts = rec["key"].split("/")
        up = str(e.get("hub") or "") or next(("/".join(parts[:n]) for n in range(2, len(parts)) if "/".join(parts[:n]) in _registry("projects")), "")
    bad = _verbs.list_refusal(rec, up)
    if bad: return bad
    try:
        with _PROJECT_LOCK:
            before = (_prj.marks().get(rec["id"]) or {})
            now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            changed = not before.get("on_purpose") or bool(scope and before.get("scope") != scope)
            # every call renews `at` and `by`: the first-agent window (project-agent) runs from the latest list, by the latest label
            _prj.set_mark(rec["id"], on_purpose=before.get("on_purpose") or now, at=now, by=sender, **({"scope": scope} if scope else {}))
    except ValueError as e:
        return 503, {"error": _verbs.unwritable(e)}
    _projects_sync_safe(force=True)
    rec, bad = _one_project(rec["id"])
    if bad: return bad
    return _verbs.list_answer(rec, changed)


def _project_agent_rename(machine: str, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    """`post project-agent-rename`, in the shape of `post project`: _PROJECT_LOCK is held only for the quick checks (the gate, the names, the project, the
    name clash with other projects) and to put the page key in _RENAMING; the gbrain read, the edit, the put and the read back run outside it, so a slow
    gbrain never stalls `post project-agent` or `post project-list` (whose clients give up at 30 s). A second rename of the same page while one is in
    flight is a 409 "in progress", which changes nothing. The key leaves _RENAMING in a finally. A writer outside stackshot is caught by the put's
    expected revision."""
    check_only, bad = _verbs.check_only_flag(body)
    if bad: return bad
    return _rename_run(lambda: _project_agent_rename_checks(machine, body), check_only)


def _rename_run(checks: Any, check_only: bool = False) -> tuple[int, dict[str, Any]]:
    """The lock, the in-flight key, the write and the contacts of a rename; `checks()` is the answer or the tuple to go on with (see _project_agent_rename).
    `check_only`: the same checks and the same refusals (the in-progress 409 too), then `_project_agent_rename_write` stops before it writes; the key is not taken and no contact is touched."""
    with _PROJECT_LOCK:
        pre = checks()
        if isinstance(pre[0], int):
            return pre
        busy = pre[0]["key"] or pre[0]["id"]
        if busy in _RENAMING:
            return 409, {"error": f"a rename of {busy} is in progress; try again"}
        if not check_only:
            _RENAMING.add(busy)
    if check_only:
        return _project_agent_rename_write(*pre, check_only=True)
    try:
        return _contacts._contact_after_agent(_project_agent_rename_write(*pre), "rename", pre[1], pre[2])
    finally:
        with _PROJECT_LOCK:
            _RENAMING.discard(busy)


def follow_session_rename(old: str, new: str) -> None:
    """The registry saw a session renamed `old` → `new` (fleet/clients.py, ON_RENAME): each project record that lists `old` as an agent and does not list `new` has the entry moved by the
    one verb `post project-agent-rename` runs (project_verbs.agent_rename: the entry, the keeper mark, the board's fields, the page's lines), so there is one implementation. A project that lists
    `new` already keeps today's alias and is left as it is; a name another project holds, a refusal or a failing write is one log line and changes nothing more, and the registry's rename stands.
    An agent no project lists, named only in the board's fields (front, back, …), has those fields and the sub-page marks moved (project_verbs.board_agent_rename), the items' contacts follow, and so do the sub-pages' `agent:` lines (board_agent_pages). Run again with the same pair it finds `old` listed nowhere and does nothing."""
    try:
        old, new = str(old or "").strip(), str(new or "").strip()
        if not (_verbs.NAME_RE.fullmatch(old) and _verbs.NAME_RE.fullmatch(new)) or old.casefold() == new.casefold():
            return
        ents = _pr.entries()
        pids = [pid for pid, e in ents.items() if _verbs.holds_agent(e, old) and not _verbs.holds_agent(e, new)]
        for pid in pids:
            status, out = _rename_run(lambda pid=pid: _rename_target(pid, old, new, "session-rename", session=True))
            if status != 200:
                log.warning("rename %s → %s: the entry on %s was not moved (%s: %s)", old, new, pid, status, str((out or {}).get("error") or out)[:200])
        _follow_board_rename(old, new)
    except Exception as e:  # noqa: BLE001
        log.warning("rename %s → %s: the project entries were not moved (%s: %s)", old, new, type(e).__name__, e)


def _follow_board_rename(old: str, new: str) -> None:
    """The step of follow_session_rename for an agent that is named only in the board's fields; every other rename writes nothing here."""
    with _PROJECT_LOCK:
        res = _verbs.board_agent_rename(old, new, by="session-rename")
    if res.get("warning"):
        log.warning("rename %s → %s: %s", old, new, res["warning"])
    if res["board"]:
        _projects_sync_safe(force=True)
        _contacts._contact_after_agent((200, {}), "rename", old, new)
        for why in _verbs.board_agent_pages(old, new, io=_page_io())[1]:
            log.warning("rename %s → %s: a sub-page's agent: line was not moved: %s", old, new, why)


_clients.ON_RENAME.append(follow_session_rename)
_clients.ON_UNFOLLOWED.append(_verbs.board_forget_ids)


def _project_agent_retire(machine: str, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    """`client.py post project-agent-retire <project> <name> [--sender <label>]`: sala retired a session, so stackshot takes the agent off its project:
    its line is removed from the project's agents map in the record (a pending entry of the name goes with it), with a timeline line on the page.
    Who: the New session form's caller only, as `post project-agent-rename` (a live pass of an approved key whose label covers `sender`), else 403. Like the rename, the record is changed (no page's `agents:` block is read or written),
    then the timeline line is added (page_debt's page store: gbrain's `add_timeline_entry`, dated today in the instance timezone, source "stackshot").
    A refused put (a revision that moved on) is read again and tried again; a page that still cannot be written is told in the answer, the record being right. The quick checks and the key in _RENAMING are under _PROJECT_LOCK; the gbrain calls run
    outside it, so a slow gbrain stalls nobody else, and a second retire or rename of the same page meanwhile is a 409 "in progress".
    Answers: 200 {result: "line removed"} the agent was on the project's agents map in the record (front or `background:`) and its entry is gone (a pending entry for
    the same name is dropped with it; also the project's own session, named by its `display-name:`, on a one-session project that has no agents map: the record gets an empty one, and the note says so) · 200 {result: "dropped"} the agent was only pending here (its page line still owed): the pending entry is removed,
    no page is written · 200 {result: "not listed"} it is on no page of the project and not pending: nothing to do (a repeat after a lost reply, or a
    session that never had a line), with the reason · 404 unknown project · 400 a bad body, name or sender, an ambiguous slug, a page that is not a hub
    · 403 not the form · 409 a rename or retire of the page is in progress; try again
    · 502 gbrain did not give the page, refused the write twice or the read back does not show the removal, or the line is removed but the timeline line
    could not be written (the error says which; the page holds the removal)."""
    with _PROJECT_LOCK:
        pre = _project_agent_retire_checks(machine, body)
        if isinstance(pre[0], int):
            return pre
        busy = pre[0]["key"] or pre[0]["id"]
        if busy in _RENAMING:
            return 409, {"error": f"a rename or retire of {busy} is in progress; try again"}
        _RENAMING.add(busy)
    try:
        return _contacts._contact_after_agent(_project_agent_retire_write(*pre), "retire", pre[1])
    finally:
        with _PROJECT_LOCK:
            _RENAMING.discard(busy)


def _project_agent_move(machine: str, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    """`client.py post project-agent-move <project> <name> <to_project> [--to-board <board>] [--sender <label>]`: the agent's entry moves from a project of THIS board (the server that answers) to a project of the board `to_board`
    names (a board's name as the roster calls it, or this board's own; none = this board): the same name, front flag, mandate line, role and surface, none left here (project_verbs.agent_move). The gate is the retire's and nothing wider: a pass of
    an approved key whose label covers `sender`, else 403. The target board is written by that board's own tool in a child process (a server holds one board's record lock), first; this board's record then drops the entry. A failed second step
    takes the first back, or says the name is on both boards and the commands that finish it. The quick checks and the key in _RENAMING are under _PROJECT_LOCK, the writes outside it.
    Answers: 200 {moved: true, name, front, mandate, from, to, readback, lines} · 400 a bad body · 403 not the form · 404 unknown project, agent or board · 409 the target lists the name, a board field names the agent, a third board lists it, a move is running, a rename or retire is in progress · 502 a step failed (the error says what stands)."""
    fields, bad = _verbs.move_fields(machine, body, _caller_pass.form_pass_ok)
    if bad:
        return bad
    project, name, to_project, to_board, sender = fields
    to_config = ""
    if to_board:
        boards, _unreadable = _boards.listing()
        hit = next((b for b in boards if b.config and b.store and to_board in (b.name, _boards.board_name_of(b))), None)
        if hit is not None:
            to_config = hit.config
        elif to_board not in (_boards.MAIN, _verbs.board_name() or _boards.MAIN):
            return 404, {"error": f"no board {to_board!r} on this server (a board the roster lists, or none for this board)"}
    with _PROJECT_LOCK:
        reg = _prj.with_made(_registry("projects"))
        rec, bad = _verbs.pick_project(project, _recs_of(project, reg))
        if bad:
            return bad
        bad = _verbs.hub_refusal(rec, reg.get(rec["key"]) or {}, "move the agent from there")
        if bad:
            return bad
        busy = rec["key"] or rec["id"]
        if busy in _RENAMING:
            return 409, {"error": f"a rename, retire or move of {busy} is in progress; try again"}
        _RENAMING.add(busy)
    try:
        try:
            res = _verbs.agent_move(rec["id"], name, to_project, to_config=to_config, by=sender, io=_page_io())
        except _verbs.VerbError as e:
            return e.status, {"error": e.message}
        except ValueError as e:
            return 503, {"error": _verbs.unwritable(e)}
        _projects_sync_safe(force=True)
        return 200, res
    finally:
        with _PROJECT_LOCK:
            _RENAMING.discard(busy)


if __name__ == "__main__":      # `python -m stackshot.service.projects agent-name <key> <a,b,c>`: the answer of this process's board, for another board's server (`_agent_name_elsewhere`); `board` is set so it never asks again
    if len(sys.argv) == 4 and sys.argv[1] == "agent-name":
        _st, _ct, _body = _agent_name({"key": sys.argv[2], "names": sys.argv[3], "board": "self"})
        print(_body); sys.exit(0 if _st == 200 else 1)
    print("usage: python -m stackshot.service.projects agent-name <key> <name,name,...>", file=sys.stderr); sys.exit(2)
