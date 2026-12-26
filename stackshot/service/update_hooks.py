"""update_hooks.py: what an update still reaches in server.py, and the one place that holds it.

`Hooks` is the table web/wiring.py builds and gives to `install` (web/server.py calls it at its import); `_hooks()` reads it back when an update runs. The holder `_hooks_` lives here and nowhere else:
service/update.py re-exports `Hooks`, `install` and `_hooks` (and reads `_hooks_` through a module `__getattr__`), so the callers of update keep their names. This module imports nothing of the service: update.py imports it."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable


@dataclass(frozen=True)
class Hooks:
    """What an update still reaches in server.py (the notices and helpers it shares with the create tool, the close and the telling, the per-write flags and a few constants), in the names they have there without the leading underscore;
    web/wiring.py builds one and gives it to `install`. A gate raises `ToolError` itself; a flag is a function that reads (or, `close_was_set`, writes) the thread-local."""
    after_open: Callable[..., Any]
    anchor_wait_gate: Callable[..., Any]
    ask_none: tuple[str, ...]      # the words that mean no ask, no observers, no check (server._ASK_NONE)
    ask_owed: Callable[..., Any]
    basis_put: Callable[..., Any]
    basis_words: str                  # how the wait_basis gate names what a park waits on (owner_words._BASIS_WORDS)
    cap_ok_drop: Callable[..., Any]
    cap_ok_put: Callable[..., Any]
    contact_alive: Callable[..., Any]
    contact_fronts: Callable[..., Any]
    contact_same: Callable[..., Any]
    date_only_wait: Callable[..., Any]
    date_parked: Callable[..., Any]
    eff_state: Callable[..., Any]
    evwait_gate: Callable[..., Any]
    evwait_preread: Callable[..., Any]
    fallback_wait_date: Callable[..., Any]
    finishes_own_line: Callable[..., Any]
    fmt: Callable[..., Any]
    form_notes: Callable[..., Any]
    gate_ask: Callable[..., Any]
    gate_options: Callable[..., Any]
    handoffs_in: Callable[..., Any]
    hold_held_by: Callable[..., Any]
    hold_set: Callable[..., Any]
    is_held: Callable[..., Any]
    lift_ask: Callable[..., Any]
    machine_note: Callable[..., Any]
    pr_anchor_note: Callable[..., Any]
    contact_main: Callable[..., Any]
    model_apply: Callable[..., Any]
    model_guards_on: Callable[..., Any]
    model_of: Callable[..., Any]
    nag: Callable[..., Any]
    name_on_write: Callable[..., Any]
    next_put: Callable[..., Any]
    owed_mark: Callable[..., Any]
    owner_quote_on: Callable[..., Any]
    owner_state_mover: Callable[..., Any]
    owner_then_default: Callable[..., Any]
    then_stands: Callable[..., Any]
    owner_want: Callable[..., Any]
    parse_wake: Callable[..., Any]
    publish: Callable[..., Any]
    record_fixes: Callable[..., Any]
    owing_note: Callable[..., Any]
    release_after: Callable[..., Any]
    render_hold_at: Callable[..., Any]     # web/render.py's hold_at, option_lines, same_ref and when_words (web/ sits above this module)
    render_option_lines: Callable[..., Any]
    render_same_ref: Callable[..., Any]
    render_when_words: Callable[..., Any]
    said_note: Callable[..., Any]
    scoped_anchors: Callable[..., Any]
    session_id: Callable[..., Any]
    session_roster: Callable[..., Any]
    state_apply: Callable[..., Any]
    state_end: Callable[..., Any]
    store_ref: Callable[..., Any]
    switchover_on: Callable[..., Any]
    update: Callable[..., Any]
    wait_end_sent_back: Callable[..., Any]
    wake_at: Callable[..., Any]
    wake_event_set: Callable[[], None]     # wake the minute loop at once (wake_event.wake(): the event and the wake file) when a wake or a hold changed
    wake_park_line: Callable[..., Any]
    wake_step_note: Callable[..., Any]
    wake_window_note: Callable[..., Any]
    watch_on_write: Callable[..., Any]
    writer_owes: Callable[..., Any]
    zone: Callable[..., Any]               # the board's time zone as server.py holds it (ZONE, read when the reply is made): the confirm reply says when in it


_hooks_: Hooks | None = None


def install(hooks: Hooks) -> None:
    """Give the update the gates and notices that are still server.py's (once, at its import)."""
    global _hooks_
    _hooks_ = hooks


def _hooks() -> Hooks:
    if _hooks_ is None:
        raise RuntimeError("the update has no hooks installed (web/wiring.py installs them, called from web/server.py at its import)")
    return _hooks_
