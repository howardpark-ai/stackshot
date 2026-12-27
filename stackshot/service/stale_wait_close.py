"""stale_wait_close.py: the server's end of the stale-waits check (stackshot/audit/stale_waits.py): its settings, and the one write it makes, the close of a waiting item whose wait is defunct.

A script never writes an item file. The check sends `POST /client/stale-wait-close` and this module closes the item through the update path of the `complete` tool (`update.complete_item`), so the close
settles the item's steps, ends its anchors, tells its mover and writes its timeline as every close does. The server refuses what the check itself would not send: a board whose `[stale_waits] mode`
is not "close", a board that names a `keeper` (its record is kept by one session, who is messaged, never overruled), an item that is not open, an item that is not waiting, and a close not backed by two
DEFUNCT verdicts at least CONFIRM_HOURS apart.

  [stale_waits] mode     "report" (the default) | "close" | "off"; any other word reads as "report"
  [stale_waits] keeper   the one session that keeps this board's record ("" = none): the check messages it and never closes
"""
from __future__ import annotations

import time
from typing import Any

from fastmcp.exceptions import ToolError

from stackshot.core import config as _cfg
from stackshot.github import ghsync as _gh
from stackshot.model import model as _model
from stackshot.model import steps as _steps
from stackshot.core import members as _members
from stackshot.model.ids import _norm_id
from stackshot.service import store as _store
from stackshot.waits import waiting as _wt
from stackshot.core.text import one_line
from stackshot.model.item import is_open, meta_of

MODES = ("off", "report", "close")
DEFAULT_MODE = "report"
CONFIRM_HOURS = 12.0
LABEL = "stale waits check"


def mode() -> str:
    v = _cfg.get("stale_waits", "mode")
    if v is None or str(v).strip() == "":
        return DEFAULT_MODE
    s = str(v).strip().lower()
    return s if s in MODES else DEFAULT_MODE        # a mistyped word never closes


def keeper() -> str:
    """The one session that keeps this board's record, "" when none does."""
    return str(_cfg.get("stale_waits", "keeper") or "").strip()


def _text(body: dict[str, Any], key: str, limit: int) -> str:
    return one_line(body.get(key))[:limit]


def close_post(machine: str, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    """body: item, reason, quote, first_at, second_at (epochs of the two DEFUNCT verdicts), sender (the label the record keeps, with the machine) -> (200, {item, closed}); 400 a refusal, nothing written."""
    try:
        if mode() != "close":
            raise ToolError("Refused: [stale_waits] mode is not \"close\" on this board")
        if keeper():
            raise ToolError("Refused: this board's record is kept by one named session; the check messages it and never closes")
        if _never_closed_board():
            raise ToolError("Refused: the stale-waits check never closes an item on this board (a person's own board); it only reports")
        gid = _norm_id(str(body.get("item") or ""))
        reason, quote = _text(body, "reason", 300), _text(body, "quote", 300)
        if not reason or not quote:
            raise ToolError("Refused: a close needs the reason and the quoted evidence line")
        try:
            first, second = float(body.get("first_at")), float(body.get("second_at"))
        except (TypeError, ValueError):
            raise ToolError("Refused: a close needs the times of the two DEFUNCT verdicts (first_at, second_at)") from None
        if second - first < CONFIRM_HOURS * 3600 or second > time.time() + 300:
            raise ToolError(f"Refused: the two DEFUNCT verdicts must be at least {CONFIRM_HOURS:g} hours apart")
        item = _store._load(gid)
        if not is_open(item):
            raise ToolError(f"Refused: {_gh.shown(gid)} is not open")
        if not _is_waiting(item, time.time()):
            raise ToolError(f"Refused: {_gh.shown(gid)} no longer waits")
        open_rows, why = _close_scope(item)
        if why:
            raise ToolError(f"Refused: {_gh.shown(gid)} {why}; a person or another session has a say in it, so the check reports it and never closes it")
        from stackshot.service import update as _update_svc      # here, not at the top: the check's own process reads the settings above and must not load the whole write path
        by = f"{LABEL} (a script on {machine})"
        _update_svc.complete_item(gid, outcome="dropped", reason=_fit(f"the work this wait stood for is already done: {reason}"), sender=by,
                                  outcome_text=f"- The wait no longer stands: {reason}\n- Evidence: \"{quote}\"\n- Judged defunct twice, {(second - first) / 3600:.0f} hours apart, by the {LABEL}",
                                  happened=f"The {LABEL} found this wait defunct and closed it: {reason}"[:160], dropped=open_rows or None)
    except ToolError as e:
        return 400, {"error": str(e)}
    return 200, {"item": _gh.shown(gid), "closed": True}




def _never_closed_board() -> bool:
    kind = str(_cfg.get("board", "kind") or "").strip().lower()
    own = str(_cfg.get("behind_frontdoor", "board_name") or "").strip().casefold()      # this process's own board name, as boards.main_name reads it (that module reads the board list)
    named = _cfg.get("stale_waits", "never_close")      # boards (own names) whose items this path never closes, whatever their mode says
    return kind == "personal" or (bool(own) and isinstance(named, list) and own in {str(n).strip().casefold() for n in named})


def _close_scope(item: dict[str, Any]) -> tuple[list[int], str]:
    """(the 1-based open steps the close may drop, "" ) or ([], why the item may not be closed here). Only steps of the item's own mover may be dropped; a decision (needs, ask, options) and a step of anyone else, a person included, stand."""
    from stackshot.anchors import anchors as _anchors      # here: the check's own process reads the settings of this module and loads nothing of the write path
    meta = meta_of(item)
    if _wt.needs_of(meta) or meta.get("ask") or meta.get("options"):
        return [], "has a decision or a need open (needs, ask or options)"
    try:
        mover = str(_model.derive(item, time.time(), None).picker or "").strip()
    except Exception:  # noqa: BLE001
        mover = ""
    if _wt.is_parked(item) and not mover:
        mover = str(meta.get("mover") or "").strip()
    view = _steps.view(meta)
    rows = [(i + 1, view[i]) for i in _steps.open_order(view)]      # in the order of their lines in next, each with its step number
    mine = mover and not _members.is_member(mover)
    out = []
    for n, r in rows:
        who = _steps.opener(r.get("text")) or str(r.get("by") or "")
        if not (mine and _anchors.same_session(who, mover)):
            return [], f"has an open step that is not the mover's (step {n})"
        out.append(n)
    return out, ""


def _fit(text: str) -> str:
    from stackshot.model.field_gates import _close_reason_max, _fit as fit
    return fit(text, _close_reason_max())


def _is_waiting(item: dict[str, Any], now: float) -> bool:
    if _wt.is_parked(item):
        return True
    try:
        m = _model.derive(item, now, None)
    except Exception:  # noqa: BLE001
        return False
    return m.state == _model.WAITING
