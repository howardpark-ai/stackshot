"""row_text.py: the save-time check that the words a write stores can be drawn on a card.

A card (a home row) is drawn from the stored words, and the page that places it keeps a row only if every tag and attribute of it is one the board's own renderer writes (web/home_rows.py). A row that is
refused is repaired (each refused tag loses its refused attribute, else its attributes, else the tag itself with its words kept); only a row that cannot be read at all is drawn as plain text. This module asks that
same check about the words of a write while it is made: words are always saved as written, and where the card repairs them the reply says what the card changes. A save is never refused for card text.

Imports point down only: the check itself is the surface's, reached through the save hooks (`row_text`)."""
from __future__ import annotations

from typing import Any

from stackshot.core import call_log as _calls
from stackshot.service.save_hooks import hooks as _hooks


def _lines(value: Any) -> str:
    """The words of a field as one text: a string, a list of strings, or a list of options (label and line)."""
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        return "\n".join(_lines(v) for v in value.values())
    if isinstance(value, (list, tuple)):
        return "\n".join(_lines(x) for x in value)
    return ""


def judge(fields: dict[str, Any], plain: tuple[str, ...] = ()) -> list[tuple[str, str]]:
    """Each field's words (`fields`, by name; a name in `plain` is shown escaped, as a draft is) put to the card's check → the repairs as (field, note); a field with no words is not judged."""
    repairs: list[tuple[str, str]] = []
    for field, value in fields.items():
        text = _lines(value)
        if not text.strip():
            continue
        try:
            row_text = _hooks().row_text
        except RuntimeError:
            return repairs      # no surface installed (a tool run without the server): nothing draws a card, so nothing is checked
        kind, what = row_text(text, plain=field in plain)
        if kind == "repaired":
            names = ", ".join(sorted(set(what))[:3])
            repairs.append((field, f"{field} has markup the card would refuse as written ({names}); it is saved as written, and the card draws it without that tag or attribute (the words stay, a link shows as plain words)"))
    return repairs


def check(fields: dict[str, Any], plain: tuple[str, ...] = ()) -> None:
    """`judge` for a write in progress: each repair is told in the reply (one line, however many fields: a kind is told once in a reply)."""
    repairs = judge(fields, plain)
    if repairs:
        _calls.fixed("row-text", " ".join(n + "." for _, n in repairs), fields=[f for f, _ in repairs])
