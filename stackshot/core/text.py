"""text.py: the text handling more than one module needs. Stdlib only."""
from __future__ import annotations

from typing import Any


def one_line(v: Any) -> str:
    """`v` as one line: every run of white space (line ends too) made one space, the ends trimmed. Any false value (None, "", 0) reads as ""."""
    return " ".join(str(v or "").split())


def first_line(v: Any) -> str:
    """The first line of `v` that is not blank, its ends trimmed; "" when there is none. Any false value reads as ""."""
    return str(v or "").split("\n")[0].strip()


def text_or_empty(v: Any) -> str:
    """A string with its ends trimmed; "" for anything that is not a string (a number too)."""
    return v.strip() if isinstance(v, str) else ""
