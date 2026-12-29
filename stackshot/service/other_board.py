"""other_board.py: the board of an agent that is not this one's, and the words a refusal says of it. It reads only the agents' roster and the caller's scope, so that
both the write gates (gates.py) and the message tool (messaging.py) import it."""
from __future__ import annotations

import sys

from stackshot.service import agent_keys as _agent_keys
from stackshot.service import member_scope as _scope


def asker_board(sender: str) -> str:
    """The board of `sender` when it is an agent of another board than this one; "" for a person, a sender no roster lists and an agent of this board."""
    w = _agent_keys.load_world()
    if not sender or w.is_person(sender):
        return ""
    home = next((b for b in (w.board_of(n.casefold()) for n in (sender, *w.names_of_id(sender))) if b is not None), "")
    return home if home and home.casefold() != w.board.casefold() else ""


def works_on(name: str) -> str:
    """The other board whose agent `name` is, for the words of a refusal about a session with no pane here; "" for this board's own, for a name no roster places, and for a caller held
    to this board's own (member_scope.restricted), who is told no other board's name. Never raises."""
    try:
        return "" if _scope.restricted(_scope.CALLER.get()) else asker_board(name)
    except Exception as e:  # noqa: BLE001 — the words are an extra: the refusal stands as it was
        print(f"other board: the board of a session not read: {e.__class__.__name__}", file=sys.stderr, flush=True)
        return ""


def works_there(name: str, board: str) -> str:
    """What a refusal says after the name of a session `name` that works on the board `board`."""
    return f"works on the {board} board, so send the work there, as a message to that board (message(to={name!r}, board={board!r}, …))"
