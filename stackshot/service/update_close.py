"""update_close.py: the server's default close: which arguments of a close switch it off, and the outcome, reason and bullet it writes for a close that left them out.

Moved out of service/update.py, which re-exports every name here, so `update_item` and its callers read them as before. This module imports nothing of update."""
from __future__ import annotations

from typing import Any

from stackshot.github import ghsync as _gh
from stackshot.model import steps as _steps
from stackshot.model.bullet_text import _clip_line
from stackshot.service import gates as _gates
from stackshot.core.text import one_line
from stackshot.model.item import meta_of


CLOSE_REASON_DEFAULT = "closed with every step done (set by the server)"
CLOSE_TEXT_DEFAULT = "- every step is done (set by the server)"
CLOSE_REASON_DROPPED = "closed with every step done or dropped (set by the server)"      # the same words when a step was dropped
CLOSE_TEXT_DROPPED = "- every step is done or dropped (set by the server)"
CLOSE_DEFAULT_ARGS = frozenset({"item_id", "sender", "status", "outcome", "reason", "outcome_text", "description", "superseded_by", "said", "done", "dropped", "happened"})      # the allow list of the server's default close: the close's own fields (description is the old name of outcome_text in a close), the owner's recorded words and the step marks. A close that passes any other argument, today's or one added later, gets no default: it is judged as it was before the default existed, so nothing a writer sent is ever thrown away
SERVER_ARGS = frozenset({"fixes", "until_wait", "busy_note", "route_record"})      # the fields of UpdateArgs (service/update_args.py) the tool layer or the server computes itself, never a caller's (route_record: a script route's step write, item_sync.py, which never closes; every other one is a parameter of the update tool)


def _arg_passed(v: Any) -> bool:
    """Does a call pass this argument: anything but None, False, 0 or a blank string (an empty list or dict is passed: it clears)."""
    if v is None or v is False or (isinstance(v, int) and not isinstance(v, bool) and v == 0):
        return False
    return not (isinstance(v, str) and not v.strip())


def close_extra_args(args: dict[str, Any]) -> list[str]:
    """The arguments a close passes beside CLOSE_DEFAULT_ARGS (sorted; the server's own SERVER_ARGS aside): only with none may the server fill in a close's outcome."""
    return sorted(k for k, v in args.items() if k not in CLOSE_DEFAULT_ARGS and k not in SERVER_ARGS and _arg_passed(v))


def _close_default(gid: str, item_was: dict[str, Any], keeper: str, done: Any, dropped: Any, outcome: str, reason: str, outcome_text: str, superseded_by: str,
                   extra: list[str], tool: bool = False) -> tuple[str, str, str, str, str, list[str]]:
    """A close that leaves out its outcome, reason or outcome_text, on an item with no open step and at least one done (counting the steps this call marks), is accepted: the server
    writes outcome done, the reason CLOSE_REASON_DEFAULT and the bullet CLOSE_TEXT_DEFAULT for the parts the caller left out (the parts it gave stay as given). → (outcome, reason, outcome_text,
    the line that tells what the server wrote ("" when nothing was defaulted), why nothing could be ("" when the close is complete, or is not one this default reads),
    the fields the server wrote (the item's mark, OUTCOME_SERVER_KEY)).
    Two rules switch it off whole, and the close is then judged as it was before this default existed (gate_close's refusal, word for word): the call passes an argument outside
    CLOSE_DEFAULT_ARGS (`extra`: close_extra_args), or the item as it stood waits on the owner in any form (gates.owner_waiting). A step the call marks done or dropped is an open one
    (steps.resolve refuses any other), and an open step of his is a wait on him: only a session's own steps are closed past by a default.
    An open step, no step at all, or a done check on the item that has not passed (one that has closes the item itself) leaves the close as the caller sent it too: the gate refuses it and says why.
    `tool`: the complete tool's own close, which takes no marks: its refusal names only what it takes."""
    if (outcome and reason and outcome_text) or superseded_by or outcome not in ("", "done"):
        return outcome, reason, outcome_text, "", "", []
    m = meta_of(item_was)
    if extra or _gates.owner_waiting(m):
        return outcome, reason, outcome_text, "", "", []      # an argument outside the allow list, or an item that waits on the owner: the close as sent, refused as before
    try:
        steps = _steps.view(m, keeper=keeper)
        dropped_now = set(_steps.resolve(steps, dropped, "dropped"))
        marked = {*_steps.resolve(steps, done, "done"), *dropped_now}
    except _steps.StepError:
        return outcome, reason, outcome_text, "", "", []      # the marks cannot be read: they are refused on their own, and no default is guessed past them
    wrote = [n for n, v in (("outcome", outcome), ("reason", reason), ("outcome_text", outcome_text)) if not v]
    them = "them" if len(wrote) > 1 else "it"
    open_ix = [i + 1 for i in _steps.open_order(steps) if i not in marked]
    many = len(open_ix) > 1
    open_words = f"step{'s' if many else ''} {', '.join(str(i) for i in open_ix[:8])}{' and more' if len(open_ix) > 8 else ''} {'are' if many else 'is'} still open"
    chk = one_line(m.get("check"))
    if chk:
        return outcome, reason, outcome_text, "", (f"Nothing is written and the item stays open: the server fills in {', '.join(wrote)} only on a close that leaves nothing behind, and "
                                                   + "; ".join([f"the item's done check ({_clip_line(chk, 60)}) has not passed", *([open_words] if open_ix else [])]) + f". Pass {', '.join(wrote)} yourself"), []
    if open_ix:
        return outcome, reason, outcome_text, "", (f"Nothing is written and the item stays open: {open_words}, so the server cannot fill in {', '.join(wrote)} "
                                                   + (f"(it does that only when every step is done or dropped). Pass {', '.join(wrote)} yourself" if tool else
                                                      f"(it does that only when every step is done or dropped). Mark {'them' if many else 'it'} in the same call (done=[...] or dropped=[...]) and leave out what you want filled, or pass {', '.join(wrote)} yourself")), []
    if not steps:
        return outcome, reason, outcome_text, "", ("Nothing is written and the item stays open: " + ("it has no steps and no outcome, so the server cannot fill in " if len(wrote) == 3 else "it has no steps, so the server cannot fill in ")
                                                   + f"{', '.join(wrote)}. Pass {them} yourself" + ("" if tool else ", or add the steps and mark them")), []
    done_now = set(_steps.resolve(steps, done, "done")) - dropped_now
    if not done_now and not any(st["status"] == _steps.DONE for st in steps):
        return outcome, reason, outcome_text, "", "", []      # every step dropped and none done: nothing was done to record as done, so the close is judged as before (gate_close's refusal)
    any_dropped = any(st["status"] == _steps.DROPPED for st in steps) or bool(dropped_now)
    reason_d, text_d = (CLOSE_REASON_DROPPED, CLOSE_TEXT_DROPPED) if any_dropped else (CLOSE_REASON_DEFAULT, CLOSE_TEXT_DEFAULT)      # a step dropped is no step done: the words say "done or dropped"
    told = (f"{_gh.shown(gid)} closed as done with every step done or dropped; the call left out {', '.join(wrote)}, so the server wrote "
            + "; ".join({"outcome": "outcome done", "reason": f"the reason \"{reason_d}\"", "outcome_text": f"the outcome bullet \"{text_d}\""}[n] for n in wrote)
            + "; to give the real end state, reopen with status=open and a next line, then close again with outcome, reason and outcome_text")
    return outcome or "done", reason or reason_d, outcome_text or text_d, told, "", wrote
