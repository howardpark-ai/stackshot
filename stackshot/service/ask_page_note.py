"""ask_page_note.py: the reply line for a decision whose ask rests on nothing to open.

A decision item whose ask links no page, whose item holds no draft and no reference link, and which no canvas names leaves him nothing to open: he decides from the ask's words alone. A decision may rest on
words alone, so this is a `notice:` line in the reply of the create or update, never a refusal and never a message, mail or notice to him. A write is never failed by it: any trouble reading the item or
the canvas store gives no line."""
from __future__ import annotations

import re
import sys
from typing import Any

from stackshot.model import canvas_field as _cf
from stackshot.model.needs import _needs_kinds
from stackshot.service import canvas as _canvas
from stackshot.service import store as _svcstore
from stackshot.model.item import is_open, meta_of

_LINK = re.compile(r"https?://|\]\(|<a\s", re.I)      # any link in the ask: a document, an artifact or a canvas address all count as its page


def note(gid: str, item: "dict[str, Any] | None" = None) -> str:
    """The `notice:` line (with its leading line break) when the open item `gid` needs a decision, holds an ask with no link in it and no canvas names it; "" in every other case, and when the item
    or the canvas store cannot be read."""
    try:
        it = item if item is not None else _svcstore._load(gid)
        meta = meta_of(it)
        ask = str(meta.get("ask") or "").strip()
        if not is_open(it) or "decision" not in _needs_kinds(meta) or not ask or _LINK.search(ask):
            return ""
        if str(meta.get("draft") or "").strip() or meta.get("links") or _cf.current(meta):      # a draft, reference links and the canvas field are drawn beside the ask: something to open
            return ""
        if _canvas.root().is_dir() and _canvas.standing_for_item(gid, meta, ""):      # with no canvas store here no canvas names the item
            return ""
    except Exception as e:  # noqa: BLE001  — the write is saved; a line that fails is a stderr line, never a failed call
        print(f"ask page note: {gid} not read: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
        return ""
    return ("\nnotice: this decision's ask rests on nothing to open: it links no page, the item has no draft and no canvas names it. Link the page it rests on in the ask's Decide part, by the page's own URL "
            "(an artifact, a document or a mockup page), name a canvas of the board with the canvas parameter (canvas=<number>), never as a link or number in the ask, or put the text to decide on in draft, or add a canvas that links this item in its opening part.")
