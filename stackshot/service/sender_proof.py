"""sender_proof.py: who may send a message from this board to a personal board's agent, and what the message says of the sender.

`[board] personal_sends_need_key` is off unless the board's config sets it. Off, nothing is refused or logged and no reply changes: a message to a recipient that is, or may be, a personal board's agent ends with the
server's line, `Sender proven by its own key` (member or `Member unknown`, session, time, board) or `Sender NOT proven`. On a machine where no board may be personal, and for a shared board's agent, nothing is added.

With it on (`= true`), a send whose recipient is not positively an agent of a shared board goes only when the call's own agent key proves the sender, the sender written is that agent, and the server itself knows the agent as an
instance owner's: from the key's `--member` mark or from a `[[members]] agents` listing, at least one of the two, and neither naming anyone else. The typed sender is never what is trusted, and whatever cannot be read is a
refusal. The server's own messages are not judged; the words on them say no member is proven.

Each judged call writes one access-log line (`personal_board_send`, outcome `ok`) and each refusal one (outcome `refused`), with the proven agent, the board, the recipient and the reason, never any text. An `ok` line says the
sender passed this check, not that the message was delivered. messaging.py asks `refusal` for each recipient it resolves and ends the delivered message with `footer`."""
from __future__ import annotations

import contextvars
import datetime as dt
import sys
from pathlib import Path

from stackshot.core import access_log as _access
from stackshot.core import boards as _boards
from stackshot.core import config as _cfg
from stackshot.core import members as _members
from stackshot.service import agent_keys as _agent_keys
from stackshot.service import member_scope as _scope

EVENT = "personal_board_send"
NO_KEY, OTHER_SENDER, KEY_UNREAD, MEMBER_KEY, MEMBER_UNKNOWN = "no-key", "sender-differs", "mark-unreadable", "member-key", "member-unknown"
_PASSED: contextvars.ContextVar[tuple[bool, str]] = contextvars.ContextVar("sender_proof_passed", default=(False, ""))      # (this call's send passed the proof, the words the server adds to its message)


def on() -> bool:
    """`[board] personal_sends_need_key`: on for any value but unset and false, so a mistyped one never leaves the check off."""
    v = _cfg.get("board", "personal_sends_need_key")
    return v is not None and v is not False


def begin() -> contextvars.Token:
    """The start of one message call; `end` takes the token back."""
    return _PASSED.set((False, ""))


def end(token: contextvars.Token) -> None:
    _PASSED.reset(token)


def footer() -> str:
    """The words the server adds to the message it delivers or holds: the member, session, time and board of a proven sender, or that no member is proven; "" for a call that needed no proof."""
    return _PASSED.get()[1]


def waiting(to: str) -> str:
    """What the reply to a proven sender adds when `to` has not been given the message or is not awake; "" for every other call."""
    return f". {to} is NOT AWAKE or has not been given this yet: nobody has read it, so no answer comes until {to} takes a turn" if _PASSED.get()[0] else ""


def _now() -> str:
    return dt.datetime.now(_cfg.tz()).strftime("%Y-%m-%d %H:%M %Z")


def _declared_shared(b: _boards.Board) -> bool:
    """Whether the config of the board `b` says it is shared, or says nothing. What it declares counts, not `Board.kind`: a personal board that gained a second member is still protected."""
    kind = _cfg.get("board", "kind") if not b.config else (_cfg.read(Path(b.config)).get("board") or {}).get("kind")
    return _cfg.kind_of(kind) == "shared"


def _on_shared_board(to: str) -> bool:
    """Whether every name of the recipient `to` that the roster places is on a shared board, and there is one. A recipient the roster places nowhere, a personal board's user agent and anything that cannot be read are a no."""
    try:
        w = _agent_keys.load_world()
        names = [n.casefold() for n in (to, *w.names_of_id(to))]
        if w.user_agents.intersection(names):
            return False
        homes = {h.casefold() for h in map(w.board_of, names) if h is not None}
        if not homes:
            return False
        home = _boards.home_beside()
        boards = [*_boards.listing()[0], *([home] if home else [])]
        shared = {}
        for b in boards:
            name = w.board if b.main and b is not home else _boards.roster_name_of(b, home)
            shared[name.casefold()] = _declared_shared(b)
        listed = _boards.agent_boards([b for b in boards if not _declared_shared(b)], pending=True)      # a name this board lists too is still the personal board's
        if {n.casefold() for n in listed}.intersection(names):
            return False
        return all(shared.get(h, False) for h in homes)
    except Exception as e:  # noqa: BLE001 — a recipient that cannot be placed is held to the proof
        print(f"sender proof: the recipient's board not read: {e.__class__.__name__}", file=sys.stderr, flush=True)
        return False


def _owner(entry: dict) -> tuple[str, str]:
    """(the name of the owner the server knows the key's agent as, why it knows none); the sources are the key's `member` and the members list, never anything the message says."""
    claims = []
    if "member" in entry:
        member = entry["member"]
        if not isinstance(member, str) or not member.strip():
            return "", KEY_UNREAD
        claims.append((_scope.instance_owner(member), _scope.member_name(member)))
    if (listed := _members.agent_member(entry["agent"])) is not None:
        claims.append((_scope.instance_owner(listed.name), listed.name))
    if not claims:
        return "", MEMBER_UNKNOWN
    if others := [name for owns, name in claims if not owns]:
        return others[0], MEMBER_KEY
    return claims[0][1], ""


def _line(opening: str, agent: str, entry: dict) -> str:
    """The server's line of a proven sender: `opening` (who the owner is), then the session, the time and the board."""
    session = str(entry.get("session") or "") or "no session id on record"
    return f"{opening} Session: {agent} ({session}). Sent: {_now()}. An agent of the {_agent_keys.board()} board."


def _a_board_may_be_personal() -> bool:
    """Whether any board here may be a personal one: one declares it, or one (the home instance included) cannot be read."""
    try:
        boards, skipped = _boards.listing()
        home = _boards.home_beside()
        beside = _boards.boards_dir().parent / "stackshot.toml"
        if home is None and beside.is_file() and _cfg.kind_of((_cfg.read(beside).get("board") or {}).get("kind")) != "shared":
            return True
        return bool(skipped) or not all(_declared_shared(b) for b in [*boards, *([home] if home else [])])
    except Exception as e:  # noqa: BLE001 — boards that cannot be read may be anyone's
        print(f"sender proof: the boards not read: {e.__class__.__name__}", file=sys.stderr, flush=True)
        return True


def _mark(sender: str) -> str:
    """The line for a message that is only marked, never refused: what the call's key proves of the sender written."""
    try:
        agent = _agent_keys.verified()
        if agent and _agent_keys.same_agent(sender, agent) and (entry := _agent_keys.live_entry(agent)) is not None:
            owner, why = _owner(entry)
            if not why:
                return _line(f"Sender proven by its own key. Member: {owner}.", agent, entry)
            if why == MEMBER_KEY:
                return _line(f"Sender proven by its own key. Member: {owner} (not an instance admin).", agent, entry)
            return _line("Sender proven by its own key. Member unknown.", agent, entry)
    except Exception as e:  # noqa: BLE001 — a key that cannot be judged proves nothing
        print(f"sender proof: the key not judged: {e.__class__.__name__}", file=sys.stderr, flush=True)
    return f"Sender NOT proven: the name is what the caller typed. Sent: {_now()}."


def _judge(sender: str) -> tuple[str, str, str]:
    """(the agent the call's key proves, why it may not send, the words for its message when it may)."""
    agent = _agent_keys.verified()
    if not agent:
        return "", NO_KEY, ""
    try:
        if not _agent_keys.same_agent(sender, agent):
            return agent, OTHER_SENDER, ""
        entry = _agent_keys.live_entry(agent)
        if entry is None:
            return agent, KEY_UNREAD, ""
        owner, why = _owner(entry)
        if why:
            return agent, why, ""
        return agent, "", _line(f"Sender proven by its own key. Member: {owner}.", agent, entry)
    except Exception as e:  # noqa: BLE001 — a key that cannot be judged proves nothing
        print(f"sender proof: the key not judged: {e.__class__.__name__}", file=sys.stderr, flush=True)
        return agent, KEY_UNREAD, ""


def _words(why: str, agent: str, to: str) -> str:
    head = f"Refused: {to[:80]!r} is, or may be, an agent of a personal board, and this board sends it a message only from a sender its own agent key proves and the server knows as an instance admin's. "
    return head + {
        NO_KEY: "This call carries no key that proves an agent. Send it from a session connected with its own agent key (the key its launcher issued, on a board with [agent_keys] mode observe or enforce), "
                "or put the request on a board item for someone who can.",
        OTHER_SENDER: f"The key of this call belongs to {agent}, not to the sender written. Send again with sender={agent!r}.",
        KEY_UNREAD: f"The key record of {agent} cannot be read, so it is not known whose key it is. Have the person who runs the instance issue {agent} a new key, then send again.",
        MEMBER_UNKNOWN: f"The server does not know whose session {agent} is: its key records no member and no member lists it as their agent. If it is an instance admin's, have the person who runs the instance issue its key "
                       "with --member, then send again.",
        MEMBER_KEY: f"The server knows {agent} as the agent of a member who does not run the instance. Ask the person who runs the instance to send it, or put the request on a board item.",
    }[why]


def refusal(sender: str, to: str, auth: str) -> str:
    """"" when the send of `sender` to the session `to` may go on, else the refusal's words. `auth` is the signed-in identity of the message call ("server": the server's own message).
    It also sets the server's line for this recipient (`footer`)."""
    enforced = on()
    if _on_shared_board(to) if enforced else not _a_board_may_be_personal() or _on_shared_board(to):
        if not enforced:
            _PASSED.set((False, ""))      # a pass may end at another recipient than it was first meant for
        return ""
    if auth == _scope.SERVER:
        _PASSED.set((False, f"No member is proven: this is the server's own message, sent {_now()}."))
        return ""
    if not enforced:
        _PASSED.set((False, _mark(sender)))
        return ""
    agent, why, words = _judge(sender)
    if why or not _PASSED.get()[0]:      # one `ok` line a call, however often it is passed on
        claimed = _agent_keys.log_name(sender)
        _access.event(EVENT, "refused" if why else "ok", actor=_agent_keys.log_name(agent) if agent else "?", board=_agent_keys.board(), reason=why, tool="message",
                      detail={"to": _agent_keys.log_name(to), **({"claimed": claimed} if why and claimed != "?" else {})})
    if why:
        return _words(why, agent, to)
    _PASSED.set((True, words))
    return ""
