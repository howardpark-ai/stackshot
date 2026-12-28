"""update_ask_checks.py: an update's checks of the ask and the decision: the question written with no state of its own, the ask a needs=decision item owes, and the checks of its wording and options.

Moved out of service/update.py, which calls each function where the code stood, so the checks fire in the order they did there. This module imports nothing of update."""
from __future__ import annotations

from typing import Any

from stackshot.core import members as _members
from stackshot.github import ghsync as _gh
from stackshot.model import decision_gates as _dg
from stackshot.model import faults as _faults
from stackshot.model import member_gates as _mgates
from stackshot.model import model as _model
from stackshot.model.item import is_completed, is_open
from stackshot.service import asks as _asks
from stackshot.service.update_waits import _parked


_STATE_GIVEN = frozenset({"needs", "clear_needs", "agent", "status", "mover", "then", "clear_mover", "clear_then", "wake", "clear_wake", "hold", "clear_hold", "ask_by",
                          "wait_kind", "wait_anchor", "wait_event", "after", "clear_after", "waits", "wait_mode", "clear_wait", "wait_basis", "clear_wait_basis", "step", "supplies",
                          "recycle", "clear_recycle", "clear_ask", "clear_options", "done", "dropped", "reword", "work", "clear_next"})


def _asks_alone(item: dict[str, Any], meta: dict[str, Any], was_needs: list[str], ask: str, opts: Any, given: dict[str, Any]) -> bool:
    """Is this a question for the owner written with no state of its own: an ask or options (the item then holds an ask) on an open item that is not on his call and not in his hands,
    and a call that gives no needs, mover, wait, status or step? The server then adds the decision need, as needs=decision beside the ask would."""
    return bool(is_open(item) and (ask or opts) and (ask or meta.get("ask")) and "decision" not in [str(x).lower() for x in was_needs]
                and not (_STATE_GIVEN & (set(given) - ({"status"} if str(given.get("status") or "").strip().lower() == "open" else set()))) and not _members.is_member(_model.norm_who(meta.get("mover"))))


def lone_ask(gid: str, item: dict[str, Any], meta: dict[str, Any], was_needs: list[str], ask: str, opts: Any, given: dict[str, Any]) -> tuple[list[str] | None, str]:
    """A question written alone (_asks_alone): the needs that add the decision need (None: none is added) and the reply's note of it."""
    ask_note = ""        # what the server did with a question written alone: the decision need it added, or why it did not
    needs = None
    if _asks_alone(item, meta, was_needs, ask, opts, given):      # a question for the owner, written with no state of its own: the same write as needs=decision beside it, so the mover, the owner's step and the page follow the one path
        if _parked(meta):
            ask_note = (f"\n(the ask and its options are stored, but {_mgates.asked_member(meta)} does not have the question: {_gh.shown(gid)} is parked, so no decision need was added and it does not reach his move while it is parked;"
                        f" unpark it with clear_wait=true (and clear_hold=true if it holds) and needs=decision in one write)")
        else:
            needs = [*was_needs, "decision"]
            ask_note = "\n(added the decision need; the question is on his move now)"
    return needs, ask_note


def ask_checks(fc: Any, item: dict[str, Any], meta: dict[str, Any], *, lifted: str, ask_note: str, ask: str, ask_sent: str, ask_bad: bool, ask_was: Any, opts: Any, opts_bad: bool,
               description: str, reformat: bool, closing: bool, needs_set: bool, was_needs: list[str], next_touch: Any) -> str:
    """The checks of the ask and the decision, in the order they run, their faults collected in `fc` (_ask_owed raises its own). Returns the ask's lines of the reply."""
    asked = lifted + ("" if is_completed(item) or ask_bad else _asks._ask_owed(meta)) + ask_note   # a needs=decision item left without an ask (a completion never needs one; an ask that was sent but is not in the form is that fault already); then what the server did with a question written alone
    read_meta = {**meta, "ask": ask_sent.strip()} if ask_bad else meta      # what the checks that read the ask's words see: the ask as sent when it is not in the form (it is stored by no write: the call is refused), else the item as it would be stored
    asking = bool(ask) or ask_bad
    if not is_completed(item) and not closing and (asking or meta.get("ask") != ask_was):   # only a call that writes or changes the ask
        if ask_bad:       # the checks that read the ask's parts (one decision, an open question, the Recommend part, his own action) cannot be judged on an ask that is not in the form: the alternatives, the design link and the mockup read its words and still run
            fc.skip("the checks of the ask's parts (one decision, an open question, the Recommend part, his own action)", "they read the parts of the ask, which is not in the form (above)")
        else:
            fc.call_family(*_faults.DECISION, _dg._gate_one_decision, meta, item.get("description") or "", bool(lifted) and not ask)
    if not is_completed(item) and (asking or (description and not reformat) or needs_set or opts is not None):   # only a call that writes what it reads
        if opts_bad:      # the checks that read the options cannot be judged: the list they would read is refused above (the ones that read the ask and the text still run)
            fc.skip("the checks that the decision's wording fits its options (alternatives named, an open question, the Recommend part)", "they read the options, which are refused above")
        else:
            fc.call_family(*_faults.DECISION, _dg._gate_alternatives, read_meta, item.get("description") or "")
    if not is_completed(item) and not closing and (asking or meta.get("ask") != ask_was or opts is not None
                                                               or (needs_set and "decision" not in [str(x).lower() for x in was_needs])):   # a write that sets the ask or the options, or puts the item on his call: an open question needs options
        if not opts_bad and not ask_bad:
            fc.call_family(*_faults.DECISION, _dg._gate_open_question, meta)
            fc.call_family(*_faults.DECISION, _dg._gate_recommend_stance, meta)       # the same writes: no options and a Recommend that is no yes or no
        fc.call(_dg._gate_design_link, read_meta)                                # the same writes: a design, plan or proposal asked about is linked in the ask (its own fault)
    if not is_completed(item) and not closing and (asking or (description and not reformat) or next_touch or needs_set or opts is not None):   # a write that sets the ask or the text it is read against
        fc.call(_dg._gate_mockup, read_meta, item.get("description") or "")      # a mockup named or linked in the text rides on the ask too (its own fault, like the design link: no other fix of the wording changes it, so it is not held back by theirs)
    if not is_completed(item) and not closing and (ask or needs_set or opts is not None or next_touch):   # his own action asked as a decision: only a call that writes what it reads
        if not ask_bad:
            fc.call_family(*_faults.DECISION, _dg._gate_own_action, meta, next_only=not (ask or needs_set or opts is not None))
    if not is_completed(item) and (ask or opts):
        asked += _dg._options_note(meta) + _dg._actor_note(meta, options=bool(opts), ask=bool(ask))
    return asked
