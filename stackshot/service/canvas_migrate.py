"""canvas_migrate.py — the one-off move of a decision's canvas link out of its ask and into the canvas field (model/canvas_field.py).

A decision made before the field existed names its canvas with a markdown link typed into the ask. `plan(item)` says, for one open decision, what the ask and the field become; `run(dry)` does it for
every open decision of this board: the canvas must exist on the board, the ask without the link must still be an ask (the Decide part left), and the write is one filing write by the server (the
migration author): no state, no clock, no mover and no options change, so the ask stays on whose move it was. A link that cannot be taken out cleanly is listed as `manual` and left. Run by
`client.py decision-canvas [--apply]` (a dry run unless --apply) and read by tools/decision_canvas_migrate.py."""
from __future__ import annotations

from typing import Any

from stackshot.core.store import _item_files
from stackshot.model import canvas_field as _cf
from stackshot.model import migration as _mig
from stackshot.model.needs import _needs_of
from stackshot.service import canvas as _canvas
from stackshot.service import store as _svcstore
from stackshot.service import writes as _writes

DONE, MANUAL, HAS = "move", "manual", "has"


def _parse_ask(text: str) -> Any:
    from stackshot.service import asks as _asks      # the one parser of the ask line, as the save check reads it (the server has installed it)
    return _asks._hooks().parse_ask(text)


def plan(item: dict[str, Any], exists: Any = None, parse: Any = None) -> dict[str, Any] | None:
    """One item → None when it is not an open decision with a canvas link in its ask, else {"state": move | manual | has, "canvas", "before", "after", "why"}. `exists(n)` tells whether canvas n is
    on the board (default: the store's record); `parse` is the ask parser (default: the server's installed one; the operator script, which runs outside the server, passes web/render.parse_ask)."""
    meta = item.get("metadata") if isinstance(item.get("metadata"), dict) else {}
    ask = str(meta.get("ask") or "")
    if item.get("status") != "open" or "decision" not in [str(x).lower() for x in _needs_of(meta)] or not ask:
        return None
    found = _cf.first_link(ask)
    if not found:
        return None
    n = found[1]
    after = _cf.strip_links(ask)
    row = {"state": MANUAL, "canvas": n, "before": ask, "after": after, "why": ""}
    held = _cf.of(meta)
    if held and held != n:
        row["state"], row["why"] = HAS, f"the item already holds canvas {held}, the ask links canvas {n}: decide which by hand"
        return row
    if not (exists or _exists)(n):
        row["why"] = f"canvas {n} is not a canvas of this board"
    elif _cf.first_link(after):
        row["why"] = "a second canvas link stays in the ask"
    elif (parse or _parse_ask)(after) is None:
        row["why"] = "the ask is no ask once the link is taken out (the Decide part is empty or the line is misshaped): edit it by hand"
    else:
        row["state"] = DONE
    return row


def _exists(n: int) -> bool:
    try:
        return _canvas.read(n) is not None
    except Exception:  # noqa: BLE001
        return False


def _write(gid: str, row: dict[str, Any]) -> bool:
    """The filing write of one planned item, unless it moved on since it was read → True when written."""
    with _writes.ITEM_LOCK:
        it = _svcstore._load(gid)
        meta = it.get("metadata") if isinstance(it.get("metadata"), dict) else {}
        if it.get("status") != "open" or str(meta.get("ask") or "") != row["before"]:
            return False
        meta["ask"] = row["after"]
        meta["canvas"] = row["canvas"]
        it["metadata"] = meta
        _writes.save(gid, it, note=f"canvas {row['canvas']} moved from the ask to the canvas field", author=(_mig.AUTHOR, _mig.AUTHOR), mirror=False)
    return True


def run(dry: bool = True, parse: Any = None) -> dict[str, Any]:
    """Every open decision of this board with a canvas link in its ask → {"dry_run", "counts": {move, manual, has}, "items": [{item, state, canvas, before, after, why, written}], "written": n}."""
    from stackshot.github import ghsync as _gh
    counts = {DONE: 0, MANUAL: 0, HAS: 0}
    rows: list[dict[str, Any]] = []
    written = 0
    for gid, _p in _item_files():
        try:
            it = _svcstore._load_open(gid)
        except Exception:  # noqa: BLE001
            continue
        row = plan(it, parse=parse) if it else None
        if row is None:
            continue
        counts[row["state"]] += 1
        row = {"item": _gh.shown(gid), **row}
        if row["state"] == DONE and not dry:
            row["written"] = _write(gid, row)
            written += int(row["written"])
        rows.append(row)
    return {"dry_run": bool(dry), "counts": counts, "items": rows, "written": written}
