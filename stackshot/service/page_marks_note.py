"""page_marks_note.py: the notice for a decision item whose option letters, their order or their count differ from the options its canvas shows.

The canvas that designs a decision is the one source of its options, in logical order, and the item's options follow it. A canvas marks an option with `data-option="<letter>"` on the element that
shows it, and a block of a shared canvas with `data-for="<item id>"` (a number, or a letter and a number such as s48) on an element around that item's options (canvas_page.option_marks). The board letters an item's options by place (A, B, C ...),
so the item's letters are the first n capitals. Said on a canvas write (for each decision item the page links) and on an item write (for the item): a `notice:` line, never a refusal, and nothing is
changed. A canvas with no marked options, an item with none, a canvas that cannot be read, or any trouble gives no line."""
from __future__ import annotations

import sys
from typing import Any

from stackshot.core import config as _cfg
from stackshot.github import ghsync as _gh
from stackshot.model.ids import link_gid
from stackshot.service import canvas as _canvas
from stackshot.service import canvas_page as _page
from stackshot.service import store as _svcstore
from stackshot.model.item import meta_of


def _letters(item: dict[str, Any]) -> list[str]:
    """The letters the board gives the item's options: A, B, C ... by place."""
    opts = [o for o in (meta_of(item)).get("options") or [] if isinstance(o, dict)]
    return [chr(65 + i) for i in range(min(len(opts), 26))]


def _sentence(gid: str, number: Any, have: list[str], shown: list[str]) -> str:
    where = f"canvas {number}" if number else "this canvas"
    few = [x[:20] for x in shown[:26]] + (["…"] if len(shown) > 26 else [])      # the page's own words, as many as it likes: the reply says a few
    return (f"{_gh.shown(gid)}'s options are {', '.join(have)} but {where} shows {', '.join(few)}: the canvas that designs a decision is the one source of its options, in its order, "
            "and the item's options follow it. Write the item's options in the canvas's order (or fix the canvas); the write is saved as it is")


def _one(gid: str, marks: "dict[int | str | None, list[str]]", nums: "list[int | str]", number: Any, item: "dict[str, Any] | None" = None) -> str:
    """The sentence for `gid` against the options a page marks for it (`marks`, canvas_page.option_marks; `nums`, the items it links), "" when they agree or nothing can be compared."""
    if not marks:
        return ""
    mine = [n for n in nums if link_gid(n) == gid]
    shown = marks.get(mine[0]) if mine else None
    if shown is None and len(nums) <= 1:
        shown = marks.get(None)
    have = _letters(item if item is not None else _svcstore._load(gid))
    if not shown or not have or shown == have:
        return ""
    return _sentence(gid, number, have, shown)


def for_canvas(page: str, board: str, number: Any = None) -> list[str]:
    """The notices of a canvas write: one sentence for each item the page links whose options differ from the ones the page marks for it."""
    try:
        if not board or "data-option" not in page:
            return []
        out = []
        marks, nums = _page.option_marks(page), _page.item_links(page, board)      # the page read once, however many items it links
        for n in nums:
            gid = link_gid(n)
            try:
                one = _one(gid, marks, nums, number)
            except Exception:      # noqa: BLE001  (an item that cannot be read: nothing to compare for it)
                continue
            if one:
                out.append(one)
        return out
    except Exception as e:  # noqa: BLE001  — the page is saved; a notice that fails is a stderr line
        print(f"canvas options note: not read: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
        return []


def for_item(gid: str, item: "dict[str, Any] | None" = None) -> str:
    """The `notice:` line of an item write (with its leading line break), "" when the options agree or nothing can be compared."""
    try:
        if not _canvas.root().is_dir():
            return ""
        _meta = meta_of(item if item is not None else _svcstore._load(gid))
        recs = _canvas.standing_for_item(gid, _meta, str(_meta.get("ask") or ""))
        if not recs:
            return ""
        raw = _canvas.page(int(recs[0]["number"]), recs[0]["current"])
        board = str(_cfg.get("instance", "board_url") or "").strip().rstrip("/")
        if raw is None or not board:
            return ""
        page = raw.decode("utf-8", "replace")
        one = _one(gid, _page.option_marks(page), _page.item_links(page, board), recs[0]["number"], item)
    except Exception as e:  # noqa: BLE001  — the write is saved; a line that fails is a stderr line, never a failed call
        print(f"canvas options note: {gid} not read: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
        return ""
    return f"\nnotice: {one}" if one else ""
