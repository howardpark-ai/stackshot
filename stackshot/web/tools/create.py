"""create.py: the `create` tool: a new board item, its text, parameters and the call into the create service."""
from __future__ import annotations

import dataclasses
import inspect
from typing import Annotated, Any, NamedTuple

from fastmcp.exceptions import ToolError
from pydantic import Field

from stackshot.model import model as _model
from stackshot.service import create as _create_svc, gates as _gates, job_alert as _job_alert, released_live as _rlive, wait_fixes as _wait_fixes, writes as _writes
from stackshot.service.create_args import CreateArgs
from stackshot.waits import browser_wait as _browser_wait, wait_list_write as _wlw
from stackshot.web import glossary_line as _glossary
from stackshot.web.auth import oauth as _oauth
from stackshot.web.tools.notes import _off_map_note, _owner_param
from stackshot.web.tools.text import _CHECK_PARAM, _DESCRIPTION_PARAM, _MODEL_PAGE, _MOVER_PARAM, _LINKS_PARAM, _CANVAS_PARAM, _DRAFT_PARAM, _DRAFT_HEAD_PARAM, _ASK_ROWS_PARAM, _HAPPENED_NEW_PARAM, _OPTIONS_PARAM, _STEP_PROOF_PARAM, _THEN_PARAM, _WAIT_EVENT_PARAM, _WAIT_KIND_PARAM, _WAIT_MODE_PARAM, _WAITS_PARAM, _NEXT_PARAM, _ASK_PARAM, _UNTIL_PARAM, _NEEDS_PARAM, _BRIEF_PARAM, _WAIT_ANCHOR_PARAM, _PRIORITY_PARAM, _DUE_PARAM, _lead, load_text, _ADDS

_evwait_preread = None      # set by register: the server's own, looked up at each call
_sender_not_owner = None      # set by register: the server's own, looked up at each call


_T = load_text("create")


_CREATE_DESC = (
    _T.description("create")
)


def stackshot_create(
    subject: str,
    description: _DESCRIPTION_PARAM,
    project: str,
    owner: str = "",
    next: _NEXT_PARAM = "",
    needs: _NEEDS_PARAM = "",
    priority: _PRIORITY_PARAM = "",
    due: _DUE_PARAM = "",
    anchors: list[str] | None = None,
    request_id: str = "",
    owner_name: str = "",
    ask: _ASK_PARAM = "",
    options: _OPTIONS_PARAM = None,
    agent: str = "",
    observers: list[str] | str = "",
    after: list[str] | str = "",
    said: list[dict[str, Any]] | str | None = None,
    check: _CHECK_PARAM = "",
    goal: str = "",
    mover: _MOVER_PARAM = "",
    then: _THEN_PARAM = "",
    wait_kind: _WAIT_KIND_PARAM = "",
    wait_anchor: _WAIT_ANCHOR_PARAM = "",
    wait_event: _WAIT_EVENT_PARAM = "",
    ask_by: str = "",
    until: _UNTIL_PARAM = "",
    sender: Annotated[str, Field(description=_T.param("sender"))] = "",
    draft: _DRAFT_PARAM = "",
    links: _LINKS_PARAM = None,
    canvas: _CANVAS_PARAM = None,
    draft_head: _DRAFT_HEAD_PARAM = None,
    ask_rows: _ASK_ROWS_PARAM = None,
    brief: _BRIEF_PARAM = "",
    happened: _HAPPENED_NEW_PARAM = "",
    step_proof: _STEP_PROOF_PARAM = None,
    wait_reason: str = "",
    contact: str = "",
    waits: _WAITS_PARAM = None,
    wait_mode: _WAIT_MODE_PARAM = "",
    test: Annotated[bool, Field(description=_T.param("test"))] = False,
) -> str:
    who = _oauth._who()
    call, fix_note, gloss_note, owner_note = _prepare(CreateArgs.from_names(locals()), sender)
    with _rlive.reading():      # one write: a [released.repos] checkout its waits name is read once, before the lock, and the gate under it uses that read
        _evwait_preread(call.wait_kind, call.wait_event)      # an event wait's facts (GitHub, git) are read before the item lock, not under it
        for phrase_ in _wlw.event_phrases(call.waits):      # …and those of every event line of a list
            _evwait_preread("event", phrase_)
        with _writes.session_write():
            reply = _create(call) + fix_note + gloss_note + owner_note + _off_map_note(call.owner, call.project)
    return reply + _job_alert.create_line(call.subject, call.description, who)      # after the write and outside its locks: a read of every board's files


class _Prepared(NamedTuple):
    """What the tool settles before the item lock: the call the write gets, and the notes the reply ends with about what was changed in it."""
    call: CreateArgs
    fix_note: str
    gloss_note: str
    owner_note: str


def _prepare(call: CreateArgs, sender: str) -> _Prepared:
    """The tool's gates before the item lock, in their order, on the call as the tool was handed it; `sender` is the tool's own parameter, which becomes the call's `owner`. A refusal is a ToolError."""
    if any(ord(c) < 32 or ord(c) == 127 for c in call.request_id):      # plain text, as the question routes require of theirs
        raise ToolError("request_id = a random string of yours, without control characters")
    owner_note = _owner_param("create", call.owner)           # step 4b: owner is accepted with a note until [model] owner_param_until, then refused
    _sender_not_owner(sender)
    owner = str(sender or "").strip() or str(call.owner or "").strip()    # the creator: the record's keeper
    if not owner:
        raise ToolError("Refused: pass sender=<your own session name or id>: the server records the sender as the item's creator. "
                        f"Say who moves the item with mover=<a session, {_model.member_word()} or the project's background agent>. The item model: {_MODEL_PAGE}.")
    subject, description, gloss_note = _glossary.apply(call.subject, call.description)      # a retired role word with one term is rewritten; one with several is saved as written and the reply names its terms
    fixes: list[tuple[str, str, str]] = []; fix_note = ""
    vals = {"mover": call.mover, "then": call.then}
    words_ = _gates.lazy_said(call.said, owner)
    for f_, v_ in list(vals.items()):
        vals[f_], n_, fx_ = _gates.fix_front_mover(f_, v_, owner, call.project, "", None, words_, "create")       # a front agent gets no hand-off notice: another session's value becomes the project's builder, and the reply says so
        fix_note += n_; fixes += fx_
    call = dataclasses.replace(call, subject=subject, description=description, owner=owner, fixes=fixes, **vals)
    _why_browser = _browser_wait.refusal([call.wait_reason, call.wait_event], sets_wait=bool(call.until.strip() or call.ask_by.strip() or call.after or call.waits or call.wait_kind.strip() or call.wait_event.strip()))      # a wait that waits on a browser being connected (waits/browser_wait.py), before any model is asked
    if _why_browser:
        raise ToolError(_why_browser)
    _gates.gate_self_wait("", owner, next_text=call.next, mover=call.mover, needs=call.needs, after=call.after, wait_kind=_wlw.judged_as(call.waits) if _wlw.passed(call.waits) and not _wlw.clearing(call.waits) else call.wait_kind, wait_reason=call.wait_reason, creating={"subject": call.subject, "project": call.project})   # before the item lock: it may ask a model; a list names its blockers (its lines that are not dates)
    return _Prepared(call, fix_note, gloss_note, owner_note)


def _create(*args: Any, **kwargs: Any) -> str:
    """The create tool without its identity check (_who): the reply text of service/create.py's create_item."""
    call = CreateArgs.of(args, kwargs)
    gid_, reply_ = _create_svc.create_item(call)
    return reply_ + (_wait_fixes._dated_step_after(gid_) if gid_ and not call.test else "")      # a step of his that names a time ahead is parked until shortly before it (the server's own park, service/wait_fixes)


_create.__signature__ = inspect.signature(CreateArgs)      # the write's parameters stay visible to anything that reads them


def register(mcp, *, evwait_preread, sender_not_owner) -> None:
    """Adds the tool of this module to `mcp`, and takes the server's callables the bodies use."""
    global _evwait_preread, _sender_not_owner
    _evwait_preread = evwait_preread
    _sender_not_owner = sender_not_owner
    mcp.tool(name="create", description=_lead(_CREATE_DESC), annotations=_ADDS)(stackshot_create)
