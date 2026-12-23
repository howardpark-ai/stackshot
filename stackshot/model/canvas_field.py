"""canvas_field.py — the canvas of a decision: the page of this board its owner opens before he decides (a pure module, no config and no store).

An item can carry `metadata.canvas`: the number of one canvas of its own board. The ask then holds no link to it: the item page, the home row, the brief and the panel draw the canvas on one line of
their own right under the question, as "Canvas <n> · <title>" in the reader's language, the title read from the canvas record (ui/render_state.py `canvas_line`), never from the ask and never translated.
`canvas=0`, "none", "clear" or "-" clears the field on an update (so does `clear_canvas=true`).
Nothing else drops it: an answer, a taken-down ask and a close keep it, so the item keeps a link to its canvas.

The save check refuses a link to a canvas written as text inside the ask, an option or a step (`link_faults`): the number goes in this field.
"""
from __future__ import annotations

import re
from typing import Any

KEY = "canvas"
PAST = "canvas_past"      # metadata: True once the question the canvas was written for is gone; the canvas is then the item's record, never the page of a later question
PAST_OF = "canvas_past_of"   # metadata, beside PAST: the question (ask, options) that was taken off; that same question put back makes the canvas its page again
WRITTEN = "canvas_set"    # metadata, for one save: this write passed `canvas`, the same number too (`settle` takes it off)
NONE = ("none", "clear", "-", "0")
FORM = "canvas=<number of a canvas of this board>, for example canvas=12 (clear_canvas=true removes it)"

# a markdown link whose address holds /canvas/<number>, or a bare http(s) address that does; the number is group "n" or "m"
_LINK_RX = re.compile(r"\[[^\]]*\]\(\s*<?[^)\s>]*?/canvas/(?P<n>[1-9][0-9]{0,9})\b[^)]*\)|https?://[^\s)\]>]*?/canvas/(?P<m>[1-9][0-9]{0,9})\b[^\s)\]>]*", re.I)


def is_clear(v: Any) -> bool:
    """Is the value a clear: an empty string, 0, or one of none, clear, -?"""
    return (v == 0 and not isinstance(v, bool)) or (isinstance(v, str) and (not v.strip() or v.strip().lower() in NONE))


def parse(v: Any) -> tuple[int | None, list[str]]:
    """canvas as given → (the number to store, 0 to clear, None when not passed; the faults, each naming `canvas` and the fix). A string of digits is read as the number (a client that sends every argument as a string)."""
    if v is None:
        return None, []
    if is_clear(v):
        return 0, []
    if isinstance(v, bool):
        return None, [f"canvas is the number of a canvas of this board, not true or false: {FORM}"]
    if isinstance(v, float) and v == int(v):
        v = int(v)
    if isinstance(v, str) and re.fullmatch(r"[0-9]{1,10}", v.strip().lstrip("#")):      # a bare number, or one with the hash a reader types before it
        v = int(v.strip().lstrip("#"))
    if not isinstance(v, int) or v < 1 or v > 9_999_999_999:
        return None, [f"canvas must be the number of a canvas of this board (a whole number from 1): {FORM}"]
    return v, []


def of(meta: dict[str, Any] | None) -> int | None:
    """The canvas number the item holds, None when it holds none (a damaged value reads as none)."""
    v = (meta or {}).get(KEY)
    return v if isinstance(v, int) and not isinstance(v, bool) and v >= 1 else None


def past(meta: dict[str, Any] | None) -> int | None:
    """The canvas number when it is an earlier question's (PAST), else None."""
    return of(meta) if (meta or {}).get(PAST) else None


def current(meta: dict[str, Any] | None) -> int | None:
    """The canvas number that serves the item as it stands: None when it holds none, and when the one it holds is an earlier question's."""
    return None if (meta or {}).get(PAST) else of(meta)


def decides(meta: dict[str, Any]) -> bool:
    needs = meta.get("needs")
    return "decision" in [str(x).strip().lower() for x in (needs if isinstance(needs, list) else [needs])]


def superseded(meta: dict[str, Any] | None) -> int | None:
    """The canvas number that must not serve as the page of the question the item asks now: the earlier question's, while a newer decision is asked; None otherwise, so an answered item's canvas is drawn as its own, the chosen option marked."""
    return past(meta) if meta and decides(meta) else None


def _question(meta: dict[str, Any]) -> list[Any]:
    return [meta.get("ask"), meta.get("options")]


def settle(meta: dict[str, Any], before: dict[str, Any] | None) -> None:
    """Keep PAST true to the change from `before` to `meta`, on every save: a write that names a canvas makes it the standing one; taking the ask or the decision off makes a kept canvas the earlier question's, until the same question is asked again."""
    written = meta.pop(WRITTEN, False)
    if of(meta) is None or (before is not None and (written or of(before) != of(meta))):
        meta.pop(PAST, None)
        meta.pop(PAST_OF, None)
    elif before is None:
        return
    elif meta.get(PAST):
        if decides(meta) and meta.get(PAST_OF) == _question(meta):
            meta.pop(PAST)
            meta.pop(PAST_OF)
    elif (before.get("ask") and not meta.get("ask")) or (decides(before) and not decides(meta)):
        meta[PAST] = True
        meta[PAST_OF] = _question(before)


def first_link(text: Any) -> tuple[str, int] | None:
    """The first link to a canvas address in `text` as (the link as written, cut at 80 characters; the canvas number), None when there is none."""
    m = _LINK_RX.search(str(text or ""))
    return (m.group(0)[:80], int(m.group("n") or m.group("m"))) if m else None


def strip_links(text: str) -> str:
    """`text` without its canvas links (a markdown link goes whole, a bare address goes), the gap closed: what the migration leaves of an ask."""
    out = _LINK_RX.sub("", str(text or ""))
    out = re.sub(r"[ \t]{2,}", " ", out)
    out = re.sub(r"\s+([,.;:!?])", r"\1", out)
    return out.strip()


def link_faults(**texts: Any) -> list[str]:
    """The faults of the texts a write sets (field name → text, or a list of texts): one for each field that holds a link to a canvas, naming the field the canvas goes in."""
    out = []
    for field, text in texts.items():
        for part in (text if isinstance(text, (list, tuple)) else [text]):
            hit = first_link(part)
            if hit:
                out.append(f"Refused: the {field} links canvas {hit[1]} ({hit[0]}). A canvas is not a link in the {field}: pass canvas={hit[1]} on create or update and the board draws it on its own line "
                           f"under the question, in the reader's language, with its title. Take the link out of the {field}.")
                break
    return out
