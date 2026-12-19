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
from stackshot.model.ids import _norm_id
from stackshot.service import store as _store
from stackshot.service import update as _update_svc
from stackshot.waits import waiting as _wt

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
    return " ".join(str(body.get(key) or "").split())[:limit]


def close_post(machine: str, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    """body: item, reason, quote, first_at, second_at (epochs of the two DEFUNCT verdicts), sender (the label the record keeps, with the machine) -> (200, {item, closed}); 400 a refusal, nothing written."""
    try:
        if mode() != "close":
            raise ToolError("Refused: [stale_waits] mode is not \"close\" on this board")
        if keeper():
            raise ToolError("Refused: this board's record is kept by one named session; the check messages it and never closes")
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
        if item.get("status") != "open":
            raise ToolError(f"Refused: {_gh.shown(gid)} is not open")
        if not _is_waiting(item, time.time()):
            raise ToolError(f"Refused: {_gh.shown(gid)} no longer waits")
        by = f"{LABEL} (a script on {machine})"
        open_rows = [i + 1 for i, r in enumerate(_steps.view(item.get("metadata") or {})) if r.get("status") == _steps.OPEN]    # the steps the wait stood for: dropped with the close, as a session's own close would
        _update_svc.complete_item(gid, outcome="dropped", reason=_fit(f"the work this wait stood for is already done: {reason}"), sender=by,
                                  outcome_text=f"- The wait no longer stands: {reason}\n- Evidence: \"{quote}\"\n- Judged defunct twice, {(second - first) / 3600:.0f} hours apart, by the {LABEL}",
                                  happened=f"The {LABEL} found this wait defunct and closed it: {reason}"[:160], dropped=open_rows or None)
    except ToolError as e:
        return 400, {"error": str(e)}
    return 200, {"item": _gh.shown(gid), "closed": True}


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
