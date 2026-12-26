"""nums.py: a stored value read as a number, 0.0 when it is none. The two readers differ on purpose: which one a caller takes says whether a number written as text counts."""
from __future__ import annotations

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
