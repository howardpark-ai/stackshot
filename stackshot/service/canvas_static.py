"""canvas_static.py: the rules of a canvas page a VM-held key writes (docs/canvas.md): it runs no script and reaches no outside address. Pure functions over the page's text: no store, no config, no network.

    scan(page, board)   (the first fault in words, "" for a page that fits; the item keys (canvas_page.key) the page links or marks)
    with_meta(page)     the page with a content security policy of its own, for a reader that gets the page's text without the board's headers
    CSP                 the policy such a page is served with (web/canvas_guard.py)

It is an allowlist, never a list of bad words, and it reads only a strict form of HTML: every `<` opens a comment, the doctype at the very start, or a tag written whole (quoted or plain attribute values), and no
comment, attribute value, style or title holds another. In that form this reading and a browser's agree on where each tag begins and ends, so nothing can hide from it in text a browser would read as markup. Anything else is refused.
The response headers block the same things again, so this is one of two walls, and the only one for a link a reader taps (no header stops that).
The scan reads a page in one pass and runs before any other parser sees it (service/vm_canvas.py): whatever a page holds, it costs time in proportion to its length (tests/canvas_scan_cost_scenario.py).
Splitting a page for translation costs its markup times its nesting (service/page_nodes.py), and the server waits on it, so a page holds at most MAX_MARKUP tags and comments and nests at most MAX_DEPTH deep, both read by the splitter itself."""
from __future__ import annotations

import html
import re

from stackshot.model.ids import item_head
from stackshot.service import canvas as _c
from stackshot.service import canvas_page as _page
from stackshot.service import page_nodes as _nodes

_POLICY = "default-src 'none'; style-src 'unsafe-inline'; img-src data:; font-src data:; media-src data:; connect-src 'none'; frame-src 'none'; worker-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'"
CSP = f"sandbox; {_POLICY}; frame-ancestors 'self'"      # no allow-scripts and no script-src: default-src 'none' is what a script falls to
META = f'<meta http-equiv="Content-Security-Policy" content="{_POLICY}">'

MAX_MARKUP = 20_000      # tags, comments and the doctype of one page
MAX_DEPTH = 64           # inline tags of one sentence, one inside the other
_LONG_REF = re.compile(r"&#[0-9]{32}")      # html.unescape refuses a numeric character reference of thousands of digits, in a page's text as in an attribute

_WS = r"[ \t\n\r\f]"      # the white space of HTML; Python's \s holds more, which a browser reads as part of a name or a value
_PREFIX = re.compile(rf"\ufeff?(?:{_WS}|<!--(?!-?>)(?:(?!--!>|-->).)*+-->)*+(?:<!doctype{_WS}+html{_WS}*>)?", re.I | re.A | re.S)
_START = re.compile(r"<([A-Za-z][A-Za-z0-9-]*)", re.A)
_ATTR = re.compile(rf"{_WS}+([A-Za-z_:][A-Za-z0-9_.:-]*)(?:{_WS}*={_WS}*(?:\"([^\"]*)\"|'([^']*)'|([^ \t\n\r\f\"'=<>`]+)))?", re.A)
_CLOSE = re.compile(rf"{_WS}*/?>", re.A)
_END = re.compile(rf"</([A-Za-z][A-Za-z0-9-]*){_WS}*>", re.A)

_TAGS = frozenset("""html head body title meta style main section article aside header footer nav div span p h1 h2 h3 h4 h5 h6 ul ol li dl dt dd table thead tbody tfoot tr th td caption colgroup col
    a b i em strong u s small sub sup mark code pre kbd samp var br hr wbr blockquote q cite abbr dfn time del ins figure figcaption img details summary address ruby rt rp bdi bdo data meter progress""".split())
_GLOBAL = frozenset("class id style title lang dir role hidden tabindex translate".split())
_OWN_ATTRS = {"a": {"href"}, "img": {"src", "alt", "width", "height"}, "td": {"colspan", "rowspan", "headers"}, "th": {"colspan", "rowspan", "headers", "scope"}, "col": {"span"}, "colgroup": {"span"},
              "ol": {"start", "reversed", "type"}, "li": {"value"}, "data": {"value"}, "details": {"open", "name"}, "time": {"datetime"}, "del": {"datetime"}, "ins": {"datetime"},
              "meter": {"value", "min", "max", "low", "high", "optimum"}, "progress": {"value", "max"}, "meta": {"charset", "name", "content"}}
_IMAGE = re.compile(r"data:image/(?:png|jpeg|gif|webp);base64,[A-Za-z0-9+/]+={0,2}", re.A)
_FRAGMENT = r"#[A-Za-z0-9_.:-]*"
_CSS_AT = re.compile(r"@([A-Za-z-]*)", re.A)
_CSS_AT_OK = frozenset(("media", "supports", "container", "layer", "keyframes", "-webkit-keyframes"))
_CSS_NAME = r"[^\x00-\x20(){};:,>+~!*/=\"'\[\]|^$&.#@<%?]"
_CSS_CALL = re.compile(rf"(?<!{_CSS_NAME})({_CSS_NAME}*+)\(")      # the name before a parenthesis, "" for a plain one; it starts where a run of its characters starts, so a long run is read once
_CSS_CALLS = frozenset("""rgb rgba hsl hsla hwb lab lch oklab oklch color color-mix light-dark var env attr calc min max clamp minmax repeat fit-content translate translatex translatey rotate scale skew matrix
    blur brightness drop-shadow linear-gradient radial-gradient conic-gradient repeating-linear-gradient repeating-radial-gradient repeating-conic-gradient cubic-bezier steps counter counters
    not is where has and or nth-child nth-last-child nth-of-type nth-last-of-type lang dir selector media supports container layer""".split())


class _Fault(Exception):
    pass


def _css(css: str) -> None:
    """A style's text: no escape (it can spell any name), no at-rule that loads, and no function outside the list (`url()`, `image-set()`, `src()` and every other loader are outside it)."""
    if "\\" in css:
        raise _Fault("a style holds no backslash")
    for name in _CSS_AT.findall(css):
        if name.lower() not in _CSS_AT_OK:
            raise _Fault(f"a style takes no @{name[:30]}")
    for name in _CSS_CALL.findall(css):
        if name and not (name.isascii() and name.lower() in _CSS_CALLS):
            raise _Fault(f"a style takes no {name[:30]}(): no url() and nothing else that loads")


class _Links:
    """The two addresses of the board a page may link: an item's page and a canvas's."""

    def __init__(self, board: str) -> None:
        base = board.rstrip("/")
        self.item = re.compile(item_head(base) + rf"([A-Za-z]?)([0-9]{{1,{_page.MARK_DIGITS}}})/?(?:{_FRAGMENT})?", re.I | re.A) if base else None
        self.canvas = re.compile(re.escape(base + _c.PATH) + rf"/{_c.NUMBER}(?:/versions/{_c.VERSION_ID})?(?:{_FRAGMENT})?", re.A) if base else None


def _address(value: str) -> str:
    """A URL as an attribute writes it, read one way only: printable ASCII, no space, no backslash (a browser reads it as a slash) and no character reference but &amp;."""
    rest = value.replace("&amp;", "")
    if not re.fullmatch(r"[\x21-\x7e]*", value) or "\\" in value or "&" in rest:
        raise _Fault("an address is plain printable ASCII: no space, no backslash, no character reference but &amp;")
    return value.replace("&amp;", "&")


def _tag(tag: str, attrs: "list[tuple[str, str]]", links: _Links, named: "list[int | str]") -> None:
    seen: set[str] = set()
    for name, value in attrs:
        if name in seen:
            raise _Fault(f"<{tag}> writes {name} twice")
        seen.add(name)
        if not (name in _GLOBAL or name in _OWN_ATTRS.get(tag, ()) or name.startswith(("data-", "aria-"))):
            raise _Fault(f"<{tag}> takes no {name[:40]} attribute (no event handler and nothing that loads)")
        if name == "style":
            if "&" in value:
                raise _Fault("a style attribute holds no character reference")
            _css(value)
        elif name in ("data-for", "data-decision"):
            said = html.unescape(value)
            if not (said.isascii() and all(c.isprintable() or c in " \t\n\r\f" for c in said)):      # a control character is white space to one reading and not to another
                raise _Fault(f"{name} names an item by its number")
            if (found := _page.mark_key(said)) is not None:      # the reading the board's option marks use (canvas_page.option_marks)
                named.append(found)
            elif said.rstrip()[-1:].isdigit():
                raise _Fault(f"{name} names an item by its number, and this one is too long to be one")
        elif tag == "a" and name == "href":
            to = _address(value)
            if links.item is not None and (m := links.item.fullmatch(to)):
                named.append(_page.key(m.group(1), m.group(2)))
            elif not (re.fullmatch(_FRAGMENT, to) or (links.canvas is not None and links.canvas.fullmatch(to))):
                raise _Fault("a link goes to an item or a canvas of this board, or to a #place in the page: no other address and no javascript:")
        elif tag == "img" and name == "src":
            if not _IMAGE.fullmatch(_address(value)):
                raise _Fault("a picture is written into the page as data:image/png, jpeg, gif or webp in base64")
    if tag == "meta":
        got = {n: v.lower() for n, v in attrs}
        if ("charset" in got and got["charset"] != "utf-8") or ("name" in got and got["name"] not in ("viewport", "color-scheme")):
            raise _Fault("a meta tag is the charset (utf-8), viewport or color-scheme: no http-equiv and no other")


def _read(page: str, links: _Links, named: "list[int | str]") -> None:
    at = _PREFIX.match(page).end()      # every part of it is optional, so it always matches
    while (at := page.find("<", at)) >= 0:
        if page.startswith("<!--", at):
            end = page.find("-->", at + 4)
            body = page[at + 4:end]
            if end < 0 or body.startswith((">", "->")) or "--!>" in body or "<" in body:
                raise _Fault("a comment is <!-- words -->, is closed and holds no <")
            at = end + 3
        elif m := _END.match(page, at):
            if m.group(1).lower() not in _TAGS:
                raise _Fault(f"there is no </{m.group(1)[:30]}> in such a page")
            at = m.end()
        elif m := _START.match(page, at):
            tag, at = m.group(1).lower(), m.end()
            if tag not in _TAGS:
                raise _Fault(f"<{tag[:30]}> is not one of its elements (no script, form, control, frame, link, base, svg or embed)")
            attrs = []
            while a := _ATTR.match(page, at):
                attrs.append((a.group(1).lower(), next((v for v in a.group(2, 3, 4) if v is not None), "")))
                if "<" in attrs[-1][1]:
                    raise _Fault("an attribute value holds no <: write &lt;")
                at = a.end()
            close = _CLOSE.match(page, at)
            if close is None:
                raise _Fault(f"<{tag}> is not written whole: name=\"value\" pairs apart by spaces, then >")
            at = close.end()
            _tag(tag, attrs, links, named)
            if tag in ("style", "title"):      # raw text to a browser, `/>` or not: it ends at its own end tag alone
                end = re.compile(rf"</{tag}{_WS}*>", re.I | re.A).search(page, at)
                if end is None or "<" in page[at:end.start()]:
                    raise _Fault(f"a <{tag}> is closed and holds no <")
                if tag == "style":
                    _css(page[at:end.start()])
                at = end.end()
        else:
            raise _Fault("a < that opens no tag or comment is written &lt;")


def scan(page: str, board: str) -> "tuple[str, list[int | str]]":
    """(the first fault, "" for none; the item keys the page links or marks, in the order met). `board`: the board's own address; with none, no link but a #place fits."""
    named: list[int | str] = []
    try:
        if _LONG_REF.search(page):
            raise _Fault("a number in it is too long to read")
        _read(page, _Links(board), named)      # first: it refuses a quote in a tag's name, which the splitter would read again and again
        if _nodes.markup_count(page, MAX_MARKUP) > MAX_MARKUP:
            raise _Fault(f"it holds more than {MAX_MARKUP} tags and comments")
        if _nodes.nesting(page) > MAX_DEPTH:
            raise _Fault(f"its inline tags stand more than {MAX_DEPTH} deep inside each other")
    except _Fault as e:
        return str(e), list(dict.fromkeys(named))
    return "", list(dict.fromkeys(named))


def with_meta(page: str) -> str:
    """The page with META before everything that could load, after the doctype when it opens with one."""
    at = _PREFIX.match(page).end()
    return page[:at] + META + page[at:]
