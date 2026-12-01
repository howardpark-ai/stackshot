"""ask_page_note.py: the reply line for a decision item that has no page of its own.

A canvas names every item its opening part links, so the item panel of a decision made from a parent that has a canvas stays empty until the shared page's opening part links the new item. A decision may rest on a
document, an artifact or need no page, so this is a `notice:` line and never a refusal. A write is never failed by it: any trouble reading the item or the canvas store gives no line."""
from __future__ import annotations

import re
import sys
from typing import Any

from stackshot.model.needs import _needs_kinds
from stackshot.service import canvas as _canvas
from stackshot.service import store as _svcstore

_LINK = re.compile(r"https?://|\]\(|<a\s", re.I)      # any link in the ask: a document, an artifact or a canvas address all count as its page


def note(gid: str, item: "dict[str, Any] | None" = None) -> str:
    """The `notice:` line (with its leading line break) when the open item `gid` needs a decision, holds an ask with no link in it and no canvas names it; "" in every other case, and when the item
    or the canvas store cannot be read."""
    try:
        it = item if item is not None else _svcstore._load(gid)
        meta = it.get("metadata") or {}
        ask = str(meta.get("ask") or "").strip()
        if it.get("status") != "open" or "decision" not in _needs_kinds(meta) or not ask or _LINK.search(ask):
            return ""
        if not _canvas.root().is_dir():      # no store here to read: nothing is said
            return ""
        if _canvas.for_item(gid):
            return ""
    except Exception as e:  # noqa: BLE001  — the write is saved; a line that fails is a stderr line, never a failed call
        print(f"ask page note: {gid} not read: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
        return ""
    return ("\nnotice: this decision has no page in its panel and its ask links none. If it rests on a page, add a canvas that links this item in its opening part "
            "(or add the link to the parent's page when the parent has one; a canvas names every item it links).")
