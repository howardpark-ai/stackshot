"""ask_rows.py: the rows under a decision's question, metadata.ask_rows (a pure module, no config and no store).

A question is one line. When it is about several things they are listed here, one row each: a plain name, the address or other exact value, and an optional short note. The rows belong to the question: they go
when it goes, a new question written without rows drops them, and they are part of the question's reference (model/ask_ref.py). `ask_rows=[]` (or "none", "clear", "-") clears them on an update.
"""
from __future__ import annotations

import json
from typing import Any

KEY = "ask_rows"
MIN_ROWS = 2
MAX_ROWS = 8
CAPS = (("name", 80), ("value", 120), ("note", 160))      # the order a row is drawn in; note is optional
NONE = ("none", "clear", "-")

FORM = (f'ask_rows=[{{"name": "<plain name>", "value": "<address or other exact value>", "note": "<date, count>"}}, {{...}}], {MIN_ROWS} to {MAX_ROWS} rows, '
        f'each value one line: name at most {CAPS[0][1]} characters, value at most {CAPS[1][1]}, note optional and at most {CAPS[2][1]}')


def _fault(i: int, row: Any) -> str:
    """Why one row is refused ("" when it passes)."""
    if not isinstance(row, dict):
        return f"row {i} is not an object with a name and a value"
    for k in row:
        if k not in dict(CAPS):
            return f"row {i} has no key {k!r}"
    for k, cap in CAPS:
        v = row.get(k)
        if k == "note" and (v is None or v == ""):
            continue
        if not isinstance(v, str) or not v.strip():
            return f"row {i}: {k} is a non-empty line of text"
        if len(v.strip().splitlines()) > 1:
            return f"row {i}: {k} is one line, without a line break"
        if len(v.strip()) > cap:
            return f"row {i}: {k} is at most {cap} characters (got {len(v.strip())})"
    return ""


def _clean(row: dict[str, Any]) -> dict[str, str]:
    return {k: str(row[k]).strip() for k, _ in CAPS if str(row.get(k) or "").strip()}


def parse(v: Any) -> tuple[list[dict[str, str]] | None, list[str]]:
    """ask_rows as given → (the rows to store, [] to clear, None when not passed; the faults, each naming `ask_rows` and the form). A JSON string of the list is read as the list."""
    if v is None:
        return None, []
    if (isinstance(v, str) and (not v.strip() or v.strip().lower() in NONE)) or (isinstance(v, list) and not v):
        return [], []
    if isinstance(v, str):
        try:
            v = json.loads(v)
        except ValueError:
            v = None
    if not isinstance(v, list):
        return None, [f"Refused: ask_rows must be a list of rows: {FORM}"]
    if not MIN_ROWS <= len(v) <= MAX_ROWS:
        return None, [f"Refused: ask_rows takes {MIN_ROWS} to {MAX_ROWS} rows, got {len(v)}. {FORM}"]
    faults = [f"Refused: ask_rows {why}. {FORM}" for why in (_fault(i, r) for i, r in enumerate(v, 1)) if why]
    return (None, faults) if faults else ([_clean(r) for r in v], [])


def valid(raw: Any) -> list[dict[str, str]]:
    """A stored list, [] when it is damaged (a page never draws half a list)."""
    got, faults = parse(raw) if isinstance(raw, list) else ([], [])
    return got if got and not faults else []


def of(meta: dict[str, Any] | None) -> list[dict[str, str]]:
    return valid((meta or {}).get(KEY))
