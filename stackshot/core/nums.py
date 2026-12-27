"""nums.py: a stored value read as a number. The readers differ on purpose: which one a caller takes says whether a number written as text counts and what one that is none reads as (0.0 or None)."""
from __future__ import annotations

import math
from typing import Any


def float_or_zero(v: Any) -> float:
    """What `float` makes of `v` (a number written as text too, and True as 1.0); 0.0 for a false value and for one `float` refuses with TypeError or ValueError."""
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


def number_or_zero(v: Any) -> float:
    """`v` when it already is an int or a float (a bool is neither here); 0.0 for anything else."""
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else 0.0


def finite_or_none(v: Any, limit: float) -> float | None:
    """`v` as a float when it is an int or a float (no bool), finite and no larger than `limit` in size; else None (an integer too large to convert too)."""
    if not isinstance(v, (int, float)) or isinstance(v, bool):
        return None
    try:
        f = float(v)
    except OverflowError:
        return None
    return f if math.isfinite(f) and abs(f) <= limit else None
