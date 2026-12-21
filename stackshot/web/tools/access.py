"""access.py: whether each MCP tool reads or writes, kept beside the tools. The board-boundary rule is read on every board, write on the caller's own board, so each tool is one or the other.

`TOOL_CLASS` names every tool this package registers (tests/agent_keys_shadow_scenario.py fails when a registered tool is missing, or a name listed here is no tool). A tool whose class depends on its
arguments says `BY_ARGS`, and `_WRITES_BY_ARGS` holds its test. `is_write` answers for one call; a tool the table does not know counts as a write, so a new tool is held to the stricter rule until it is listed.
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
    "create": WRITE,
    "update": WRITE,
    "complete": WRITE,
    "confirm": WRITE,
    "message": WRITE,
    "route": WRITE,
    "bump_versions": WRITE,
    "invite": WRITE,
    "canvas": BY_ARGS,
    "anchors": BY_ARGS,
}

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
