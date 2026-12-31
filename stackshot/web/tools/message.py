"""message.py: the `message` tool: a message to another session."""
from __future__ import annotations

from stackshot.web.auth import oauth as _oauth
from stackshot.web.tools.notes import _off_map_note_to
from stackshot.web.tools.text import MSG_MAX, _lead, load_text, _CHANGES

_T = load_text("message", {"MSG_MAX": str(MSG_MAX)})

_message = None      # set by register: the server's own, looked up at each call


def stackshot_message(to: str,
                      text: str,
                      sender: str,
                      fyi: bool = False,
                      question: bool = False,
                      reply_to: str = "") -> str:
    out = _message(to, text, sender, auth=_oauth._who(), fyi=fyi, question=question, no_self=True, reply_to=reply_to)      # `sender` is the caller's own label; `auth` is the signed-in account the server checked, kept in the log
    return out + _off_map_note_to(sender, to)       # a message to a project page: the sender may be off that project's map


def register(mcp, *, message) -> None:
    """Adds the tool of this module to `mcp`, and takes the server's callable the body uses."""
    global _message
    _message = message
    mcp.tool(name="message", description=_lead(_T.description("message")), annotations=_CHANGES)(stackshot_message)
