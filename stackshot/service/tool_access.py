"""tool_access.py: whether each MCP tool reads or writes, and which arguments of a write name its writer. The board-boundary rule is read on every board, write on the caller's own board, so each tool is one or the other.

`TOOL_CLASS` names every tool stackshot/web/server.py registers (tests/agent_keys_shadow_scenario.py fails when a registered tool is missing, or a name listed here is no tool). A tool whose class depends on its
arguments says `BY_ARGS`, and `_WRITES_BY_ARGS` holds its test. `is_write` answers for one call; a tool the table does not know counts as a write, so a new tool is held to the stricter rule until it is listed.

`ARGS` puts every argument of every tool that can write in one class, so what may name the writer is decided here and not where a check happens to look. tests/agent_key_signin_scenario.py walks the parameters of the
registered tools and fails on an argument, or a key of a structured one, that no class holds.
Pure: no file, no clock, no config. Stdlib only."""
from __future__ import annotations

from typing import Any, Callable

READ, WRITE, BY_ARGS = "read", "write", "by-args"

TOOL_CLASS: dict[str, str] = {
    "brief": READ,
    "get": READ,
    "get_file": READ,
    "sessions": READ,
    "rules": READ,
    "autonomy": READ,
    "start": READ,
    "create": WRITE,
    "update": WRITE,
    "complete": WRITE,
    "confirm": WRITE,
    "message": WRITE,
    "route": WRITE,
    "bump_versions": WRITE,
    "invite": WRITE,
    "slack_post": WRITE,
    "canvas": BY_ARGS,
    "anchors": BY_ARGS,
}

WRITER, TARGET, CONTENT = "writer", "target", "content"

# WRITER   says who the write is by: what is recorded as an author, a creator, or the agent whose status it is. A signed-in agent may name only itself here (service/agent_keys.py `sign`).
# TARGET   names someone the write is for or about: who gets a step, an item or a message, who watches it, whose transcript holds the quoted words. Free, as it is for any caller.
# CONTENT  names nobody the board acts on: words, dates, numbers, ids, switches.
# A structured argument is listed by its keys, `work.agent` for an object and `said[].session` for a list of objects; the text form of one (a JSON string) has the same keys.
ARGS: dict[str, dict[str, str]] = {
    "create": {
        WRITER: "sender owner owner_name",
        TARGET: "agent contact mover needs next observers then said[].session",
        CONTENT: "after anchors ask ask_by brief canvas check description draft due goal happened priority project request_id subject test until wait_anchor wait_event wait_kind wait_mode wait_reason "
                 "ask_rows[].name ask_rows[].value ask_rows[].note draft_head.from draft_head.to draft_head.cc draft_head.subject draft_head.attachments draft_head.in_gmail_draft links[].label links[].url options[].label options[].line options[].recommended "
                 "said[].tag said[].quote said[].msg said[].kind step_proof[].step step_proof[].proof waits[].kind waits[].until waits[].anchor waits[].event waits[].after",
    },
    "update": {
        WRITER: "sender owner owner_name work.agent",
        TARGET: "agent contact mover needs next observers reword.* tell_him then said[].session",
        CONTENT: "after anchors ask ask_by brief canvas check clear_after clear_ask clear_brief clear_canvas clear_check clear_draft clear_due clear_goal clear_hold clear_mover clear_needs clear_next clear_options "
                 "clear_rank clear_recycle clear_then clear_wait clear_wait_basis clear_wake description done draft dropped due expected_by expected_reason goal happened hold item_id outcome outcome_text priority "
                 "project rank reason recycle status step subject superseded_by supplies until wait_anchor wait_basis wait_event wait_kind wait_mode wait_reason wake watch_reason "
                 "ask_rows[].name ask_rows[].value ask_rows[].note draft_head.from draft_head.to draft_head.cc draft_head.subject draft_head.attachments draft_head.in_gmail_draft links[].label links[].url options[].label options[].line options[].recommended "
                 "said[].tag said[].quote said[].msg said[].kind step_proof[].step step_proof[].proof waits[].kind waits[].until waits[].anchor waits[].event waits[].after work.text work.state work.remove",
    },
    "complete": {WRITER: "sender", TARGET: "said[].session", CONTENT: "description happened item_id outcome outcome_text reason superseded_by said[].tag said[].quote said[].msg said[].kind"},
    "confirm": {WRITER: "sender", CONTENT: "item_id"},
    "message": {WRITER: "sender", TARGET: "to", CONTENT: "fyi question reply_to text"},
    "route": {WRITER: "sender", TARGET: "to", CONTENT: "notice reason ruling"},
    "canvas": {WRITER: "sender", CONTENT: "action number page title version"},
    "anchors": {CONTENT: "add items project remove"},
    "bump_versions": {CONTENT: "host"},
    "invite": {TARGET: "address", CONTENT: "remove"},
    "slack_post": {TARGET: "channel", CONTENT: "text thread_ts"},
}


def writer_args(tool: str) -> tuple[str, ...]:
    """The arguments of `tool` that name its writer, as `ARGS` writes them. A tool the table does not know is taken to have a `sender`: the stricter reading until it is listed, as with `is_write`."""
    return tuple(ARGS.get(tool, {WRITER: "sender"}).get(WRITER, "").split())


_CANVAS_READS = ("read", "history", "list")


def _canvas_writes(args: dict[str, Any]) -> bool:
    return str(args.get("action") or "").strip().lower() not in _CANVAS_READS


def _anchors_writes(args: dict[str, Any]) -> bool:
    return bool(args.get("add") or args.get("remove"))


_WRITES_BY_ARGS: dict[str, Callable[[dict[str, Any]], bool]] = {"canvas": _canvas_writes, "anchors": _anchors_writes}


def is_write(tool: str, args: Any) -> bool:
    """True when this call of `tool` writes (an unlisted tool counts as a write)."""
    cls = TOOL_CLASS.get(tool, WRITE)
    if cls == BY_ARGS:
        return _WRITES_BY_ARGS[tool](args if isinstance(args, dict) else {})
    return cls == WRITE
