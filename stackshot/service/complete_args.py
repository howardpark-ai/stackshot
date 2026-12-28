"""complete_args.py: one close's call (which item ends, how, and who closes it) as one frozen object.

The complete write takes this object instead of an argument list, so a new parameter is declared here (and, where a session passes it, on the complete tool's signature) and read as `call.<name>` where it is needed.
The complete tool builds one from its flat signature; the server's own writers keep the flat call `complete_item(item_id, …)` (service/update.py), which builds one too. Nothing changes the object."""
from __future__ import annotations

import dataclasses
from typing import Any

from stackshot.service.call_args import CallArgs


@dataclasses.dataclass(frozen=True)
class CompleteArgs(CallArgs):
    """The complete tool's parameters under its own names, and what only the server passes: `dropped`."""
    item_id: str
    outcome: str = ""
    reason: str = ""
    description: str = ""
    superseded_by: str = ""
    sender: str = ""
    said: list[dict[str, Any]] | str | None = None
    outcome_text: str = ""
    happened: str = ""
    dropped: list[int] | None = None
