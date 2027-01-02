"""create_args.py: one create write's call (what the new item is made of, and who files it) as one frozen object.

The create write takes this object instead of an argument list, so a new parameter is declared here (and, where a session passes it, on the create tool's signature) and read as `call.<name>` where it is needed.
The create tool builds one from its flat signature; the server's own writers keep the flat call `create_item(subject=…, …)` (service/create.py), which builds one too. Nothing changes the object: a value the
write rewrites before it saves is a local of the write, and a changed call is a new object (`dataclasses.replace`)."""
from __future__ import annotations

import dataclasses
from typing import Any

from stackshot.service.call_args import CallArgs


@dataclasses.dataclass(frozen=True)
class CreateArgs(CallArgs):
    """The create tool's parameters under its own names (but `sender`, which the tool turns into `owner`), and what only the server passes: `by`, `extra`, `fixes`, `told_by_caller`, `line_writer`."""
    subject: str
    description: str
    project: str
    owner: str
    next: str = ""
    needs: list[str] | str = ""
    priority: str = ""
    due: str = ""
    anchors: list[str] | None = None
    request_id: str = ""
    owner_name: str = ""
    ask: str = ""
    options: list[dict[str, Any]] | str | None = None
    agent: str = ""
    observers: list[str] | str = ""
    after: list[str] | str = ""
    said: list[dict[str, Any]] | str | None = None
    check: str = ""
    by: str = ""
    goal: str = ""
    mover: str = ""
    then: str = ""
    wait_kind: str = ""
    wait_anchor: str = ""
    wait_event: str = ""
    ask_by: str = ""
    draft: str = ""
    links: Any = None
    canvas: Any = None
    draft_head: Any = None
    ask_rows: Any = None
    brief: str = ""
    happened: str = ""
    step_proof: list[dict[str, Any]] | str | None = None
    contact: str = ""
    extra: dict[str, Any] | None = None
    fixes: "list[tuple[str, str, str]] | None" = None
    until: str = ""
    waits: list[dict[str, Any]] | str | None = None
    wait_mode: str = ""
    test: bool = False
    told_by_caller: bool = False
    wait_reason: str = ""
    line_writer: str = ""
