"""update_hooks.py: what an update still reaches in web/, and the one place that holds it.

`Hooks` is the table web/wiring.py builds and gives to `install` (web/server.py calls it at its import); `_hooks()` reads it back when an update runs. The holder `_hooks_` lives here and nowhere else:
service/update.py re-exports `Hooks`, `install` and `_hooks` (and reads `_hooks_` through a module `__getattr__`), so the callers of update keep their names. This module imports nothing of the service: update.py imports it."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable


@dataclass(frozen=True)
class Hooks:
    """What an update reaches in web/, which the service cannot import: the reply's text of the item and its notes, the page debt, the renderer's rules for a hold, an option, a link and a time, the session id of a name, the
    publish and the board's time zone, in the names they have there without the leading underscore; web/wiring.py builds one and gives it to `install`. What sits in service/ or below is imported and called."""
    fmt: Callable[..., Any]                # the whole item: a confirm's reply
    fmt_change: Callable[..., Any]         # the item as an update's reply carries it: what the write changed and what the next step needs
    form_notes: Callable[..., Any]
    pr_anchor_note: Callable[..., Any]
    nag: Callable[..., Any]
    owed_mark: Callable[..., Any]
    publish: Callable[..., Any]
    owing_note: Callable[..., Any]
    render_hold_at: Callable[..., Any]     # web/render.py's hold_at, option_lines, same_ref and when_words
    render_option_lines: Callable[..., Any]
    render_same_ref: Callable[..., Any]
    render_when_words: Callable[..., Any]
    session_id: Callable[..., Any]
    writer_owes: Callable[..., Any]
    zone: Callable[..., Any]               # the board's time zone as server.py holds it (ZONE, read when the reply is made): the confirm reply says when in it


_hooks_: Hooks | None = None


def install(hooks: Hooks) -> None:
    """Give the update what it reaches in web/ (once, at the server's import)."""
    global _hooks_
    _hooks_ = hooks


def _hooks() -> Hooks:
    if _hooks_ is None:
        raise RuntimeError("the update has no hooks installed (web/wiring.py installs them, called from web/server.py at its import)")
    return _hooks_
