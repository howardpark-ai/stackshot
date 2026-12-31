"""complete.py: the `complete` and `confirm` tools: closing an item with its outcome, and confirming one is still current."""
from __future__ import annotations

from typing import Any

from stackshot.service import update as _update_svc
from stackshot.service.complete_args import CompleteArgs
from stackshot.web.auth import oauth as _oauth
from stackshot.web.tools.notes import _sender_required
from stackshot.web.tools.text import _lead, load_text, _CHANGES

_T = load_text("complete")

_sender_not_owner = None      # set by register: the server's own, looked up at each call


_COMPLETE_DESC = _T.description("complete")


def stackshot_complete(item_id: str, outcome: str = "", reason: str = "", description: str = "",
                       superseded_by: str = "", sender: str = "",
                       said: list[dict[str, Any]] | str | None = None,
                       outcome_text: str = "", happened: str = "") -> str:
    """Close an item with how it ended; its description is _COMPLETE_DESC. The fields default to empty so that a pane with
    an older cached schema gets the refusal that says what is missing and how to close through the portal, not a schema error."""
    call = CompleteArgs.from_names(locals())      # the tool's parameters as it was handed them, before any local of its own
    _oauth._who()
    _sender_required(sender)
    _sender_not_owner(sender)
    return _update_svc.complete_item(call)


def stackshot_confirm(item_id: str, sender: str = "") -> str:
    """Mark an item still true: sets its `confirmed` clock only. item_id: board#N (a bare number N or #N is read as board#N)."""
    _oauth._who()
    _sender_required(sender)
    _sender_not_owner(sender)
    return _update_svc.confirm_item(item_id, sender)


def register(mcp, *, sender_not_owner) -> None:
    """Adds the tools of this module to `mcp`, and takes the server's callables the bodies use."""
    global _sender_not_owner
    _sender_not_owner = sender_not_owner
    mcp.tool(name="complete", description=_lead(_COMPLETE_DESC), annotations=_CHANGES)(stackshot_complete)
    mcp.tool(name="confirm", description=_lead(_T.description("confirm")), annotations=_CHANGES)(stackshot_confirm)
