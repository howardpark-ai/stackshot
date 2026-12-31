"""page_nodes.py: the text nodes of a canvas page, which are all that is ever translated (service/translate.py, docs/item-translation.md). Standard library only.

A page is cut into tags and text by a scan that never changes a byte it does not replace: `nodes(html)` lists the words a reader sees, `localize(html, lookup)` gives the page back with each of those words
replaced by what `lookup` says (and left as written where it says nothing). Tags and every attribute in them, comments, doctype, and the whole content of script, style, textarea, pre, code, kbd, samp, svg,
math, noscript and template are never text nodes: they come back exactly as they were. So is the content of an element that marks itself as text to keep: `translate="no"`, or a
`data-deliverable-lang` attribute with any value (a draft post, an email or a message that is the deliverable, in the language it is written in). A text node is the run of text between two tags, its entities read (`&amp;`) and its runs of white space made one;
a translation goes back escaped (`<`, `>`, `&`), so a translation can never open a tag.

What is translated is a unit (`units`): a sentence that an inline tag (a link, a tooltip span, bold, code) cuts into several text nodes is one unit, with a token where each tag stands, so the translator can move the words and the tags
together. `localize` writes the page's own tag bytes back at the tokens; a unit with no translation of its own (or one that broke a token) takes the translation of each of its text nodes, as before there were units."""
from __future__ import annotations

import bisect
import html as _html
import itertools
import re
import unicodedata
from typing import Callable, Iterator, NamedTuple
from stackshot.core.text import one_line

_NAME = re.compile(r"</?([A-Za-z][^\s/>]*)")
_LETTER = re.compile(r"[A-Za-z]")
_LETTERS = re.compile(r"[^\W\d_]")      # a letter of any script
_RUN = re.compile(r"[^\s/>]*")        # what a tag name can run on through
_STEP = re.compile(r"[^>\"']*")       # plain characters in a tag, up to its `>` or a quote
_RAW = frozenset(("script", "style", "textarea"))      # their content ends at the next closing tag of the same name, whatever it holds
_SKIP = frozenset(("pre", "code", "kbd", "samp", "svg", "math", "noscript", "template"))      # their content is skipped while one is open


_VOID = frozenset(("area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"))
_INLINE = frozenset("a abbr acronym b bdi bdo big button cite data del dfn em font i ins label mark nobr q s small span strong sub sup time tt u var".split())      # a sentence runs on through these
_OPAQUE = frozenset(("code", "kbd", "samp", "svg", "math"))      # inline, and kept as written: one token stands for the whole element
_ATOM = frozenset(("img", "wbr"))      # inline and empty: a token too. `br` ends a sentence
_BOLD = frozenset(("b", "strong"))      # what a label that opens a block is written in (`_labelled`)
_TOKEN = re.compile(chr(0x27E6) + r"([+=-])(\d+)" + chr(0x27E7))      # +n opens the n-th tag of a unit, -n closes it, =n is something kept as written
MAX_UNIT = 4_000      # a longer run is not joined: its text nodes are translated one by one
MARKER_CHARS = 16      # the longest word of a marker before a bold label (`_marker`)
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


def as_written(text: str, to: str = "ko") -> bool:
    """True for a page that gets no `to` copy: its `html` tag declares a language the translator does not read on the way to `to` (into Korean it reads English, into English both), or marks the whole page as kept (`translate="no"`).
    A page that declares English is translated like one that declares nothing: `lang="en"` is what a page's template usually carries, not a wish to stay English."""
    lang = declared_lang(text)
    if lang and lang.split("-")[0] not in (("ko", "en") if to == "en" else ("en",)):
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


def _markup(text: str) -> Iterator[tuple[int, int, int]]:
    """The (start, end, resume) of every tag and comment of a page, where `resume` is where reading goes on: past the whole content of a script, style or textarea, which is never read for tags."""
    tags = _Tags(text)
    pos = 0
    while m := tags.search(pos):
        a, b = m
        pos = b
        named = _NAME.match(text, a, b)
        if named and (name := named.group(1).lower()) in _RAW and not text.startswith("</", a) and not text.startswith("/>", b - 2):
            close = re.compile(rf"</{re.escape(name)}(?![A-Za-z0-9])", re.I).search(text, b)
            pos = close.start() if close else len(text)
        yield a, b, pos


def _segments(text: str) -> list[tuple[int, int]]:
    """The (start, end) of every run of text outside a tag and outside the skipped elements."""
    out: list[tuple[int, int]] = []
    depth = 0
    kept: list[str] = []      # the name of the element that keeps its content, and how many of its own name are open inside it
    inside = 0
    at = 0
    for a, b, resume in _markup(text):
        if a > at and not depth and not kept and text[at:a].strip():
            out.append((at, a))
        tag = text[a:b]
        named = _NAME.match(tag)
        at = resume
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
        if name in _SKIP:
            if closing:
                depth = max(0, depth - 1)
            elif not tag.endswith("/>"):
                depth += 1
    if len(text) > at and not depth and not kept and text[at:].strip():
        out.append((at, len(text)))
    return out


def markup_count(text: str, most: int) -> int:
    """How many tags, comments and declarations the splitter finds in a page, counted no further than one past `most`."""
    return sum(1 for _ in itertools.islice(_markup(text), most + 1))


def nesting(text: str) -> int:
    """How deep the tags of one sentence stand inside each other, as `units` reads them: it goes down a page's runs level by level, so this and the count of markup bound what splitting it costs."""
    deepest = 0
    for run in _runs(text):
        depth = 0
        for kind, *_ in run:
            depth += {"open": 1, "close": -1}.get(kind, 0)
            deepest = max(deepest, depth)
    return deepest


def collapse(raw: str) -> str:
    """A text node as it is translated and keyed: entities read, runs of white space one space, no white space at either end."""
    return " ".join(_html.unescape(raw).split())


def nodes(text: str) -> list[str]:
    """The text nodes of a page, each once, in the order they first appear."""
    return list(dict.fromkeys(c for a, b in _segments(text) if (c := collapse(text[a:b]))))


class Unit(NamedTuple):
    """A stretch of a page that is translated as one string: `source` (the words, with a token for each tag among them), where it starts and ends in the page, what each token stands for, and the text nodes inside it."""
    source: str
    start: int
    end: int
    tags: dict[str, str]
    parts: tuple[str, ...]


def _token(sign: str, n: int) -> str:
    return f"{chr(0x27E6)}{sign}{n}{chr(0x27E7)}"


def _element_ends(text: str, markup: list[tuple[int, int, int]]) -> dict[int, int]:
    """{where an element's opening tag starts: the end of its closing tag}, for every element that closes, in one pass."""
    ends: dict[int, int] = {}
    opened: dict[str, list[int]] = {}      # per name, where each element still open starts
    for a, b, _ in markup:
        tag = text[a:b]
        named = _NAME.match(tag)
        if not named or tag.endswith("/>"):
            continue
        name = named.group(1).lower()
        if not tag.startswith("</"):
            opened.setdefault(name, []).append(a)
        elif opened.get(name):
            ends[opened[name].pop()] = b
    return ends


def _runs(text: str) -> list[list[tuple[str, int, int, str]]]:
    """The page as runs of (kind, start, end, tag name) that no block tag cuts: kind is text, space, atom, open or close, and every open in a run has its close in it."""
    segments = set(_segments(text))
    starts = sorted(a for a, _ in segments)
    runs: list[list[tuple[str, int, int, str]]] = [[]]
    markup = list(_markup(text))
    ends = _element_ends(text, markup)
    at = 0
    for a, b, resume in markup + [(len(text), len(text), len(text))]:
        if a < at:
            continue      # inside an element one token stands for
        if a > at:
            if (at, a) in segments:
                runs[-1].append(("text", at, a, ""))
            elif not text[at:a].strip():
                runs[-1].append(("space", at, a, ""))
            else:
                runs.append([])
        at = resume
        if a == len(text):
            break
        tag = text[a:b]
        named = _NAME.match(tag)
        if not named:
            runs[-1].append(("atom", a, b, ""))      # a comment
            continue
        name = named.group(1).lower()
        closing = tag.startswith("</")
        if name in _ATOM or (name in _INLINE and tag.endswith("/>")):
            runs[-1].append(("atom", a, b, name))
        elif not closing and (name in _OPAQUE or (name in _INLINE and _keeps(tag))):
            stop = b if tag.endswith("/>") else ends.get(a, -1)
            if stop < 0 or bisect.bisect_left(starts, b) != bisect.bisect_left(starts, stop):      # badly nested tags can leave words inside that are read on their own
                runs.append([])
            else:
                runs[-1].append(("atom", a, stop, name))
                at = stop
        elif name in _INLINE:
            runs[-1].append(("close" if closing else "open", a, b, name))
        else:
            runs.append([])
    return [part for run in runs for piece in _balanced(run) for part in _labelled(text, piece)]


def _balanced(run: list[tuple[str, int, int, str]]) -> list[list[tuple[str, int, int, str]]]:
    """`run` cut at every tag whose pair is not in it, and at the pairs around such a tag."""
    bad: set[int] = set()
    opened: list[tuple[int, int]] = []      # (place, how many bad tags there were when it opened)
    named: dict[str, int] = {}
    for i, (kind, _, _, name) in enumerate(run):
        if kind == "open":
            opened.append((i, len(bad)))
            named[name] = named.get(name, 0) + 1
        elif kind == "close":
            if not named.get(name):
                bad.add(i)
                continue
            while True:
                j, before = opened.pop()
                named[run[j][3]] -= 1
                if run[j][3] == name:
                    break
                bad.add(j)
            if len(bad) > before:
                bad.update((i, j))
    bad.update(j for j, _ in opened)
    out: list[list[tuple[str, int, int, str]]] = [[]]
    for i, item in enumerate(run):
        if i in bad:
            out.append([])
        else:
            out[-1].append(item)
    return out


def _labelled(text: str, run: list[tuple[str, int, int, str]]) -> list[list[tuple[str, int, int, str]]]:
    """`run` cut after a bold label that opens it, so the label and what follows are translated apart: joined, a translation can carry words over the label's end (`<b>Later, (4)</b> More ...`). The label is a `b` or
    `strong` that opens the run, or follows only markers (`_marker`: an option letter, a chip), and plain text follows it. The cut is made when that text starts with an enclosed number, or when the label ends in `.`,
    `:`, `!`, `?` or an enclosed number and the text starts with a capital letter, or a label of two words or more has that text right against its closing tag (`_abuts`) and it starts with a capital letter. A bold first word alone is no sign: `<b>Ask</b> Dana first.` stays one sentence. The markers are then pieces of their own. A lone
    capital letter is cut off too when the text after the label merely starts with a capital: alone it is never sent, so it stays as written."""
    def ahead(i: int) -> int:
        return next((j for j in range(i, len(run)) if run[j][0] not in ("space", "atom")), len(run))

    first = ahead(0)
    markers: list[str] = []
    cuts = [0]      # where each marker's piece ends
    while (word := _marker(text, run[first:first + 3])) is not None:
        markers.append(word)
        cuts.append(first + 3)
        first = ahead(first + 3)
    if first == len(run) or run[first][0] != "open" or run[first][3] not in _BOLD:
        return [run]
    depth, end = 0, first
    for end in range(first, len(run)):
        depth += {"open": 1, "close": -1}.get(run[end][0], 0)
        if not depth:
            break
    after = next((item for item in run[end + 1:] if item[0] not in ("space", "atom")), None)
    inner = [item for item in run[first + 1:end] if item[0] == "text"]
    head = collapse(text[after[1]:after[2]])[:1] if after and after[0] == "text" else ""
    last = collapse(text[inner[-1][1]:inner[-1][2]])[-1:] if inner else ""
    numbered = lambda c: bool(c) and unicodedata.category(c) == "No"
    if numbered(head) or (head.isupper() and (numbered(last) or last in tuple(".:!?") or _abuts(text, run, first, end))):
        cuts.append(end + 1)
    elif not (head.isupper() and any(len(m) == 1 and m.isupper() for m in markers)):
        return [run]
    return [run[a:b] for a, b in zip(cuts, cuts[1:] + [len(run)])]


def _abuts(text: str, run: list[tuple[str, int, int, str]], first: int, end: int) -> bool:
    """Is the label from `first` to `end` two words or more, with no white space on either side of where it closes before the text? An option card is written so (`<b>Both later</b>Neither`); a sentence has a space
    (`<b>Talk to</b> Dana`), and a split word has a one-word label (`<b>i</b>Phone`)."""
    words = "".join(_html.unescape(text[a:b]) for kind, a, b, _ in run[first + 1:end] if kind in ("text", "space"))
    if len(words.split()) < 2 or words[-1:].isspace():
        return False
    kind, a, b, _ = run[end + 1]
    return kind == "text" and not _html.unescape(text[a:b])[:1].isspace()


def _marker(text: str, items: list[tuple[str, int, int, str]]) -> str | None:
    """The word of a marker, when `items` are one: a `span` that holds one word of at most MARKER_CHARS characters (an option letter or number, a "Recommended" chip) and nothing else."""
    if [item[0] for item in items] != ["open", "text", "close"] or items[0][3] != "span":
        return None
    word = collapse(text[items[1][1]:items[1][2]])
    return word if len(word) <= MARKER_CHARS and " " not in word else None


def units(text: str) -> list[Unit]:
    """The units of a page, in the order they start. Text nodes are joined where words stand outside the inline tags between them (`Read the <a>guide</a> first`); tags that only sit side by side (a row of links or chips)
    give one unit each."""
    out: list[Unit] = []
    for run in _runs(text):
        pair: dict[int, int] = {}
        opened: list[int] = []
        # each item is read once, here: a page nested thousands deep asks for the same items again at every level
        read = [_html.unescape(text[a:b]) if kind in ("text", "space") else text[a:b] for kind, a, b, _ in run]      # text with its entities read, a tag as written
        node = [" ".join(s.split()) if kind == "text" else "" for (kind, *_), s in zip(run, read, strict=True)]
        least = [0]      # the fewest characters the items before each place take in a unit (a token has four or more)
        words = [0]      # how many of the items before each place are text
        for i, (kind, _a, _b, _) in enumerate(run):
            least.append(least[-1] + (len(read[i]) if kind in ("text", "space") else 4))
            words.append(words[-1] + bool(node[i]))
            if kind == "open":
                opened.append(i)
            elif kind == "close":
                j = opened.pop()
                pair[j], pair[i] = i, j
        todo = [(0, len(run))]
        while todo:
            lo, hi = todo.pop()
            while lo < hi:      # what has no words at either end stays out of the unit
                if run[lo][0] in ("space", "atom"):
                    lo += 1
                elif run[lo][0] == "open" and words[pair[lo]] == words[lo]:
                    lo = pair[lo] + 1
                elif run[hi - 1][0] in ("space", "atom"):
                    hi -= 1
                elif run[hi - 1][0] == "close" and words[pair[hi - 1]] == words[hi]:
                    hi = pair[hi - 1]
                else:
                    break
            children: list[int] = []
            alone: list[int] = []
            i = lo
            while i < hi:
                kind, a, b, _ = run[i]
                if kind == "open":
                    children.append(i)
                    i = pair[i]
                elif kind == "text":
                    alone.append(i)
                i += 1
            if not alone and not children:
                continue
            if any(_LETTERS.search(read[i]) for i in alone) and (unit := _unit(run, read, node, least, lo, hi)):
                out.append(unit)
                continue
            for i in alone:
                if unit := _unit(run, read, node, least, i, i + 1):
                    out.append(unit)
            todo.extend((i + 1, pair[i]) for i in children)
    return sorted(out, key=lambda u: u.start)


def _unit(run: list[tuple[str, int, int, str]], read: list[str], node: list[str], least: list[int], lo: int, hi: int) -> Unit | None:
    """The items lo to hi of a run as one unit, or None when they hold no words, are too long to join, or hold a literal token bracket. `read`, `node` and `least` are what `units` read of the run's items."""
    pieces: list[str] = []
    tags: dict[str, str] = {}
    parts: list[str] = []
    opened: list[int] = []
    n = size = 0
    if hi - lo > MAX_UNIT or (hi - lo > 1 and least[hi] - least[lo] > MAX_UNIT):      # too long, said before the items are walked
        return None
    for i in range(lo, hi):
        kind, raw = run[i][0], read[i]
        if kind in ("text", "space"):
            piece = raw
            if node[i]:
                parts.append(node[i])
        else:
            if kind == "close":
                piece = _token("-", opened.pop())
            else:
                n += 1
                piece = _token("+" if kind == "open" else "=", n)
                if kind == "open":
                    opened.append(n)
            tags[piece] = raw
        size += len(piece)
        if size > MAX_UNIT and hi - lo > 1:
            return None
        pieces.append(piece)
    source = one_line("".join(pieces))
    if not parts or (tags and any(chr(0x27E6) in p for p in parts)):
        return None
    return Unit(source, run[lo][1], run[hi - 1][2], tags, tuple(parts))


def _shape(s: str) -> tuple[dict[str, str], set[str]] | None:
    """({token: the pair it stands inside}, {the pairs that hold something}) of a string's tokens, or None when they do not nest."""
    inside: dict[str, str] = {}
    filled: set[str] = set()
    opened: list[tuple[str, int]] = []      # (number, where its text starts)
    for m in _TOKEN.finditer(s):
        sign, n = m.groups()
        parent = opened[-1][0] if opened else ""
        if sign == "-":
            if parent != n:
                return None
            _, start = opened.pop()
            if s[start:m.start()].strip():
                filled.add(n)
        elif sign + n in inside:
            return None
        else:
            inside[sign + n] = parent
            if sign == "+":
                opened.append((n, m.end()))
    return None if opened else (inside, filled)


def has_tags(s: str) -> bool:
    """Does `s` hold the tokens of a joined unit?"""
    return bool(_TOKEN.search(s))


def without_tags(s: str) -> str:
    """`s` with the tokens of a joined unit taken out."""
    return _TOKEN.sub("", s)


def faithful(source: str, out: str) -> bool:
    """Does the translation `out` of a unit hold each token of `source` once, nested as it was, with no pair left empty that held words?"""
    want = _shape(source)
    if want is None:
        return True      # the page's own words look like tokens: such a string is never joined, so there is nothing to put back
    got = _shape(out)
    return got is not None and got[0] == want[0] and want[1] <= got[1]


def _padded(raw: str, new: str) -> str:
    return raw[:len(raw) - len(raw.lstrip())] + new + raw[len(raw.rstrip()):]


def localize(text: str, lookup: Callable[[str], str | None]) -> str:
    """The page with every unit and text node `lookup` gives a replacement for replaced, leading and trailing white space kept; the rest of the page byte for byte as it was."""
    changes: list[tuple[int, int, str]] = []
    for unit in units(text):
        got = lookup(unit.source) if unit.tags else None
        if got and got.strip() and faithful(unit.source, got):
            bits = _TOKEN.split(got.strip())      # text, sign, number, text, ...
            built = _html.escape(bits[0], quote=False) + "".join(unit.tags[_token(sign, n)] + _html.escape(after, quote=False) for sign, n, after in zip(bits[1::3], bits[2::3], bits[3::3]))
            changes.append((unit.start, unit.end, _padded(text[unit.start:unit.end], built)))
    done = iter(sorted(changes))
    span = next(done, None)
    for a, b in _segments(text):
        while span and span[1] <= a:
            span = next(done, None)
        if span and span[0] < b:
            continue
        raw = text[a:b]
        got = lookup(collapse(raw)) if collapse(raw) else None
        if got and got.strip():
            changes.append((a, b, _padded(raw, _html.escape(got.strip(), quote=False))))
    parts: list[str] = []
    at = 0
    for a, b, new in sorted(changes):
        parts.append(text[at:a] + new)
        at = b
    return "".join(parts) + text[at:]
