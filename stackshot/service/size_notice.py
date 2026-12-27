"""size_notice.py: the reply line of a create or update that leaves an open item over the size of one item.

One item is one outcome: at most MAX_STEPS open steps of the mover's own (a step for the owner, a person, does not count) and at most MAX_PRS pull-request anchors. The limit is kept by this
notice and never by a refusal: the write has gone through, and the line says how to split the item. A read (get) never carries it. Any trouble reading the item or the anchors gives no line.

Imports point down only: the anchors, the item reads, the model."""
from __future__ import annotations

import sys
from typing import Any

from stackshot.anchors import anchors as _anc
from stackshot.core import call_log as _calls
from stackshot.model import merge_tie as _mt
from stackshot.model import steps as _steps
from stackshot.service import item_read as _item_read
from stackshot.model.item import is_open, meta_of

MAX_STEPS = 5
MAX_PRS = 2


def counts(gid: str, item: dict[str, Any], keeper: str = "") -> tuple[int, int]:
    """(the open steps of the mover's own, the pull-request anchors scoped to the item). A step the owner or a person holds (`is_his`, a line naming nobody not counted as his) is left out."""
    meta = meta_of(item)
    steps = sum(1 for s in _steps.view(meta, keeper=keeper) if s["status"] == _steps.OPEN and not _steps.is_his(s["text"], unnamed_is_his=False))
    prs = sum(1 for a in _item_read._scoped_anchors(str(meta.get("project") or ""), gid) if _mt.PR_URL.search(str(a.get("url") or "")))
    return steps, prs


def note(gid: str, item: dict[str, Any], keeper: str = "") -> str:
    """The one `(note: …)` line (with its leading line break) when the open item has more than MAX_STEPS open steps of the mover's own or more than MAX_PRS pull-request anchors; "" otherwise."""
    if not is_open(item) or not gid:
        return ""
    try:
        n, m = counts(gid, item, keeper)
    except Exception as e:  # noqa: BLE001  — the write is saved; a note that fails is a stderr line, never a failed write
        print(f"size notice: {gid} not made: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
        return ""
    if n <= MAX_STEPS and m <= MAX_PRS:
        return ""
    _calls.noted("size")   # the call log counts the calls whose answer carried this line (a `note` tag, no text)
    return (f"\n(note: this item has {n} open steps and {m} PR anchors, and the limit is {MAX_STEPS} open steps and {MAX_PRS} PR anchors: "
            "open a new item for the later stages, put the plan on the project page under a `Plan` heading with one list line per step naming its item as `board#N`, and keep this item to the current stage)")
