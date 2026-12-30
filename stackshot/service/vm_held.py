"""vm_held.py: what a key the issuing side marked VM-held may do (the key store's `mark_of`). A key held inside a VM counts as readable by anything in that VM, so it never acts for a member.

It may read, create an item, send a message as itself (and post to Slack, where the server names it for that), and update or complete an item it moves while no member step or decision is open on it. One thing more: a decision it raised itself may be written again with `update` while it is
open (`_revision`: ask, options, draft, draft_head and links only, always with a fresh ask and a `happened` sentence, none of them emptied, and it is put to the member anew). Who raised it is metadata.ask_rec `key`, which only `mark` writes, from the key of the call, never from a `sender`. Everything else is refused, and so is a tool or an argument that
`ALLOWED` does not name, so one added later is refused until it is listed here. These places call this module, each one the single way in:
  * web/middleware.py `_AgentKeys`, which every MCP tool call passes: `limit` (the tool and its arguments);
  * service/update.py `update_item`, under the item lock: `check_item` (whose item it is and what is open on it);
  * service/writes.py `save`: `check_save` (the item's own write leaves a member's recorded steps and words as they were), and `mark` (whose key wrote the ask);
  * web/tools/anchors.py `_pr_anchor_note`: a `create` or `update` adds no anchor of its own.
A refusal is one `agent_key_refused` line (the agent, the board, the tool and which limit, never a value) and its text says what to do instead. A decision written again is one `agent_key_allowed` line."""
from __future__ import annotations

import contextvars
import dataclasses
import re
import time
from dataclasses import dataclass
from typing import Any, NoReturn

from fastmcp.exceptions import ToolError

from stackshot.core import members as _members
from stackshot.model import ask_leaves as _askl
from stackshot.model import ask_shape as _ask_shape
from stackshot.model import model as _model
from stackshot.model import steps as _steps
from stackshot.model import timeline as _timeline
from stackshot.core.text import one_line
from stackshot.model.item import is_open, meta_of
from stackshot.service import agent_keys as _keys
from stackshot.service import measure_stamps as _measures
from stackshot.service.update_args import UpdateArgs
from stackshot.waits import parked_step as _parked_step

RULE = "vm-held"      # the `reason` of the access-log line

_ITEM_ARGS = frozenset("""after anchors ask ask_by brief canvas check contact description draft draft_head due goal happened links mover needs next observers options priority project sender step_proof subject
    then until wait_anchor wait_event wait_kind wait_mode wait_reason waits""".split()) - {"anchors"}      # what `create` and `update` both take
ALLOWED: dict[str, frozenset[str] | None] = {      # None: a tool that only reads, whatever it is asked
    "brief": None, "get": None, "get_file": None, "sessions": None, "rules": None, "autonomy": None, "start": None,
    "canvas": frozenset({"action", "number", "version", "sender"}),
    "anchors": frozenset({"project", "items"}),
    "slack_post": frozenset({"channel", "text", "thread_ts"}),      # the tool lets through the one agent [slack_post] names (service/slack_post.py)
    "message": frozenset({"to", "text", "sender", "fyi", "question", "reply_to"}),
    "create": _ITEM_ARGS | frozenset({"agent", "owner", "owner_name", "request_id", "test"}),
    "update": _ITEM_ARGS | frozenset("""agent clear_after clear_ask clear_brief clear_canvas clear_check clear_draft clear_due clear_goal clear_hold clear_mover clear_needs clear_next clear_options clear_recycle
        clear_then clear_wait clear_wait_basis clear_wake done dropped expected_by expected_reason hold item_id outcome outcome_text owner owner_name reason recycle reword status step superseded_by supplies
        tell_him wait_basis wake watch_reason work""".split()),
    "complete": frozenset("description happened item_id outcome outcome_text reason sender superseded_by".split()),
}
_CANVAS_READS = ("read", "history", "list")
_HEAD_WORDS = {"from": "sender", "to": "recipients", "cc": "recipients", "subject": "subject", "attachments": "attachments", "in_gmail_draft": "Gmail draft"}      # a draft_head key as the member reads it
_SERVER_WORDS = re.compile(r"^(?:Changed: [^.]*\.|Nothing changed\.) ")      # what `_say_changed` puts before the writer's sentence
_QUESTION = frozenset({"ask", "options", "draft", "draft_head", "links"})      # what of an open decision its raiser may write again
_REVISION = _QUESTION | {"happened", "item_id", "sender", "agent"}      # …and every argument such a call may carry
_UNSENT = {f.name: f.default for f in dataclasses.fields(UpdateArgs) if f.default is not dataclasses.MISSING}      # what `update` reads as not passed; any other value, an empty one too, is acted on or may be

_INSTEAD = ("It may read, create an item, send a message as itself, update or complete an item it moves while no member step or decision is open on it, and write again an open decision it raised. For anything else, ask a session outside the VM to do it, "
            "or leave it for the member to do on the board.")


@dataclass
class Call:
    """One tool call of a VM-held key: the agent, the tool, its arguments, and the item it updates once `check_item` has seen it (`revising`: the call writes its own open decision again)."""
    agent: str
    tool: str
    args: dict[str, Any]
    gid: str = ""
    revising: bool = False
    logged: bool = False


HELD: "contextvars.ContextVar[Call | None]" = contextvars.ContextVar("vm_held_call", default=None)


def _refuse(agent: str, tool: str, why: str, text: str) -> NoReturn:
    _keys.log_refusal(RULE, agent, _keys.board(), tool, detail={"limit": why})
    raise ToolError(f"Refused: this agent key is marked VM-held, {text}")


def _given(value: Any) -> bool:
    return not (value is None or value == "" or value is False or value == [] or value == {})


def limit(agent: str, tool: str, args: Any) -> "contextvars.Token":
    """Refuse the call when a VM-held key may not make it, else mark it as such a key's (`HELD`); the token resets the mark."""
    a = args if isinstance(args, dict) else {}
    if tool not in ALLOWED:
        _refuse(agent, tool, "tool", f"and {tool} is not open to it. {_INSTEAD}")
    allowed = ALLOWED[tool]
    if allowed is not None:
        extra = sorted(k for k, v in a.items() if k not in allowed and _given(v))
        if "said" in extra:
            _refuse(agent, tool, "said", "so it cannot carry a member's words. Leave `said` out: the member answers on the board themselves, or a session outside the VM records what they said.")
        if extra:
            _refuse(agent, tool, "argument", f"and cannot send {', '.join('`' + k + '`' for k in extra)} to {tool}. Leave that out. {_INSTEAD}")
        if tool == "canvas" and str(a.get("action") or "").strip().lower() not in _CANVAS_READS:
            _refuse(agent, tool, "argument", f"and can only read canvases ({', '.join(_CANVAS_READS)}). Ask a session outside the VM to write the page.")
    return HELD.set(Call(agent, tool, dict(a)))


def _member_open(item: dict[str, Any], mod: Any) -> bool:
    """Whether a member's step or a decision stands open on the stored item. A step that carries the member's note does not count: they answered it, and the agent that moves the item judges the note."""
    meta = _parked_step.beside_note(meta_of(item))
    return bool(_model.clean(meta.get("ask")) or "decision" in [str(n).lower() for n in _as_list(meta.get("needs"))] or _steps.open_members(meta) or mod.owner_moves
                or (is_open(item) and _model.owner_state(meta, mod.today)))


def _as_list(v: Any) -> list[Any]:
    return v if isinstance(v, list) else [v] if v else []


def _revision(call: Call, shown: str, item: dict[str, Any], mod: Any) -> None:
    """Refuse unless the call writes again an open decision that this agent's own key raised, with a fresh ask and nothing else."""
    meta = meta_of(item)
    raised = str(_askl.rec_of(meta).get("key") or "")
    rows, _at, whose = _steps.member_rows(meta)
    open_rows = sum(1 for s, who in zip(rows, whose, strict=True) if who and s.get("status") == "open")
    movers = [w for k in ("mover", "then") if (w := _model.norm_who(meta.get(k))) and not _members.is_member(w)]      # a session stored to move it: another one has taken it over
    if not (is_open(item) and "decision" in [str(n).lower() for n in _as_list(meta.get("needs"))] and _model.clean(meta.get("ask")) and raised and _keys._same_agent(raised, call.agent)
            and all(_keys._same_agent(w, call.agent) for w in movers) and open_rows <= 1 and not meta.get("consent")):
        _refuse(call.agent, call.tool, "not-raiser", f"and {shown} has a member step or decision open that this key cannot write again: it rewrites only an open decision that it raised itself and still holds, "
                                                     "with no other member step beside it. Send a message (message tool) to a session outside the VM with what you have.")
    sent = _sent(call.args)
    if extra := sorted(sent - _REVISION):
        _refuse(call.agent, call.tool, "argument", f"and {shown} has a decision open: writing it again takes only {', '.join(sorted(_QUESTION))}. Leave out {', '.join('`' + k + '`' for k in extra)}.")
    withdrawn = any(_empties(call.args[k]) for k in sent & _QUESTION)
    if withdrawn or "ask" not in sent or (meta.get("options") and "options" not in sent):
        _refuse(call.agent, call.tool, "no-fresh-ask", f"and a change to the decision open on {shown} is a new question: send `ask` (and `options`, when it has them) in the same call as what changed. "
                                                       "It cannot withdraw the question or empty any part of it.")
    if "happened" not in sent or _empties(call.args["happened"]):
        _refuse(call.agent, call.tool, "no-happened", f"and a decision written again says what changed: send `happened` (one sentence) in the same call for {shown}.")
    call.revising = True


def _sent(args: dict[str, Any]) -> set[str]:
    """The arguments the call really passes: all but null and a value that is the parameter's own default."""
    return {k for k, v in args.items() if not (v is None or (k in _UNSENT and type(v) is type(_UNSENT[k]) and v == _UNSENT[k]))}


def _empties(v: Any) -> bool:
    """Would the tool read this value of a question argument as clearing it, or as nothing?"""
    if isinstance(v, str):
        return not v.strip() or v.strip().lower() in _ask_shape._ASK_NONE
    return not v


def check_item(gid: str, shown: str, item: dict[str, Any], mod: Any) -> None:
    """For the first item write of an `update` or `complete` call of a VM-held key (the server's own writes that follow from it are not the key's): refused unless no member step or decision is open on the item
    and the agent moves it. `item` is the stored one, read under the item lock, and `mod` what the model derives from it."""
    call = HELD.get()
    if call is None or call.gid or call.tool not in ("update", "complete"):
        return
    call.gid = gid
    if _member_open(item, mod):
        if call.tool == "update" and _QUESTION & _sent(call.args):
            _revision(call, shown, item, mod)
            return
        _refuse(call.agent, call.tool, "member-open", f"and {shown} has a member step or decision open, which only the member or a session outside the VM changes. Wait for the member's answer on the board, "
                                                      "or send a message (message tool) to a session outside the VM with what you have.")
    mover = _model.clean(mod.mover or mod.picker or meta_of(item).get("mover"))
    if not mover or not _keys._same_agent(mover, call.agent):
        _refuse(call.agent, call.tool, "not-mover", f"so it changes only an item it moves, and {shown} is not one. Send its mover a message (message tool), or create an item of your own.")


def _member_record(item: dict[str, Any]) -> tuple[list[Any], Any]:
    """What an item holds of its members' own: their steps that are no longer open, and the words stored as theirs."""
    meta = meta_of(item)
    rows, _at, whose = _steps.member_rows(meta)
    return [(s.get("text"), s.get("status"), s.get("by"), s.get("at")) for s, who in zip(rows, whose, strict=True) if who and s.get("status") != "open"], meta.get("said") or []


def check_save(gid: str, shown: str, before: dict[str, Any] | None, after: dict[str, Any]) -> None:
    """Refuse the save of the item a VM-held call writes when it would change or drop a member's step already ticked or dropped, or the words stored as a member's."""
    call = HELD.get()
    if call is None or call.gid != gid or before is None:
        return
    if call.revising:
        _check_revised(call, shown, meta_of(before), meta_of(after))
    (had, said), (has, says) = _member_record(before), _member_record(after)
    if said != says or any(row not in has for row in had):
        _refuse(call.agent, call.tool, "member-record", f"and this write would change a member's step or words already recorded on {shown}. Leave those as they are: no done, dropped or reword on a member's step.")


def _repeats(before: dict[str, Any], after: dict[str, Any]) -> bool:
    """Did this write add no sentence, or the writer's own last one again (the server's words before it aside, and a cut end allowed for)?"""
    had, has = _timeline.entries(before)[-1:], _timeline.entries(after)[-1:]
    if not had or had == has:
        return had == has
    said, new = _SERVER_WORDS.sub("", had[0]["text"]), has[0]["text"] if has else ""
    return new.startswith(said[:-1]) if said != had[0]["text"] and said.endswith("…") else new == said


def _changed_parts(before: dict[str, Any], after: dict[str, Any]) -> list[str]:
    """The parts of the question this write changed, in the words of the timeline line, read from the stored values and never from the call."""
    head, was = after.get("draft_head") or {}, before.get("draft_head") or {}
    parts = [("question", one_line(after.get("ask")) != one_line(before.get("ask"))), ("choices", after.get("options") != before.get("options")),
             ("message text", after.get("draft") != before.get("draft")),      # as stored: a line break moved is a change too
             *((word, head.get(key) != was.get(key)) for key, word in _HEAD_WORDS.items()), ("links", (after.get("links") or []) != (before.get("links") or []))]
    return list(dict.fromkeys(word for word, moved in parts if moved))


def _say_changed(before: dict[str, Any], meta: dict[str, Any]) -> None:
    """Put the changed parts before the writer's sentence in the timeline entry this write added: the writer picks the sentence, the server says what moved. The sentence is cut to fit, the parts never."""
    entries = _timeline.entries(meta)
    parts = _changed_parts(before, meta)
    head = f"Changed: {', '.join(parts)}. " if parts else "Nothing changed. "
    said, room = entries[-1]["text"], _timeline.MAX - len(head)
    entries[-1]["text"] = head + (said if len(said) <= room else said[:room - 1].rstrip() + "…")
    meta[_timeline.KEY] = entries


def _check_revised(call: Call, shown: str, before: dict[str, Any], after: dict[str, Any]) -> None:
    """What the revising write saves, whatever form its arguments took: the decision still asked, no part of it emptied, and (on its first save) a new timeline entry."""
    gone = [k for k in sorted(_QUESTION) if before.get(k) and not after.get(k)]
    if gone or "decision" not in [str(n).lower() for n in _as_list(after.get("needs"))]:
        _refuse(call.agent, call.tool, "emptied", f"and this write would empty part of the decision open on {shown}. Send the new value of what changed; a part cannot be removed.")
    if not call.logged and _repeats(before, after):
        _refuse(call.agent, call.tool, "no-happened", f"and `happened` repeats the last sentence on {shown}: say what changed this time.")


def mark(gid: str, before: dict[str, Any] | None, after: dict[str, Any]) -> None:
    """After the save has stamped the ask's record (metadata.ask_rec): when a VM-held call wrote the question, keep its key's agent there as `key` (a later change of it by any other writer drops that: model/ask_leaves.py `stamp`),
    and on a question written again `revised`, so an answer that names no question is not taken for it (service/answer.py). That question is put to the member anew: `asked_at` gets this time, once."""
    call = HELD.get()
    meta = after.get("metadata")
    if call is None or not isinstance(meta, dict) or not (rec := _askl.rec_of(meta)):
        return
    own = call.gid == gid and call.tool == "update"
    if own and call.revising:
        rec.update(key=call.agent, revised=True)
        if not call.logged:
            call.logged = True
            _say_changed((before or {}).get("metadata") or {}, meta)
            asked = meta.get(_measures.ASKED) or []
            if len(asked) == len(((before or {}).get("metadata") or {}).get(_measures.ASKED) or []):      # the save's own stamp added none: the same words asked again
                meta[_measures.ASKED] = [*asked, time.time()]
            _keys.log_allowed(RULE, call.agent, _keys.board(), call.tool, detail={"limit": "revise-decision"})
    elif (own or (call.tool == "create" and before is None)) and _askl.changed(meta, (before or {}).get("metadata")):
        rec["key"] = call.agent
