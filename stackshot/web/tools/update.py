"""update.py: the `update` tool: the change of an existing item, its text, parameters and form pieces."""
from __future__ import annotations

import dataclasses
from typing import Annotated, Any, NamedTuple

from fastmcp.exceptions import ToolError
from pydantic import Field

from stackshot.core import call_log as _calls, config as _cfg, members as _members
from stackshot.model import ask_leaves as _askl, model as _model, states as _states, step_split as _step_split, work as _work
from stackshot.model.ask_shape import _ASK_NONE
from stackshot.model.ids import _norm_id
from stackshot.service import ask_page_note as _ask_page_note, page_marks_note as _page_marks_note, canvas_words_note as _canvas_words_note, elsewhere_address_note as _elsewhere_address_note, gates as _gates, telling as _telling, wait_fixes as _wait_fixes, writes as _writes
from stackshot.service.store import _load
from stackshot.service.update_args import UpdateArgs
from stackshot.waits import browser_wait as _browser_wait
from stackshot.waits import park_step as _park_step
from stackshot.waits import until_write as _uw, wait_list_write as _wlw, waiting as _wt
from stackshot.web import glossary_line as _glossary
from stackshot.web.auth import oauth as _oauth
from stackshot.model.field_gates import _fleet_tool, _when_idle
from stackshot.web.tools.notes import _off_map_note_item, _owner_param, _sender_required
from stackshot.web.tools.text import _SEVERAL, _AFTER_PARAM, _ALIASES, _CHECK_PARAM, _CONTACT_PARAM, _DESCRIPTION_PARAM, _SUBJECT_PARAM, _LINKS_PARAM, _CANVAS_PARAM, _DRAFT_PARAM, _DRAFT_HEAD_PARAM, _HAPPENED_PARAM, _MOVER_PARAM, _OPTIONS_PARAM, _OUTCOME_PARAM, _OUTCOME_TEXT_PARAM, _P_BARE, _P_EX2, _P_OLD, _P_PLACE_STEP, _REASON_PARAM, _SAID_PARAM, _SELF_WAIT_FORM, _STEP_PROOF_PARAM, _THEN_PARAM, _WAIT_EVENT_PARAM, _WAIT_KIND_PARAM, _WAIT_MODE_PARAM, _WAITS_PARAM, _lead, load_text, _CHANGES

_ask_after_write = None      # set by register: the server's own, looked up at each call
_sender_not_owner = None      # set by register: the server's own, looked up at each call
_update = None      # set by register: the server's own, looked up at each call
_busy_read = None      # set by register: when the agent-state snapshot behind that proof was read (the refusal says so); None leaves the refusal's plain words
_busy_live = None      # set by register: the server's proof of what of a mover's own runs on an item (gates.gate_busy_hold); None passes every write


_OPEN_ITEMS = ["a member's name", "you"] if _SEVERAL else [_members.first_name(), *_ALIASES[:1], "you"]
_OPEN_LIST = ", ".join(f"{i}:" for i in _OPEN_ITEMS[:-1]) + f" or {_OPEN_ITEMS[-1]}:"
_T = load_text("update", {
    "OPEN_LIST": _OPEN_LIST, "WORK_TEXT_MAX": str(_work.TEXT_MAX), "STATE_LINE_MAX": str(_states.LINE_MAX), "STEP_SPLIT_OVER": str(_step_split.SPLIT_OVER), "STEP_SPLIT_MAX": str(_step_split.SPLIT_MAX), "STEP_SPLIT_ACTIONS": str(_step_split.MAX_ACTIONS), "STEP_SUMMARY_MAX": str(_step_split.SUMMARY_MAX), "P_PLACE_STEP": _P_PLACE_STEP, "P_OLD": _P_OLD,
    "P_BARE": _P_BARE, "P_EX2": _P_EX2, "BASIS_MAX_WAKE_DAYS": str(_wt.BASIS_MAX_WAKE_DAYS), "TZ_ABBR": str(_cfg.tz_abbr()), "WHEN_IDLE": str(_when_idle()),
    "FLEET_TOOL": str(_fleet_tool())})


def _backstop_field(item_id: str, status: str) -> str:
    """The working field a hand-off kept its date in ("wake" or "ask_by"), "" when the item a write has just saved stores its date as until (or none)."""
    try:
        m = _load(_norm_id(item_id, bare=True)).get("metadata") or {}
    except Exception:  # noqa: BLE001
        return ""
    if _wt.stored_until(m):
        return ""
    return "wake" if _model.clean(m.get("wake")) else "ask_by" if _model.clean(m.get("ask_by")) else ""


RANK_RETIRED = _T.piece("RANK_RETIRED")


# The update parameters whose text is read as the write's new text (ask_leaves.author_says_wrong): the sentence that takes an ask off his move must be ALL the new text of the call, so every
# parameter that can carry free text is listed here, and every other parameter says why it carries none, or why its text is not read (_ASK_RECORD_PARAMS). A test keeps the three lists equal to
# the update signature, so a parameter added later has to be placed in one of them.
_ASK_TEXT_PARAMS = ("subject", "description", "next", "options", "said", "work", "check", "wait_basis", "reason", "expected_reason", "step", "supplies", "goal", "wait_event", "draft", "draft_head", "links", "brief", "watch_reason",
                    "outcome_text", "wait_reason", "reword", "waits",                                         # free text (a list's lines carry anchors, events and item ids)
                    "owner_name", "owner", "agent", "observers", "tell_him", "step_proof",                                # stored as written, with no check against a closed set: counted as text too
                    "wait_anchor", "then")                                                                    # a stored string a session names, accepted as written (found by a real update call with a hedge in it)
_ASK_NONTEXT_PARAMS = (
    "item_id", "status", "priority", "outcome", "wait_kind",                                                 # a fixed word, or the item's own id
    "due", "wake", "until", "expected_by", "ask_by",                                                                  # a date or a time
    "needs", "mover", "contact", "sender", "project",                                                        # a kind, or a session, a front agent or a page: a string with words in it is refused or not stored (a test sends one through the real update)
    "anchors", "after", "superseded_by",                                                                     # a link or an item id: the same test
    "done", "dropped", "rank",                                                                               # step numbers; a retired field
    "wait_mode",                                                                                             # all or any
    "canvas",                                                                                                # the number of a canvas of this board (a whole number, checked against the board's canvases)
    "ask", "clear_ask",                                                                                      # the ask itself: a write that sets one takes the ask-time check, not this
    "clear_needs", "clear_due", "clear_wake", "hold", "clear_hold", "recycle", "clear_recycle", "clear_options", "clear_after", "clear_wait_basis", "clear_rank", "clear_goal", "clear_mover",
    "clear_then", "clear_wait", "clear_draft", "clear_brief", "clear_canvas", "clear_next", "clear_check")                                   # switches

# Free text that is not read: the timeline sentence records what the write did, so it goes with the author's sentence without being a second word of theirs.
_ASK_RECORD_PARAMS = ("happened",)


def _ask_write_texts(params: "dict[str, Any]") -> "list[str]":
    """Every string a write carries in a text parameter (_ASK_TEXT_PARAMS; a mapping or list parameter gives each string inside it), for ask_leaves.new_lines and author_says_wrong."""
    return [x for n in _ASK_TEXT_PARAMS for x in _askl.text_leaves(params.get(n))]


_WAIT_FORM = _T.piece("WAIT_FORM")
_CHECKLIST_FORM = _T.piece("CHECKLIST_FORM")

_REWORD_PARAM = Annotated[dict[Any, str] | str | None, Field(description=_T.param("REWORD"))]

_WORK_PARAM = Annotated[dict[str, Any] | str | None, Field(description=_T.param("WORK"))]

_DONE_PARAM = Annotated[list[int | str] | int | str | None, Field(description=_T.param("DONE"))]

_DROPPED_PARAM = Annotated[list[int | str] | int | str | None, Field(description=_T.param("DROPPED"))]

_WAKE_PARAM = Annotated[str, Field(description=_T.param("WAKE"))]


_ASK_BY_PARAM = Annotated[str, Field(description=_T.param("ASK_BY"))]


_UNTIL_PARAM = Annotated[str, Field(description=_T.param("UNTIL"))]


_NEXT_PARAM = Annotated[str, Field(description=_T.param("NEXT"))]


_ASK_PARAM = Annotated[str, Field(description=_T.param("ASK"))]


_HOLD_PARAM = Annotated[bool, Field(description=_T.param("HOLD"))]


_WAIT_BASIS_PARAM = Annotated[str, Field(description=_T.param("WAIT_BASIS"))]


_RANK_PARAM = int                  # retired: refused, and the refusal says so (no parameter text)
_CLEAR_RANK_PARAM = bool


_UPDATE_DESC = _T.piece("UPDATE_DESC")


def stackshot_update(
    item_id: str,
    subject: _SUBJECT_PARAM = "",
    description: _DESCRIPTION_PARAM = "",
    status: str = "",
    next: _NEXT_PARAM = "",
    needs: list[str] | str = "",
    priority: str = "",
    due: str = "",
    anchors: list[str] | None = None,
    owner: str = "",
    owner_name: str = "",
    clear_needs: bool = False,
    project: Annotated[str, Field(description=_T.param("project"))] = "",
    sender: str = "",
    clear_due: bool = False,
    wake: _WAKE_PARAM = "",
    clear_wake: bool = False,
    hold: _HOLD_PARAM = False,
    clear_hold: bool = False,
    ask: _ASK_PARAM = "",
    recycle: bool = False,
    clear_recycle: bool = False,
    outcome: _OUTCOME_PARAM = "",
    reason: _REASON_PARAM = "",
    superseded_by: str = "",
    options: _OPTIONS_PARAM = None,
    agent: str = "",
    observers: list[str] | str | None = None,
    tell_him: Annotated[str, Field(description="Front agent names, comma-separated.")] = "",
    after: _AFTER_PARAM = None,
    work: _WORK_PARAM = None,
    said: Annotated[list[dict[str, Any]] | str | None, Field(description=_SAID_PARAM)] = None,
    check: _CHECK_PARAM = "",
    clear_options: bool = False,
    clear_ask: bool = False,
    clear_after: bool = False,
    wait_basis: _WAIT_BASIS_PARAM = "",
    clear_wait_basis: bool = False,
    rank: _RANK_PARAM = 0,
    clear_rank: _CLEAR_RANK_PARAM = False,
    expected_by: str = "",
    expected_reason: str = "",
    step: str = "",
    supplies: str = "",
    goal: str = "",
    mover: _MOVER_PARAM = "",
    then: _THEN_PARAM = "",
    wait_kind: _WAIT_KIND_PARAM = "",
    wait_anchor: str = "",
    wait_event: _WAIT_EVENT_PARAM = "",
    ask_by: _ASK_BY_PARAM = "",
    until: _UNTIL_PARAM = "",
    clear_goal: bool = False,
    clear_mover: bool = False,
    clear_then: bool = False,
    clear_wait: bool = False,
    draft: _DRAFT_PARAM = "",
    clear_draft: bool = False,
    links: _LINKS_PARAM = None,
    canvas: _CANVAS_PARAM = None,
    clear_canvas: Annotated[bool, Field(description=_T.param("clear_canvas"))] = False,
    draft_head: _DRAFT_HEAD_PARAM = None,
    brief: Annotated[str, Field(description=_T.param("brief"))] = "",
    clear_brief: Annotated[bool, Field(description=_T.param("clear_brief"))] = False,
    happened: _HAPPENED_PARAM = "",
    clear_next: bool = False,
    clear_check: bool = False,
    done: _DONE_PARAM = None,
    dropped: _DROPPED_PARAM = None,
    step_proof: _STEP_PROOF_PARAM = None,
    watch_reason: str = "",
    outcome_text: _OUTCOME_TEXT_PARAM = "",
    wait_reason: Annotated[str, Field(description=_T.param("wait_reason"))] = "",
    contact: _CONTACT_PARAM = "",
    reword: _REWORD_PARAM = None,
    waits: _WAITS_PARAM = None,
    wait_mode: _WAIT_MODE_PARAM = "",
) -> str:
    """The update tool; its description is _UPDATE_DESC + _SELF_WAIT_FORM + _WAIT_FORM."""
    if rank or clear_rank:
        raise ToolError(RANK_RETIRED)       # a stale caller is told, never silently ignored
    _oauth._who()
    _sender_required(sender)
    _sender_not_owner(sender)
    subject, description, gloss_note = _glossary.apply(subject, description)      # a retired role word with one term is rewritten; one with several is saved as written and the reply names its terms
    note = _owner_param("update", owner)           # step 4b: owner is accepted with a note until [model] owner_param_until, then refused
    fixes: list[tuple[str, str, str]] = []
    status = _close_status(status, outcome, reason, outcome_text, superseded_by)      # before every gate that reads status
    _telling.HO_STATE.handback = set()      # the front agents this write's gate keeps as a hand-back (gates.fix_front_mover); the hand-off notice reads them
    try:
        call, fix_note, park_note, alias_used, alias_date, alias_ends = _prepare(UpdateArgs.from_names(locals()), until)
        gid_ = _norm_id(item_id, bare=True)
        ask_pre = _gates.ask_pre(item_id)      # the ask that stands before this write, for its tail (the reminder, the ask-time check, an ask the author calls wrong)
        with _writes.session_write():
            out = _update(call) + fix_note + gloss_note
            out += park_note
            out += _wait_fixes._dated_step_after(gid_, bool(clear_wait or clear_hold or clear_wake or until.strip().lower() in _ASK_NONE))      # a step of his that names a time ahead is parked until shortly before it (the server's own park, service/wait_fixes)
            if alias_used:
                out += _uw.alias_note(alias_used, _model.clean(alias_date), alias_ends, _backstop_field(item_id, call.status))
            return out + note + _off_map_note_item(sender, item_id, project) + _ask_after_write(ask_pre, sender, ask, clear_ask or ask.strip().lower() in _ASK_NONE, _ask_write_texts(call.named()), work=work) + _ask_page_note.note(gid_) + (_canvas_words_note.note(gid_) if (ask or options) else "") + _elsewhere_address_note.note(gid_) + (_page_marks_note.for_item(gid_) if options else "")
    finally:
        _park_step.take_pending()      # a line the write did not take is not left for the next write of this thread
        _telling.HO_STATE.handback = set()      # the flag is this write's: a later write on this thread starts without it


class Prepared(NamedTuple):
    """The call the update tool hands the write, and what the reply says of how it was changed."""
    call: UpdateArgs
    fix_note: str                  # a mover or then that named a front agent
    park_note: str                 # a park that went to a step of its own
    alias_used: str                # the older name of until= the call used ("" when none), its date, and whether that name is ending
    alias_date: Any
    alias_ends: Any


def _prepare(call: UpdateArgs, until: str) -> Prepared:
    """The update tool's gates before the item lock, in their order: each refuses, or changes what the call passes on. `until` is the tool's parameter the write does not take. A park leaves its line for this thread's write (park_step.set_pending): the caller takes it back if the write does not."""
    item_id, sender, status = call.item_id, call.sender, call.status
    mover, then, wake, ask_by, hold, wait_kind, waits = call.mover, call.then, call.wake, call.ask_by, call.hold, call.wait_kind, call.waits
    fix_note = ""
    if _model.clean(mover) or _model.clean(then):
        try:
            item_ = _load(_norm_id(item_id, bare=True))
            meta_ = (item_.get("metadata") or {})
        except Exception:  # noqa: BLE001
            item_, meta_ = None, {}      # an unknown item is the write's to refuse
        proj_ = call.project or str(meta_.get("project") or "")
        vals = {"mover": mover, "then": then}
        words_ = _gates.lazy_said(call.said, sender)
        _marked, _ends = _gates.step_marks(meta_, call.done, call.dropped, call.reword, call.work, sender), bool(call.clear_next) or str(status or "").strip().lower() not in ("", "open")      # a write that ticks, drops or rewords the holder's step (any form the tool reads), closes the item or clears next leaves no step for a hand-back to reach
        for f_, v_ in list(vals.items()):
            vals[f_], n_, fx_ = _gates.fix_front_mover(f_, v_, sender, proj_, str(meta_.get(f_) or ""), meta_, words_, item=item_, marked=_marked, ends=_ends)    # a front agent gets no hand-off notice: another session's value becomes the project's builder and the reply says so; the value the item already holds changes nothing; the same value sent again is kept as sent; a sibling front agent of the project, with the owner's words in said, is kept as sent and told
            fix_note += n_; call.fixes.extend(fx_)
        mover, then = vals["mover"], vals["then"]
    list_in = _wlw.passed(waits) and not _wlw.clearing(waits)      # a wait on a list: its date is the backstop, read as an anchor or item wait's is, and it names its blockers (the lines)
    if list_in:
        old_ = [n for n, v in (("wake", wake), ("ask_by", ask_by), ("hold", hold)) if v and str(v).strip().lower() not in _ASK_NONE]
        if old_:
            raise _gates.waits_clash(old_)
    wake, ask_by, until_wait, alias_used, alias_date = _gates.until_in(item_id, status, until, wake, ask_by, hold, "list" if list_in else wait_kind)     # the date as the gates below read it; wake, ask_by and hold are aliases of until
    alias_ends = _wait_fixes._wait_alias_gate(alias_used)
    try:
        _stored_browser = _browser_wait.stored_texts(_load(_norm_id(item_id, bare=True)).get("metadata") or {})      # a reason the item stores and the call sends again is no new one (the service reads the same)
    except Exception:  # noqa: BLE001
        _stored_browser = []      # an unknown item is the write's to refuse
    _why_browser = _browser_wait.refusal([call.wait_reason, call.wait_basis, call.wait_event, call.step], sets_wait=bool(wake or ask_by or hold or call.after or until_wait or list_in or wait_kind.strip() or call.wait_event.strip() or call.wait_basis.strip())
                                         and str(status or "").strip().lower() not in ("completed", "closed", "done"), skip=_stored_browser)      # before the self-wait check asks a model: the service's own check (service/update.py) is the one every other route reaches
    if _why_browser:
        raise ToolError(_why_browser)
    _gates.gate_self_wait(_norm_id(item_id, bare=True), sender, next_text=call.next, wake=wake, mover=mover, needs=call.needs, after=call.after or "", wait_kind=_wlw.judged_as(waits) if list_in else wait_kind, hold=hold, wait_basis=call.wait_basis, state="your-step" if call.step.strip() else "blocked" if call.supplies.strip() else "",
                          status=status, wait_reason=call.wait_reason, clear_next=call.clear_next, clear_wake=call.clear_wake, clear_needs=call.clear_needs, clear_after=call.clear_after, clear_wait=call.clear_wait, clear_hold=call.clear_hold)   # before the item lock: it may ask a model
    gid_ = _norm_id(item_id, bare=True)
    live_ = (lambda g_, who_: _busy_live(g_, who_)) if _busy_live is not None else None
    _gates.gate_busy_hold(gid_, sender, hold=hold, wake=wake, ask_by=ask_by, wait_kind="list" if list_in else wait_kind, needs=call.needs, after=call.after or "",
                          mover=mover, next_text=call.next, status=status, done=call.done, clear_hold=call.clear_hold, clear_wake=call.clear_wake, clear_wait=call.clear_wait, clear_needs=call.clear_needs, clear_after=call.clear_after,
                          clear_next=call.clear_next, live=live_, read_at=_busy_read)      # before the item lock: an item its mover is moving is not paused
    park_ = _gates.park_to_step(gid_, sender, hold=hold, wake=wake, ask_by=ask_by, wait_kind="list" if list_in else wait_kind, needs=call.needs, after=call.after or "", mover=mover, next_text=call.next, status=status,
                               done=call.done, clear_hold=call.clear_hold, clear_wake=call.clear_wake, clear_wait=call.clear_wait, clear_needs=call.clear_needs, clear_after=call.clear_after, clear_next=call.clear_next, waits=waits, wait_basis=call.wait_basis, wait_event=call.wait_event, said=call.said, reason=call.wait_reason)      # before the item lock: a park never sits on a step its mover could start
    park_note = ""
    next_, wait_event, wait_basis = call.next, call.wait_event, call.wait_basis
    if park_ is not None:
        next_, park_note = park_["next"], park_["note"]      # the wait goes to a step of its own; the item stays alive on the build steps
        hold, wait_kind, ask_by, wait_event, until_wait, wake, wait_basis = False, "", "", "", "", "", ""
        _park_step.set_pending(park_["line"])
    busy_note = _gates.busy_note_answer(gid_, hold=hold, next_text=next_, reword=call.reword, mover=mover, live=live_)      # …and the proof for the reply note of a doing item whose next reads as a wait, read here, never under the item lock
    call = dataclasses.replace(call, mover=mover, then=then, wake=wake, ask_by=ask_by, hold=hold, wait_kind=wait_kind, next=next_, wait_event=wait_event, wait_basis=wait_basis, until_wait=until_wait, busy_note=busy_note)
    return Prepared(call, fix_note, park_note, alias_used, alias_date, alias_ends)


def _close_status(status: str, *close_parts: str) -> str:
    """`status` as the write reads it: "closed" or "done" sent with a part of a close means a close, the tool's "completed", and the reply says so. Every check of a close still judges it. With no part of a close it stays as sent, and is refused."""
    if str(status or "").strip().lower() not in ("closed", "done") or not any(str(v or "").strip() for v in close_parts):
        return status
    _calls.fixed("status-closed", f'status="{status.strip()}" was read as status="completed", the status that closes an item', fields=["status"], stored="completed", sent=status)
    return "completed"


def register(mcp, *, ask_after_write, sender_not_owner, update, busy_live=None, busy_read_at=None) -> None:
    """Adds the tool of this module to `mcp`, and takes the server's callables the bodies use."""
    global _ask_after_write, _sender_not_owner, _update, _busy_live, _busy_read
    _busy_live = busy_live
    _busy_read = busy_read_at
    _ask_after_write = ask_after_write
    _sender_not_owner = sender_not_owner
    _update = update
    mcp.tool(name="update", description=_lead(_T.description("update")), annotations=_CHANGES)(stackshot_update)
