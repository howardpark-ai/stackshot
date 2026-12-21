"""canvas_arg.py: the `canvas` parameter of create and update (model/canvas_field.py): checked against the canvases this board keeps (service/canvas.py).

A number is stored only when the board has a record of that canvas: a decision's canvas line is drawn from the record, so a number with none would draw nothing. The checks run before anything is written."""
from __future__ import annotations

from typing import Any

from fastmcp.exceptions import ToolError

from stackshot.model import canvas_field as _cf
from stackshot.service import canvas as _canvas


def gate(canvas: Any, clear: bool = False) -> int | None:
    """create/update(canvas=..., clear_canvas=...) → the number to store, 0 to clear, None when not passed. A bad value, a number the board has no canvas for, and a clear with a number are refused."""
    got, faults = _cf.parse(canvas)
    if faults:
        raise ToolError("Refused: " + "; ".join(faults))
    if clear:
        if got:
            raise ToolError("Refused: clear_canvas removes the canvas; it does not go with a canvas number")
        return 0
    if got:
        try:
            rec = _canvas.read(got)
        except (_canvas.Unreadable, OSError):
            rec = None
        if rec is None:
            raise ToolError(f"Refused: canvas {got} is not a canvas of this board. Add the page first (the canvas tool, action=add) and pass the number it returns; {_cf.FORM}")
    return got
