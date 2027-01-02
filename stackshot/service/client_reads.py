"""client_reads.py: the reads of the client API and the item facts they carry.

What a machine's hooks read: the page registry, the brief, the rulebook, a page's freshness, the open items a session moves (`items?key=`), the open items it is the contact of or an observer on (`involved?key=`), the owner's whole Your move group (`your-move`), the open asks a message named to a session this turn (`asks-named?key=&since=`, service/ask_named.py) and what the end-of-turn check needs about the items a reply names
(`item-facts`), served to a machine that proves itself with its own token, so a client needs no checkout of the repository. `_client_get` is the one entry of the read calls (web/routes/client_api.py is the thin
surface that serves it); `_client_involved` and `_client_item_facts` read the store once per call, `_client_items` answers from one view of it that every session shares and that no ask waits long for (`_items_view`); `_wait_fields`, `_then_label_raw`, `_item_mover_label`, `_basis_wait_of` and
`_item_list` are the readers of an item's mover (read by service/item_read.py's `_item_mover`), its `then`, its wait and its list that those two (and the wake passes, the update's hand-over and the tools that probe an item) share.

A read that looks at every open item can ask for the session roles once per item (`involved`: its contact lookup; `your-move`: the queue rule's front-agent test, while the rule is on), so `_client_get` runs those two inside a pass
memo (core/passmemo.py): the roles are worked out once for the request and dropped when it ends.

A service module: it reads the store and writes nothing. What it still reaches in the surface (the rulebook text, the renderer's brief and words, the notice's ruling, the report of holds, the page's time, the board's
ids as shown, the home page's list rule and its reading of a wait's end and the time zone) comes through `Hooks` in service/passes_hooks.py, which web/wiring.py fills (web/server.py calls it at its import). A suite that replaces one of these functions sets it on this
module (and `time` here, since this module reads its own clock).

Imports point down only: this module imports the domain, core and the services beside it, never web/ and never audit/."""
from __future__ import annotations

import contextvars
import datetime as dt
import json
import os
import re
import socket
import sys
import threading
import time
from typing import Any

from fastmcp.exceptions import ToolError

from stackshot.anchors import anchors as _anc
from stackshot.model import title_label as _tl
from stackshot.projects import brains as _brains
from stackshot.core import boards as _boards
from stackshot.core import config as _cfg
from stackshot.core import instance as _inst
from stackshot.core import passmemo as _passmemo
from stackshot.core import store as _store
from stackshot.fleet import clients as _clients
from stackshot.fleet import fleet as _fleet
from stackshot.fleet import inbox_holds as _inbox_holds
from stackshot.fleet import liveness as _lv
from stackshot.fleet import sessions_registry as _sr
from stackshot.github import ghsync as _gh
from stackshot.service import pr_link as _pr_link
from stackshot.model import member_gates as _mgates
from stackshot.model import model as _model
from stackshot.model import said_wait as _saidwait   # an alive item whose next line says it waits reads waiting (said_wait.py)
from stackshot.model import queued as _queued
from stackshot.model import states as _states
from stackshot.core import members as _members
from stackshot.model.ids import _GID, _norm_id
from stackshot.model.needs import _after_of, _needs_of, _needs_sessions, _observers_of
from stackshot.projects import page_upstream as _page_upstream
from stackshot.projects import project_registry as _pr
from stackshot.projects import projects as _prj
from stackshot.projects.project_registry import ROLES, ROSTER, _registry, _roles_sync_safe, _roster_sync_safe
from stackshot.service import agents as _agents
from stackshot.service import answer_handover as _handover
from stackshot.service import ask_named as _ask_named
from stackshot.service import client_words as _words
from stackshot.service import consent_list as _consent_list
from stackshot.service import contacts as _contacts
from stackshot.service import foryou as _fy
from stackshot.service import gates as _gates
from stackshot.service import item_read as _item_read
from stackshot.service.items import open_items as _open_items
from stackshot.service import member_scope as _scope
from stackshot.service import outside_reads as _outside
from stackshot.service.passes_hooks import hooks as _hooks
from stackshot.service.projects import _agent_name, _projects_list
from stackshot.service.store import _as_current, _legacy_needs, _load, _path
from stackshot.waits import dated_wait as _dw
from stackshot.waits import waiting as _wt
from stackshot.model.item import is_open, meta_of


NO_SUCH_READ = "no such read"       # what the client API answers (404) to a verb no branch of _client_get took; the route reads it to tell a verb it handled from a guess


_LOCALE_READS = ("items", "involved", "your-move", "requests", "for-you", "holds", "answer")


def _in_locale(got: tuple[int, str, str], locale: str, fields: tuple[str, ...]) -> tuple[int, str, str]:
    """A list read's answer with its rows' text in the asked language (English: the answer as it is)."""
    status, ctype, body = got
    return (status, ctype, _words.localize_rows(body, _words.Words(locale), fields)) if status == 200 and locale else got


def _held() -> bool:
    """Whether the caller of the read in hand is held to this board's own rows (service/member_scope.py). No caller (the server itself) is not."""
    return _scope.restricted(_scope.CALLER.get())


def _live_on(page: str) -> dict:
    """What an archived project's answer says of where its page lives now: `live_on` = the other boards (never this one) whose project record holds a live (not archived) record of `page`, sorted;
    `live_on_unread` = the boards whose record could not be read, only when there are any (an empty `live_on` is no proof then). A held caller is told of no other board."""
    if _held():
        return {"live_on": []}
    unread: list[tuple[str, str]] = []
    recs = _boards.other_records_by_board(unread)
    mine = _boards.main_name()
    live = sorted(b for b, rs in recs.items() if b != mine and any(r.get("page") == page and r.get("status") != "archived" for r in rs.values()))
    return {"live_on": live, **({"live_on_unread": sorted({b for b, _why in unread if b != mine})} if any(b != mine for b, _why in unread) else {})}


def _say_archived(rec: dict) -> dict:
    """The record `get project` answers for a project: an active one as it is; an archived one (`retired` true) with `archived` true, `archive` = who, when, how and why the record says it
    was archived (`at`, `by`, `how`, `why`; absent when only the page's status line says archived), `live_on` = the other boards that hold a live record of its page now and `live_on_unread` = the boards that could not be read."""
    if not rec.get("retired"):
        return rec
    v = _pr.resolve(rec["id"]) or {}
    return {**rec, "archived": True, **({"archive": v["retired"]} if v.get("retired") else {}), **_live_on(rec["key"])}


def _archived_without_page(key: str) -> dict | None:
    """The answer of `get project` for an archived project the page registry does not hold (one with no page: the record keeps it and the registry is built from pages), else None.
    The shape is the archived-answer subset (id, key, title, name, type, hub, scope, agents {}, status, retired, listed, archived, archive, live_on), not a full registry record."""
    v = _pr.resolve(key)
    if not v or not v["archived"] or v["via"] == "sub_page":
        return None
    return {"id": v["id"], "key": v["page"], "title": v["title"], "name": v["name"], "type": v["type"], "hub": v["hub"], "scope": v["scope"], "agents": {}, "status": "archived", "retired": True,
            "listed": False, "archived": True, **({"archive": v["retired"]} if v.get("retired") else {}), **(_live_on(v["page"]) if v["page"] else {"live_on": []})}


def _no_such_read() -> str:
    """The 404 of GET /client/{what} for a `what` that is no read: it names every read with what each takes, those the route answers itself and `outside_reads.READS` among them."""
    forms = ("registry", "rules", "brief", "requests[?done_hours=<n>][&locale=<en|ko>]", "project?key=<id | page key | slug> (an archived project's answer says archived: true, archive, live_on, live_on_unread)", "projects?scope=<" + "|".join([*_prj.scopes(), "all"]) + ">[&q=<text>]", "agent-name?key=<project>&names=<a,b,c>", "page-ts?key=<page key or project id>", "items?key=<session>[&locale=<en|ko>]", "involved?key=<session>[&locale=<en|ko>]", "item-facts?key=<session>&ids=<id,…>", "asks-named?key=<session>&since=<epoch>", "item-record?key=<item id>", "search?q=<words>[&limit=<n>][&locale=<en|ko>]", "open-records?key=<session>", "anchors-record", "projects-record", "project-fields?key=<project>|all=1", "agent-listed?key=<name>", "roster", "answer?key=<item id>[&locale=<en|ko>]", "notice?key=<notice id>", "holds[?locale=<en|ko>]", "inbox-holds[?key=<key>]", "inbox-waiting?key=<name[,id]>", "for-you[?locale=<en|ko>]", "your-move[?locale=<en|ko>]", "test-items", "jobs[?machine=<host>]", "outside-agents", "whoami", "owners", "config", "roles", "state-files", "consents[?member=<name>]", "decision-time", "recycle-wanted", "puller-lag", "background-wanted", "project-activity", *_outside.READS)
    return NO_SUCH_READ + ": " + " | ".join(forms)


def _client_get(what: str, params: dict[str, str]) -> tuple[int, str, str]:
    """One read of the client API → (status, content type, body)."""
    if what == "registry":
        try:
            return 200, "application/json", _gates.registry_text()
        except Exception:
            return 503, "text/plain", "no registry yet"
    if what == "roles":                 # roles.json as the server keeps it; written here first if it is not there yet
        if not ROLES.exists():
            _roles_sync_safe()
        try:
            text = ROLES.read_text(encoding="utf-8")
            return 200, "application/json", _own_roles(text) if _held() else text
        except Exception:
            return 503, "text/plain", "no roles yet"
    if what == "roster":                # roster.json as the server keeps it (core/roster.py); written here first if it is not there yet
        return _client_roster()
    if what == "projects-record":       # the project record alone, the value `state-files` carries as `projects` (client.py get projects-record)
        return _client_projects_record()
    if what == "project-fields":        # `projects fields` for a box whose server is elsewhere (client.py get project-fields)
        return _client_project_fields(params)
    if what == "agent-listed":          # `pages.py agent-listed` for a box whose server is elsewhere (client.py get agent-listed)
        return _client_agent_listed(params)
    if what == "state-files":           # the files a box that does not run the server reads from its own state folder; the puller of such a box keeps copies (puller 12, [client] mirror_server_state)
        return _state_files()
    if what == "rules":
        return 200, "text/markdown; charset=utf-8", _hooks().rules_text("full")
    if what == "brief":
        return 200, "text/plain; charset=utf-8", _hooks().rmod_render(str(_store.STORE), "brief")
    if what == "project":               # phase A: one project's record by id, full key or bare slug: {id, key, keeper, agents}; an archived project's also says archived: true, archive {at, by, how, why}, live_on [boards], live_on_unread [boards]
        key = str(params.get("key") or "").strip()
        if not key or len(key) > 200:
            return 400, "text/plain", "key = a project: its id (prj_<8 hex>), its page key or its bare slug"
        try:
            recs = _prj.refs(key, _registry("projects"))
        except ValueError as e:         # the id file is damaged and the registry has no id for the page: nothing is minted, the reader tries again
            return 503, "text/plain", f"the project record cannot be read right now: {e}"
        if not recs:
            gone = _archived_without_page(key)
            if gone:
                return 200, "application/json", json.dumps(gone, ensure_ascii=False)
            return 404, "text/plain", f"no project {key!r}: an id (prj_<8 hex>), a page key (projects/<slug>, infra/<slug>) or a bare slug of a page in the registry"
        if len(recs) > 1:
            return 400, "text/plain", f"{key!r} is ambiguous: it names {' and '.join(r['key'] for r in recs)}; write the full key or the id"
        return 200, "application/json", json.dumps(_say_archived(recs[0]), ensure_ascii=False)
    if what == "projects":              # the fleet tool's New session form: the listed projects of a scope, hidden ones too when q matches (projects?scope=<s>&q=<text>)
        return _projects_list(params)
    if what == "agent-name":            # would `post project-agent` take these names as new agents of a project (agent-name?key=<project>&names=<a,b,c>): the same checks, nothing written
        return _agent_name(params)
    if what == "page-ts":
        key = _prj.to_key(str(params.get("key") or "").strip("/"))
        if key.endswith(".md"):
            key = key[:-3]
        if not re.fullmatch(_cfg.page_dirs_re() + r"/[\w./-]+", key) or ".." in key:
            return 400, "text/plain", "key = a page key, " + " or ".join(f"{d}/<slug>" for d in _cfg.page_dirs())
        brain = _brains.for_key(key)
        unread = not brain.default and bool(_brains.problem(brain))     # a second copy that cannot be read: no time, so the caller does not check the page (the registry's old date would read as owed)
        ts = 0 if unread else int(_hooks().page_ts(key))
        since = str(params.get("since") or "")
        if not unread and re.fullmatch(r"[0-9]{1,12}", since) and ts < int(since):     # the caller is about to call the page owed: an edit the copy has not pulled yet may settle that (waits a few seconds at most)
            try:
                ts = max(ts, _page_upstream.edit_ts(key, int(since), wait=_page_upstream.WAIT))
            except Exception:  # noqa: BLE001  — the local copy's answer stands
                pass
        return 200, "application/json", json.dumps({"key": key, "ts": ts or None})
    if what in _LOCALE_READS and (locale := _words.asked(params)) is None:      # `locale=en|ko` on the reads that carry item text (service/client_words.py)
        return 400, "text/plain", _words.REFUSAL
    if what == "items":
        with _passmemo.scope():         # each row asks for its contact, which reads the board roster: built once for the read
            return _in_locale(_client_items(str(params.get("key") or "")), locale, ("next",))
    if what == "involved":              # the open items a session is the contact of or an observer on, newest write first (client.py get involved <session>)
        with _passmemo.scope():         # its contact lookup asks for the session roles once per open item: built once for the read
            return _in_locale(_client_involved(str(params.get("key") or "")), locale, ())
    if what == "asks-named":            # the standing asks the session wrote or moves that a message which reached it since its turn began names (service/ask_named.py; the end-of-turn board question)
        return _ask_named._client_asks_named(str(params.get("key") or ""), str(params.get("since") or ""))
    if what == "item-facts":
        with _passmemo.scope():         # as for `items`
            return _client_item_facts(str(params.get("key") or ""), str(params.get("ids") or ""))
    if what == "item-record":           # one item's stored record, as the file holds it (client.py get item-record <id>)
        return _client_item_record(str(params.get("key") or ""))
    if what == "open-records":          # the stored records of the open items a session moves or is named on (client.py get open-records <session>)
        return _client_open_records(str(params.get("key") or ""))
    if what == "anchors-record":        # the anchors map as its file holds it (client.py get anchors-record)
        return _client_anchors_record()
    if what == "answer":                # a script reads the owner's latest board answer on an item (client.py get answer <board name>#N)
        return _handover._client_answer(str(params.get("key") or ""), _words.Words(locale))
    if what == "notice":                # a script reads what the router did with a notice (client.py get notice <id>): the text get(item_id=<id>) shows
        nid = _hooks().notice_asked("notice " + str(params.get("key") or "").strip())
        if not nid:
            return 400, "text/plain", "key = a notice id: the twelve hex characters a message to a project returns (\"notice a1b2c3d4e5f6\"; six on an older notice)"
        try:
            return 200, "text/plain; charset=utf-8", _hooks().notice_report(nid)
        except ToolError as e:
            return 404, "text/plain", str(e)
    if what == "consents":              # the items whose consent is state A for a member (?member=<name>): what that member's personal board watches (service/consent_list.py)
        return _consent_list.payload(params)
    if what == "your-move":             # the owner's whole Your move group, the home page's own list with no cap (client.py get your-move)
        with _passmemo.scope():         # with the queue rule on, the group asks for the session roles once per item an agent moves: built once for the read
            return _in_locale(_client_your_move(_first_only()), locale, ("ask",))
    if what == "test-items":            # the explicit list of the test items, which no other list shows (client.py get test-items)
        return _client_test_items()
    if what == "holds":                 # the open items on hold whose hold names no reason: read only, each mover releases its own
        return 200, "text/plain; charset=utf-8", _hooks().holds_report(locale=locale)
    if what == "inbox-holds":           # what is held on sessions' inboxes (fleet/inbox_holds.py): {holds: [{kind, key, origin, since, expires}]}, one key's with ?key=
        got = _inbox_holds.listing(str(params.get("key") or "").strip())
        if _held():
            got["holds"] = [h for h in got["holds"] if _scope.own(h["key"])]
        return 200, "application/json", json.dumps(got, ensure_ascii=False)
    if what == "inbox-waiting":         # does a line wait for this session (?key=<name>[,<transcript id>]): {keys, hub, msg, waiting, held}; held or not it counts
        keys = [k.strip() for k in str(params.get("key") or "").split(",") if k.strip()]
        if not keys or len(keys) > 20:
            return 400, "text/plain", "key = the session's name, or its name and transcript id separated by a comma"
        if _scope.board_held() and not _scope.takes_every(_scope.CALLER.get(), keys):      # the whole call, so a key of another's is never half answered
            return 403, "text/plain", "key = sessions this machine takes lines for"
        asked = [k for k in keys if _scope.own(k)] if _held() else keys
        return 200, "application/json", json.dumps({**_inbox_holds.waiting(asked), "keys": keys}, ensure_ascii=False)
    if what == "requests":              # the items filed from a handoff message, open and lately closed (service/request_item.py)
        hours = str(params.get("done_hours") or "24")
        if not re.fullmatch(r"[0-9]{1,6}", hours):
            return 400, "text/plain", "done_hours = whole hours a closed item stays listed (24 by default, 168 at most)"
        from stackshot.service import request_item as _request_item   # imported at use: request_item reads this module's mover label
        with _passmemo.scope():         # each row's mover reads the session roles: built once for the read
            return 200, "application/json", json.dumps(_request_item.listing(int(hours), _words.Words(locale), _first_only()), ensure_ascii=False)
    if what == "for-you":               # the For you list: {"generated", "rows": newest first}
        return 200, "application/json", json.dumps(_words.localize_for_you(_fy.payload(), _words.Words(locale)), ensure_ascii=False)
    return 404, "text/plain", _no_such_read()


def _json_file(path: Any) -> Any:
    """A state file's JSON, None when it is absent or unreadable (a half-written file never is: the writers rename a finished one into place)."""
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _projects_record() -> Any:
    """The project record as published (projects.json, parsed, nothing else done to it), None when it is absent or does not read. `state-files` carries this value as `projects` and `projects-record` answers it alone.
    A held caller gets this board's own published file instead, the one with no other board's entries merged in."""
    path = _prj.published_path()
    return _json_file(path.with_name(_prj.OWN_FILE) if _held() else path)


def _own_roles(text: str) -> str:
    """roles.json with the entries of this board's own agents alone."""
    doc, names = json.loads(text), _scope.own_names()
    return json.dumps({**doc, **{k: {n: v for n, v in (doc.get(k) or {}).items() if n in names} for k in ("sessions", "ids")}}, ensure_ascii=False)


def _own_roster(doc: dict) -> dict:
    """The roster with this board's own agents and projects alone. A drift line can name another board, so none is given."""
    names = _scope.own_names()
    return {**doc, "agents": {n: a for n, a in (doc.get("agents") or {}).items() if n in names},
            "projects": {k: v for k, v in (doc.get("projects") or {}).items() if v.get("board") == doc.get("board")}, "drift": []}


_HELD_MACHINE = ("letter", "fleet", "online", "master", "master_session")      # what of a machine.json a held caller's box mirrors: which machine, and whether it is up


_NO_HOST = "-"      # the `host` a member's box is answered: no hostname, and not empty (the puller takes an answer that names no host for a failed read)


def _own_fleet(fleet: dict) -> dict:
    """The fleet view with this board's own sessions alone: a machine that runs none of them is left out, and a machine's master is named only when it is one of them. For a member who is no admin
    of the instance, a machine that is not the one asking is its letter alone."""
    who = _scope.CALLER.get()
    member = _scope.held_member(who)
    mine_letter = ((_clients.load().get("machines") or {}).get(who.removeprefix(_scope.MACHINE)) or {}).get("letter") if member and who.startswith(_scope.MACHINE) else None
    out = {}
    for letter, v in fleet.items():
        rows = _sr._Index(v["sessions"] or {})
        mine = dict(_scope.own_rows(rows))
        if not mine:
            continue
        machine = {k: x for k, x in (v["machine"] or {}).items() if k in _HELD_MACHINE}      # no CLI version, setup or update record
        for field in ("master", "master_session"):
            if machine.get(field) and not _scope.own(machine[field]):
                machine[field] = ""
        if member and letter != mine_letter:
            machine = {"letter": letter}
        out[letter] = {"machine": machine, "sessions": {sid: {**row, "url": ""} for sid, row in mine.items()}}
    return out


def _client_projects_record() -> tuple[int, str, str]:
    """`projects-record`: exactly the value `state-files` carries under `projects` (the project record, one JSON object), without the other files. 503 when the file is absent, does not read or is no object (never a smaller or empty answer)."""
    rec = _projects_record()
    if not isinstance(rec, dict):
        return 503, "text/plain", f"the project record {_UNREADABLE}"
    return 200, "application/json", json.dumps(rec, ensure_ascii=False)


def _client_agent_listed(params: dict[str, str]) -> tuple[int, str, str]:
    """`agent-listed?key=<name>`: the exit code and line `pages.py agent-listed <name>` gives on the server box, as {"code", "line"}. 400 no name."""
    name = str(params.get("key") or "").strip()
    if not name:
        return 400, "text/plain", "agent-listed takes key=<session name>"
    from stackshot.projects import pages
    code, line = pages.agent_listed(name)
    return 200, "application/json", json.dumps({"code": code, "line": line}, ensure_ascii=False)


def _client_project_fields(params: dict[str, str]) -> tuple[int, str, str]:
    """`project-fields?key=<project>` or `?all=1`: what `stackshot projects fields <project> | --all` prints on the server box, for the command on another box. 404 no such project, 503 the registry or the record does not read."""
    code, out = _prj.read_fields(None if params.get("all") else str(params.get("key") or ""), own_only=_held())
    if code:
        return (404 if code == 1 else 503), "text/plain", str(out)
    return 200, "application/json", json.dumps(out, ensure_ascii=False, sort_keys=True)


def _client_roster() -> tuple[int, str, str]:
    """`roster`: the roster of the board the client addresses, the published roster.json as the file holds it ({schema, generated, board, agents, projects, drift}). 503 when it is not there after one sync, does not read or is no object."""
    if not ROSTER.exists():
        _roster_sync_safe()
    rec = _json_file(ROSTER)
    if not isinstance(rec, dict):
        return 503, "text/plain", f"the roster {_UNREADABLE}"
    return 200, "application/json", json.dumps(_own_roster(rec) if _held() else rec, ensure_ascii=False)


def _state_files() -> tuple[int, str, str]:
    """`get state-files` -> {host, generated, projects, fleet, versions, advertised_commit}: the server's published files as a box that does not run the server needs them in its own
    state folder. `projects` is projects.json, `fleet` is {letter: {machine, sessions}} (clients/fleet/<letter>/machine.json and sessions.json, a letter only when both read), `versions` is
    site/versions.json and `advertised_commit` the text of clients/advertised-commit; one that is not there is null (or "" for the commit), never an empty stand-in. `host` is the server's
    own hostname: the puller writes nothing on the box that carries it. roles.json is `get roles`. Read only; the machine token the route checks is the gate. A held caller
    gets this board's own projects and sessions alone and no `versions` (the instance's machine list, the admin's in the web panel too). A member who is no admin of the instance gets no hostname in `host`,
    the name and online state of the asking machine alone, and of any other machine its letter."""
    broken = set(_fleet.sessions_unreadable())
    fleet = {L: {"machine": _fleet.read(L, "machine"), "sessions": _fleet.read(L, "sessions")} for L in _fleet.letters() if L not in broken}
    held = _held()
    if held:
        print(f"state-files: machine details withheld from {_scope.CALLER.get()!r}", file=sys.stderr, flush=True)
        fleet = _own_fleet(fleet)
    try:
        sha = _cfg.state("clients", "advertised-commit").read_text(encoding="utf-8").strip()
    except OSError:
        sha = ""
    out = {"host": _NO_HOST if _scope.held_member(_scope.CALLER.get()) else socket.gethostname(), "generated": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
           "projects": _projects_record(), "fleet": {L: v for L, v in fleet.items() if v["machine"]},
           "versions": None if held else _json_file(_cfg.state("site", "versions.json")), "advertised_commit": sha}
    return 200, "application/json", json.dumps(out, ensure_ascii=False)


def _wait_fields(gid: str, it: dict[str, Any], ctx: "_agents._WaitCtx") -> dict[str, Any]:
    """The wait fields on an item as the items API carries them (the web board and the fleet tool read them): mover {kind, who, via?}. The fields that
    carried a computed expected-by time stay in the answer so that a reader written against them does not break, always empty (expected_by null, wait "",
    overdue null): they go in a later release."""
    try:
        mv = dict(ctx.mover(gid, it))
    except Exception:  # noqa: BLE001  — a reading that fails never fails the list
        return {}
    if mv.get("kind") == _wt.OWNER_KIND:
        mv["kind"] = _cfg.owner_mover_kind()      # [items_api] owner_mover_kind: the word a reader of the API matches for the owner's move ("legacy" by default, or "owner")
    elif mv.get("kind") == "session":
        mv["who"] = _sr._session_label(str(mv.get("who") or "")) or str(mv.get("who") or "")
    if mv.get("via"):
        mv["via"] = _gh.shown(str(mv["via"]))
    return {"mover": mv, "expected_by": None, "wait": "", "overdue": None}


_ROLE_MOVER, _ROLE_THEN, _ROLE_NEEDS = "mover", "then", "needs"     # the values of a client items row's `roles` (pages.py words them)


_VIEW_TTL = 30.0        # s: the longest a board view is served whatever else holds. A backstop only: the files are in the stamp, the dates the rows read in `valid_until` (`_next_edge`, `_clock_edge`) and the queue map is compared at each read; no input is left to this bound
_VIEW_FRESH_NS = 200_000_000   # a file written within this long before its stamp is read could be written again with the same stamp: such a view is never taken to hold
_VIEW_KEYS_MAX = 512    # the answers kept per view, one per asking session; a view that has this many serves the others without keeping them
VIEW_WAIT_S = 0.2       # s: the longest an ask waits for the look made after it arrived before it is answered from the kept view (`_kept_answer`)
VIEW_COLD_WAIT_S = 5.0  # s: the longest it waits in all when the kept view may not answer or there is none; a caller gives up at 6 s
VIEW_WAITERS_MAX = 8    # the asks that may wait past `VIEW_WAIT_S` at once, so that waiting never takes all the route's worker threads: one over this is told at once that the items cannot be read
VIEW_FAILED_MAX_AGE_S = 120.0  # s: while the latest look failed, the oldest kept view an ask is answered from, counted from when its read began
_OVERLAY_MAX = 128      # item files this process wrote since the kept view was read that an ask reads itself; with more the view is not answered from
_VIEW_BUILD = threading.Lock()      # held by the thread that looks, for the length of one look (`_make_looks`); no ask takes it
_VIEW: dict[str, "_ItemsView | None"] = {"v": None}
_LOOK_FAILED = {"v": False}                          # did the latest look that ended fail
_WAITERS = threading.BoundedSemaphore(VIEW_WAITERS_MAX)
_EDGE_FIELDS = ("until", "wake", "ask_by")      # the metadata fields that hold a date the model, the dated-wait rule or a relay's ask-by day reads against the clock


def _board_stamp() -> tuple[frozenset, int]:
    """(what the items view stands on, the newest mtime of it in ns). The stat of every item file and every file of the store (the registry, anchors, project record: `name, mtime_ns, size, inode`),
    the fleet view's machine and session files, and the signature of the session registry as the registry's own cache holds it (`sessions_registry.signature`: the registry trusts its look at its directory for a
    second, and a view must not stand on a newer one than the reads it is built from go through). A file added, removed, rewritten or replaced reads as another stamp; a file the readers never open is not looked at.
    Never raises."""
    parts: list[tuple] = []
    newest = 0

    def files(d: Any, tag: str, keep: Any) -> list[str]:
        nonlocal newest
        subdirs: list[str] = []
        try:
            with os.scandir(d) as it:
                for e in it:
                    n = e.name
                    if n[:1] == ".":
                        continue
                    try:
                        if e.is_dir():
                            subdirs.append(n)
                            continue
                        if not keep(n):
                            continue
                        st = e.stat()
                    except OSError:         # gone between the listing and the stat: the next stamp lists it again
                        continue
                    parts.append((tag, n, st.st_mtime_ns, st.st_size, st.st_ino))
                    newest = max(newest, st.st_mtime_ns)
        except OSError:
            parts.append((tag, None))
        return subdirs

    letters = lambda names: [n for n in names if len(n) == 1 and n.isalpha()]
    for L in letters(files(_store.STORE, "store", lambda n: n.endswith(".json"))):
        files(_store.STORE / L, "store/" + L, lambda n: n.endswith(".json"))
    for L in letters(files(_fleet.FLEET_DIR, "fleet", lambda n: False)):
        files(_fleet.FLEET_DIR / L, "fleet/" + L, lambda n: n in ("machine.json", "sessions.json"))
    try:
        sig = _sr.signature()
    except Exception:  # noqa: BLE001
        sig = None
    parts.append(("registry", sig))
    for f in sig or ():
        newest = max(newest, f[2] or 0)
    return frozenset(parts), newest


def _next_edge(m: dict[str, Any], now: float, soon_s: float) -> float | None:
    """The first instant after `now` at which a date of an item (`_EDGE_FIELDS`) can change what a row of it says: the date itself, read as a wake (the start of the day or the minute) and as a due day (the end of
    the day), and `soon_s` before it, where a doing item's wake stops being far enough ahead to read as a wait (dated_wait.of and held_wait). None when the item holds no such date."""
    edge: float | None = None
    for k in _EDGE_FIELDS:
        v = m.get(k)
        if not v:
            continue
        for e in (_wt.wake_epoch(v), _wt.due_epoch(v)):
            for at in ((e, e - soon_s) if e is not None else ()):
                if at > now and (edge is None or at < edge):
                    edge = at
    return edge


def _clock_edge(now: float) -> float:
    """The first instant after `now` at which the clock alone, with no file written, changes an answer, for every input the rows read except the items' own dates: the next midnight in the instance zone (the
    dated-wait rule reads a step's day against today), the moment a session that is gone leaves the fleet's grace (its name stops resolving: fleet.by_name), and the moment the session registry stops standing in for
    a file that does not read (its `stale_until`). An item whose date cannot be read drops the view at once (in `_items_pass`: that input's own bound is now, so that board is built at every read, as the per-read path did). The queue
    map (a mover's second item quiet for an hour) has no edge here: its own cache renews it every `_QUEUE_TTL` seconds and `_ItemsView.holds` compares the view's copy with the map at each read."""
    zone = _cfg.tz()
    edge = dt.datetime.combine(dt.datetime.fromtimestamp(now, zone).date() + dt.timedelta(days=1), dt.time(), zone).timestamp()
    grace = _lv.grace()
    for r in _fleet.sessions().values():
        t = _lv.ts(r.get("gone")) if isinstance(r, dict) and r.get("gone") else 0.0
        if t and now < t + grace < edge:
            edge = t + grace
    su = _sr.load().stale_until
    if su != float("inf"):
        edge = min(edge, now + max(0.0, su - time.monotonic()))
    return edge


class _ItemsView:
    """The board read once for every asking session: per open item its parsed file and the identities of who moves it, who takes it after the answer and who its needs name (the part that asks
    nothing of the asker), the fleet's names as they were then, the queue map the rows read and each item's row. `body_for(key)` is one session's answer. Nothing in it depends on who asks: the thread that
    reads it has no caller, and what a caller may see is narrowed from the answer on its way out (web/routes/client_api.py).
    `valid_until` is the first instant the clock alone changes an answer (`_next_edge`, `_clock_edge`); the view does not hold from then on. `seq` is the store's write count when its read began."""
    __slots__ = ("stamp", "at", "seq", "nm", "ctx", "entries", "rows", "bodies", "queue", "queue_on", "cfg", "valid_until", "sc", "settled")

    def __init__(self, stamp: frozenset, at: float, seq: int, nm: Any, ctx: Any, entries: list, queue: dict[str, str], queue_on: bool, valid_until: float) -> None:
        self.stamp, self.at, self.seq, self.nm, self.ctx, self.entries, self.queue, self.queue_on, self.valid_until = stamp, at, seq, nm, ctx, entries, queue, queue_on, valid_until
        self.cfg = _cfg.CFG
        self.rows: dict[str, dict[str, Any]] = {}
        self.bodies: dict[str, str] = {}
        self.sc: tuple[dict, dict, dict] | None = None      # the registry, id file and marks the rows' group is read from, taken at the first row
        self.settled = True      # no file it stands on was a moment old when it was read (`_VIEW_FRESH_NS`)

    def holds(self, stamp: frozenset, now: float) -> bool:
        """Is this view what the per-read path would answer now: the files it stands on are as they were and were not a moment old, the running config is the one it was built under, no date it read has come, it is
        younger than `_VIEW_TTL`, and the queue map the rows read (a derived reading of the board that its own cache renews every few seconds, `_queue_map`) is the map now."""
        from stackshot.service import audit_ticks as _audit_ticks
        return (self.settled and self.stamp == stamp and self.cfg is _cfg.CFG and 0 <= now - self.at < _VIEW_TTL and now < self.valid_until
                and (not self.queue_on or self.queue == _audit_ticks._queue_map()))

    def row(self, gid: str, p: Any, it: dict[str, Any]) -> dict[str, Any]:
        """The session-free part of an item's row (everything but `roles` and `role`), built once per view: by the look that reads it, else (a row that failed there) by the ask that lists it."""
        r = self.rows.get(gid)
        if r is None:
            if self.sc is None:
                self.sc = _scope_ctx()
            r = self.rows[gid] = _item_row(gid, p, it, self.ctx, self.queue, self.sc)
        return r

    def to_read_over(self) -> "list[Any] | None":
        """The item files to read over this view for it to say what the board holds now: the ones this process wrote since its read began. None when that does not do it: the view was built from a file written a
        moment before (`settled`) or under another config, a date it read has come, a file it stands on is not as it was and is none of those writes, or the writes cannot be told or are more than `_OVERLAY_MAX`.
        The view's age is no part of it. The queue map is not compared: a row's `list` alone reads it, and working it out may read the whole board."""
        if not (self.settled and self.cfg is _cfg.CFG and self.at <= time.time() < self.valid_until):
            return None
        stamp = contextvars.Context().run(_board_stamp)[0]      # as the thread that looks takes it
        paths = _store.written_since(self.seq)      # asked after the stamp: a write between the two is read over the view as well
        if paths is None or len(paths) > _OVERLAY_MAX:
            return None
        told = {("store/" + p.parent.name, p.name) for p in paths if p.parent.parent == _store.STORE}
        return paths if all(e[:2] in told for e in self.stamp ^ stamp) else None

    def written_over(self, paths: list[Any]) -> "dict[str, tuple | None]":
        """The items of `paths` (`to_read_over`) as their files hold them now: gid -> its entry as `entries` holds one, None for one that is no open item with anyone on it any more. With any of them, every item of the
        view that waits on another (`after`) is read again too: its row and its mover read the other's file."""
        if paths:
            paths = paths + [p for _gid, p, it, *_on in self.entries if _after_of(meta_of(it))]
        over: dict[str, tuple | None] = {}
        ids = _identities(self.nm)
        for p in paths:
            letter = p.parent.name
            if p.parent.parent != _store.STORE or len(letter) != 1 or not p.stem.isdigit():
                continue
            gid = letter + p.stem
            over[gid] = None
            rec, _why = _raw_record(p)
            if rec is None or _store.is_test(rec):
                continue
            _as_current(rec)
            if is_open(rec):
                over[gid] = _entry(gid, p, rec, ids)
        return over

    def selected(self, k: str, over: dict[str, "tuple | None"]) -> list[tuple[str, Any, dict[str, Any], list[str], bool]]:
        """The one rule of which open items a session is asked about: [(gid, path, item, roles, named in needs)] of every item the session moves, takes after the answer (`then`) or is named on in its needs,
        in the store's order, with `over` (`written_over`) in place of what the view holds of those items. `items` rows and `open-records` both read it."""
        entries = self.entries
        if over:
            by_gid = {e[0]: e for e in entries}
            for gid, e in over.items():
                if e is None:
                    by_gid.pop(gid, None)
                else:
                    by_gid[gid] = e
            entries = sorted(by_gid.values(), key=lambda e: (e[0][0], int(e[0][1:])))      # the store's order
        nm = self.nm
        me = {k, _anc.canonical(k, nm)}
        me |= {nm.get(x, "") for x in list(me)}
        me.discard("")
        out = []
        for gid, p, it, mover_ids, then_ids, linked_ids in entries:
            is_mover, is_then, linked = bool(mover_ids & me), bool(then_ids & me), bool(linked_ids & me)
            if not (is_mover or is_then or linked):
                continue
            out.append((gid, p, it, ([_ROLE_MOVER] if is_mover else []) + ([_ROLE_THEN] if is_then else []) + ([_ROLE_NEEDS] if linked else []), linked))
        return out

    def body_for(self, k: str, over: dict[str, "tuple | None"]) -> str:
        """The `items` answer for the session `k`. Kept per key only with nothing laid over the view; a row of a written item is read now and never kept in it."""
        hit = None if over else self.bodies.get(k)
        if hit is not None:
            return hit
        out = []
        for gid, p, it, roles, linked in self.selected(k, over):
            row = _item_row(gid, p, it, _agents._WaitCtx(time.time()), self.queue, self.sc) if gid in over else self.row(gid, p, it)
            out.append({**row, "roles": roles, **({"role": "agent"} if linked else {})})
        body = json.dumps({"items": out}, ensure_ascii=False)
        if not over and len(self.bodies) < _VIEW_KEYS_MAX:
            self.bodies[k] = body
        return body


def _identities(nm: Any) -> Any:
    """`ids(who)`: the identities a session may be asked by (the stored form and what it resolves to in the names `nm`), each resolved once."""
    canon: dict[str, frozenset] = {}

    def ids(who: str) -> frozenset:
        r = canon.get(who)
        if r is None:
            r = canon[who] = frozenset({who, _anc.canonical(who, nm)})
        return r
    return ids


def _entry(gid: str, p: Any, it: dict[str, Any], ids: Any) -> "tuple | None":
    """An open item as a view holds it, (gid, path, item, mover, then, named in needs), the last three as identities; None when nobody is on it."""
    linked_ids = frozenset().union(*[ids(ag) for ag in _needs_sessions(meta_of(it))])      # named in its needs
    mv_, alive_ = _item_read._item_mover_model(dict(it, gid=gid))
    mover_ids = ids(mv_) if (alive_ and mv_ and not _members.is_member(mv_)) else frozenset()      # the item's mover, by its needs, its stored mover or the project's default (builder, else -main agent)
    th_ = _then_label_raw(dict(it, gid=gid))
    then_ids = ids(th_) if th_ else frozenset()
    return (gid, p, it, mover_ids, then_ids, linked_ids) if (mover_ids or then_ids or linked_ids) else None


def _items_pass(stamp: frozenset) -> _ItemsView:
    """One scan of the store for every session: each open item's file is read once, its mover, `then` and the sessions its needs name are resolved to the identities a session may be asked by, the first instant
    a date of the board changes an answer is worked out (the item's own dates and the clock's: `_next_edge`, `_clock_edge`) and each row is built, so that an ask builds none."""
    from stackshot.service import audit_ticks as _audit_ticks
    seq = _store.writes()      # before the first read: a write from here on is laid over the view by the ask that reads it (`written_over`)
    with _passmemo.scope():         # each row asks for its contact, which reads the board roster: built once for the read
        nm = _anc.names()
        now = time.time()
        queue_on = _queued.enabled()
        queue = dict(_audit_ticks._queue_map()) if queue_on else {}     # read once, as the rows are built from it (the per-read path read it at each row)
        ctx = _agents._WaitCtx(now)                # every open item has a mover, listed whatever wait it is in
        ids = _identities(nm)
        soon_s = _wt.dated_wait_min_hours() * 3600.0
        edge = _clock_edge(now)
        entries = []
        for gid, p, it in _open_items():
            try:
                e = _next_edge(meta_of(it), now, soon_s)
            except Exception:  # noqa: BLE001  — a date that cannot be read drops the view at once: it is built again at the next read
                e = now
            if e is not None and e < edge:
                edge = e
            entry = _entry(gid, p, it, ids)
            if entry:
                entries.append(entry)
        view = _ItemsView(stamp, now, seq, nm, ctx, entries, queue, queue_on, edge)
        for gid, p, it, *_on in entries:
            try:
                view.row(gid, p, it)
            except Exception:  # noqa: BLE001  — one row that cannot be built fails the asks that list it, which build it again, not every ask
                pass
        return view


class _Look:
    """One look at the store on behalf of every ask that joined it before it began: the view it found or built, or why it failed."""
    __slots__ = ("done", "view", "error")

    def __init__(self) -> None:
        self.done = threading.Event()
        self.view: _ItemsView | None = None
        self.error: Exception | None = None


class _NotRead(Exception):
    """No view to answer from: the look is still going after the wait, was not waited for or failed, and no kept view may answer."""


_LOOK_JOIN = threading.Lock()                       # guards the two below, for a few instructions
_NEXT_LOOK: dict[str, _Look | None] = {"v": None}   # the look that has not begun yet, which an ask arriving now joins
_LOOKER: dict[str, threading.Thread | None] = {"v": None}      # the one thread that makes the looks, while there is one to make


def _ask_look() -> _Look:
    """The look that has not begun yet, with the thread that makes it running. An ask joins it, so a burst costs at most the look under way and one after it, also while the board is being written, and no
    look that began before an ask is taken as its answer within the wait."""
    with _LOOK_JOIN:
        look = _NEXT_LOOK["v"]
        if look is None:
            look = _NEXT_LOOK["v"] = _Look()
        t = _LOOKER["v"]
        if t is None or not t.is_alive():
            t = threading.Thread(target=contextvars.Context().run, args=(_make_looks,), name="client-items-look", daemon=True)      # an empty context: no asker's identity or language in what every asker shares
            t.start()
            _LOOKER["v"] = t
    return look


def _make_looks() -> None:
    """The looks asked for, one at a time, until none is."""
    while True:
        with _VIEW_BUILD:
            with _LOOK_JOIN:
                look, _NEXT_LOOK["v"] = _NEXT_LOOK["v"], None
                if look is None:
                    _LOOKER["v"] = None
                    return
            try:
                look.view = _current_view()
            except Exception as e:  # noqa: BLE001  — the asks of this look get the failure; a kept view stays
                look.error = e
                print(f"client items: the board was not read: {type(e).__name__}", file=sys.stderr, flush=True)
            finally:
                _LOOK_FAILED["v"] = look.view is None
                look.done.set()


def _current_view() -> _ItemsView:
    """The kept view while it holds (`_ItemsView.holds`), else one new scan; on the thread that looks. A write by any process shows in the stamp (each file's name, mtime, size and inode). The stamp is read before the scan,
    so a write during the scan reads as a change at the next look. A view built from a file written within `_VIEW_FRESH_NS` of that read is kept but never taken to hold."""
    stamp, newest = _board_stamp()
    v = _VIEW["v"]
    if v is not None and v.holds(stamp, time.time()):
        return v
    t_ns = time.time_ns()
    v = _items_pass(stamp)
    v.settled = t_ns - newest >= _VIEW_FRESH_NS
    _VIEW["v"] = v
    return v


def _kept_answer() -> "tuple[_ItemsView, dict, float] | None":
    """The kept view with this process's later writes to lay over it and when its read began, while that says what the board holds now (`_ItemsView.to_read_over`), however old it is: an age limit would refuse every
    ask of a board read that takes longer than the wait and is asked for more seldom than the limit. None with no view, when something else changed, and after a failed look once the view is older than
    `VIEW_FAILED_MAX_AGE_S`."""
    v = _VIEW["v"]
    if v is None or (_LOOK_FAILED["v"] and time.time() - v.at > VIEW_FAILED_MAX_AGE_S):
        return None
    paths = v.to_read_over()
    return None if paths is None else (v, v.written_over(paths), v.at)


def _aged(body: str, taken: float) -> str:
    """A kept view's answer with `taken`, when the read it is answered from began: the reader's measure of how old the rows are."""
    return json.dumps({**json.loads(body), "taken": taken}, ensure_ascii=False)


def _items_view() -> "tuple[_ItemsView, dict, float | None]":
    """(the view this ask is answered from, the items written since it was read to lay over it, when a kept view's read began: None for the view of a look made after the ask). The ask asks for such a look, which
    starts a new read on the thread that looks as soon as the board is not as the kept view has it, and waits `VIEW_WAIT_S` for it: in time, that look's view as it is; else the kept view if it may answer
    (`_kept_answer`) while the look goes on behind. Else it waits, `VIEW_COLD_WAIT_S` in all, as one of `VIEW_WAITERS_MAX` at most. `_NotRead` when no view may answer then: never the old or partial rows."""
    look = _ask_look()
    if not look.done.wait(VIEW_WAIT_S):
        kept = _kept_answer()
        if kept:
            return kept
        if _WAITERS.acquire(blocking=False):
            try:
                look.done.wait(max(0.0, VIEW_COLD_WAIT_S - VIEW_WAIT_S))
            finally:
                _WAITERS.release()
    if look.view is not None:
        return look.view, {}, None
    kept = _kept_answer()      # a read that began before the ask may have ended meanwhile; after a failed look a young view still answers
    if kept:
        return kept
    raise _NotRead from look.error


def _scope_ctx() -> tuple[dict, dict, dict]:
    """(the page registry as the home page holds it, key -> id, the marks by id) that an item's group is read from, taken once for a read or a view (`anchors.scope_ctx`)."""
    return _anc.scope_ctx()


def _item_scope(it: dict[str, Any], sc: tuple[dict, dict, dict]) -> str:
    """An item's group: the scope of the board row its page rolls up to (`anchors.item_scope`, shared with the text renderer's `Board.item_scope`; the home page keeps its own copy of the rule), so it is one of the names in [project_scopes] order."""
    return _anc.item_scope(meta_of(it), *sc)


def _item_row(gid: str, p: Any, it: dict[str, Any], ctx: "_agents._WaitCtx", queue: dict[str, str] | None = None, sc: tuple[dict, dict, dict] | None = None) -> dict[str, Any]:
    """An open item's row of the items list, without the asking session's `roles` and `role`. `sc` is `_scope_ctx()`, read once by the caller that builds many rows."""
    m = meta_of(it)
    try:
        su = float(it.get("state_updated") or 0) or None
    except (TypeError, ValueError):
        su = None
    try:
        up = float(it.get("updated") or 0) or None    # any write, a filing edit too (a priority or subject edit moves only this; an ask-only write on an open item adds the decision need, a state change)
    except (TypeError, ValueError):
        up = None
    st_, st_derived = _states.of(it, lambda i_: _item_read._after_open(meta_of(i_)))     # the item's stored state, or the one derived from its fields (not sent)
    return {"gid": gid, "shown": _gh.shown(gid), "subject": _tl.bare(it.get("subject")), "needs": _hooks().shown_needs(_needs_of(m)),
            **({"state": st_, "state_fields": _states.carry_of(it)} if not st_derived else {}),      # only an item that stores a state carries it: the word an item reads as is not sent
            "contact": _contacts._contact_label(dict(it, gid=gid)),
            "next": str(m.get("next") or ""), "state_updated": su, "confirmed": _hooks().rmod_confirmed_at(it, p),
            "updated": up, "held": _item_read._is_parked(it) or bool(_item_read._after_open(m)) or _basis_wait_of(dict(it, gid=gid)), "list": _item_list(dict(it, gid=gid), queue), **_wait_fields(gid, it, ctx),
            "scope": _item_scope(it, sc or _scope_ctx())}


def _client_items(key: str) -> tuple[int, str, str]:
    """`items?key=<session>`: the open items a session moves, for the end-of-turn board check in
    pages.py. key = the asking session as its hook knows it: a transcript uuid, a cse_ id or a pane name. An item is its own when
    it moves (its needs, its stored mover, or the project's builder, else its -main agent when nothing names one) or takes after the answer (`then`: the creator is no
    one's), or when it names the session in its needs, with role "agent" (the key the hooks have read since an earlier change). Every row carries `roles`: the asking session's live roles on the item, from "mover", "then" and "needs" (named in it); the alive item a session moves without keeping or being named is listed too. One pass over the store serves every session (`_ItemsView`: it holds while the files it stands on, the dates it read against the clock and the queue map are as they were, `_VIEW_TTL` seconds at most), one read of
    the fleet's names, made on a thread of its own. An ask that the pass does not reach in `VIEW_WAIT_S` is answered from the last view, with this process's later item writes read over it, only while nothing else it
    stands on has changed (`_items_view`); such an answer carries `taken`. Else it waits for the pass, `VIEW_COLD_WAIT_S` at most; 503 when that does not end in time, fails, or `VIEW_WAITERS_MAX` asks wait already. Held items, items that wait on an open item (after) and doing items the board lists as waiting for a wake that states its reason (wait_basis) are listed with held: true (the hook skips them). Every row carries `list`: the home page's list the item is in, "your-move", "agents" or "waiting" (home.list_of), the key the fleet tool's items sheet groups by, so it shows the page's three groups; never empty (an item the page cannot place is in "agents", as there)."""
    k = str(key or "").strip()
    if not k or len(k) > 200 or any(c in k for c in "\r\n\t"):
        return 400, "text/plain", "key = the asking session: its transcript uuid, cse_ id or pane name"
    try:
        view, over, taken = _items_view()
    except _NotRead:
        return 503, "text/plain", f"the items {_UNREADABLE}"
    body = view.body_for(k, over)
    return 200, "application/json", body if taken is None else _aged(body, taken)


def _back_on(item: dict[str, Any]) -> str | None:
    """The day a waiting item comes back, "YYYY-MM-DD": the end date the home page's Waiting row shows after "until" (web.home.end_of, the one reader the row and its sort use), on the item model as the board displays it.
    A stored date is a wall-clock day of the instance's own time zone, with or without a time of day, so its first ten characters are the day and nothing is converted. None when the item is not waiting, its wait ends on no date or
    the reading fails (the queue is not read: a queued item's wait has no date)."""
    try:
        end = _hooks().home_end_of(_model.view(item, _item_read._model_of(item), after_open=lambda i_: _item_read._after_open(meta_of(i_))))
    except Exception:  # noqa: BLE001  — a reading that fails gives no day, never a failed answer
        return None
    return str(end).strip()[:10] if end else None


def _client_involved(key: str) -> tuple[int, str, str]:
    """`involved?key=<session>`: the open items the session is the contact of or an observer on, whoever moves them, newest write first -> {"items": [{shown, subject, url, mover, contact, observers, list, held, until, state_updated, updated}]}.
    key = a session as `items?key=` reads it (a transcript uuid, a cse_ id, a pane name or a permanent id), matched the way that read matches a session: the key and what it resolves to (`anchors.canonical`) against the
    stored name and what that resolves to, so a renamed session is still found. An item matches when its contact (the live one: the stored contact while it is still a front agent, else the project's -main agent, else its lead, as the row's
    `contact` shows it) is the session, or the session is one of its observers (`metadata.observers`); closed items never. A row carries the fields `items` rows carry under the same names and in the same format (`shown`, `subject`,
    `contact`, `list` "your-move" | "agents" | "waiting", `held`, `state_updated`, `updated`: all taken from `_item_row`, so the two reads cannot disagree), `mover` as `item-facts` gives it (the name of whoever the item model says
    moves the item now; for a waiting item who takes it when the wait ends; the owner as the model names him; "" for none: not the `mover` object of an `items` row, the older reading that still names a session for an item the owner moves),
    `url` as `your-move` gives it (the item's page under the board address, the path alone when the instance has none), `observers`, the item's observers by the name each session has now, and `until`, the day a held item comes back
    (`_back_on`; null for an item that is not held, whatever date it stores, and for a held one whose wait ends on no date). The order is the last write first (`updated`, an item that stores none
    by `state_updated`), items of one time in the store's order. No cap, as `items` has none. An unknown session is `{"items": []}`; a blank, over-long or multi-line key is 400, as for `items`. One scan of the store per call, which
    reads the same files and applies the same readers as `_items_pass`; it writes nothing."""
    from stackshot.service import audit_ticks as _audit_ticks
    k = str(key or "").strip()
    if not k or len(k) > 200 or any(c in k for c in "\r\n\t"):
        return 400, "text/plain", "key = the session: its transcript uuid, cse_ id or pane name"
    nm = _anc.names()
    now = time.time()
    me = {k, _anc.canonical(k, nm)}
    me |= {nm.get(x, "") for x in list(me)}
    me.discard("")
    canon: dict[str, frozenset] = {}

    def is_me(who: str) -> bool:
        r = canon.get(who)
        if r is None:
            r = canon[who] = frozenset({who, _anc.canonical(who, nm)})
        return bool(r & me)
    queue_on = _queued.enabled()
    queue = dict(_audit_ticks._queue_map()) if queue_on else {}
    ctx = _agents._WaitCtx(now)
    base = _inst.BOARD_URL.rstrip("/")
    sc = _scope_ctx()
    found: list[tuple[float, dict[str, Any]]] = []
    for gid, p, it in _open_items():
        m = meta_of(it)
        contact = _contacts._contact_of(m, lead=True)
        observers = _observers_of(m)
        if not ((contact and is_me(contact)) or any(is_me(o) for o in observers)):
            continue
        r = _item_row(gid, p, it, ctx, queue, sc)
        names = list(dict.fromkeys(_sr._session_label(o) or o for o in observers))
        row = {"shown": r["shown"], "subject": r["subject"], "url": _gh.item_link(base, gid) or _gh.item_path(gid), "mover": _item_mover_label(dict(it, gid=gid), nm), "contact": r["contact"], "observers": names,
               "list": r["list"], "held": r["held"], "until": _back_on(dict(it, gid=gid)) if r["held"] else None, "state_updated": r["state_updated"], "updated": r["updated"],
               "scope": r["scope"]}
        found.append((float(r["updated"] or r["state_updated"] or 0.0), row))
    found.sort(key=lambda t: -t[0])
    return 200, "application/json", json.dumps({"items": [row for _t, row in found]}, ensure_ascii=False)


def _client_test_items() -> tuple[int, str, str]:
    """`test-items`: every item a proof or a live check made (`create` with test=true), open or closed, newest write first, as JSON: {"items": [{shown, subject, status, project, url, updated}]}. The one list that shows them: the home page, the counts, the brief, board.md, `your-move`, `items` and the audit leave them out."""
    base = _inst.BOARD_URL.rstrip("/")
    rows: list[dict[str, Any]] = []
    for gid, it in sorted(_store.read_items(test=True, must_list=True).items(), key=lambda t: (t[0][0], int(t[0][1:]))):      # the store's order, by number: items written at one time keep it
        if not _store.is_test(it):
            continue
        rows.append({"shown": _gh.shown(gid), "subject": str(it.get("subject") or ""), "status": str(it.get("status") or ""), "project": str((meta_of(it)).get("project") or ""),
                     "url": _gh.item_link(base, gid) or _gh.item_path(gid), "updated": float(it.get("updated") or 0)})
    rows.sort(key=lambda r: -r["updated"])
    return 200, "application/json", json.dumps({"items": rows}, ensure_ascii=False)


def _first_only() -> str:
    """The member a list is narrowed to, "" for no narrowing: the first one, for a board-held token (the page token is the only one that reads these lists, web/member_reach.py) on a board of several."""
    return _members.first_name() if _scope.board_held() and _mgates.many() else ""


def _client_your_move(viewer: str = "") -> tuple[int, str, str]:
    """`your-move`: every open item in the owner's Your move group, whoever the item's session mover is or whether it has one -> {"items": [{shown, subject, url, ask, updated, scope}], "group": {<language code>: <the group's name>}}, the items in the order the home page draws the
    group (the brief's first five lines are the head of the same list). The group is the renderer's own (`Board.your_move`, built on `home_pairs`, the call the home page, board.md and the brief all take their lists from), so
    this read has no selection rule of its own and cannot drift from them. `ask` is the open ask line, "" for an item with none; `updated` is the item's last write in epoch seconds; `scope` is the name of the subsection the home page draws the item in (`Board.item_scope`). No cap: the group is as long as the queue,
    and a row is a few hundred bytes. An empty group is `{"items": [], "group": {...}}`. `group` is the heading the home page draws over the list, in each language of the string table (`your_move_group`, the page's own
    lookup asked once per language); a language with no catalog on the install gets the English text, as the page does."""
    return 200, "application/json", json.dumps({"items": _hooks().rmod_your_move(str(_store.STORE), viewer), "group": _hooks().rmod_your_move_group()}, ensure_ascii=False)


def _then_label_raw(item: dict[str, Any]) -> str:
    """The session id or name an alive item's `then` (stored, else the model's) or a waiting item's post-wake mover names; "" for none or the owner."""
    try:
        mod = _item_read._model_of(dict(item, gid=str(item.get("gid") or item.get("id") or "")))
        who = mod.then if mod.state == _model.ALIVE else ((mod.then if _members.is_member(mod.wait.mover) else mod.wait.mover) if mod.wait else "")      # a waiting item's picker takes the role `then` (or, when he picks it up, the `then` beside him)
    except Exception:  # noqa: BLE001
        who = ""
    return "" if (not who or _members.is_member(who)) else who


def _basis_wait_of(item: dict[str, Any]) -> bool:
    """Is the open item a doing item the board lists as waiting for a wake that states its reason (dated_wait.basis_wait)? The end-of-turn board question skips it like a held one."""
    try:
        return _dw.basis_wait(item, time.time(), lambda i_: _item_read._after_open(meta_of(i_))) is not None
    except Exception:  # noqa: BLE001
        return False


def _item_list(item: dict[str, Any], queue: dict[str, str] | None = None) -> str:
    """Which of the home page's three lists an open item is in, as the wire word: "your-move", "agents" or "waiting" (home.list_of on the model's reading). The home page's own
    rule for an item it cannot place (a failed reading, or a dead one) is Agents at work (home.classify), so the field is never empty: the items sheet groups as the page does."""
    from stackshot.service import audit_ticks as _audit_ticks
    try:
        it = dict(item, gid=str(item.get("gid") or item.get("id") or ""))
        vw = _saidwait.overlay(it, _model.view(it, _item_read._model_of(it), after_open=lambda i_: _item_read._after_open(meta_of(i_))))
        which = _hooks().home_list_of(_queued.overlay(vw, (_audit_ticks._queue_map() if queue is None else queue).get(it["gid"], "")))     # a doing item with a far wake and every step dated is listed as waiting, and one queued behind its mover's other item
    except Exception:  # noqa: BLE001
        which = ""
    return which or _hooks().home_agents()


def _item_mover_label(item: dict[str, Any], names: dict[str, str], who: str | None = None) -> str:
    """The mover as a person reads it; "" for a closed item or when the reading fails. `who` = the mover when the caller has read it already (_item_mover)."""
    try:
        who = _item_read._item_mover(item) if who is None else who
        if not who or _members.is_member(who):
            return who
        return names.get(_anc.canonical(who, names), "") or _sr._session_label(who)
    except Exception:  # noqa: BLE001
        return ""


def _client_item_facts(key: str, ids: str) -> tuple[int, str, str]:
    """`item-facts?key=<session>&ids=g7,g8`: what the end-of-turn check needs about the items a reply's Board lines
    name, so it can note a line about an item the session is neither the mover nor the `then` of nor the linked agent of, or one already closed (a
    session that kept reporting on a closed item). Per known id: status, mover (the mover's name), mover_me (the asking session
    is the mover), mine (the session is its `then`), agent (the item names the session in its needs), project (its metadata.project, for the pane's
    page gate when a portal write's reply did not say it), and for a closed item its close time in words and outcome. An
    unknown id is left out."""
    k = str(key or "").strip()
    if not k or len(k) > 200 or any(c in k for c in "\r\n\t"):
        return 400, "text/plain", "key = the asking session: its transcript uuid, cse_ id or pane name"
    want = [g.strip().lower().replace("#", "") for g in str(ids or "").split(",") if g.strip()][:20]
    if not want or not all(_GID.match(g) for g in want):
        return 400, "text/plain", "ids = item ids, comma-separated (at most 20)"
    nm = _anc.names()
    me = {k, _anc.canonical(k, nm)}
    me |= {nm.get(x, "") for x in list(me)}
    me.discard("")
    out = {}
    sc = _scope_ctx()
    for g in dict.fromkeys(want):
        p = _path(g)
        try:
            with open(p, encoding="utf-8") as f:
                it = json.load(f)
        except Exception:
            continue
        if not isinstance(it, dict):
            continue
        _legacy_needs(it)
        m = meta_of(it)
        mover = _item_read._item_mover(it)
        th_ = _then_label_raw(dict(it, gid=g))
        row = {"status": str(it.get("status") or ""), "shown": _gh.shown(g),
               "mover": _item_mover_label(it, nm, mover), "mover_me": bool(mover and ({mover, _anc.canonical(mover, nm)} & me)),
               "mine": bool(th_ and ({th_, _anc.canonical(th_, nm)} & me)), "agent": any({ag, _anc.canonical(ag, nm)} & me for ag in _needs_sessions(m)),
               "project": str(m.get("project") or ""), "contact": _contacts._contact_label(it), "scope": _item_scope(it, sc)}
        if row["status"] != "open":
            try:
                ts = float(it.get("state_updated") or it.get("updated") or 0)
            except (TypeError, ValueError):
                ts = 0.0
            if ts:
                row["closed"], row["closed_words"] = ts, _hooks().rmod_when_words(dt.datetime.fromtimestamp(ts, _hooks().zone()))
            if m.get("outcome"):
                row["outcome"] = str(m["outcome"])
        out[g] = row
    return 200, "application/json", json.dumps({"items": out}, ensure_ascii=False)


PAGE_FACTS = ("shown", "status", "mover", "project")


def _page_item_facts(ids: list[str], viewer: str) -> tuple[int, dict[str, Any] | str]:
    """`item-facts?ids=g7` as the page token gets it at the board's own name: one id, the PAGE_FACTS fields of its row and no other. It takes no `key`, so none a caller sends changes the
    answer. With a `viewer` (a member's name) an item that is another member's alone is left out, as an unknown id is (request_item.shown_to)."""
    if len(ids) != 1 or "," in ids[0]:
        return 400, "ids = one item id"
    with _passmemo.scope():         # as for `items`
        status, _, body = _client_item_facts("page", ids[0])
    if status != 200:
        return status, body
    from stackshot.service import request_item as _request_item   # imported at use: request_item reads this module's mover label
    return 200, {"items": {g: {f: row[f] for f in PAGE_FACTS} for g, row in json.loads(body)["items"].items() if not viewer or _request_item.shown_to(_load(g), viewer)}}


_RECORDS_MAX = 300              # open-records: at most this many records in one answer
_RECORDS_BYTES = 4_000_000      # open-records and anchors-record: …and at most about this many bytes of JSON; past either, `truncated` is true and the rest is left out
_UNREADABLE = "cannot be read right now"


def _raw_record(p: Any) -> tuple[dict[str, Any] | None, str]:
    """An item file as the store holds it, parsed and nothing else done to it (no legacy read-through, nothing derived) → (record, ""), (None, "missing") when there is no such file,
    (None, "unreadable") when it is there and does not read or is no object."""
    try:
        with open(p, encoding="utf-8") as f:
            rec = json.load(f)
    except FileNotFoundError:
        return None, "missing"
    except (OSError, ValueError):
        return None, "unreadable"
    return (rec, "") if isinstance(rec, dict) else (None, "unreadable")


def _anchors_file() -> dict[str, Any] | None:
    """The anchors file parsed as it stands: {} when there is none, None when it is there and does not read or is no map (a caller answers 503 then, never a smaller answer)."""
    try:
        with open(_anc.FILE, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _row(gid: str, rec: dict[str, Any], anchors: dict[str, Any]) -> dict[str, Any]:
    """One item as the raw reads give it: `record` the file as it is; `anchors` the anchors that name this item (anchor_scope: from every project's page, each once, with `page` and `pages`; a project-wide
    anchor names no item), the one the model's own readers use."""
    meta = rec.get("metadata") if isinstance(rec.get("metadata"), dict) else {}
    scoped = [{k: v for k, v in a.items() if k != "scoped"} for a in _item_read._scoped_anchors(str(meta.get("project") or ""), gid, anchors)]
    return {"id": gid, "shown": _gh.shown(gid), "record": rec, "anchors": scoped}


def _client_item_record(key: str) -> tuple[int, str, str]:
    """`item-record?key=<item id>`: one item's stored record exactly as its file holds it (subject, status, metadata with its steps, phase, mover and wait fields), open or closed, nothing derived, with the anchors that
    name it. -> {id, shown, record, anchors[, pr_ref]}: `id` the store's id now (an old id of a migrated item is read through the alias map), `shown` how it is written for a person (<board name>#N), `anchors` the
    entries of the anchors file scoped to the item (`[]` for none), `pr_ref` (open item only, and only when the server has its key) the `bx-` name a public pull request puts on a line of its own in its body. 400 for a bad id, 404 for an id that names no item, 503 when the item's file or the anchors file is there and does not read."""
    k = str(key or "").strip()
    if not k or len(k) > 200 or any(c in k for c in "\r\n\t"):
        return 400, "text/plain", "key = an item id as shown: <board name>#<n>, or <letter><n> for an older item"
    try:
        gid = _norm_id(k)
    except ToolError as e:
        return 400, "text/plain", str(e)
    rec, why = _raw_record(_path(gid))
    if why == "missing":
        return 404, "text/plain", f"no item {_gh.shown(gid)}"
    anchors = _anchors_file()
    if rec is None or anchors is None:
        return 503, "text/plain", f"the {'item' if rec is None else 'anchors'} file {_UNREADABLE}"
    row = _row(gid, rec, anchors)
    if rec.get("status") in ("open", "on_hold") and (ref := _pr_link.name_of(gid)):      # the name a public pull request may carry, as `get` shows it; none for a closed item or while the server has no key
        row["pr_ref"] = ref
    return 200, "application/json", json.dumps(row, ensure_ascii=False)


def _client_open_records(key: str) -> tuple[int, str, str]:
    """`open-records?key=<session>`: the stored records of the open items the session moves, takes after the answer or is named on in the needs of: the selection of `items?key=` (the view's `selected`), each as
    `item-record` gives it now (the file as it is, with its anchors), in one call. -> {session, total, truncated, unreadable, items: [{id, shown, record, anchors}]}; `total` is how many open items the session has
    (one that closed since the view was read is not counted), the answer holds at most `_RECORDS_MAX` of them and about `_RECORDS_BYTES` bytes, `truncated` is true when it left some out; `unreadable` lists the
    ids of items whose file stopped reading during this call (left out of `items`; a file corrupt before the call is skipped by the view and is in neither). A closed item is not listed. 503 when the anchors file does not read."""
    k = str(key or "").strip()
    if not k or len(k) > 200 or any(c in k for c in "\r\n\t"):
        return 400, "text/plain", "key = the asking session: its transcript uuid, cse_ id or pane name"
    anchors = _anchors_file()
    if anchors is None:
        return 503, "text/plain", f"the anchors file {_UNREADABLE}"
    try:
        view, over, taken = _items_view()
    except _NotRead:
        return 503, "text/plain", f"the items {_UNREADABLE}"
    sel = view.selected(k, over)
    out: list[dict[str, Any]] = []
    bad: list[str] = []
    size, listed, gone = 0, 0, 0
    for gid, p, _it, _roles, _linked in sel:
        rec, why = _raw_record(p)
        if rec is None or rec.get("status") not in ("open", "on_hold"):         # on_hold: the retired status the reads still take for an open, held item
            if rec is None and why == "unreadable":
                bad.append(gid)
            else:
                gone += 1
            listed += 1
            continue
        row = _row(gid, rec, anchors)
        n = len(json.dumps(row, ensure_ascii=False))
        if len(out) >= _RECORDS_MAX or (out and size + n > _RECORDS_BYTES):
            break
        out.append(row); size += n; listed += 1
    got = json.dumps({"session": k, "total": len(sel) - gone, "truncated": listed < len(sel), "unreadable": bad, "items": out}, ensure_ascii=False)
    return 200, "application/json", got if taken is None else _aged(got, taken)


def _client_anchors_record() -> tuple[int, str, str]:
    """`anchors-record`: the anchors map as its store file holds it ({project key: [{url, items, added, by}]}), nothing derived. -> {anchors, truncated}: `anchors` is {} when the file is not there; past about `_RECORDS_BYTES`
    bytes the projects after that point are left out and `truncated` is true. 503 when the file is there and does not read."""
    data = _anchors_file()
    if data is None:
        return 503, "text/plain", f"the anchors file {_UNREADABLE}"
    out: dict[str, Any] = {}
    size, truncated = 0, False
    for page, entries in data.items():
        n = len(json.dumps(entries, ensure_ascii=False)) + len(str(page))
        if out and size + n > _RECORDS_BYTES:
            truncated = True
            break
        out[page] = entries; size += n
    return 200, "application/json", json.dumps({"anchors": out, "truncated": truncated}, ensure_ascii=False)
