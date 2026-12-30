"""wait_call.py: what one create or update says about an item's wait, and who sends it, as one frozen object.

The checks that run on a wait before the item lock (gates.gate_self_wait, gate_busy_hold, park_to_step) take it: the create and update tools build it once from their call, each check reads the fields it
judges, and a new field is declared here. A field left alone is one the call did not send. Nothing changes the object: a check that reads a value another way works on a copy (`dataclasses.replace`)."""
from __future__ import annotations

import dataclasses
from typing import Any


@dataclasses.dataclass(frozen=True)
class WaitCall:
    """The values are the call's own, as the tool has settled them: `next_text` is its `next`, `state` what its `step` or `supplies` makes of the item."""
    sender: str
    next_text: str = ""
    wake: str = ""
    ask_by: str = ""
    hold: bool = False
    wait_kind: str = ""
    mover: str = ""
    needs: Any = ""
    after: Any = ""
    waits: Any = None
    wait_basis: str = ""
    wait_event: str = ""
    wait_reason: str = ""
    said: Any = None
    state: str = ""
    status: str = ""
    done: Any = None
    clear_next: bool = False
    clear_wake: bool = False
    clear_needs: bool = False
    clear_after: bool = False
    clear_wait: bool = False
    clear_hold: bool = False
