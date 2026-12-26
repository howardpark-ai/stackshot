"""update_args.py: one update write's call (who sends it and what it sets) as one frozen object.

The update write takes this object instead of an argument list, so a new parameter is declared here (and, where a session passes it, on the update tool's signature) and read as `call.<name>` where it is needed.
The update tool builds one from its flat signature; the server's own writers keep the flat call `_update(item_id, sender=…, …)` (service/update.py), which builds one too. Nothing changes the object: a value the
write rewrites before it saves is a local of `update_unlocked`, and a changed call is a new object (`dataclasses.replace`)."""
from __future__ import annotations

import dataclasses
from typing import Any, Mapping


@dataclasses.dataclass(frozen=True)
class UpdateArgs:
    """The update tool's parameters under its own names (but `rank`, `clear_rank` and `until`, which the tool refuses or turns into these), then what only the server passes."""
    item_id: str
    subject: str = ""
    description: str = ""
    status: str = ""
    next: str = ""
    needs: list[str] | str = ""
    priority: str = ""
    due: str = ""
    anchors: list[str] | None = None
    owner: str = ""
    owner_name: str = ""
    clear_needs: bool = False
    project: str = ""
    sender: str = ""
    clear_due: bool = False
    wake: str = ""
    clear_wake: bool = False
    hold: bool = False
    clear_hold: bool = False
    ask: str = ""
    recycle: bool = False
    clear_recycle: bool = False
    outcome: str = ""
    reason: str = ""
    superseded_by: str = ""
    options: list[dict[str, Any]] | str | None = None
    agent: str = ""
    observers: list[str] | str | None = None
    tell_him: list[str] | str | None = None
    after: list[str] | str | None = None
    work: dict[str, Any] | str | None = None
    said: list[dict[str, Any]] | str | None = None
    check: str = ""
    clear_options: bool = False
    clear_ask: bool = False
    clear_after: bool = False
    wait_basis: str = ""
    clear_wait_basis: bool = False
    expected_by: str = ""
    expected_reason: str = ""
    step: str = ""
    supplies: str = ""
    goal: str = ""
    mover: str = ""
    then: str = ""
    wait_kind: str = ""
    wait_anchor: str = ""
    wait_event: str = ""
    ask_by: str = ""
    clear_goal: bool = False
    clear_mover: bool = False
    clear_then: bool = False
    clear_wait: bool = False
    draft: str = ""
    clear_draft: bool = False
    links: Any = None
    canvas: Any = None
    clear_canvas: bool = False
    draft_head: Any = None
    brief: str = ""
    clear_brief: bool = False
    happened: str = ""
    clear_next: bool = False
    clear_check: bool = False
    done: list[int | str] | int | str | None = None
    dropped: list[int | str] | int | str | None = None
    step_proof: list[dict[str, Any]] | str | None = None
    watch_reason: str = ""
    wait_reason: str = ""
    outcome_text: str = ""
    contact: str = ""
    reword: dict[Any, str] | str | None = None
    fixes: "list[tuple[str, str, str]] | None" = None
    until_wait: bool = False
    waits: list[dict[str, Any]] | str | None = None
    wait_mode: str = ""
    busy_note: str | None = None
    route_record: dict[str, str] | None = None      # a script route's write for its step (service/item_sync.py), no tool passes it: step= then replaces no line by itself, and this is what the route records, {"own": …, "sent": …} (owner_steps.route_writes)

    def named(self) -> dict[str, Any]:
        """Every field by name, in the order declared. No value is copied: a list here is the caller's own."""
        return dict(vars(self))

    @classmethod
    def from_names(cls, names: Mapping[str, Any]) -> "UpdateArgs":
        """The call made of those of `names` that are fields: the update tool passes its own `locals()`, its parameters as its gates left them."""
        return cls(**{f.name: names[f.name] for f in dataclasses.fields(cls) if f.name in names})

    @classmethod
    def of(cls, args: tuple[Any, ...], kwargs: dict[str, Any]) -> "UpdateArgs":
        """The call that `args` and `kwargs` make: the object itself when that is all they pass, else the flat call."""
        if len(args) == 1 and not kwargs and isinstance(args[0], cls):
            return args[0]
        return cls(*args, **kwargs)
