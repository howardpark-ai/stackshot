"""panel_timeline.py — the item brief's timeline: what an item went through, from its checklist. Pure: the item's rows in, the rows to draw out; the store's history is not read.

A row is a finished step (its first line) or one of the owner's decisions (Board.decision_rows), in the order the item page draws them (model/steps.py drawn_order). A dropped step and an open one are not rows: the detail view keeps them."""
from __future__ import annotations

import datetime
from typing import Any

from stackshot.model import steps as _steps
from stackshot.web import wait_words as _ww

LAST = 3      # a closed item shows its first row and this many at the end


def rows(checklist: list[dict[str, Any]]) -> list[tuple[str, float | None]]:
    """(the words, when) of each thing that happened, oldest first. `checklist` is steps.drawn_order's."""
    out = []
    for x in checklist:
        if x["status"] in (_steps.DONE, "decided") and (words := _steps.first_line(_ww.step(x["text"]))):      # the server's own wait step in the reader's language, as the item page words it
            out.append((words, float(x["at"]) if x.get("at") else None))
    return out


def folded(all_rows: list, closed: bool) -> tuple[list, list, list]:
    """(rows shown above the fold, rows folded away, rows shown under it). An open item shows its newest row and folds the earlier ones; a closed one shows its first and its last three and folds the middle."""
    if not closed:
        return [], all_rows[:-1], all_rows[-1:]
    if len(all_rows) <= LAST + 1:
        return [], [], all_rows
    return all_rows[:1], all_rows[1:-LAST], all_rows[-LAST:]


def when(ts: float | None, now: datetime.datetime) -> str:
    """The time of a row of today, as 05:48; of any other day its date, as 3/2. "" when the row has no time."""
    if not ts:
        return ""
    t = datetime.datetime.fromtimestamp(ts, now.tzinfo)
    return t.strftime("%H:%M") if t.date() == now.date() else f"{t.month}/{t.day}"
