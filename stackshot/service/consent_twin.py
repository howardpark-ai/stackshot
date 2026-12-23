"""consent_twin.py: the twin of a shared item on a member's personal board (`POST /client/consent-twin`, `client.py post consent-twin`).

A shared board never reads a member's own mail or files (model/consent.py). When the member answers A ("my personal board watches"), their personal board reads the member's own source, judges it,
and tells the shared item only a verdict (service/consent_cross.py). To have something to watch with, the personal board keeps one item per shared item: the twin. It waits on the member's own
anchor (the one `GET /client/consents` named), so the personal board's watcher reads that source as it reads any of the owner's, and it holds no text of the source, nor of the shared item.

The body is a closed set of fields and nothing else is read:

    board      the shared board's name (a word: it only labels the pointer)
    item       the shared item, as `get consents` showed it
    anchor     the anchor the shared item's wait stands on, a personal source of this board's member
    source     the source as the member names it (the consent record's `source`)
    condition  what the wait is for (the record's `condition`)
    member     the member the consent is for: this board's one member
    state      "A": the row as `get consents` returned it (this board cannot read the shared record; the shared board stays the authority when a verdict arrives)
    project    the page key of the project on this board that keeps the twin (its front agent owns it)
    sender     who asks: the member, or a session in that member's `[[members]] agents`

The twin is marked `metadata.consent_twin = "<board>#<item>"`: while an open item carries that mark, a repeat call answers it and files nothing (`made` false). A first call is two writes in order:
the anchor goes onto the project's anchors (the anchors tool's add, which a personal-source anchor allows only to the personal board's owner), then the item is created waiting on it. Refused before the first write,
with the store untouched: a field outside the nine, a board that is not personal or has `[consent] enforce_from` unset, a member who is not this board's, a state other than A, an anchor that does not
read the member's own account, a sender who is not the member or one of the member's agents, a project with no page or no front agent. If the create itself is refused by the item gates after the anchor was added (the one failure that can follow the first write), the anchor stays on the project: it is the member's own
anchor, a repeat call adds nothing twice, and removing it is the anchors tool's, not this route's.

A service module: the anchor add (the web layer's tool) and the words of the item (the string table) come in as callables from the route that calls it (`_client_post`); imports point down only."""
from __future__ import annotations

import json
import re
import threading
from typing import Any, Callable

from fastmcp.exceptions import ToolError

from stackshot.anchors import anchors as _anc
from stackshot.core import config as _cfg
from stackshot.core import members as _members
from stackshot.core.store import _item_files
from stackshot.fleet import sessions_registry as _sr
from stackshot.github import ghsync as _gh
from stackshot.projects import projects as _prj
from stackshot.projects.project_registry import _registry
from stackshot.service import consent_ask as _ask
from stackshot.service import consent_cross as _cross
from stackshot.service import create as _create_svc
from stackshot.service import front_turn as _front_turn
from stackshot.service import item_read as _item_read
from stackshot.service import store as _svcstore
from stackshot.service import watching as _watching
from stackshot.service import writes as _writes

FIELDS = ("board", "item", "anchor", "source", "condition", "member", "state", "project", "sender")
MARK = "consent_twin"
ANCHOR_MARK = "consent_twin_anchor"      # on the twin: "added" when the twin put the anchor on the project, "had" when the project listed it already (the end of the consent takes back only an anchor it added)
SOURCE_MAX, CONDITION_MAX = 60, 80
_BOARD = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,39}")
_ITEM = re.compile(r"[A-Za-z]?[0-9]{1,9}")
_ANCHOR = re.compile(r"[A-Za-z0-9][A-Za-z0-9:._/@-]{0,199}")
_LOCK = threading.Lock()
ASK_BY = "2099-01-01"      # the twin waits until its source speaks or the shared item's verdict ends it: no near date
SHAPE = ("body = {board (the shared board's name), item (as get consents showed it), anchor, source (at most " f"{SOURCE_MAX}" " characters), condition (at most " f"{CONDITION_MAX}" " characters), "
         "member (this board's member), state (A), project (a page key of this board), sender (the member, or a session in the member's agents)}, and no other field")

AddAnchor = Callable[[str, str, str], Any]      # (project page key, anchor, who) -> the anchors tool's add; raises ToolError
Words = Callable[..., str]                      # (key, **fields) -> the item's text from the string table


def _refused(why: str, status: int = 400) -> tuple[int, dict[str, Any]]:
    return status, {"error": "Refused: " + why}


def _line(v: Any, name: str, cap: int) -> tuple[str, str]:
    if not isinstance(v, str) or not v.strip():
        return "", f"{name} is a line of text. {SHAPE}"
    one = v.strip()
    if len(one) > cap or any(ord(c) < 32 or ord(c) == 127 for c in one) or any(c in one for c in "<>`[]"):
        return "", f"{name} is one plain line of at most {cap} characters. {SHAPE}"
    return one, ""


def _open_twin(pointer: str) -> str:
    """The id of the open item that carries `pointer` as its twin mark, "" when none (the mark is looked for as text first, so a store of thousands is cheap to scan)."""
    for gid, p in _item_files():
        try:
            with open(p, encoding="utf-8") as f:
                text = f.read()
            if MARK not in text:
                continue
            it = json.loads(text)
        except Exception:  # noqa: BLE001
            continue
        if isinstance(it, dict) and it.get("status") == "open" and str((it.get("metadata") or {}).get(MARK) or "") == pointer:
            return gid
    return ""


def _added_by_a_twin(anchor: str, project: str) -> bool:
    """Is the anchor on `project` one an open twin of it put there (mark "added")? A second twin on the same anchor then carries the mark on, so the last twin to end takes the anchor off."""
    want = _watching.anchor_key(anchor)
    for gid, p in _item_files():
        try:
            with open(p, encoding="utf-8") as f:
                text = f.read()
            if ANCHOR_MARK not in text:
                continue
            it = json.loads(text)
        except Exception:  # noqa: BLE001
            continue
        m = (it.get("metadata") or {}) if isinstance(it, dict) else {}
        if it.get("status") == "open" and m.get(ANCHOR_MARK) == "added" and str(m.get("project") or "") == project and _watching.anchor_key(str(m.get("wait_anchor") or "")) == want:
            return True
    return False


def twin(machine: str, body: dict[str, Any], add_anchor: AddAnchor, words: Words) -> tuple[int, dict[str, Any]]:
    """The route's work → (status, {twin, pointer, project, made}). 200 a twin that exists or was made, 400 a body or a refusal as above, 409 the project has no front agent to keep the twin."""
    if not isinstance(body, dict):
        return _refused("the body is an object. " + SHAPE)
    extra = sorted(str(k) for k in body if k not in FIELDS)
    if extra:
        return _refused(f"not taken: {', '.join(extra)}. " + SHAPE)
    vals: dict[str, str] = {}
    for k in ("board", "item", "anchor", "member", "state", "project", "sender"):
        v = body.get(k)
        if not isinstance(v, str) or not v.strip() or len(v) > 200 or any(ord(c) < 32 or ord(c) == 127 for c in v):
            return _refused(f"{k} is required, one line of text. " + SHAPE)
        vals[k] = v.strip()
    vals["source"], why = _line(body.get("source"), "source", SOURCE_MAX)
    if why:
        return _refused(why)
    vals["condition"], why = _line(body.get("condition"), "condition", CONDITION_MAX)
    if why:
        return _refused(why)
    if not _BOARD.fullmatch(vals["board"]) or not _ITEM.fullmatch(vals["item"]) or not _ANCHOR.fullmatch(vals["anchor"]):
        return _refused("board is a word, item an id as get consents showed it, anchor an anchor id. " + SHAPE)
    if _ask.enforce_from() is None:
        return _refused("[consent] enforce_from is not set on this board, so no consent is asked yet and there is no twin to keep")
    if _cfg.board_kind() != "personal":
        return _refused("this is not a personal board: a twin lives on the member's own board, and a shared board never reads a member's own source")
    me = _members.first()
    person = _members.person_of(vals["member"])
    if person is None or person != me:
        return _refused("member is not this board's member: a twin is kept for the one person this board belongs to")
    if vals["state"] != "A":
        return _refused("state is A: only a consent the member answered A (their personal board watches) has a twin; the shared board stays the authority on it")
    if not _cross._is_member(vals["sender"], me.name):
        return _refused("sender is the member, or a session in the member's agents")
    if not _anc.reads_own_account(_watching.anchor_key(vals["anchor"])):
        return _refused("anchor is not one of the member's own accounts (mail, calendar, drive): only those have a twin")
    try:
        recs = _prj.refs(vals["project"], _registry("projects"))
    except ValueError as e:
        return 503, {"error": f"the project record cannot be read right now, nothing was filed: {e}"}
    if len(recs) != 1:
        return _refused(f"project {vals['project']!r} names {'no page' if not recs else 'more than one page'}: write one page key of this board")
    key = recs[0]["key"]
    pointer = f"{vals['board']}#{vals['item']}"
    with _LOCK:      # the look for the twin and the two writes are one step, so two calls for one shared item make one twin
        found = _open_twin(pointer)
        if found:
            meta = _svcstore._load(found).get("metadata") or {}
            return 200, {"twin": _gh.shown(found), "pointer": pointer, "project": str(meta.get("project") or key), "made": False}
        front = _item_read._front_keepers(key, "consent_twin")
        if not front:
            return 409, {"error": f"no front agent is listed for {key} in {_item_read.FRONT_SRC_OR_PAGE}, so nobody keeps the twin; " + _item_read.FRONT_FIX}
        owner = front[0]
        mover = _sr._session_label(_front_turn.mover_for(key, owner)[0])      # the front agent keeps the twin; while the board's `back` field is set its lead or the back session moves it
        subject = words("consent.twin.subject", source=vals["source"], condition=vals["condition"])
        line = words("consent.twin.line", pointer=pointer)
        have = {_watching.anchor_key(str(e.get("url") or "")) for e in _anc.load().get(key, [])}
        added = _added_by_a_twin(vals["anchor"], key)
        try:
            add_anchor(key, vals["anchor"], me.name)      # the first write: the project lists the anchor, which the wait must stand on
            _writes.TERMINAL_ROW.on = True      # a script's item: it owes no page
            try:
                gid, _reply = _create_svc.create_item(subject=subject, description="- " + line, project=key, owner=owner, next=f"{mover}: wait for {vals['condition']}", mover=mover,
                                                      by=f"{vals['sender']} (a script on a client machine)", wait_kind="anchor", wait_anchor=vals["anchor"], wait_event=vals["condition"],
                                                      ask_by=ASK_BY, extra={MARK: pointer, ANCHOR_MARK: "had" if _watching.anchor_key(vals["anchor"]) in have and not added else "added"})
            finally:
                _writes.TERMINAL_ROW.on = False
        except ToolError as e:
            return 400, {"error": str(e)}
    return 200, {"twin": _gh.shown(gid), "pointer": pointer, "project": key, "made": True}
