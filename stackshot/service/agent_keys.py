"""agent_keys.py: the shadow check of the board-boundary write rule, for the sender a tool call CLAIMS.

The rule (docs/principles.md SS-09): every agent reads on every board, writes only on its own board, belongs to exactly one board; only a personal board's user agent acts across boards. Today the
sender of a call is a label the caller typed. This module decides what the rule would say about that label, so the log shows what a key-proven sender would change before anything is refused.

    `[agent_keys] mode`   "off" (the default, and any value this module does not know): the check does nothing.
                          "observe": a call the rule would refuse writes one `agent_key_shadow` access-log line (tool, board, the claimed sender, the rule) and goes on.
                          "enforce": the call is refused with a ToolError that names the rule, with one `agent_key_refused` line. Nothing in the repo sets it; a test covers it.
A `message` by an agent of another board is how a note reaches this board's agents, so this rule refuses it in no mode, for a signed-in agent too: it writes the same access-log line with outcome `observed` and the rule `cross-board-message`.
A call of an agent signed in by its key (below) is not a shadow case: the rule refuses it in observe as in enforce, and it judges the agent the key proves, on every write: whatever sender it writes, with an empty one or none, and on a tool that takes no sender.

Key rules (stage five), for a write of a call that is not signed in and claims a sender. Each is off until its key names a day, and runs in observe and enforce:
    `[agent_keys] no_key_log_from`      `no-key`: the call's key proves no agent (none sent, or one that proves nobody). A member, a personal board's user agent (it has no key: it writes through a front door) and a `message`
                                        by another board's agent are not held to it.
    `[agent_keys] wrong_key_log_from`   `sender-differs`: the key of the header proves another agent than the sender. (A signed-in agent is held to this by `sign` already, with no wait.)
The day (YYYY-MM-DD, in `[instance] timezone`) and the LOG_DAYS full days after it only log: one `agent_key_shadow` line, outcome `observed`, whose `detail.refused_from` is the first day of refusal. From that day the
call is refused, with one `agent_key_refused` line.

`check(tool, args)` is the one entry point; web/middleware.py `_AgentKeys` calls it for every tool call. A call with no signed-in agent that carries no sender claims nothing, so it is never judged, and a read is never judged.
A fault of the check (a roster that cannot be built) writes one stderr line and lets the call through, in every mode. Arguments and texts are never logged: the line holds the tool name, the board, the sender
(only when it has the shape of a name or of a cse_ id) and the rule.

Rules (`UNKNOWN_SENDER`, `OTHER_BOARD`), for a write by a sender that is no person of the board:
    unknown-sender   the roster lists no agent of that name (or an old name of one)
    other-board      the roster lists it on another board, and it is no personal board's user agent (a `message` of such an agent is `cross-board-message` instead, logged and let through)

The key of a direct connection (stage three): a caller may send the agent key the launcher issued (service/agent_key_store.py) in the request header `HEADER`. In mode observe or enforce, `verify` looks the key up for each
write, keeps the agent it proves in `VERIFIED` for the rest of that call, and writes one `agent_key_mismatch` access-log line when the key proves nobody (`key-unknown`) or proves another agent than the sender the call
writes (`sender-differs`). It blocks nothing and changes no item or message field, in any mode; a call with no key writes nothing. The line holds the tool, the board, the verified agent as `actor` and the claimed sender
in `detail` (each only when it has the shape of a name, the sender also of a cse_ id, else `?`), never the key. A sender written as an old name, an alias or a session id of the agent is the same agent where the sessions registry or the fleet view can tell. Mode off reads no header and no file.

Sign-in by key (stage five): a client that connects with `Authorization: Bearer ssk_...` (the key of the store, 43 characters after the prefix) is signed in as the one agent the key belongs to, on the one board whose
store holds it, and as nobody else: never the owner, never a member. `sign_in(token)` is the whole decision, for the board's own sign-in (`web/auth/oauth.py _Provider.verify_token`, before any other check, so a key is
never handed to Google; it is also what the board's token check for the sign-in service asks: `web/routes/door_verify.py`). It signs an agent in when `[agent_keys] mode` is `observe` or `enforce`, with the same restrictions in both:
    off               the store is not read; a bearer that starts with `ssk_` is refused (401) as any bearer the board does not know, with one `agent_key_refused` line (`mode-off`)
    observe, enforce  the key signs in; the mode still decides what the board-boundary rule does to a call with no key (observe logs, enforce refuses)
The store is read again whenever its file changed, so a key revoked by `tools/agent_keys.py revoke` is refused at the next request, with no restart. A call of an agent that is already signed in (it came through the
front door, or on the board's own sign-in) is checked against the store again, and against the key's stamp (`still_signed_in`: a key issued again for the same agent is another stamp, so the old sign-in ends at once, whatever
window a signed identity has). A signed-in agent is never a member and never the owner: `web/auth/oauth.py _who` answers it with the label `agent:<name>`, which no member list holds, and the invite tool refuses it.
One thing it does for the board's person: on a personal board, an agent the roster lists on that board (`of_this_board`) adds own-account anchors (web/tools/anchors.py, one `agent_key_account_anchor` line).
The writer of its call comes from the signed-in identity in one place, `sign`: an argument that names a writer (`tool_access.ARGS`: `sender`, create's and update's `owner` and `owner_name`, the `agent` of update's `work`)
must name this agent or the call is refused, and the tool gets the agent's name as `sender` whatever was typed, so what it records and who it holds the write to is that agent, never the item's mover. Arguments that
name who gets a step, an item or a message stay free. Every write of it is stamped with the agent as its verified writer (`VERIFIED`, stage four).
Every sign-in writes one `agent_key_signin` line and every refusal one `agent_key_refused` line (access_log.event, none held back: each request is one line; `sign_in(others=True)` is the one exception, for a `mode-off` answer or a key this board does not hold), with event, the agent (`?` when the key proves nobody), the board
and the reason: `mode-off`, `malformed` (it holds a key's prefix and is not exactly a key: another shape, or a space or a quote around it), `key-unknown` (no such key; a revoked or replaced key is this too, as the store keeps only hashes, and so is
a key that stopped working because another session took its name: that line names the agent), `wrong-board` (the key's entry names another board than this one, or a call named another board: the front door logs that), `board-name` (this board's name cannot be written in an agent identity), `sender-differs` (a write names another writer), `check-failed` (the check itself raised). No line holds a key, a part of
one or a hash.
Stdlib plus the config, the roster, the key store, the front door's identity words and the access log."""
from __future__ import annotations

import contextvars
import datetime as dt
import json
import re
import sys
import time
from dataclasses import dataclass, field, replace
from typing import Any, Callable

from stackshot.anchors import anchors as _anc

from stackshot.core import access_log as _access
from stackshot.core import config as _cfg
from stackshot.core import frontdoor_identity as _ident
from stackshot.core import members as _members
from stackshot.fleet import sessions_registry as _sr
from stackshot.model import work as _work
from stackshot.service import agent_key_store as _store
from stackshot.service import tool_access as _tools

OFF, OBSERVE, ENFORCE = "off", "observe", "enforce"
MODES = (OFF, OBSERVE, ENFORCE)
UNKNOWN_SENDER, OTHER_BOARD = "unknown-sender", "other-board"
CROSS_MESSAGE = "cross-board-message"      # not a refusal: the rule of a `message` by an agent of another board, which `check` only logs
EVENT = "agent_key_shadow"
MISMATCH_EVENT = "agent_key_mismatch"
KEY_UNKNOWN, SENDER_DIFFERS = "key-unknown", "sender-differs"
MALFORMED, MODE_OFF, WRONG_BOARD, BOARD_NAME = "malformed", "mode-off", _ident.AGENT_WRONG_BOARD, "board-name"
CHECK_FAILED = "check-failed"
MARK_UNREAD = "mark-unreadable"      # a key whose entry carries no mark it may stand without, or one that is no known word (agent_key_store.mark_of)
NO_KEY = "no-key"
KEY_RULES = {NO_KEY: "no_key_log_from", SENDER_DIFFERS: "wrong_key_log_from"}      # a key rule and the `[agent_keys]` key that switches it on
LOG_DAYS = 3      # the full days a key rule only logs, after the day its config key names


class _Unchecked(str):
    pass


UNCHECKED = _Unchecked()      # `verify`'s answer for a key it could not check: an empty name, so it proves nobody, and no key rule is held to the call
SIGNIN_EVENT, REFUSED_EVENT = _ident.AGENT_SIGNIN_EVENT, _ident.AGENT_REFUSED_EVENT
ALLOWED_EVENT = "agent_key_allowed"      # a VM-held key's write of its own open decision, or of a page beside it (service/vm_held.py, vm_canvas.py)
KEY_SHAPE = re.compile(rf"{re.escape(_store.PREFIX)}[A-Za-z0-9_-]{{43}}")      # a key as `agent_key_store.issue` makes it: the prefix and token_urlsafe(32)
HEADER = "x-stackshot-agent-key"      # the one request header that carries the key (HTTP names are case-blind)
VERIFIED: contextvars.ContextVar[str] = contextvars.ContextVar("agent_key_verified", default="")      # the agent the call's key proves ("" when none was sent or it proves nobody); set by `_AgentKeys` for the length of one tool call
ROSTER_TTL = 60.0          # seconds a built roster is reused: the check runs on every tool call and building one reads the record, the pages and the other boards' roles
_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,60}")      # the shape of a session name (web/requestlog.py): a log line keeps it
_CSE = re.compile(r"cse_[0-9A-Za-z]{20,60}")      # the shape of a cloud session id: a log line keeps it too, so a refused one can be traced

StoreError = _store.StoreError


def listing() -> list[dict[str, Any]]:
    """The keys the store holds, without a key or a hash, for the client API's key list (service/outside_reads.py) and service/member_scope.py: the store is read through this module only."""
    return _store.listing()


def member_of(agent: str) -> str:
    """The member the key of `agent` records, "" for none, for service/member_scope.py. Raises StoreError."""
    return _store.member_of(agent)


def live_entry(agent: str) -> dict[str, Any] | None:
    """The store's entry of the working key `agent` holds for this board, or None, for service/member_scope.py. Raises StoreError."""
    return _store.live_entry(agent)


def tied_vm(entry: dict[str, Any]) -> str:
    """The VM `agent_keys.py tie` recorded on a key while that still counts, else "", for service/vm_canvas.py."""
    return _store.tied_vm(entry)


def mode() -> str:
    """`[agent_keys] mode`: "off" for a missing key, a value that is no word of MODES, or a table that is no table."""
    v = _cfg.get("agent_keys", "mode", default=OFF)
    v = v.strip().casefold() if isinstance(v, str) else ""
    return v if v in MODES else OFF


def refused_from(rule: str) -> dt.date | None:
    """The first day the key rule `rule` refuses: the one after the LOG_DAYS full days that follow the day its `[agent_keys]` key names. None (the rule is off) when the key is unset or names no day."""
    day = _cfg.iso_day(_cfg.get("agent_keys", KEY_RULES[rule], default=None))
    return None if day is None else day + dt.timedelta(days=LOG_DAYS + 1)


@dataclass(frozen=True)
class World:
    """What the rule is decided against; `load_world` reads it, a test hands its own."""
    board: str                                             # the board this server writes
    board_of: Callable[[str], str | None]                  # an agent's board by name or old name, case-folded; None when the roster lists none
    is_person: Callable[[str], bool]                       # a member of the board (a person), not an agent
    user_agents: frozenset[str] = field(default_factory=frozenset)      # case-folded names that may act across boards
    names_of_id: Callable[[str], list[str]] = lambda _: []      # the names of the session a session id stands for; [] for no id and for one nothing maps


def decide(tool: str, args: Any, world: World) -> tuple[str, str, str]:
    """(rule, sender, board) for a call the rule would refuse, or CROSS_MESSAGE for a `message` by another board's agent; ("", "", "") for one it lets through unremarked: a read, a call with no sender, a person, an agent of the board, a user agent."""
    a = args if isinstance(args, dict) else {}
    sender = _claimed(tool, a)
    if not sender or _passes(sender, world):
        return "", "", ""
    board = _board_of_call(a, world)
    key = sender.casefold()
    home = world.board_of(key)
    if home is None:      # a caller may write its session id: it is judged by the first name of that session the roster lists
        key, home = next(((n.casefold(), world.board_of(n.casefold())) for n in world.names_of_id(sender) if world.board_of(n.casefold()) is not None), (key, None))
    if home is None:
        return UNKNOWN_SENDER, sender, board
    if home.casefold() != board.casefold():
        return (CROSS_MESSAGE if tool == "message" else OTHER_BOARD), sender, board
    return "", "", ""


def _claimed(tool: str, a: dict[str, Any]) -> str:
    """The sender a write claims; "" for a read and for a call with none."""
    sender = re.sub(r"\s+", " ", a["sender"]).strip() if isinstance(a.get("sender"), str) else ""
    return sender if sender and _tools.is_write(tool, a) else ""


def _passes(sender: str, world: World) -> bool:
    """Whether the sender passes wherever it writes: a member of the board, or a user agent, by name or session id (on every board, one whose roster does not list it included)."""
    return world.is_person(sender) or bool(world.user_agents.intersection(n.casefold() for n in (sender, *world.names_of_id(sender))))


def _board_of_call(a: dict[str, Any], world: World) -> str:
    return a["board"].strip() if isinstance(a.get("board"), str) and a["board"].strip() else world.board


def _key_rule(tool: str, args: Any, world: World, rule: str, proven: str) -> tuple[str, str, str]:
    """(key rule, sender, board) for a write of a call that is not signed in; ("", "", "") when neither key rule is about it. `rule` is what `decide` answered for it, `proven` the agent the header key proves ("" for none)."""
    a = args if isinstance(args, dict) else {}
    sender = _claimed(tool, a)
    if not sender:
        return "", "", ""
    if proven:
        broken = "" if _same_agent(sender, proven) else SENDER_DIFFERS
    else:
        broken = "" if rule == CROSS_MESSAGE or _passes(sender, world) else NO_KEY
    return (broken, sender, _board_of_call(a, world)) if broken else ("", "", "")


def _key_refusal_text(rule: str, sender: str, proven: str) -> str:
    """The ToolError text of a key rule past its days of logging."""
    who = sender if _NAME.fullmatch(sender) else "the sender"
    if rule == NO_KEY:
        return f"Refused: this write by {who} carries no agent key. An agent writes on the connection that holds the key its launcher issued."
    return f"Refused: the key of this call belongs to {proven}, not to {who}. A write goes as the agent its key belongs to."


def refusal_text(rule: str, sender: str, board: str) -> str:
    """The ToolError text of `enforce`, naming the rule."""
    who = sender if _NAME.fullmatch(sender) else "the sender"
    if rule == UNKNOWN_SENDER:
        return f"Refused: {who} is not a registered agent of the {board} board. An agent writes only on its own board."
    return f"Refused: {who} belongs to another board, not {board}. An agent writes only on its own board (only a personal board's user agent acts across boards)."


_cache: tuple[float, World] | None = None


def _names_of_id(ref: str) -> list[str]:
    """The names of the session the session id `ref` stands for (anchors.canonical, over the fleet registry), less one another session has now. A cse_ id is read through the transcripts whose reports named it as their bridge, and has names only when
    every one that has any has the same ones. [] for a name and for an id nothing maps."""
    if not _anc.is_id(ref):
        return []
    ids = [ref]
    if ref.startswith("cse_"):
        from stackshot.fleet import clients as _clients      # at the call, as load_world's imports are
        ids = _clients.bridged(ref)
    found = {tuple(n for n in _sr.names_of(sid) if _sr.resolve(n) == sid) for sid in map(_anc.canonical, ids)} - {()}
    return list(found.pop()) if len(found) == 1 else []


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
    home = _boards.home_beside()      # a board whose config names no `[board_create] main_state` has none of the home instance's agents in its roster, and their messages must still arrive
    for n in _boards.agent_boards([home] if home else []):
        homes.setdefault(n.casefold(), _boards.roster_name_of(home, home))
    w = World(board=ros.board, board_of=homes.get, is_person=_members.is_member, user_agents=frozenset(_boards.user_agents()), names_of_id=_names_of_id)
    _cache = (now, w)
    return w


def of_this_board(agent: str) -> bool:
    """Whether the roster lists the agent `agent` on this board. It answers a grant, so a roster that cannot be built is a no (`check` lets such a call through), and a user agent of another board is a no too."""
    try:
        w = load_world()
        home = w.board_of(agent.casefold())
    except Exception as e:  # noqa: BLE001
        print(f"agent keys: board of an agent not read: {e.__class__.__name__}", file=sys.stderr, flush=True)
        return False
    return home is not None and home.casefold() == w.board.casefold()


def log_refusal(rule: str, sender: str, board: str, tool: str, *, event: str = REFUSED_EVENT, detail: dict[str, Any] | None = None) -> None:
    """The one access-log line of a refusal of the board rule: who, the board, the rule and the tool, never an argument or a text. Never raises."""
    _access.event(event, "refused", actor=_name(sender) if sender else "", board=board, reason=rule, tool=tool, detail=detail)


def log_allowed(rule: str, sender: str, board: str, tool: str, *, detail: dict[str, Any] | None = None) -> None:
    """The one access-log line of a write a key's limit lets through by exception, the pair of `log_refusal`. Never raises."""
    _access.event(ALLOWED_EVENT, "ok", actor=_name(sender), board=board, reason=rule, tool=tool, detail=detail)


def check(tool: str, args: Any, *, world: Callable[[], World] | None = None, signed: str = "", proven: str = "") -> None:
    """The one entry point. off: nothing. observe: one access-log line for a call the rule would refuse. enforce: one `agent_key_refused` line and ToolError with the rule's text. CROSS_MESSAGE is one `observed` line in either, never a refusal. Never raises for a fault of its own.
    `signed` is the agent signed in by its key ("" for any other caller): every write of such a call is judged, by the agent's own name whatever sender it carries (`sign` has made it the agent's) or with none, a member
    of that name lifts nothing, and a refusal holds in observe too. For any other caller the key rules follow (`proven`, the agent its header key proves)."""
    m = mode()
    if m == OFF:
        return
    if signed:
        args = {**(args if isinstance(args, dict) else {}), "sender": signed}
    try:
        w = (world or load_world)()
        rule, sender, board = decide(tool, args, replace(w, is_person=lambda _: False) if signed else w)
    except Exception as e:  # noqa: BLE001 — a check that cannot be made never costs a call
        print(f"agent keys: check not made for {tool}: {e.__class__.__name__}", file=sys.stderr, flush=True)
        return
    if rule:
        refused = rule != CROSS_MESSAGE
        if refused and (m == ENFORCE or signed):
            from fastmcp.exceptions import ToolError          # at the call: the check of mode off needs none
            log_refusal(rule, sender, board, tool)
            raise ToolError(refusal_text(rule, sender, board))
        _access.event(EVENT, "refused" if refused else "observed", actor=_name(sender), board=board, reason=rule, tool=tool)
    if not signed and proven is not UNCHECKED:
        _check_key(tool, args, w, rule, proven)


def _check_key(tool: str, args: Any, world: World, rule: str, proven: str) -> None:
    """The key rules for a call that is not signed in: nothing, one would-refuse line while a rule only logs, or its refusal (ToolError and one line). A fault of its own lets the call through, as in `check`."""
    try:
        broken, sender, board = _key_rule(tool, args, world, rule, proven)
        start = refused_from(broken) if broken else None
        if start is None:
            return
        early = dt.datetime.fromtimestamp(time.time(), _cfg.tz()).date() < start
    except Exception as e:  # noqa: BLE001
        print(f"agent keys: key rule not checked for {tool}: {e.__class__.__name__}", file=sys.stderr, flush=True)
        return
    actor, detail = (_name(proven), {"claimed": _name(sender)}) if broken == SENDER_DIFFERS else (_name(sender), {})
    if early:
        _access.event(EVENT, "observed", actor=actor, board=board, reason=broken, tool=tool, detail={**detail, "refused_from": start.isoformat()})
        return
    _access.event(REFUSED_EVENT, "refused", actor=actor, board=board, reason=broken, tool=tool, detail=detail or None)
    from fastmcp.exceptions import ToolError
    raise ToolError(_key_refusal_text(broken, sender, proven))


def log_bridged(tool: str, args: Any, *, signed: str = "", proven: str = "", world: Callable[[], World] | None = None) -> None:
    """One `agent_key_bridge` line for a write the checks above let through whose `cse_` writer they took for an agent through a session row's bridge. `args` are the caller's own, before `sign` rewrote them.
    Nothing for a writer the checks did not take (another board, another agent than the key's): their own lines say that. Mode off does nothing. Never raises."""
    try:
        if mode() == OFF or not isinstance(args, dict) or not _tools.is_write(tool, args):
            return
        paths = _tools.writer_args(tool) if signed else ("sender",)      # only a signed-in call is held to the writer arguments beside `sender`
        named = (_NESTED[p][0](args.get(p.partition(".")[0])) if "." in p else _words(args.get(p)) for p in paths)
        cse = next((v for v in named if _CSE.fullmatch(v)), "")
        names = _names_of_id(cse) if cse else []
        if not names:
            return
        agent = signed or proven
        if agent and not _same_agent(cse, agent):
            return
        w = (world or load_world)()
        if not signed:
            if decide(tool, args, w)[0]:
                return
            agent = agent or next((n for n in names if w.board_of(n.casefold()) is not None), names[0])
        _access.event("agent_key_bridge", actor=_name(agent), board=_board_of_call(args, w), tool=tool, detail={"claimed": cse})
    except Exception as e:  # noqa: BLE001
        print(f"agent keys: bridged writer not logged for {tool}: {e.__class__.__name__}", file=sys.stderr, flush=True)


def verified() -> str:
    """The agent the current call's key proves, or "" (no key, an unknown key, mode off, or outside a call)."""
    return VERIFIED.get()


def _name(text: str) -> str:
    """The sender or agent as a log line keeps it: a name case-folded, a cloud session id as written, else "?"."""
    if _CSE.fullmatch(text):
        return text
    t = text.casefold()
    return t if _NAME.fullmatch(t) else "?"


def _same_agent(sender: str, agent: str) -> bool:
    """Whether the written sender is the agent the key proves: the registry answers by permanent id (so an old name, an alias or a session id it holds is the same agent); where it cannot tell, the names are compared
    case-folded, a session id (a cloud session's cse_ id included) by the names of its session (`_names_of_id`)."""
    r = _sr.same(sender, agent)
    return r if r is not None else _name(agent) in {_name(n) for n in (sender, *_names_of_id(sender))}


def verify(tool: str, args: Any, headers: Any) -> str:
    """The agent the request's key proves ("" for none), and one `agent_key_mismatch` line when a write's key proves nobody or another agent than its sender. Mode off returns "" without reading the key. A fault of the check answers UNCHECKED. Never raises, never blocks."""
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
        return UNCHECKED


def vm_held(agent: str) -> bool:
    """Whether the key `agent` holds is held to what a VM-held key may do (service/vm_held.py): anything but a key that reads as ordinary, a store that cannot be read included."""
    try:
        return _store.mark_of_agent(agent) != _store.ORDINARY
    except _store.StoreError:
        return True


# ------------------------------------------------------------------------------------------------ sign-in by a bearer key

@dataclass(frozen=True)
class SignedIn:
    agent: str      # the agent's name as the store writes it
    board: str      # this board's name, lower case
    sid: str        # the store's stamp of the key (agent_key_store.stamp)
    member: str = ""      # the member whose own agent the key is marked as; "" for an unmarked key
    vm_held: bool = False      # a VM-held key: at the front door it reaches no personal brain


_KEY_IN = re.compile(rf"(?<![A-Za-z0-9._~+/-]){re.escape(_store.PREFIX)}")      # the prefix where a token could start: at the front, or after a character no bearer token holds (RFC 6750), such as a space, a tab or a quote


def is_key(token: Any) -> bool:
    """Whether a bearer token holds an agent key: such a token is never handed to another sign-in, so a key is never sent to Google. The MCP bearer parser takes all that follows `Bearer ` and trims nothing, so a second space
    or a tab before the key is part of the token here; `sign_in` refuses that one as `malformed`."""
    return isinstance(token, str) and _KEY_IN.search(token) is not None


def _refused(reason: str, agent: str = "?", board: str = "") -> None:
    """One `agent_key_refused` line, never held back (a refusal is a line each time): the key is never in it."""
    _access.event(REFUSED_EVENT, "refused", actor=agent, board=board, reason=reason)


def _mark(member: Any, agent: str, owns: Callable[[str, str], bool] | None) -> str:
    """The member a sign-in carries for the front door: the one the key records, only while `owns(member, agent)` says `agent` is still that member's on this board, asked at each sign-in. "" otherwise,
    with no `owns`, when that cannot be judged, and for a name an identity cannot hold: the agent then signs in as an unmarked one and reaches no personal brain."""
    if owns is None or not (isinstance(member, str) and _ident.member_shaped(member)):
        return ""
    try:
        return member if owns(member, agent) else ""
    except Exception as e:  # noqa: BLE001 — a mark that cannot be judged is no mark
        print(f"agent keys: the key's member not judged: {e.__class__.__name__}", file=sys.stderr, flush=True)
        return ""


def sign_in(token: Any, *, owns: Callable[[str, str], bool] | None = None, others: bool = False) -> SignedIn | None:
    """The agent a bearer key signs in on this board, or None; one access-log line either way. Never raises. Modes `observe` and `enforce` sign an agent in; with `off` the store is not read.
    `owns` answers whether a named agent is a member's (`member_scope.owns_agent`, which this module cannot import: that module imports this one); a caller that passes none gets an unmarked agent.
    `others` is the sign-in service saying it has other boards to ask: the two answers that only mean "not a key of this board" (`key-unknown`, `mode-off`) then write no line, and the service asks again
    without it when no board takes the key. A stopped key of this board is held here, so its line, which names the agent, is written either way."""
    try:
        if mode() == OFF:
            if not others:
                _refused(MODE_OFF)
            return None
        if not isinstance(token, str) or not KEY_SHAPE.fullmatch(token):
            _refused(MALFORMED)
            return None
        entry, stopped = _store.match_key(token)
        sid = _store.stamp(entry)
        if entry is None or not sid:
            if not others:
                _refused(KEY_UNKNOWN)
            return None
        mark = _store.mark_of(entry)
        if stopped:      # this board holds it, so no other board's answer stands for it: its line is written whoever asks
            _refused(KEY_UNKNOWN if mark else MARK_UNREAD, _name(str(entry.get("agent") or "")))
            return None
        agent, board, home = str(entry.get("agent") or ""), _store.board_name().casefold(), str(entry.get("board") or "")
        if home.casefold() != board:
            _refused(WRONG_BOARD, _name(agent), _name(home))
            return None
        if not _ident.agent(board, agent, sid):      # a board whose name is not a board's shape (a folder name) cannot be written in an agent identity: said, never a silent 503 at the front door
            _refused(BOARD_NAME, _name(agent))
            return None
        _access.event(SIGNIN_EVENT, "ok", actor=_name(agent), board=board)
        return SignedIn(agent, board, sid, _mark(entry.get("member"), agent, owns), mark != _store.ORDINARY)
    except Exception as e:  # noqa: BLE001 — a key that cannot be checked signs nobody in
        print(f"agent keys: key not checked for a sign-in: {e.__class__.__name__}", file=sys.stderr, flush=True)
        _refused(CHECK_FAILED)
        return None


def board() -> str:
    """This board's own name, as the key store keeps it."""
    return _store.board_name()


def still_signed_in(agent: str, sid: str) -> bool:
    """Whether an agent that signed in is still one: the mode is not `off` and the store holds, for this board now, the key of it that carries the stamp `sid` (a revoked or replaced key is no longer there). A no is one
    `agent_key_refused` line (`mode-off` or `key-unknown`). Never raises."""
    try:
        if mode() == OFF:
            _refused(MODE_OFF, _name(agent), _name(_store.board_name()))
            return False
        if _store.holds(agent, _store.board_name(), sid):
            return True
        _refused(KEY_UNKNOWN, _name(agent), _name(_store.board_name()))
        return False
    except Exception:  # noqa: BLE001
        _refused(CHECK_FAILED, _name(agent))
        return False


def _words(value: Any) -> str:
    return "" if value is None else re.sub(r"\s+", " ", str(value)).strip()


def _work_agent(value: Any) -> str:
    """The agent `work` names, read by the tool's own parser, so the JSON text of an object is read as the object is. "" for a form that parser refuses: the tool refuses it with its own words."""
    try:
        return str(_work.parse(value)["agent"]) if value is not None else ""
    except ValueError:
        return ""


def _work_of(value: Any, agent: str) -> dict[str, Any]:
    """`work` with its agent written as `agent`; asked only for a value `_work_agent` read a name in, so it is an object or the text of one."""
    return {**(json.loads(value.strip()) if isinstance(value, str) else value), "agent": agent}


_NESTED = {"work.agent": (_work_agent, _work_of)}      # how a writer argument that is a key of a structured one is read and written; `sign` fails on a nested writer path with no entry


def writers(tool: str, args: Any) -> dict[str, str]:
    """{writer argument (`tool_access.writer_args`): the name this write gives in it}, the ones it names nobody in left out. Empty for a read."""
    a = args if isinstance(args, dict) else {}
    if not _tools.is_write(tool, a):
        return {}
    named = {path: (_NESTED[path][0] if "." in path else _words)(a.get(path.partition(".")[0])) for path in _tools.writer_args(tool)}
    return {path: name for path, name in named.items() if name}


def sign_member(tool: str, args: Any, label: str) -> Any:
    """The arguments of a write by a signed-in member who does not run the board, as the tool gets them: every argument that names the writer (`tool_access.writer_args`) is that member's `label`, whatever the
    call named. `sender` is always set, the agent of `work` is replaced where the call named one, and the other writer inputs are left out. A read is as it was."""
    a = dict(args) if isinstance(args, dict) else {}
    if not _tools.is_write(tool, a):
        return args
    for path in _tools.writer_args(tool):
        top, _, key = path.partition(".")
        if key:
            read, write = _NESTED[path]
            if read(a.get(top)):
                a[top] = write(a[top], label)
        elif top == "sender":
            a[top] = label
        else:
            a.pop(top, None)
    return a


def one_line(tool: str, args: Any) -> Any:
    """The arguments of a call with each writer's name on one line and free of control characters (`members.plain_line`); the arguments themselves when there is nothing to change."""
    if not isinstance(args, dict) or not _tools.is_write(tool, args):
        return args
    changed: dict[str, Any] = {}
    for path in _tools.writer_args(tool):
        top, _, key = path.partition(".")
        read, write = _NESTED[path] if key else (lambda v: v, lambda _, name: name)
        named = read(args.get(top))
        if isinstance(named, str) and (clean := _members.plain_line(named)) != named:
            changed[top] = write(args[top], clean)
    return {**args, **changed} if changed else args


def sign(tool: str, args: Any, agent: str) -> Any:
    """The arguments of a call of the signed-in agent `agent` as the tool gets them: the one place the writer of its call comes from. A read is as it was. In a write, every argument that names the writer
    (`tool_access.writer_args`) must name this agent, by any name the registry knows it by, else the call is refused with a ToolError and one `agent_key_refused` line (`sender-differs`). What passes is written as the
    agent's own name, one left empty is dropped, and `sender` is always the agent, so nothing the caller typed decides whose write it is. An argument that names a target is not looked at."""
    a = dict(args) if isinstance(args, dict) else {}
    if not _tools.is_write(tool, a):
        return args
    paths = _tools.writer_args(tool)
    for path in paths:
        top, _, key = path.partition(".")
        read, write = _NESTED[path] if key else (_words, lambda _, name: name)
        named = read(a.get(top))
        if not named:
            if not key:
                a.pop(top, None)
        elif _same_agent(named, agent):
            a[top] = write(a[top], agent)
        else:
            _refused(SENDER_DIFFERS, _name(agent), _name(_store.board_name()))
            from fastmcp.exceptions import ToolError          # at the call: the rest of this module needs none
            who = named if _NAME.fullmatch(named.casefold()) else "another name"
            raise ToolError(f"Refused: this connection is signed in as the agent {agent} by its key, so a write goes as {agent} and no one else ({path}={who}).")
    if "sender" in paths:
        a["sender"] = agent
    return a
