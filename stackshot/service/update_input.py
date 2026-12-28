"""update_input.py: the stage of an update that runs before the item is read: the call's arguments as the write takes them.

The words that clear a field ("none", "clear", "-", an empty list) become the clear flags, ids are shown in their public form, a next line's opener is stored as the session's id, and the ask and the options
are checked for their form. It reads no item and writes nothing; a fault of the form goes to the write's collector (model/faults.py), so it is refused with the others. This module never imports update."""
from __future__ import annotations

import dataclasses
from typing import Any, NamedTuple

from stackshot.model import faults as _faults
from stackshot.model import nextlines as _nl
from stackshot.model import steps as _steps
from stackshot.model.ask_shape import _ASK_NONE
from stackshot.service import asks as _asks
from stackshot.service import wait_gates as _wait_gates
from stackshot.service import writes as _writes
from stackshot.service.store import _shown_ids
from stackshot.service.update_args import UpdateArgs
from stackshot.service.update_close import close_extra_args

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


def read(call: UpdateArgs) -> CallInput:
    if not _steps.reword_given(call.reword):
        call = dataclasses.replace(call, reword=None)             # {} and "{}" name no step: the call is as if it passed none
    given = {k: v for k, v in call.named().items() if k not in ("item_id", "sender", "wait_reason", "fixes", "until_wait", "busy_note", "route_record") and v not in (None, "", False, 0)}
    close_extra = close_extra_args(call.named())
    fc = _faults.current()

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
    ask_by_given = bool(call.ask_by.strip()) and call.ask_by.strip().lower() not in _ASK_NONE      # a blank or "none" ask_by gives no date (as a wake or until of "none" clears and gives none)

    clear_ask = call.clear_ask
    if clear_ask and ask.strip() and ask.strip().lower() not in _ASK_NONE:
        fc.add("Refused: clear_ask drops the ask; it does not go with a new ask")
    clear_ask = clear_ask or ask.strip().lower() in _ASK_NONE       # ask="none" or clear_ask=true clears it, like due and wake
    own_links = not (_writes.question() or _writes.cold_ask())       # a script's question and the cold call's ask link what they link: a script cannot make a decision page; both are flags the server sets around its own write, never a label a caller passes (the sender is free text)
    ask_bad, ask_sent, n_ask = False, ask, fc.count
    ask = "" if clear_ask else (fc.call_text(_asks._gate_ask, ask, links=own_links, default="") if ask else "")
    if ask_sent and not ask and not clear_ask and fc.count > n_ask:
        ask_bad = True      # an ask that is not in the form is stored by nothing here (the call is refused), but the checks of the decision that read its words (alternatives, a design or a mockup named) read it as sent: `read_meta` in update.py
    n_opts = fc.count
    opts = fc.call_text(_wait_gates._gate_options, call.options, links=own_links)           # None: not passed; []: clear
    opts_bad = fc.count > n_opts      # the options are refused and not stored here: the checks that read them (alternatives, an open question, the Recommend part) are named as not made, never kept as the same mistake again
    if call.clear_options:                                 # the flag, like clear_wake: the same as options=[] / "none"
        if opts:
            fc.add("Refused: clear_options drops the options; it does not go with a new list")
        opts = []

    return CallInput(call, given, close_extra, happened, subject, description, reason, outcome_text, next, next_given, next_drop, next_touch, server_next,
                     due, clear_due, wake, clear_wake, needs, needs_set, clear_needs, ask_by_given, ask, ask_sent, ask_bad, clear_ask, own_links, opts, opts_bad)
