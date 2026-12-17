"""page_nodes.py: the text nodes of a canvas page, which are all that is ever translated (service/translate.py, docs/item-translation.md). Standard library only.

A page is cut into tags and text by a scan that never changes a byte it does not replace: `nodes(html)` lists the words a reader sees, `localize(html, lookup)` gives the page back with each of those words
replaced by what `lookup` says (and left as written where it says nothing). Tags and every attribute in them, comments, doctype, and the whole content of script, style, textarea, pre, code, kbd, samp, svg,
math, noscript and template are never text nodes: they come back exactly as they were. A text node is the run of text between two tags, its entities read (`&amp;`) and its runs of white space made one;
a translation goes back escaped (`<`, `>`, `&`), so a translation can never open a tag."""
from __future__ import annotations

import html as _html
import re
from typing import Callable

_NAME = re.compile(r"</?([A-Za-z][^\s/>]*)")
_OPEN = re.compile(r"</?[A-Za-z][^\s/>]*")      # a tag's name; what follows is read up to the `>` that is outside quotes
_STEP = re.compile(r"[^>\"']*")
_RAW = frozenset(("script", "style", "textarea"))      # their content ends at the next closing tag of the same name, whatever it holds
_SKIP = frozenset(("pre", "code", "kbd", "samp", "svg", "math", "noscript", "template"))      # their content is skipped while one is open


class _Tags:
    """The tags of a page, found left to right in one pass. A tag that never closes (a `<` with no `>` outside quotes after it) is text. A tag is read to its `>` in steps, each ending at a `>` or a quote;
    where one step ends decides the rest, so a step that led to a failure is remembered and a later tag that reaches it fails at once. That keeps a page of thousands of unclosed tags linear."""

    def __init__(self, text: str):
        self.text = text
        self.failed: set[int] = set()     # step ends from which no tag closes
        self.run = (0, -1)                # the last run of plain characters read: it starts at `run[0]` and ends at `run[1]`
        self.no_comment_end = self.no_cdata_end = False      # a search for the end of a comment or CDATA section ran to the end of the page and found none

    def _attrs(self, i: int) -> int:
        """The end of the tag whose name ends at `i`, or -1 when it does not close."""
        text, seen = self.text, []
        while True:
            lo, hi = self.run
            if not lo <= i <= hi:
                hi = _STEP.match(text, i).end()
                self.run = (i, hi)
            if hi in self.failed:
                break
            seen.append(hi)
            c = text[hi:hi + 1]
            if c == ">":
                return hi + 1
            j = text.find(c, hi + 1) if c else -1
            if j < 0:
                break
            i = j + 1
        self.failed.update(seen)
        return -1

    def search(self, pos: int) -> tuple[int, int] | None:
        text = self.text
        while True:
            i = text.find("<", pos)
            if i < 0:
                return None
            pos = i + 1
            head = text[i + 1:i + 2]
            if head in ("!", "?"):
                if text.startswith("<!--", i) and not self.no_comment_end:
                    if (j := text.find("-->", i + 4)) >= 0:
                        return i, j + 3
                    self.no_comment_end = True
                if text.startswith("<![CDATA[", i) and not self.no_cdata_end:
                    if (j := text.find("]]>", i + 9)) >= 0:
                        return i, j + 3
                    self.no_cdata_end = True
                j = text.find(">", i + 2)
                if j < 0:
                    return None
                return i, j + 1
            m = _OPEN.match(text, i)
            if m and (end := self._attrs(m.end())) >= 0:
                return i, end


def _segments(text: str) -> list[tuple[int, int]]:
    """The (start, end) of every run of text outside a tag and outside the skipped elements."""
    out: list[tuple[int, int]] = []
    depth = 0
    at = 0
    pos = 0
    tags = _Tags(text)
    while True:
        m = tags.search(pos)
        end = m[0] if m else len(text)
        if end > at and not depth and text[at:end].strip():
            out.append((at, end))
        if not m:
            return out
        tag = text[m[0]:m[1]]
        named = _NAME.match(tag)
        pos = at = m[1]
        if not named:
            continue
        name = named.group(1).lower()
        closing = tag.startswith("</")
        if name in _RAW and not closing and not tag.endswith("/>"):
            close = re.compile(rf"</{re.escape(name)}(?![A-Za-z0-9])", re.I).search(text, pos)
            pos = at = close.start() if close else len(text)
        elif name in _SKIP:
            if closing:
                depth = max(0, depth - 1)
            elif not tag.endswith("/>"):
                depth += 1


def collapse(raw: str) -> str:
    """A text node as it is translated and keyed: entities read, runs of white space one space, no white space at either end."""
    return " ".join(_html.unescape(raw).split())


def nodes(text: str) -> list[str]:
    """The text nodes of a page, each once, in the order they first appear."""
    return list(dict.fromkeys(c for a, b in _segments(text) if (c := collapse(text[a:b]))))


def localize(text: str, lookup: Callable[[str], str | None]) -> str:
    """The page with every text node `lookup` gives a replacement for replaced, its leading and trailing white space kept; the rest of the page byte for byte as it was."""
    parts: list[str] = []
    at = 0
    for a, b in _segments(text):
        raw = text[a:b]
        got = lookup(collapse(raw)) if collapse(raw) else None
        if not got or not got.strip():
            continue
        lead = raw[:len(raw) - len(raw.lstrip())]
        trail = raw[len(raw.rstrip()):]
        parts.append(text[at:a] + lead + _html.escape(got.strip(), quote=False) + trail)
        at = b
    return "".join(parts) + text[at:]
