"""vm_held.py: what a key the issuing side marked VM-held may do (the key store's `mark_of`). A key held inside a VM counts as readable by anything in that VM, so it never acts for a member.

It may read, create an item, send a message as itself (and post to Slack, where the server names it for that), and update or complete an item it moves while no member step or decision is open on it. Everything else is refused, and so is a tool or an argument that
`ALLOWED` does not name, so one added later is refused until it is listed here. These places call this module, each one the single way in:
  * web/middleware.py `_AgentKeys`, which every MCP tool call passes: `limit` (the tool and its arguments);
  * service/update.py `update_item`, under the item lock: `check_item` (whose item it is and what is open on it);
  * service/writes.py `save`: `check_save` (the item's own write leaves a member's recorded steps and words as they were);
  * web/tools/anchors.py `_pr_anchor_note`: a `create` or `update` adds no anchor of its own.
A refusal is one `agent_key_refused` line (the agent, the board, the tool and which limit, never a value) and its text says what to do instead."""
from __future__ import annotations

import contextvars
from dataclasses import dataclass
from typing import Any, NoReturn

from fastmcp.exceptions import ToolError

from stackshot.model import model as _model
from stackshot.model import steps as _steps
from stackshot.model.item import is_open, meta_of
from stackshot.service import agent_keys as _keys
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

_INSTEAD = ("It may read, create an item, send a message as itself, and update or complete an item it moves while no member step or decision is open on it. For anything else, ask a session outside the VM to do it, "
            "or leave it for the member to do on the board.")


@dataclass
class Call:
    """One tool call of a VM-held key: the agent, the tool, and the item it updates once `check_item` has seen it."""
    agent: str
    tool: str
    gid: str = ""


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
    return HELD.set(Call(agent, tool))


def _member_open(item: dict[str, Any], mod: Any) -> bool:
    """Whether a member's step or a decision stands open on the stored item. A step that carries the member's note does not count: they answered it, and the agent that moves the item judges the note."""
    meta = _parked_step.beside_note(meta_of(item))
    return bool(_model.clean(meta.get("ask")) or "decision" in [str(n).lower() for n in _as_list(meta.get("needs"))] or _steps.open_members(meta) or mod.owner_moves
                or (is_open(item) and _model.owner_state(meta, mod.today)))


def _as_list(v: Any) -> list[Any]:
    return v if isinstance(v, list) else [v] if v else []


def check_item(gid: str, shown: str, item: dict[str, Any], mod: Any) -> None:
    """For the first item write of an `update` or `complete` call of a VM-held key (the server's own writes that follow from it are not the key's): refused unless no member step or decision is open on the item
    and the agent moves it. `item` is the stored one, read under the item lock, and `mod` what the model derives from it."""
    call = HELD.get()
    if call is None or call.gid or call.tool not in ("update", "complete"):
        return
    call.gid = gid
    if _member_open(item, mod):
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
    (had, said), (has, says) = _member_record(before), _member_record(after)
    if said != says or any(row not in has for row in had):
        _refuse(call.agent, call.tool, "member-record", f"and this write would change a member's step or words already recorded on {shown}. Leave those as they are: no done, dropped or reword on a member's step.")
