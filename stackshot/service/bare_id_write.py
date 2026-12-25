"""bare_id_write.py: POST /client/bare-board-id, the write of tools/bare_board_id_report.py --apply: one open item, or one canvas, whose text writes an item in the old single-board id form
(model/bare_board_id.py) gets each of them written with the board's name.

Only an id that has one answer is corrected: the board a link's address names (`<board>/items/N` or the older `?item=<board>/N`, the same N), else this board's own name. The server computes the text itself, from what it holds now,
so a write never rests on a stale copy. The caller's token must be a machine in [model] rebullet_machines (the server box, as for the other bulk passes); an item must be open (a closed one is left
alone); a board with no name of its own corrects only what a link names. An item is saved as a filing edit (its state clock and confirm stay), as the author the script's sender names; a canvas is a
revision of its page (canvas_write.update), so the page it replaces stays as a version; an old page with no item link in its first part is revised all the same, for the item its record has (the
rule for a new page's link is not the sweep's to enforce), and every other check of that write holds.

A service module: it reads the store and the config and writes only through `writes.save` and `canvas_write.update`, under the item lock."""
from __future__ import annotations

from typing import Any

from fastmcp.exceptions import ToolError

from stackshot.core import config as _cfg
from stackshot.github import ghsync as _gh
from stackshot.model import bare_board_id as _bbi
from stackshot.model.ids import _norm_id
from stackshot.service import canvas as _c
from stackshot.service import canvas_write as _cw
from stackshot.service import owner_words as _ow
from stackshot.service import store as _store
from stackshot.service import writes as _writes


def _own() -> str:
    n = _gh.id_prefix()
    return "" if n == _bbi.OLD_WORD else n


def write(spec: dict[str, Any], machine: str) -> dict[str, Any]:
    """The body: `item` (an id the board shows) or `canvas` (its number), and `sender`. → {"target", "action": set | already, "via_link", "via_own"}; a refusal raises ToolError."""
    allowed = _cfg.get("model", "rebullet_machines", default=[])
    allowed = [allowed] if isinstance(allowed, str) else [str(x) for x in allowed] if isinstance(allowed, list) else []
    if not machine or machine not in allowed:
        raise ToolError("Refused: the old-id sweep writes only from the server box (a machine in [model] rebullet_machines; none is set when the list is empty)")
    by = _ow._script_sender(spec, machine)
    if spec.get("canvas") not in (None, ""):
        return _canvas(spec.get("canvas"), by)
    gid = _norm_id(str(spec.get("item") or ""))
    with _writes.ITEM_LOCK:
        item = _store._load(gid)
        _writes.key_item_guard(gid, item)
        if item.get("status") != "open":
            raise ToolError(f"Refused: {_gh.shown(gid)} is not open; a closed item is left alone")
        new, a, b = _bbi.item_fixed(item, _own())
        if not (a or b):
            return {"target": _gh.shown(gid), "action": "already", "via_link": 0, "via_own": 0}
        _writes.REFORMAT.on = True
        try:
            _writes.save(gid, new, note="old single-board ids written with the board name")
        finally:
            _writes.REFORMAT.on = False
    return {"target": _gh.shown(gid), "action": "set", "via_link": a, "via_own": b}


def _canvas(number: Any, by: str) -> dict[str, Any]:
    n = _cw._number(number)
    rec = _c.read(n) or {}
    data = _c.page(n, rec["current"]) if rec.get("current") else None      # the whole page, not read_page's cut one: a page over the read cap must not be saved short
    if data is None:
        raise ToolError(f"Refused: canvas {n} has no readable current page")
    text = data.decode("utf-8")
    new, a, b = _bbi.fix(text, _own())
    if not (a or b):
        return {"target": f"canvas {n}", "action": "already", "via_link": 0, "via_own": 0}
    _cw.update(n, new, str(rec.get("title") or ""), by, keep_item=True)
    return {"target": f"canvas {n}", "action": "set", "via_link": a, "via_own": b}
