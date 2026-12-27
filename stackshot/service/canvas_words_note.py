"""canvas_words_note.py: the reply line for a decision item whose ask or option label is not in its canvas.

An item that links a canvas copies the canvas's own words, so the reader sees one version of the decision. When the Decide clause of the ask or an option label is not found in the canvas's
current page text, the reply carries a `notice:` line saying which part differs. It is never a refusal and never fails a write: no canvas, no ask, a page that cannot be read, or any
trouble gives no line. `line` of an option is not compared."""
from __future__ import annotations

import sys
from typing import Any

from stackshot.core import canvas_words as _cw
from stackshot.model.line_forms import decide_of
from stackshot.service import canvas as _canvas
from stackshot.service import store as _svcstore
from stackshot.model.item import meta_of


def note(gid: str, item: "dict[str, Any] | None" = None) -> str:
    """The `notice:` line (with its leading line break), "" when the words match or nothing can be compared."""
    try:
        it = item if item is not None else _svcstore._load(gid)
        meta = meta_of(it)
        ask = str(meta.get("ask") or "").strip()
        if not ask or not _canvas.root().is_dir():
            return ""
        decide = decide_of(ask)
        labels = [str(o.get("label") or "") for o in meta.get("options") or [] if isinstance(o, dict)]
        recs = _canvas.standing_for_item(gid, meta, ask)
        if not recs:
            return ""
        raw = _canvas.page(int(recs[0]["number"]), recs[0]["current"])
        if raw is None:
            return ""
        gone = _cw.missing(_cw.plain(raw.decode("utf-8", "replace")), decide, labels)
    except Exception as e:  # noqa: BLE001  — the write is saved; a line that fails is a stderr line, never a failed call
        print(f"canvas words note: {gid} not read: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
        return ""
    if not gone:
        return ""
    parts = [("the ask's Decide clause" if g == "ask" else f'the option label "{g}"') for g in gone]
    return (f"\nnotice: {' and '.join(parts)} {'is' if len(parts) == 1 else 'are'} not in canvas {recs[0]['number']}, which this item links. Copy the canvas's own words into the item, "
            "or edit the canvas, so the reader sees one version of the decision.")
