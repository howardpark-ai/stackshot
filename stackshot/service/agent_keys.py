"""agent_keys.py: the shadow check of the board-boundary write rule, for the sender a tool call CLAIMS.

The rule (docs/principles.md SS-09): every agent reads on every board, writes only on its own board, belongs to exactly one board; only a personal board's user agent acts across boards. Today the
sender of a call is a label the caller typed. This module decides what the rule would say about that label, so the log shows what a key-proven sender would change before anything is refused.

    `[agent_keys] mode`   "off" (the default, and any value this module does not know): the check does nothing.
                          "observe": a call the rule would refuse writes one `agent_key_shadow` access-log line (tool, board, the claimed sender, the rule) and goes on.
                          "enforce": the call is refused with a ToolError that names the rule. Nothing in the repo sets it; a test covers it.

`check(tool, args)` is the one entry point; web/middleware.py `_AgentKeys` calls it for every tool call. A call that carries no sender claims nothing, so it is never judged, and a read is never judged.
A fault of the check (a roster that cannot be built) writes one stderr line and lets the call through, in every mode. Arguments and texts are never logged: the line holds the tool name, the board, the sender
(only when it has the shape of a name) and the rule.

Rules (`UNKNOWN_SENDER`, `OTHER_BOARD`), for a write by a sender that is no person of the board:
    unknown-sender   the roster lists no agent of that name (or an old name of one)
    other-board      the roster lists it on another board, and it is no personal board's user agent

The key of a direct connection (stage three): a caller may send the agent key the launcher issued (service/agent_key_store.py) in the request header `HEADER`. In mode observe or enforce, `verify` looks the key up for each
write, keeps the agent it proves in `VERIFIED` for the rest of that call, and writes one `agent_key_mismatch` access-log line when the key proves nobody (`key-unknown`) or proves another agent than the sender the call
writes (`sender-differs`). It blocks nothing and changes no item or message field, in any mode; a call with no key writes nothing. The line holds the tool, the board, the verified agent as `actor` and the claimed sender
in `detail` (each only when it has the shape of a name, else `?`), never the key. A sender written as an old name or alias of the agent is the same agent where the sessions registry can tell. Mode off reads no header and no file.
Stdlib plus the config, the roster, the key store and the access log."""
from __future__ import annotations

import contextvars
import re
import sys
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from stackshot.core import access_log as _access
from stackshot.core import config as _cfg
from stackshot.fleet import sessions_registry as _sr
from stackshot.service import agent_key_store as _store
from stackshot.service import tool_access as _tools

OFF, OBSERVE, ENFORCE = "off", "observe", "enforce"
MODES = (OFF, OBSERVE, ENFORCE)
UNKNOWN_SENDER, OTHER_BOARD = "unknown-sender", "other-board"
EVENT = "agent_key_shadow"
MISMATCH_EVENT = "agent_key_mismatch"
KEY_UNKNOWN, SENDER_DIFFERS = "key-unknown", "sender-differs"
HEADER = "x-stackshot-agent-key"      # the one request header that carries the key (HTTP names are case-blind)
VERIFIED: contextvars.ContextVar[str] = contextvars.ContextVar("agent_key_verified", default="")      # the agent the call's key proves ("" when none was sent or it proves nobody); set by `_AgentKeys` for the length of one tool call
ROSTER_TTL = 60.0          # seconds a built roster is reused: the check runs on every tool call and building one reads the record, the pages and the other boards' roles
_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,60}")      # the shape of a session name (web/requestlog.py): the only sender text a log line keeps


def mode() -> str:
    """`[agent_keys] mode`: "off" for a missing key, a value that is no word of MODES, or a table that is no table."""
    v = _cfg.get("agent_keys", "mode", default=OFF)
    v = v.strip().casefold() if isinstance(v, str) else ""
    return v if v in MODES else OFF


@dataclass(frozen=True)
class World:
    """What the rule is decided against; `load_world` reads it, a test hands its own."""
    board: str                                             # the board this server writes
    board_of: Callable[[str], str | None]                  # an agent's board by name or old name, case-folded; None when the roster lists none
    is_person: Callable[[str], bool]                       # a member of the board (a person), not an agent
    user_agents: frozenset[str] = field(default_factory=frozenset)      # case-folded names that may act across boards


def decide(tool: str, args: Any, world: World) -> tuple[str, str, str]:
    """(rule, sender, board) for a call the rule would refuse; ("", "", "") for one it lets through: a read, a call with no sender, a person, an agent of the board, a user agent."""
    a = args if isinstance(args, dict) else {}
    sender = re.sub(r"\s+", " ", str(a.get("sender") or "")).strip() if isinstance(a.get("sender"), str) else ""
    if not sender or not _tools.is_write(tool, a):
        return "", "", ""
    board = a.get("board").strip() if isinstance(a.get("board"), str) and a["board"].strip() else world.board
    key = sender.casefold()
    if world.is_person(sender):
        return "", "", ""
    home = world.board_of(key)
    if home is None:
        return UNKNOWN_SENDER, sender, board
    if home.casefold() != board.casefold() and key not in world.user_agents:
        return OTHER_BOARD, sender, board
    return "", "", ""


def refusal_text(rule: str, sender: str, board: str) -> str:
    """The ToolError text of `enforce`, naming the rule."""
    who = sender if _NAME.fullmatch(sender) else "the sender"
    if rule == UNKNOWN_SENDER:
        return f"Refused: {who} is not a registered agent of the {board} board. An agent writes only on its own board."
    return f"Refused: {who} belongs to another board, not {board}. An agent writes only on its own board (only a personal board's user agent acts across boards)."


_cache: tuple[float, World] | None = None


def load_world() -> World:
    """The live world: this board's roster (reused for ROSTER_TTL seconds), the members, the personal boards' user agents. Raises what the roster builder raises."""
    global _cache
    now = time.monotonic()
    if _cache is not None and now - _cache[0] < ROSTER_TTL:
        return _cache[1]
    from stackshot.core import boards as _boards          # at the call: both import a lot
    from stackshot.core import members as _members
    from stackshot.projects import roster_read as _roster_read
    ros = _roster_read.load_roster()
    homes: dict[str, str] = {}
    for e in ros.entries.values():
        for n in (e.name, *e.aliases):
            homes.setdefault(n.casefold(), e.board)
    w = World(board=ros.board, board_of=homes.get, is_person=_members.is_member, user_agents=frozenset(_boards.user_agents()))
    _cache = (now, w)
    return w


def check(tool: str, args: Any, *, world: Callable[[], World] | None = None) -> None:
    """The one entry point. off: nothing. observe: one access-log line for a call the rule would refuse. enforce: raises ToolError with the rule's text. Never raises for a fault of its own."""
    m = mode()
    if m == OFF:
        return
    try:
        rule, sender, board = decide(tool, args, (world or load_world)())
    except Exception as e:  # noqa: BLE001 — a check that cannot be made never costs a call
        print(f"agent keys: check not made for {tool}: {e.__class__.__name__}", file=sys.stderr, flush=True)
        return
    if not rule:
        return
    if m == ENFORCE:
        from fastmcp.exceptions import ToolError          # at the call: the check of mode off needs none
        raise ToolError(refusal_text(rule, sender, board))
    _access.event(EVENT, "refused", actor=sender.casefold() if _NAME.fullmatch(sender.casefold()) else "?", board=board, reason=rule, tool=tool)


def verified() -> str:
    """The agent the current call's key proves, or "" (no key, an unknown key, mode off, or outside a call)."""
    return VERIFIED.get()


def _name(text: str) -> str:
    t = text.casefold()
    return t if _NAME.fullmatch(t) else "?"


def _same_agent(sender: str, agent: str) -> bool:
    """Whether the written sender is the agent the key proves: the registry answers by permanent id (so an old name or an alias is the same agent); where it cannot tell, the names are compared case-folded."""
    r = _sr.same(sender, agent)
    return r if r is not None else _name(sender) == _name(agent)


def verify(tool: str, args: Any, headers: Any) -> str:
    """The agent the request's key proves ("" for none), and one `agent_key_mismatch` line when a write's key proves nobody or another agent than its sender. Mode off returns "" without reading the key. Never raises, never blocks."""
    try:
        if mode() == OFF:
            return ""
        key = headers.get(HEADER) if hasattr(headers, "get") else None
        if not isinstance(key, str) or not key.strip():
            return ""
        agent = _store.agent_for_key(key.strip()) or ""
        a = args if isinstance(args, dict) else {}
        if not _tools.is_write(tool, a):
            return agent
        sender = re.sub(r"\s+", " ", a["sender"]).strip() if isinstance(a.get("sender"), str) else ""
        board = a["board"].strip() if isinstance(a.get("board"), str) and a["board"].strip() else ""
        if not agent:
            _access.event(MISMATCH_EVENT, "observed", actor="?", board=board, reason=KEY_UNKNOWN, tool=tool, detail={"claimed": _name(sender)} if sender else None)
        elif sender and not _same_agent(sender, agent):
            _access.event(MISMATCH_EVENT, "observed", actor=_name(agent), board=board, reason=SENDER_DIFFERS, tool=tool, detail={"claimed": _name(sender)})
        return agent
    except Exception as e:  # noqa: BLE001 — a key that cannot be checked costs nothing
        print(f"agent keys: key not checked for {tool}: {e.__class__.__name__}", file=sys.stderr, flush=True)
        return ""
