"""vm_reads.py: what a read of the client API answers a board-held token (service/member_scope.py `board_held`).

The reads themselves are already narrowed to this board's own rows (service/client_reads.py). Their answer is narrowed once more here: the lists and the project's record carry only the fields named below (a field
added later is withheld until it is named), and every answer loses a person's email address and whatever reads as a key, a token or a sign-in value. A body that cannot be read as what it should be is not sent."""
from __future__ import annotations

import json
import re
from typing import Any

from stackshot.core import passmemo as _passmemo
from stackshot.projects import projects as _prj
from stackshot.service import member_scope as _scope

UNREAD = "cannot be read right now"

_PAGE = ("id", "key", "title", "name", "org", "tags", "type", "status", "scope", "hub", "board", "board_row", "split_from", "updated", "mirror", "session", "role", "name_line", "agent_prefix",
         "agents", "back_agents", "surface_agents", "role_agents", "scoped_agents", "agent_records", "lead_agents", "keeper_agent", "keeper_source", "keeper_problems")
_RECORD = ("id", "key", "title", "name", "type", "hub", "scope", "scope_set", "status", "retired", "listed", "listed_by", "sub_page", "items_30d", "keeper", "keeper_agent", "keeper_source",
           "keeper_problems", "legacy_session", "split_from", "agent_prefix", "agents", "archived", "archive", "live_on")
_AGENT = ("front", "role", "mandate_line", "keeper", "surface", "page_owed")          # one agent of a record
_ROSTER = ("schema", "generated", "board", "agents", "projects", "drift", "fields")
_ROSTER_AGENT = ("board", "kind", "front", "aliases", "projects")
_MEMBERSHIP = ("project", "id", "front", "roles")
_ROLE = ("role", "project", "keeper", "surface", "page_owed", "live", "renamed_to", "id", "board_agent")

_ADDRESS = re.compile(r"(?<![\w.%+-])[A-Za-z0-9][A-Za-z0-9._%+-]*@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
_USERINFO = re.compile(r"(?<=://)[^/\s@\"']+@")
_PARAM = re.compile(r"(?i)([?&#](?:access_|refresh_|id_)?(?:token|key|code|secret|sig|signature|auth|pass|password|invite)=)[^&#\s\"')>]+")
_VALUE = re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{16,}|github_pat_\w{20,}|sk-[A-Za-z0-9_-]{16,}|xox[abeoprs]-[A-Za-z0-9-]{8,}|AKIA[0-9A-Z]{16}|AIza[0-9A-Za-z_-]{30,}"
                    r"|eyJ[\w-]{8,}\.[\w-]{8,}\.[\w-]{8,}|[0-9a-f]{48,})|(?i:\bbearer\s+)[A-Za-z0-9._~+/=-]{16,}")
_FIELD = re.compile(r"(?i)(?:^|_)(?:e?mail|token|secret|password|passwd|credentials?|api_?key|authorization|cookie|signature|sha256|sign_?in|login)(?:_|$)")


def _text(s: str) -> str:
    s = _PARAM.sub(r"\1[removed]", _USERINFO.sub("", s))
    return _VALUE.sub("[removed]", _ADDRESS.sub("[address]", s))


def _clean(x: Any) -> Any:
    """`x` with no email address and no key, token or sign-in value: a field named for one is left out, and one written inside a text is blanked."""
    if isinstance(x, str):
        return _text(x)
    if isinstance(x, dict):
        return {_text(str(k)): _clean(v) for k, v in x.items() if not _FIELD.search(str(k))}
    if isinstance(x, list):
        return [_clean(v) for v in x]
    return x


def clean(doc: dict) -> dict:
    """What `answer` takes out of every read, for a route that answers a board-held token with its own JSON (the page token's item and canvas)."""
    return _clean(doc)


def _only(row: Any, fields: tuple[str, ...]) -> dict:
    return {k: row[k] for k in fields if k in row} if isinstance(row, dict) else {}


def _each(rows: Any, fields: tuple[str, ...]) -> dict:
    return {k: _only(v, fields) for k, v in (rows or {}).items()}


def _record(row: Any, fields: tuple[str, ...]) -> dict:
    """A page's row or a project's record with its named fields, its agents' records with theirs."""
    got = _only(row, fields)
    for key in ("agents", "agent_records"):
        if isinstance(got.get(key), dict):
            got[key] = {n: _only(a, _AGENT) if isinstance(a, dict) else a for n, a in got[key].items()}
    if isinstance(got.get("lead_agents"), list):
        names = _scope.own_names()
        got["lead_agents"] = [n for n in got["lead_agents"] if n in names]
    return got


def _shape(what: str, doc: dict) -> dict:
    if what == "inbox-waiting":      # yes or no: no count of the lines and nothing of the holds
        return {"keys": doc["keys"], "hub": int(bool(doc["hub"])), "msg": int(bool(doc["msg"])), "waiting": bool(doc["waiting"])}
    if what == "registry":
        return {"pages": {k: _record(v, _PAGE) for k, v in (doc.get("pages") or {}).items()}}
    if what == "project":
        return _record(doc, _RECORD)
    if what == "projects-record":
        return {**_only(doc, ("schema", "generated", "by_key")), "projects": {i: _record(r, _RECORD) for i, r in (doc.get("projects") or {}).items()}}
    if what == "roster":
        got = _only(doc, _ROSTER)
        got["agents"] = {n: {**_only(a, _ROSTER_AGENT), "projects": [_only(m, _MEMBERSHIP) for m in (a.get("projects") or []) if m.get("project") in (doc.get("projects") or {})]}
                         for n, a in (doc.get("agents") or {}).items()}
        got["projects"] = _each(doc.get("projects"), ("board", "id"))
        names = _scope.own_names()
        got["fields"] = {k: v for k, v in (doc.get("fields") or {}).items() if v in names}
        return got
    if what == "roles":
        return {**_only(doc, ("generated", "ids")), "sessions": _each(doc.get("sessions"), _ROLE)}
    return doc


@_passmemo.drawing()      # reads only: one build of the roster for all the rows
def answer(what: str, key: str, status: int, ctype: str, body: str) -> tuple[int, str, str]:
    """The answer of the read `what` as a board-held token gets it. `page-ts` says a time only for a page of this board's registry."""
    if status != 200:
        return status, ctype, _text(body)
    try:
        doc = json.loads(body)
        if not isinstance(doc, dict):
            raise ValueError("no object")
        if what == "page-ts" and doc.get("key") not in (_prj.registry() or {}):
            doc["ts"] = None
        return status, "application/json", json.dumps(_clean(_shape(what, doc)), ensure_ascii=False)
    except Exception as e:  # noqa: BLE001 - whatever cannot be narrowed is not sent
        print(f"vm reads: {what} is not sent ({type(e).__name__})", flush=True)
        return 503, "text/plain", f"{what} {UNREAD}"
