"""canvas_words.py: does a decision item's wording appear in its canvas page. Pure text, no store and no config.

    plain(html)                  the page's text: tags stripped (an inline tag leaves no gap, a block tag one), entities decoded, quotes, dashes and ellipsis plain, Unicode NFC, whitespace collapsed, case folded
    clause(text)                 an ask clause or option label written in markdown, as plain words
    missing(page, decide, labels)  the parts of the item not found in the page: "ask" when the Decide clause is not there, then each option label that is not

An item copies the canvas's own words; this is the comparison that says where it does not."""
from __future__ import annotations

import html
import re
import unicodedata

from stackshot.core.text import one_line

_DROP_START = re.compile(r"<(?:(script)|(style))\b", re.I)
_DROP_END = {i: re.compile(rf"</{name}\s*>", re.I) for i, name in enumerate(("script", "style"), 1)}
_COMMENT = re.compile(r"<!--.*?-->", re.S)
_TAG = re.compile(r"<(/?)([a-zA-Z][a-zA-Z0-9]*)\b[^>]*>|<[^>]*>")
_BLOCK = frozenset("p div li br h1 h2 h3 h4 h5 h6 tr td th ul ol section article blockquote pre hr".split())     # a tag that breaks the text; any other tag (a, b, i, em, strong, code, span ...) sits inside a run of words
_CHARS = str.maketrans({
    "‘": "'", "’": "'", "‚": "'", "‛": "'", "“": '"', "”": '"', "„": '"',
    "…": "...", "–": "-", "—": "-", "−": "-",
    " ": " ", " ": " ", " ": " ",
    "​": None, "‌": None, "‍": None, "⁠": None, "﻿": None,
})
_MD_LINK = re.compile(r"!?\[([^\]]*)\]\([^)]*\)")
_AUTOLINK = re.compile(r"<(?:https?|ftp|mailto):[^<>\s]*>", re.I)
_LIST_MARK = re.compile(r"(?m)^[ \t]*(?:[-+*]|\d+[.)])[ \t]+")
_EMPH = re.compile(r"\*+|`+|(?<![A-Za-z0-9])_+|_+(?![A-Za-z0-9])")     # an underscore inside a word (snake_case) stays


def _flat(text: str) -> str:
    return one_line(unicodedata.normalize("NFC", html.unescape(text)).translate(_CHARS)).casefold()


def _tag(m: "re.Match[str]") -> str:
    name = (m.group(2) or "").lower()
    return " " if (not name or name in _BLOCK) else ""


def _drop(page: str) -> str:
    """`page` with each closed script and style made one space; one that is never closed stays. One pass: once a name has no end ahead, it is not looked for again."""
    out: list[str] = []
    kept = at = 0
    endless: set[int] = set()
    while m := _DROP_START.search(page, at):
        end = None if m.lastindex in endless else _DROP_END[m.lastindex].search(page, m.end())
        if end is None:
            endless.add(m.lastindex)
            at = m.end()
            continue
        out += [page[kept:m.start()], " "]
        kept = at = end.end()
    out.append(page[kept:])
    return "".join(out)


def _up_to(rx: "re.Pattern[str]", to: "str | object", text: str, last: str) -> str:
    """`rx.sub(to, text)` for a pattern that ends at `last`, run only as far as the last one: past it nothing matches, and every start would read on to the end to find that out."""
    at = text.rfind(last)
    cut = at + len(last) if at >= 0 else 0
    return rx.sub(to, text[:cut]) + text[cut:]


def plain(page: str) -> str:
    """The text of an html page, comparable with `clause` text: an inline tag leaves no gap ("<b>design</b>." reads "design."), a block tag leaves one, an unknown tag is inline. It takes time in
    proportion to the text, whatever it holds (a VM-held key writes pages too)."""
    return _flat(_up_to(_TAG, _tag, _up_to(_COMMENT, " ", _drop(page), "-->"), ">"))


def clause(text: str) -> str:
    """The plain words of an ask clause or option label written in markdown: a link keeps its text, a bare <url> goes, emphasis marks and a leading list marker go."""
    t = _AUTOLINK.sub(" ", text)
    t = _MD_LINK.sub(r"\1", t)
    t = _LIST_MARK.sub("", t)
    return _flat(_EMPH.sub("", t))


def missing(page_text: str, decide: str, labels: list[str]) -> list[str]:
    """What the page text (from `plain`) lacks: "ask" for a Decide clause not in it, then each label not in it, as written. An empty clause or label is not compared."""
    out: list[str] = []
    d = clause(decide)
    if d and d not in page_text:
        out.append("ask")
    out += [lb for lb in labels if clause(lb) and clause(lb) not in page_text]
    return out
