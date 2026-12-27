"""update_input.py: what turns an update's call into the values the write takes, before the write reads the item.

Two stages. `prepare` is the update tool's own, before the item lock: the gates that judge the call by itself or ask something slow, and what they make of it, as a new call object. `read` is the write's first stage, for every caller.

The words that clear a field ("none", "clear", "-", an empty list) become the clear flags, ids are shown in their public form, a next line's opener is stored as the session's id, and the ask and the options
are checked for their form. `read` reads no item and writes nothing; a fault of the form goes to the write's collector (model/faults.py), so it is refused with the others. This module never imports update."""
from __future__ import annotations

import dataclasses
from typing import Any, NamedTuple

from fastmcp.exceptions import ToolError

from stackshot.model import faults as _faults
from stackshot.model import model as _model
from stackshot.model import nextlines as _nl
from stackshot.model import steps as _steps
from stackshot.model.ids import _norm_id
from stackshot.service import gates as _gates
from stackshot.service import wait_fixes as _wait_fixes
from stackshot.service import writes as _writes
from stackshot.service.store import _load, _shown_ids
from stackshot.service.update_args import UpdateArgs
from stackshot.service.update_close import close_extra_args
from stackshot.service.update_hooks import _hooks
from stackshot.waits import browser_wait as _browser_wait
from stackshot.waits import park_step as _park_step
from stackshot.waits import wait_list_write as _wlw

_CLEAR_WORDS = ("none", "clear", "-")


class CallInput(NamedTuple):
    """What the rest of the update starts from. The write may still change these values; `call` is what nothing changes."""
    call: UpdateArgs               # the call, with a reword that names no step taken out
    given: dict[str, Any]          # what the call passes, before any default or rewrite
    close_extra: Any               # what a close passes beside the allow list of the server's default close, read before any rewrite
    happened: Any
    subject: str
    description: str
    reason: str
    outcome_text: str
    next: str
    next_given: str                # as the writer gave it, before the server adds or splits a line
    next_drop: bool                # next="none": the sender's own lines are removed
    next_touch: bool               # this call writes next: lines added or replaced, the sender's removed, or all of them wiped
    server_next: bool              # the call sends no next, so a next this write sets is one the server builds
    due: str
    clear_due: bool
    wake: str
    clear_wake: bool
    needs: Any
    needs_set: bool                # needs= replaces the whole list
    clear_needs: bool
    ask_by_given: bool             # ask_by is a date of the caller's
    ask: str                       # the ask in its stored form; "" when cleared, not passed or refused
    ask_sent: str                  # the ask as the call sent it
    ask_bad: bool                  # the ask is not in the form and is stored by nothing
    clear_ask: bool
    own_links: bool                # the ask and options may link to what they link
    opts: Any                      # None: not passed; []: clear
    opts_bad: bool                 # the options are refused and not stored


class Prepared(NamedTuple):
    """The call the update tool hands the write, and what the reply says of how it was changed."""
    call: UpdateArgs
    fix_note: str                  # a mover or then that named a front agent
    park_note: str                 # a park that went to a step of its own
    alias_used: str                # the older name of until= the call used ("" when none), its date, and whether that name is ending
    alias_date: Any
    alias_ends: Any


def prepare(call: UpdateArgs, until: str, *, live: Any, read_at: Any) -> Prepared:
    """The update tool's gates before the item lock, in their order: each refuses, or changes what the call passes on. `until` is the tool's parameter the write does not take; `live` and `read_at` are
    the busy proof and when it was read (gates.gate_busy_hold). A park leaves its line for this thread's write (park_step.set_pending): the caller takes it back if the write does not."""
    none_words = _hooks().ask_none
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
        old_ = [n for n, v in (("wake", wake), ("ask_by", ask_by), ("hold", hold)) if v and str(v).strip().lower() not in none_words]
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
    live_ = (lambda g_, who_: live(g_, who_)) if live is not None else None
    _gates.gate_busy_hold(gid_, sender, hold=hold, wake=wake, ask_by=ask_by, wait_kind="list" if list_in else wait_kind, needs=call.needs, after=call.after or "",
                          mover=mover, next_text=call.next, status=status, done=call.done, clear_hold=call.clear_hold, clear_wake=call.clear_wake, clear_wait=call.clear_wait, clear_needs=call.clear_needs, clear_after=call.clear_after,
                          clear_next=call.clear_next, live=live_, read_at=read_at)      # before the item lock: an item its mover is moving is not paused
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


def read(call: UpdateArgs) -> CallInput:
    if not _steps.reword_given(call.reword):
        call = dataclasses.replace(call, reword=None)             # {} and "{}" name no step: the call is as if it passed none
    given = {k: v for k, v in call.named().items() if k not in ("item_id", "sender", "wait_reason", "fixes", "until_wait", "busy_note", "route_record") and v not in (None, "", False, 0)}
    close_extra = close_extra_args(call.named())
    fc = _faults.current()
    h = _hooks()

    happened = call.happened
    if isinstance(happened, str):
        happened = _shown_ids(happened)
    subject, description, next, ask, reason, outcome_text = (_shown_ids(x) for x in (call.subject, call.description, call.next, call.ask, call.reason, call.outcome_text))   # g7 →

    next_drop = next.strip().lower() in _nl.NONE_WORDS   # next="none" (or clear, -) removes the sender's own lines, as "none" clears due, wake and needs; an empty next is "not passed"
    if next_drop:
        next = ""
    next = _steps.store_openers(next)      # the name that opens a line the sender writes is the session's permanent id when the registry resolves it to one session (a rename then leaves the line as it is); other lines, other writers' lines and every name it cannot place stay as written
    next_given = next
    next_touch = bool(next.strip()) or call.clear_next or next_drop
    server_next = not (next.strip() or next_drop)

    due, clear_due = call.due, call.clear_due
    if due.strip().lower() in _CLEAR_WORDS:   # works from any cached tool schema, where clear_due may not exist yet
        due, clear_due = "", True
    wake, clear_wake = call.wake, call.clear_wake
    if wake.strip().lower() in _CLEAR_WORDS:  # the same for wake
        wake, clear_wake = "", True
    needs, clear_needs = call.needs, call.clear_needs
    if isinstance(needs, str) and needs.strip().lower() in _CLEAR_WORDS:  # and for needs: an older tool list may lack clear_needs
        needs, clear_needs = "", True
    needs_set = bool(needs) if isinstance(needs, list) else bool(needs.strip())   # [] clears like "none"
    if isinstance(needs, list) and not needs:
        clear_needs = True
    wake = wake.strip()
    ask_by_given = bool(call.ask_by.strip()) and call.ask_by.strip().lower() not in h.ask_none      # a blank or "none" ask_by gives no date (as a wake or until of "none" clears and gives none)

    clear_ask = call.clear_ask
    if clear_ask and ask.strip() and ask.strip().lower() not in h.ask_none:
        fc.add("Refused: clear_ask drops the ask; it does not go with a new ask")
    clear_ask = clear_ask or ask.strip().lower() in h.ask_none       # ask="none" or clear_ask=true clears it, like due and wake
    own_links = not (_writes.question() or _writes.cold_ask())       # a script's question and the cold call's ask link what they link: a script cannot make a decision page; both are flags the server sets around its own write, never a label a caller passes (the sender is free text)
    ask_bad, ask_sent, n_ask = False, ask, fc.count
    ask = "" if clear_ask else (fc.call_text(h.gate_ask, ask, links=own_links, default="") if ask else "")
    if ask_sent and not ask and not clear_ask and fc.count > n_ask:
        ask_bad = True      # an ask that is not in the form is stored by nothing here (the call is refused), but the checks of the decision that read its words (alternatives, a design or a mockup named) read it as sent: `read_meta` in update.py
    n_opts = fc.count
    opts = fc.call_text(h.gate_options, call.options, links=own_links)           # None: not passed; []: clear
    opts_bad = fc.count > n_opts      # the options are refused and not stored here: the checks that read them (alternatives, an open question, the Recommend part) are named as not made, never kept as the same mistake again
    if call.clear_options:                                 # the flag, like clear_wake: the same as options=[] / "none"
        if opts:
            fc.add("Refused: clear_options drops the options; it does not go with a new list")
        opts = []

    return CallInput(call, given, close_extra, happened, subject, description, reason, outcome_text, next, next_given, next_drop, next_touch, server_next,
                     due, clear_due, wake, clear_wake, needs, needs_set, clear_needs, ask_by_given, ask, ask_sent, ask_bad, clear_ask, own_links, opts, opts_bad)
