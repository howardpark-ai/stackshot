"""canvas_page.py: what a canvas page is checked for when it is saved, and what it is given when it is served (docs/canvas.md). Pure functions over the page's text: no store, no config, no network.

Saved (service/canvas_write.py calls these):
    item_link(page, board)        the number N of the first clickable `<a href="<site root>/<board>/items/N">` (or the older `?item=<board>/N`) in the page's first part, None when there is none. The bare text `board#N` is no link, nor is a
                                  `data-href`, a `<link>`, or an anchor in the head, a title, a textarea, a noscript or a template, or one that is hidden. The first part is the first FIRST_PART
                                  characters once the head, comments, styles and scripts are taken out, so a link written into a script or a comment does not stand for one a reader can click.
    notices(page, board, decision)  what to tell the writer about a decision page (never a refusal): its visible text is longer than one screen, or its first line carries no question or no recommendation.
    mark_key(value)               the item a `data-for` names, the one reading of it (canvas_static.py collects the same items a VM-held key's page marks).
    option_marks(page)            the option letters the page marks (`data-option`, in blocks `data-for`), per item key (`key`: a number, or `s48` for a letter id); page_marks_note.py compares them with an item's options.
    visible_lines(page, board)    the page's visible text, one line per block, the item link's own text left out (it is a way to the item, not what the page says).

Served (web/routes/canvas.py calls this on the raw address; the stored bytes never change):
    served(page)                  the page with, when it needs them, a default link color (a page that sets none; readable on white and on black, and on a dark background the page sets itself) and the shared click tooltip (a page that uses `data-tip`
                                  and has no script of its own for it), each added once at the end of the head.

Every scan of a page's text takes time in proportion to it, whatever it holds: a VM-held key writes pages too, and a pattern that starts again at each character of a long run holds the whole server
(tests/canvas_scan_cost_scenario.py). A pattern here starts a match only where a run starts, or cannot pass the next place one could start.

A service module: stdlib only."""
from __future__ import annotations

import json
import re
from collections.abc import Iterator
from html.parser import HTMLParser

from stackshot.model.ids import item_head
from stackshot.service import decision_block as _decision
from stackshot.core import theme as _theme   # the page colors, read from core/theme.css
from stackshot.core.text import one_line

FIRST_PART = 2000          # characters of the page, comments, styles and scripts out, in which the item link must be
SCREEN_CHARS = 1200        # about one phone screen of text
LINK_COLOR = _theme.value("canvas-link")           # contrast 4.58 on white and 4.58 on black: readable on a light page and on black (the colors are in core/theme.css)
LINK_LIGHT = _theme.value("canvas-link-light")     # for a page that sets a dark background of its own (contrast 8.9 on a near-black of 121212, 7.9 on 1e1e1e)

_HIDDEN_START = re.compile(r"<!--|<(?:(script)|(style)|(head))\b", re.I)
_HIDDEN_END = {i: re.compile(rf"</{name}\s*>", re.I) for i, name in enumerate(("script", "style", "head"), 1)}


def _unhidden(page: str) -> str:
    """`page` with its comments, scripts, styles and head taken out, in one pass: a comment, script or style that is not closed runs to the end; a head that is not closed stays."""
    out: list[str] = []
    kept = at = 0
    no_head = False      # a head was looked for and has no end: none after it has one either, so none is looked for again
    while m := _HIDDEN_START.search(page, at):
        if m.lastindex is None:
            end = page.find("-->", m.end())
            stop = len(page) if end < 0 else end + 3
        elif m.lastindex == 3:
            gt = -1 if no_head else page.find(">", m.end())
            close = None if gt < 0 else _HIDDEN_END[3].search(page, gt + 1)
            if close is None:
                no_head, at = True, m.end()
                continue
            stop = close.end()
        else:
            close = _HIDDEN_END[m.lastindex].search(page, m.end())
            stop = close.end() if close else len(page)
        out.append(page[kept:m.start()])
        kept = at = stop
    out.append(page[kept:])
    return "".join(out)


_BLOCKS = frozenset(("address", "article", "aside", "blockquote", "body", "br", "caption", "dd", "details", "div", "dl", "dt", "fieldset", "figcaption", "figure", "footer", "form", "h1", "h2", "h3", "h4",
                     "h5", "h6", "header", "hr", "html", "li", "main", "nav", "ol", "p", "pre", "section", "summary", "table", "td", "th", "tr", "ul"))
_SKIP = frozenset(("head", "script", "style", "title", "noscript", "template"))


def key(letter: str, digits: str) -> "int | str":
    """The key a link or a `data-for` names an item by: the number N when it has no letter (board#N), else `<letter><N>` in lower case (an item of a board whose ids carry a letter, s48: the store id itself)."""
    return f"{letter.lower()}{int(digits)}" if letter else int(digits)


def _item_of(href: str, board: str) -> "int | str | None":
    """The item key (`key`) when `href` is a link to an item of `board` (the board's address, /items/<id> or the older /?item=<board name>/<id>, a trailing slash, query or fragment allowed), else None."""
    m = re.fullmatch(item_head(board.rstrip("/")) + r"([a-z]?)(\d+)/?(?:[?#].*)?", href.strip(), re.I | re.S)
    return key(m.group(1), m.group(2)) if m else None


_NOT_SHOWN = re.compile(r"display\s*:\s*none|visibility\s*:\s*hidden", re.I)
_INERT = frozenset(("title", "textarea", "noscript", "template", "select", "option"))
_HEAD_TAGS = frozenset(("html", "head", "title", "meta", "link", "base", "style", "script", "noscript", "template"))     # what may stand in a head: any other tag starts the body
_VOID = frozenset(("area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"))
MARK_DIGITS = 18          # more digits than this name no item


def mark_key(value: str) -> "int | str | None":
    """The item key (`key`) a `data-for` value names: the number it ends in, with the letter right before it when there is one. None when it ends in no number. Read from the end, once."""
    text = value.rstrip()
    start = end = len(text)
    while start and text[start - 1].isdecimal():
        start -= 1
    if not 0 < end - start <= MARK_DIGITS:
        return None
    letter = text[start - 1] if start and text[start - 1].isascii() and text[start - 1].isalpha() else ""
    return key(letter, text[start:end])


class _Anchors(HTMLParser):
    """The item numbers of the board's links a reader can click: an `a` element with an href, in the body, not hidden (nor inside a hidden element), not inside a title, textarea, noscript or template."""

    def __init__(self, board: str) -> None:
        super().__init__(convert_charrefs=True)
        self.board = board
        self.found: list[int | str] = []
        self.inert = 0
        self.head = False
        self._shut: list[list] = []          # the hidden elements still open, innermost last, as [tag, depth of that tag inside it]

    def handle_starttag(self, tag, attrs):
        d = {k: (v or "") for k, v in attrs}
        if tag == "head":
            self.head = True
        elif tag == "body" or (self.head and not self.inert and tag not in _HEAD_TAGS):      # a head never closed ends at the first tag that cannot be in it
            self.head = False
        if tag in _INERT:
            self.inert += 1
        if self._shut and self._shut[-1][0] == tag:
            self._shut[-1][1] += 1
        elif tag not in _VOID and ("hidden" in d or _NOT_SHOWN.search(d.get("style", ""))):
            self._shut.append([tag, 1])
        if tag == "a":
            n = _item_of(d["href"], self.board) if "href" in d else None
            if n is not None and not self.head and not self.inert and not self._shut:
                self.found.append(n)

    def handle_endtag(self, tag):
        if tag == "head":
            self.head = False
        if tag in _INERT and self.inert:
            self.inert -= 1
        if self._shut and self._shut[-1][0] == tag:
            self._shut[-1][1] -= 1
            if not self._shut[-1][1]:
                self._shut.pop()


def item_links(page: str, board: str) -> list[int | str]:
    """The item keys (`key`) of every distinct clickable link to an item of `board` in the page's first part, in the order they stand; empty when there is none."""
    if not board.strip():
        return []
    p = _Anchors(board)
    p.feed(_unhidden(page)[:FIRST_PART])
    p.close()
    return list(dict.fromkeys(p.found))


def item_link(page: str, board: str) -> int | str | None:
    """The item key (`key`) of the first clickable link to an item of `board` in the page's first part, None when there is none."""
    found = item_links(page, board)
    return found[0] if found else None


# ---- a link color the page sets
_RULE = re.compile(r"(?<![^{}])([^{}]++)\{([^{}]*+)\}")      # a selector starts where a run without braces starts
_A = re.compile(r"(?:^|[\s>+~(,])a(?![\w-])|:link\b|:visited\b", re.I)
_COLOR = re.compile(r"(?:^|[;\s])color\s*:", re.I)


def _css(page: str) -> str:
    """The text of the page's style elements."""
    page = re.sub(r"<!--.*?(?:-->|\Z)", "", page, flags=re.S)
    return "\n".join(m.group(1) for m in re.finditer(r"<style\b[^>]*>(.*?)(?:</style\s*>|\Z)", page, re.S | re.I))


_STATE = re.compile(r":(?:hover|focus|focus-visible|focus-within|active|target)\b", re.I)


def _plain_css(page: str) -> str:
    """The page's css with each closed comment taken out; a `/*` that is never closed stays."""
    css = _css(page)
    out: list[str] = []
    at = 0
    while (a := css.find("/*", at)) >= 0 and (b := css.find("*/", a + 2)) >= 0:
        out.append(css[at:a])
        at = b + 2
    out.append(css[at:])
    return "".join(out)


def sets_link_color(page: str) -> bool:
    """True when a style rule of the page names a link (a, a:link, a:visited, :link, :visited, as a whole selector or as part of one) and gives it a color. A rule for a link in one state only
    (a:hover, a:focus, a:active) is not the page choosing its link color."""
    for sel, body in _RULE.findall(_plain_css(page)):
        if _COLOR.search(body) and any(_A.search(one) and not _STATE.search(one) for one in sel.split(",")):
            return True
    return False


# ---- the background the page sets, and the link color that reads on it
_PRELUDE = re.compile(r"(?<![^{};])([^{};]*+)\{")      # the words before a brace, from where they start
_INSIDE = re.compile(r"((?:[^{}]*+\{[^{}]*+\})*+)[^{}]*+\}")      # the rest of a block, its rules first
_AT_NAME = re.compile(r"@[\w-]")
_AT_MEDIA = re.compile(r"@media", re.I)
_DARK_QUERY = re.compile(r"prefers-color-scheme\s*:\s*dark", re.I)
_PAGE_SEL = re.compile(r"^\s*(?:html|body|:root|html\s+body|html\s*>\s*body)\s*$", re.I)
_BG = re.compile(r"(?:^|[;\s])background(?:-color)?\s*:\s*([^;]*)", re.I)
_NAMED = {"black": (0, 0, 0), "white": (255, 255, 255), "navy": (0, 0, 128), "darkblue": (0, 0, 139), "midnightblue": (25, 25, 112), "darkslategray": (47, 79, 79), "darkslategrey": (47, 79, 79),
          "dimgray": (105, 105, 105), "dimgrey": (105, 105, 105), "gray": (128, 128, 128), "grey": (128, 128, 128), "silver": (192, 192, 192), "whitesmoke": (245, 245, 245)}
_COLOR_TOKEN = re.compile(r"#[0-9a-f]{8}\b|#[0-9a-f]{6}\b|#[0-9a-f]{3,4}\b|(?:rgba?|hsla?)\([^)]*\)|\b[a-z]+\b", re.I)


def _at_blocks(css: str, dark: bool = False) -> Iterator[tuple[int, int, str]]:
    """(start, end, the rules inside) of each at-rule that has a block, or with `dark` of each media query for a dark scheme. The words before a brace are read once, however many `@` they hold: the first
    one starts the at-rule, and where its block does not close, no later one's does."""
    at = 0
    while m := _PRELUDE.search(css, at):
        at = m.end()
        name = (_AT_MEDIA if dark else _AT_NAME).search(m.group(1))
        if name is None or (dark and _DARK_QUERY.search(m.group(1), name.end()) is None):
            continue
        if block := _INSIDE.match(css, at):
            at = block.end()
            yield m.start() + name.start(), at, block.group(1)


def _without_at_blocks(css: str) -> str:
    out: list[str] = []
    kept = 0
    for start, end, _ in _at_blocks(css):
        out.append(css[kept:start])
        kept = end
    return "".join(out) + css[kept:]


def _color_tokens(value: str) -> list[str]:
    """The colors and words of a css value. Past its last closing bracket no color function ends, so none is looked for there: each would read on to the end to find that out."""
    cut = value.rfind(")") + 1
    return _COLOR_TOKEN.findall(value[:cut] + value[cut:].replace("(", " "))


def _rgb(token: str) -> tuple[int, int, int] | None:
    t = token.strip().lower()
    if t.startswith("#"):
        h = t[1:]
        if len(h) in (3, 4):
            h = "".join(c * 2 for c in h[:3])
        return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)) if len(h) >= 6 else None
    m = re.fullmatch(r"(rgba?|hsla?)\(([^)]*)\)", t)
    if m:
        nums = re.findall(r"-?\d+(?:\.\d+)?%?", m.group(2))[:3]
        if len(nums) < 3:
            return None
        v = [float(n.rstrip("%")) for n in nums]
        if m.group(1).startswith("rgb"):
            return tuple(int(max(0, min(255, x * 2.55 if n.endswith("%") else x))) for x, n in zip(v, nums))      # type: ignore[return-value]
        import colorsys
        r, g, b = colorsys.hls_to_rgb((v[0] % 360) / 360, max(0, min(100, v[2])) / 100, max(0, min(100, v[1])) / 100)
        return int(r * 255), int(g * 255), int(b * 255)
    return _NAMED.get(t)


def _luminance(rgb: tuple[int, int, int]) -> float:
    def lin(c: int) -> float:
        c = c / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = rgb
    return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)


def contrast(a: tuple[int, int, int], b: tuple[int, int, int]) -> float:
    hi, lo = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def _background(css: str) -> tuple[int, int, int] | None:
    """The last background color the css gives the page (html, body, :root); None when it gives none or one that is not a plain color."""
    got = None
    for sel, body in _RULE.findall(css):
        if not any(_PAGE_SEL.match(one) for one in sel.split(",")):
            continue
        for m in _BG.finditer(body):
            val = m.group(1)
            if re.search(r"url\(|gradient\(|\bvar\(|\binherit\b|\binitial\b|\bunset\b|\btransparent\b", val, re.I):
                got = None
                continue
            for tok in _color_tokens(val):
                rgb = _rgb(tok)
                if rgb is not None:
                    got = rgb
                    break
    return got


def _best(bg: tuple[int, int, int] | None) -> str:
    """The default link color that reads best on `bg` (white when the page sets none)."""
    on = bg or (255, 255, 255)
    return max((LINK_COLOR, LINK_LIGHT), key=lambda c: contrast(_rgb(c), on))      # type: ignore[arg-type]


def link_style(page: str, body_style: str = "", adaptive: bool = False) -> str:
    """The style element that gives a page its default link color: one color for the page's own background, and for a dark scheme the page sets in a media query, the one for that. `adaptive`: the page
    sets no background and is drawn in the board's scheme, so on a dark one (the browser's own dark surface, near-black, where the default reads at 4.1) it gets the light color too."""
    css = _plain_css(page) + (f"\nbody{{{body_style}}}" if body_style else "")
    dark = [rules for _, _, rules in _at_blocks(css, dark=True)]
    base = _background(_without_at_blocks(css))
    out = f":where(a:link,a:visited){{color:{_best(base)}}}"
    if dark:
        bg = _background(dark[-1]) or base
        out += f"@media (prefers-color-scheme:dark){{:where(a:link,a:visited){{color:{_best(bg)}}}}}"
    elif adaptive and base is None:
        out += f"@media (prefers-color-scheme:dark){{:where(a:link,a:visited){{color:{LINK_LIGHT}}}}}"
    return f"<style data-canvas-link>{out}</style>"


# ---- the visible text
class _Text(HTMLParser):
    def __init__(self, board: str) -> None:
        super().__init__(convert_charrefs=True)
        self.lines: list[str] = []
        self.buf: list[str] = []
        self.skip = 0
        self.mute = 0                       # inside the item link
        self.board = board if board.strip() else ""

    def flush(self) -> None:
        line = one_line("".join(self.buf))
        if line:
            self.lines.append(line)
        self.buf = []

    def handle_starttag(self, tag, attrs):
        if tag in _SKIP:
            self.skip += 1
        if tag in _BLOCKS:
            self.flush()
        if tag == "a" and self.board and _item_of(dict(attrs).get("href") or "", self.board) is not None:
            self.mute += 1

    def handle_endtag(self, tag):
        if tag in _SKIP and self.skip:
            self.skip -= 1
        if tag in _BLOCKS:
            self.flush()
        if tag == "a" and self.mute:
            self.mute -= 1

    def handle_data(self, data):
        if not self.skip and not self.mute:
            self.buf.append(data)


def visible_lines(page: str, board: str) -> list[str]:
    """The page's visible text, one entry per block."""
    p = _Text(board)
    p.feed(page)
    p.close()
    p.flush()
    return p.lines


class _OptionMarks(HTMLParser):
    """The option letters a page marks, per item: an element with `data-option="<letter>"` shows that option; the nearest element around it with `data-for="<item id>"` (the id the board prints: a number, or a letter and a number such as s48 on a board whose ids carry a letter; or the
    item's id written as `<board name>#N`) says which item the block belongs to. A mark with no such element around it is the page's own (key None). A mark inside a decision block
    (`data-decision`, service/decision_block.py) is that block's option label, not a letter, and is left out."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.blocks: dict[int | str | None, list[str]] = {}
        self._open: list[tuple[str, int | str | None, bool]] = []
        self._names: dict[str, int] = {}      # how many of each name are open, so an end tag that closes none is not looked for

    def _mark(self, tag, attrs, push):
        d = {k: (v or "") for k, v in attrs}
        scope = self._open[-1][1] if self._open else None
        in_decision = (self._open[-1][2] if self._open else False) or "data-decision" in d
        if (named := mark_key(d.get("data-for", ""))) is not None:
            scope = named
        if "data-option" in d and d["data-option"].strip() and not in_decision:
            self.blocks.setdefault(scope, []).append(d["data-option"].strip().upper())
        if push:
            self._open.append((tag, scope, in_decision))
            self._names[tag] = self._names.get(tag, 0) + 1

    def handle_starttag(self, tag, attrs):
        self._mark(tag, attrs, tag not in _VOID)

    def handle_startendtag(self, tag, attrs):
        self._mark(tag, attrs, False)

    def handle_endtag(self, tag):
        if not self._names.get(tag):
            return
        while self._open:
            name = self._open.pop()[0]
            self._names[name] -= 1
            if name == tag:
                return


def option_marks(page: str) -> dict[int | str | None, list[str]]:
    """The option letters the page marks (see _OptionMarks), in the order they stand, per item key; key None holds the marks that name no item. Empty for a page that marks none."""
    p = _OptionMarks()
    p.feed(_unhidden(page))
    p.close()
    return p.blocks


def notices(page: str, board: str, decision: bool) -> list[str]:
    """What to tell the writer of a decision page, one sentence each; none for another page and none for a page that fits."""
    if not decision:
        return []
    lines = visible_lines(page, board)
    out = []
    size = sum(len(x) for x in lines)
    if size > SCREEN_CHARS:
        out.append(f"the page is longer than one screen ({size} characters of visible text; a phone shows about {SCREEN_CHARS}): a decision page holds what the choice needs and leaves the rest to a link")
    first = lines[0] if lines else ""
    asks = "?" in first or "？" in first
    recommends = re.search(r"recommend", first, re.I) is not None
    if not asks and not recommends:
        out.append("the first line has no question and no recommendation: open the page with the question the reader decides and what you recommend")
    elif not asks:
        out.append("the first line has no question: open the page with the question the reader decides")
    elif not recommends:
        out.append("the first line has no recommendation: say in it what you recommend")
    return out


# ---- the board's theme in a page
THEMES = ("dark", "light")
_STYLE_EL = re.compile(r"(<style\b[^>]*>)(.*?)(</style\s*>|\Z)", re.S | re.I)
_SCHEME_FEATURE = re.compile(r"\(\s*prefers-color-scheme\s*:\s*(dark|light)\s*\)", re.I)
_OWN_COLORS = re.compile(r"(?:^|[;{\s])(?:background(?:-color)?|color)\s*:", re.I)
_OWN_COLOR_ATTR = re.compile(r"\s(?:bgcolor|text)\s*=|<font\b[^>]*\scolor\s*=", re.I)
_STYLE_ATTR = re.compile(r"""\sstyle\s*=\s*(?:"([^"]*)"|'([^']*)')""", re.I)
_SCHEME_PROP = re.compile(r"(?:^|[;{\s])color-scheme\s*:", re.I)
_SCHEME_META = re.compile(r"<meta\b[^>]*\bname\s*=\s*[\"']?color-scheme\b", re.I)


def _no_comments(page: str) -> str:
    return re.sub(r"<!--.*?(?:-->|\Z)", "", page, flags=re.S)


def has_dark_styles(page: str) -> bool:
    """True when the page has a way of its own to be dark: a `prefers-color-scheme: dark` query, a `color-scheme` (a property or the meta tag), or a dark background it sets on the page."""
    css = _plain_css(page)
    if re.search(r"prefers-color-scheme\s*:\s*dark", css, re.I) or _SCHEME_PROP.search(css) or _SCHEME_META.search(_no_comments(page)):
        return True
    facts = _Facts()
    facts.feed(page)
    facts.close()
    bg = _background(css + f"\nbody{{{facts.body_style}}}")
    return bg is not None and _luminance(bg) < 0.18


def sets_own_colors(page: str) -> bool:
    """True when the page gives something a color of its own (a background or a text color in a style rule or attribute, bgcolor, a font color): a page that does not is drawn in the browser's colors, which follow the theme."""
    body = _no_comments(page)
    return (_OWN_COLORS.search(_plain_css(page)) is not None or _OWN_COLOR_ATTR.search(body) is not None
            or any(_OWN_COLORS.search(a or b or "") for a, b in _STYLE_ATTR.findall(body)))


def dark_notices(page: str) -> list[str]:
    """What to tell the writer of a page that sets colors of its own and has no dark-mode styles: the board's dark theme would show it as a light page."""
    if sets_own_colors(page) and not has_dark_styles(page):
        return ["the page sets its own colors and has no dark-mode styles, so in the board's dark theme it is a light page: add `@media (prefers-color-scheme: dark){...}` rules for its background and text "
                "(the board passes its theme to the page, so that block follows the board's theme, not only the device's)"]
    return []


def _light_only(page: str) -> bool:
    """True when the page sets colors of its own and has no dark-mode ones: it assumes a light surface (dark text, light boxes), so the board draws it on one in either theme."""
    return sets_own_colors(page) and not has_dark_styles(page)


def _theme_style(theme: str, light_only: bool = False) -> str:
    """The base stylesheet every page is served with: the page's color scheme is the board's theme (both when none is given), so a page with no colors of its own is drawn dark in a dark board. A page that is
    `light_only` is drawn light in either theme, on a white surface it paints itself (the frame may be transparent). `:where` gives it no weight: any rule of the page's own wins."""
    if light_only:
        return f"<style data-canvas-theme>:where(html){{color-scheme:light;background-color:{_theme.value('canvas-paper')}}}</style>"
    return f"<style data-canvas-theme>:where(html){{color-scheme:{theme if theme in THEMES else 'light dark'}}}</style>"


def _follow(page: str, theme: str) -> str:
    """The page's `(prefers-color-scheme: dark|light)` queries in its style elements, answered by the board's theme instead of the device's (a query for the theme given matches, the other does not)."""
    def one(m: re.Match[str]) -> str:
        return "(min-width:0px)" if m.group(1).lower() == theme else "(min-width:99999px)"
    return _STYLE_EL.sub(lambda m: m.group(1) + _SCHEME_FEATURE.sub(one, m.group(2)) + m.group(3), page)


# ---- what a page is served with
_STYLE_TIP = ("<style data-canvas-tip>:where([data-tip]){cursor:pointer;text-decoration:underline dotted;text-underline-offset:2px}"
              "[data-canvas-tip-bubble]{position:absolute;z-index:2147483647;box-sizing:border-box;max-width:min(22em,calc(100vw - 16px));padding:8px 10px;border-radius:6px;"
              "background:" + _theme.value("canvas-tip-bg") + ";color:" + _theme.value("canvas-tip-fg") + ";font:14px/1.4 system-ui,sans-serif;text-align:left;white-space:pre-wrap;"
              "box-shadow:0 2px 10px " + _theme.value("canvas-tip-shadow") + "}</style>")
_SCRIPT_TIP = """<script data-canvas-tip>
(function(){
var tip=null,src=null;
function close(){if(tip){tip.remove();tip=null}if(src){src.removeAttribute('aria-expanded');src=null}}
function open(el){
close();src=el;el.setAttribute('aria-expanded','true');
tip=document.createElement('div');tip.setAttribute('role','tooltip');tip.setAttribute('data-canvas-tip-bubble','');
tip.textContent=el.getAttribute('data-tip');
(document.body||document.documentElement).appendChild(tip);
var r=el.getBoundingClientRect(),w=tip.offsetWidth,sx=window.pageXOffset,sy=window.pageYOffset,vw=document.documentElement.clientWidth;
tip.style.left=Math.max(sx+8,Math.min(r.left+sx,sx+vw-w-8))+'px';
tip.style.top=(r.bottom+sy+6)+'px';
}
function toggle(el){if(el===src){close()}else{open(el)}}
document.addEventListener('click',function(e){
var t=e.target,el=t&&t.closest?t.closest('[data-tip]'):null;
if(el){toggle(el)}else if(!(tip&&t&&tip.contains(t))){close()}
});
document.addEventListener('keydown',function(e){
if(e.key==='Escape'){close();return}
var t=e.target;
if((e.key==='Enter'||e.key===' ')&&t&&t.matches&&t.matches('[data-tip]')){e.preventDefault();toggle(t)}
});
document.addEventListener('DOMContentLoaded',function(){
var all=document.querySelectorAll('[data-tip]');
for(var i=0;i<all.length;i++){if(!all[i].hasAttribute('tabindex')){all[i].setAttribute('tabindex','0')}}
});
})();
</script>"""


class _Facts(HTMLParser):
    """What the page has that decides what it is served with, and where in it the additions go."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self.anchor = False
        self.tip = False
        self.own_tip_script = False
        self.theme_sheet = False    # the page already carries the base stylesheet
        self.scheme_meta = False    # it has a color-scheme meta tag of its own
        self._body_styles: list[str] = []
        self.head_end: tuple[int, int] | None = None        # where the head's closing tag begins
        self.after: dict[str, tuple[int, int]] = {}         # where the first head, html and doctype end
        self._script = False
        self.scripted = False       # the page has a script (it may make links)
        self.links_script = False   # it already carries the link script

    @property
    def body_style(self) -> str:
        """The `style` of the page's html and body tags, joined once however many there are."""
        return "".join(self._body_styles)

    def _at(self) -> tuple[int, int]:
        return self.getpos()

    def handle_decl(self, decl):
        if decl.lower().startswith("doctype") and "doctype" not in self.after:
            line, col = self._at()
            self.after["doctype"] = (line, col + len(decl) + 3)

    def handle_starttag(self, tag, attrs):
        names = {k for k, _ in attrs}
        if tag == "a" and "href" in names:
            self.anchor = True
        if "data-tip" in names:
            self.tip = True
        if tag == "style" and "data-canvas-theme" in names:
            self.theme_sheet = True
        if tag == "meta" and (dict(attrs).get("name") or "").lower() == "color-scheme":
            self.scheme_meta = True
        if tag in ("html", "body"):
            self._body_styles.append(";" + (dict(attrs).get("style") or ""))
        if tag in ("head", "html") and tag not in self.after:
            line, col = self._at()
            self.after[tag] = (line, col + len(self.get_starttag_text() or ""))
        if tag == "script":
            self._script = True
            self.scripted = self.scripted or not any(n.startswith("data-canvas-") for n in names)      # a script this module added is not the page's own
            if "data-canvas-links" in names:
                self.links_script = True

    def handle_endtag(self, tag):
        if tag == "head" and self.head_end is None:
            self.head_end = self._at()
        if tag == "script":
            self._script = False

    def handle_data(self, data):
        if self._script and "data-tip" in data:
            self.own_tip_script = True


def _offset(page: str, pos: tuple[int, int]) -> int:
    """The index in `page` of a (line, column) the parser reported."""
    line, col = pos
    at = 0
    for _ in range(line - 1):
        at = page.index("\n", at) + 1
    return at + col


def _put(page: str, extra: str, facts: _Facts) -> str:
    """`extra` at the end of the page's head (the closing tag the parser saw: not one in a comment or a script), else after the head's opening tag, the html tag, the doctype, else first."""
    if facts.head_end is not None:
        at = _offset(page, facts.head_end)
        return page[:at] + extra + page[at:]
    for key in ("head", "html", "doctype"):
        if key in facts.after:
            at = _offset(page, facts.after[key])
            return page[:at] + extra + page[at:]
    return extra + page


# What a page drawn inside the board (the home panel and the brief) is also given: it tells its frame's owner how tall it is, so the frame can be as tall as the page and the board's own panel is the one
# thing that scrolls. It sends a number and nothing else, to the window that holds the frame; the page can already run script and lay itself out, so this lets it ask for nothing it could not do, and the
# board clamps the number. At most 60 reports in any 2 s, so a page whose height follows the frame's (a vh unit) cannot keep the two moving forever.
_SCRIPT_FIT = """<script data-canvas-fit>
(function(){
var d=document.documentElement,last=-1,t0=0,n=0;
function send(){
var b=document.body,h=Math.ceil(Math.max(d.getBoundingClientRect().height,b?b.scrollHeight:0)),now=Date.now();
if(h===last)return;
if(now-t0>2000){t0=now;n=0}
if(++n>60)return;
last=h;parent.postMessage({canvasHeight:h},'*');
}
if(window.ResizeObserver)new ResizeObserver(send).observe(d);
window.addEventListener('load',send);
document.addEventListener('DOMContentLoaded',send);
send();
})();
</script>"""


_SCRIPT_LINKS = """<script data-canvas-links>
(function(){
if(parent===window)return;
var P=@ITEMS@,C=@CANVASES@,O=new URL(location.href).origin;
document.addEventListener('click',function(e){
var t=e.target,a=t&&t.closest?t.closest('a[href],area[href]'):null;
if(!a)return;
var u;try{u=new URL(String(a.href||''))}catch(x){return}
if(u.origin!==O)return;
var n=u.pathname,ok=n.indexOf(P)===0&&/^[A-Za-z0-9][A-Za-z0-9_-]*\\/?$/.test(n.slice(P.length))||C&&n.indexOf(C)===0&&/^[1-9][0-9]{0,9}(\\/versions\\/[0-9]{8}T[0-9]{6}\\.[0-9]{6}Z)?\\/?$/.test(n.slice(C.length))||C&&n===C.replace(/canvas\\/$/,'drive');
if(!ok)return;
e.preventDefault();parent.postMessage({canvasLink:u.href},'*');
},true);
})();
</script>"""
# A click on a link to an item of this board (the board's item address `items`, then a plain id) or to a canvas of it (`canvases`, the board's canvas address, then a number and perhaps `/versions/<id>`) or to the board's Drive opener (`drive` beside `canvases`, web/routes/drive.py, with its query and fragment) is never loaded in the frame (the frame has no session of the board's, so the board would answer "signed out"):
# the page sends the address, as the browser resolved it, to the window that holds the frame, which opens the item in the board (web/canvas_bar.py LINK_FN). Every other link, a page opened on its own (no frame)
# and an address inside the page keep the browser's own behavior: nothing new is opened or sent.
_ITEMS = re.compile(r"/(?:[A-Za-z0-9_.-]+/)*")


def served(page: str, theme: str = "", fit: bool = False, items: str = "", decision: dict | None = None, canvases: str = "", static: bool = False) -> str:
    """The page as the raw address serves it: itself, with the base theme stylesheet, a default link color and the shared tooltip added where the page needs them. `theme` is the board's (dark or light;
    anything else: the device's), which the page's `prefers-color-scheme` queries then follow. With no theme given, a page that names its own color-scheme in a meta tag keeps it. `fit` (a page drawn inside the board's panel) adds the script that reports the page's height to the window that frames it. `items` (the board's item address, ending in a slash) adds the script that sends a click on a link to an item to that window.
    `decision` (service/decision_block.py injection's config, given only where the page has a live decision block) adds the styles and the script that make the block's options selectable.
    `static` (a page a VM-held key wrote) adds no script at all, whatever else is asked for: the styles alone."""
    facts = _Facts()
    facts.feed(page)
    facts.close()
    extra = ""
    if not facts.theme_sheet and (theme in THEMES or not facts.scheme_meta):
        extra += _theme_style(theme, _light_only(page))
    if facts.anchor and not sets_link_color(page):
        extra += link_style(page, facts.body_style, not _light_only(page))
    if static:
        fit, items, decision = False, "", None
    if facts.tip and not facts.own_tip_script and not static:
        extra += _STYLE_TIP + _SCRIPT_TIP
    if items and _ITEMS.fullmatch(items) and (facts.anchor or facts.scripted) and not facts.links_script:
        extra += _SCRIPT_LINKS.replace("@ITEMS@", json.dumps(items)).replace("@CANVASES@", json.dumps(canvases if _ITEMS.fullmatch(canvases) else ""))
    if decision:
        extra += _decision.injection(decision)
    if fit:
        extra += _SCRIPT_FIT
    out = _put(page, extra, facts) if extra else page
    return _follow(out, theme) if theme in THEMES else out
