"""page_nodes.py: the text nodes of a canvas page, which are all that is ever translated (service/translate.py, docs/item-translation.md). Standard library only.

A page is cut into tags and text by a scan that never changes a byte it does not replace: `nodes(html)` lists the words a reader sees, `localize(html, lookup)` gives the page back with each of those words
replaced by what `lookup` says (and left as written where it says nothing). Tags and every attribute in them, comments, doctype, and the whole content of script, style, textarea, pre, code, kbd, samp, svg,
math, noscript and template are never text nodes: they come back exactly as they were. So is the content of an element that marks itself as text to keep: `translate="no"`, or a
`data-deliverable-lang` attribute with any value (a draft post, an email or a message that is the deliverable, in the language it is written in). A text node is the run of text between two tags, its entities read (`&amp;`) and its runs of white space made one;
a translation goes back escaped (`<`, `>`, `&`), so a translation can never open a tag."""
from __future__ import annotations

import html as _html
import re
from typing import Callable

_NAME = re.compile(r"</?([A-Za-z][^\s/>]*)")
_LETTER = re.compile(r"[A-Za-z]")
_RUN = re.compile(r"[^\s/>]*")        # what a tag name can run on through
_STEP = re.compile(r"[^>\"']*")       # plain characters in a tag, up to its `>` or a quote
_RAW = frozenset(("script", "style", "textarea"))      # their content ends at the next closing tag of the same name, whatever it holds
_SKIP = frozenset(("pre", "code", "kbd", "samp", "svg", "math", "noscript", "template"))      # their content is skipped while one is open


_VOID = frozenset(("area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"))
_ATTR = re.compile(r"""([^\s"'<>/=]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'>]*)))?""")


def _keeps(tag: str) -> bool:
    """True when an opening tag marks its content as text that is kept as written: `translate="no"` (any case, quoted or not) or a `data-deliverable-lang` attribute that has a value."""
    for m in _ATTR.finditer(tag, len(_NAME.match(tag).group(0))):
        name = m.group(1).lower()
        value = next((g for g in m.groups()[1:] if g is not None), "").strip()
        if (name == "translate" and value.lower() == "no") or (name == "data-deliverable-lang" and value):
            return True
    return False


_HTML_TAG = re.compile(r"<html(?=[\s/>])[^>]*>", re.I)


def declared_lang(text: str) -> str:
    """The language the page's own document declares, `<html lang="en">` (lower case, as written), or "" when it has no `html` tag or the tag gives no lang."""
    m = _HTML_TAG.search(text)
    if not m:
        return ""
    for a in _ATTR.finditer(m.group(0), len("<html")):
        if a.group(1).lower() == "lang":
            return next((g for g in a.groups()[1:] if g is not None), "").strip().lower()
    return ""


def as_written(text: str) -> bool:
    """True for a page that is served as stored to every reader: its `html` tag declares a language other than English (the one the translator reads), or marks the whole page as kept (`translate="no"`).
    A page that declares English is translated like one that declares nothing: `lang="en"` is what a page's template usually carries, not a wish to stay English."""
    lang = declared_lang(text)
    if lang and lang.split("-")[0] != "en":
        return True
    m = _HTML_TAG.search(text)
    return bool(m) and _keeps(m.group(0))


class _Tags:
    """The tags of a page, found left to right in one pass. A tag that never closes (a `<` with no `>` outside quotes after it) is text. A tag is read to its `>` in steps, each ending at a `>` or a quote;
    where one step ends decides the rest, so a step that led to a failure is remembered and a later tag that reaches it fails at once. A tag name runs on through every character but white space, `/` and `>`;
    when the tag does not close that way, the name is cut back to just before one of the quotes it passed (the last first), and that is read again: the same tags a backtracking pattern finds. Every name
    that starts inside one run of such characters ends at the same place and meets the same quotes, so the run is read once. That keeps a page of thousands of unclosed tags linear."""

    def __init__(self, text: str):
        self.text = text
        self.failed: set[int] = set()     # step ends from which no tag closes
        self.run = (0, 0)                 # the run of name characters last read: its first name start, and where it ends
        self.step = (0, -1)               # the last run of plain characters read: where it starts and where it ends
        self.whole = -1                   # the end of a tag read through the whole run, or -1
        self.cut = -1                     # the end of a tag read from the last quote in the run that gives one, or -1
        self.cut_at = 0                   # that quote's place
        self.below = 0                    # the quotes at or above this place in the run have been tried
        self.no_comment_end = self.no_cdata_end = False      # a search for the end of a comment or CDATA section ran to the end of the page and found none

    def _read(self, i: int) -> int:
        """The end of the tag whose plain steps start at `i`, or -1 when it does not close."""
        text, seen = self.text, []
        while True:
            lo, hi = self.step
            if not lo <= i <= hi:
                hi = _STEP.match(text, i).end()
                self.step = (i, hi)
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

    def _tag(self, i: int) -> int:
        """The end of the tag that opens at `i`, or -1."""
        text = self.text
        ns = i + 2 if text.startswith("/", i + 1) else i + 1
        if not _LETTER.match(text, ns):
            return -1
        lo, hi = self.run
        if not lo <= ns < hi:
            hi = _RUN.match(text, ns + 1).end()
            self.run, self.whole, self.cut, self.cut_at, self.below = (ns, hi), -1, -1, 0, hi
            self.whole = self._read(hi)
        if self.whole >= 0:
            return self.whole
        while self.cut < 0 and self.below > ns + 1:
            q = max(text.rfind('"', ns + 1, self.below), text.rfind("'", ns + 1, self.below))
            if q < 0:
                self.below = 0
                break
            self.below = q
            self.cut = self._read(q)
            self.cut_at = q
        return self.cut if self.cut >= 0 and self.cut_at > ns else -1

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
            if (end := self._tag(i)) >= 0:
                return i, end


def _segments(text: str) -> list[tuple[int, int]]:
    """The (start, end) of every run of text outside a tag and outside the skipped elements."""
    out: list[tuple[int, int]] = []
    depth = 0
    kept: list[str] = []      # the name of the element that keeps its content, and how many of its own name are open inside it
    inside = 0
    at = 0
    pos = 0
    tags = _Tags(text)
    while True:
        m = tags.search(pos)
        end = m[0] if m else len(text)
        if end > at and not depth and not kept and text[at:end].strip():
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
        if kept:
            if name == kept[0] and not tag.endswith("/>"):
                inside += -1 if closing else 1
                if inside == 0:
                    kept.clear()
            if not (name in _RAW and not closing):
                continue
        elif not closing and name not in _VOID and not tag.endswith("/>") and _keeps(tag):
            kept[:] = [name]
            inside = 1
            if name not in _RAW:
                continue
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
