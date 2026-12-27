"""lines.py: a text cut into its lines at newlines and nowhere else.

`str.splitlines()` also cuts at a vertical tab, a form feed, the file, group and record separators, U+0085, U+2028 and U+2029. JSON leaves U+0085, U+2028
and U+2029 raw inside a string (`ensure_ascii=False`, which the logs and stores here use), so a record that holds one is cut in two by `splitlines()` and
neither half reads. A reader of a one-record-per-line file uses `newline_lines` instead; a file of one JSON object per line is written with `append_record`
and read with `records`.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

MSG_MAX = 4000          # the message tool's length limit, in characters: the tool refuses a longer text, its text states it, and a held message (waits/held.py) arrives whole up to it


def cut_message(text: str) -> str:
    """A handed message kept to MSG_MAX, ending on a whole word: half of an item id reads as another item's. A text of exactly MSG_MAX may have been cut by the sender, so it loses
    its last word too."""
    if len(text) < MSG_MAX:
        return text
    cut = text[:MSG_MAX]
    if len(text) > MSG_MAX and text[MSG_MAX].isspace():
        return cut
    end = len(cut)
    while end and not cut[end - 1].isspace():      # a loop: a pattern anchored at the end would be quadratic on a long word
        end -= 1
    return cut[:end]


def newline_lines(text: str) -> list[str]:
    """The lines of `text`, cut at "\\n" only. For text with no other line separator this is what `text.splitlines()` returns: no empty last element for a
    trailing newline, and the "\\r" of a "\\r\\n" ending off. A lone "\\r" is no line end here (a record never ends at one: JSON escapes it)."""
    parts = text.split("\n")
    if parts and parts[-1] == "":
        parts.pop()
    return [p[:-1] if p.endswith("\r") else p for p in parts]


def append_record(path: Path, record: dict[str, Any]) -> None:
    """`record` added as one line of the file at `path`, making its folder."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")


def records(path: Path) -> list[dict[str, Any]]:
    """The objects of the file at `path`, in order. A line that does not parse or holds no object is skipped; a file that cannot be opened reads as none."""
    out = []
    try:
        for ln in newline_lines(path.read_text(encoding="utf-8")):
            try:
                d = json.loads(ln)
            except ValueError:
                continue
            if isinstance(d, dict):
                out.append(d)
    except OSError:
        pass
    return out
