"""sender_proof.py: who may send a message from this board to a personal board's agent. Off unless the board's config says `[board] personal_sends_need_key = true`.

With it on, a send whose recipient is not positively an agent of a shared board goes only when the call's own agent key proves the sender, the sender written is that agent, and the key is unmarked or marked for an owner of the
instance. The typed sender is never what is trusted. Whatever cannot be read is a refusal. The server's own messages are not judged.

Each judged call writes one access-log line (`personal_board_send`, outcome `ok`) and each refusal one (outcome `refused`), with the proven agent, the board, the recipient and the reason, never any text. An `ok` line says the
sender passed this check, not that the message was delivered. messaging.py asks `refusal` for each recipient it resolves and ends the delivered message with `footer`."""
from __future__ import annotations

import contextvars
import sys
from pathlib import Path

from stackshot.core import access_log as _access
from stackshot.core import boards as _boards
from stackshot.core import config as _cfg
from stackshot.service import agent_keys as _agent_keys
from stackshot.service import member_scope as _scope

EVENT = "personal_board_send"
NO_KEY, OTHER_SENDER, KEY_UNREAD, MEMBER_KEY = "no-key", "sender-differs", "mark-unreadable", "member-key"
_PROVEN: contextvars.ContextVar[str] = contextvars.ContextVar("sender_proof_proven", default="")      # the agent this call's send passed for


def on() -> bool:
    """`[board] personal_sends_need_key`: on for any value but unset and false, so a mistyped one never leaves the check off."""
    v = _cfg.get("board", "personal_sends_need_key")
    return v is not None and v is not False


def begin() -> contextvars.Token:
    """The start of one message call; `end` takes the token back."""
    return _PROVEN.set("")


def end(token: contextvars.Token) -> None:
    _PROVEN.reset(token)


def footer() -> str:
    """The words the server adds to the message it delivers: the proven agent and its board; "" for a call that needed no proof."""
    agent = _PROVEN.get()
    return f"Sender proven by its own key: {agent}, an agent of the {_agent_keys.board()} board." if agent else ""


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


def _judge(sender: str) -> tuple[str, str]:
    """(the agent the call's key proves, why it may not send); "" for none of either."""
    agent = _agent_keys.verified()
    if not agent:
        return "", NO_KEY
    try:
        if not _agent_keys.same_agent(sender, agent):
            return agent, OTHER_SENDER
        entry = _agent_keys.live_entry(agent)
        if entry is None:
            return agent, KEY_UNREAD
        if "member" not in entry:
            return agent, ""
        member = entry["member"]
        if not isinstance(member, str) or not member.strip():
            return agent, KEY_UNREAD
        return agent, "" if _scope.instance_owner(member) else MEMBER_KEY
    except Exception as e:  # noqa: BLE001 — a key that cannot be judged proves nothing
        print(f"sender proof: the key not judged: {e.__class__.__name__}", file=sys.stderr, flush=True)
        return agent, KEY_UNREAD


def _words(why: str, agent: str, to: str) -> str:
    head = f"Refused: {to[:80]!r} is, or may be, an agent of a personal board, and this board sends it a message only from a sender its own agent key proves. "
    return head + {
        NO_KEY: "This call carries no key that proves an agent. Send it from a session connected with its own agent key (the key its launcher issued, on a board with [agent_keys] mode observe or enforce), "
                "or put the request on a board item for someone who can.",
        OTHER_SENDER: f"The key of this call belongs to {agent}, not to the sender written. Send again with sender={agent!r}.",
        KEY_UNREAD: f"The key record of {agent} cannot be read, so it is not known whose key it is. Have the person who runs the instance issue {agent} a new key, then send again.",
        MEMBER_KEY: f"The key of {agent} is marked as a member's own agent, and that member does not run the instance. Ask the person who runs the instance to send it, or put the request on a board item.",
    }[why]


def refusal(sender: str, to: str, auth: str) -> str:
    """"" when the send of `sender` to the session `to` may go on, else the refusal's words. `auth` is the signed-in identity of the message call ("server": the server's own message)."""
    if auth == _scope.SERVER or not on() or _on_shared_board(to):
        return ""
    agent, why = _judge(sender)
    if why or not _PROVEN.get():      # one `ok` line a call, however often it is passed on
        claimed = _agent_keys.log_name(sender)
        _access.event(EVENT, "refused" if why else "ok", actor=_agent_keys.log_name(agent) if agent else "?", board=_agent_keys.board(), reason=why, tool="message",
                      detail={"to": _agent_keys.log_name(to), **({"claimed": claimed} if why and claimed != "?" else {})})
    if why:
        return _words(why, agent, to)
    _PROVEN.set(agent)
    return ""
