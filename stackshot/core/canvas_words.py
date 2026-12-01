"""canvas_words.py: does a decision item's wording appear in its canvas page. Pure text, no store and no config.

    plain(html)                  the page's text: tags stripped, entities decoded, quotes straight, whitespace collapsed, case folded
    missing(page, decide, labels)  the parts of the item not found in the page: "ask" when the Decide clause is not there, then each option label that is not

An item copies the canvas's own words; this is the comparison that says where it does not."""
from __future__ import annotations

import html
import re

_DROP = re.compile(r"<(script|style)\b.*?</\1\s*>", re.I | re.S)
_TAG = re.compile(r"<[^>]*>")
_QUOTES = str.maketrans({"‘": "'", "’": "'", "‚": "'", "‛": "'", "“": '"', "”": '"', "„": '"', " ": " "})


def _flat(text: str) -> str:
    return " ".join(html.unescape(text).translate(_QUOTES).split()).casefold()


def plain(page: str) -> str:
    """The text of an html page, comparable with `_flat` text."""
    return _flat(_TAG.sub(" ", _DROP.sub(" ", page)))


def missing(page_text: str, decide: str, labels: list[str]) -> list[str]:
    """What the page text (from `plain`) lacks: "ask" for a Decide clause not in it, then each label not in it, as written. An empty clause or label is not compared."""
    out: list[str] = []
    if _flat(decide) and _flat(decide) not in page_text:
        out.append("ask")
    out += [lb for lb in labels if _flat(lb) and _flat(lb) not in page_text]
    return out
