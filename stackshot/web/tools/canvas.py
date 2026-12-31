"""canvas.py: the `canvas` tool: the pages an agent shares with the board's owner, kept by the board (service/canvas_write.py, docs/canvas.md)."""
from __future__ import annotations

import time

from fastmcp.exceptions import ToolError

from stackshot.service import canvas_write as _w
from stackshot.service import vm_canvas as _vmc
from stackshot.service import vm_held as _vm
from stackshot.web.auth import oauth as _oauth
from stackshot.web.tools.notes import _sender_required
from stackshot.web.tools.text import _lead, load_text, _CHANGES

_T = load_text("canvas")
ACTIONS = ("add", "update", "history", "undo", "list", "read")


def _age(seconds: float) -> str:
    s = max(0, int(seconds))
    for unit, size in (("d", 86400), ("h", 3600), ("m", 60)):
        if s >= size:
            return f"{s // size}{unit}"
    return "now"


def _saved(number: int, result: str, notices: list[str]) -> str:
    """The reply of a write: the address alone on the first line (so it is the link), what happened, then a notice line for each thing worth fixing."""
    return "\n".join([_w.address(number), f"result: {result}", *(f"notice: {n}" for n in notices)])


def stackshot_canvas(action: str,
                     number: int = 0,
                     page: str = "",
                     title: str = "",
                     sender: str = "",
                     version: str = "") -> str:
    _oauth._who()
    action = str(action or "").strip().lower()
    if action not in ACTIONS:
        raise ToolError(f"Refused: action is one of {' | '.join(ACTIONS)}")
    if action in ("add", "update", "undo"):
        _sender_required(sender)
    if action == "add":
        if number:
            raise ToolError("Refused: add takes no number (the board gives it); a revision of canvas N is update")
        return _saved(*(_vmc.add if _vm.HELD.get() else _w.add)(page, title, sender))
    if action == "update":
        return _saved(*(_vmc.update if _vm.HELD.get() else _w.update)(number, page, title, sender))
    if action == "undo":
        if held := _vm.HELD.get():      # `limit` has refused it already: nothing of a VM-held key reaches the undo
            _vm.refuse(held, "argument", "and cannot undo a page.")
        return _saved(*_w.undo(number, sender))
    if action == "history":
        rows = _w.history(number)
        return "\n".join(f"{v['id']} {v.get('bytes', 0)} bytes {v.get('session') or '-'}" for v in rows) or f"canvas {number} has no earlier version"
    if action == "read":
        return _w.read_page(number, version)
    rows = _w.listing()
    now = time.time()
    return "\n".join(f"{c['number']} {c['bytes']} bytes {_age(now - c['modified'])} {_w.address(c['number'])}" + (f" {c['title']}" if c["title"] else "") for c in rows) or "no canvases"


def register(mcp) -> None:
    """Adds the tool of this module to `mcp`."""
    mcp.tool(name="canvas", description=_lead(_T.description("canvas")), annotations=_CHANGES)(stackshot_canvas)
