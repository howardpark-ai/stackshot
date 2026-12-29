"""tests/_home_look_rules.py: the rules the board-home look check holds every rendering to (tests/home_look_check.py runs them on the page in a browser; tests/home_rows_scenario.py feeds them known-bad pages).

A rule is a plain function over a parsed page (`parse(html)`) or over what a browser measured (a list of dicts), and returns a list of problems, each a line that starts with the rule's name and names the
element: `[empty-region] div.bnote (main > header.top > div.bnote): ...`. No problem is an empty list. Nothing here needs a browser or a server, so the rules run in a plain scenario suite; only the facts of
layout and of computed style (a size, a fill) come from the browser, as plain dicts.

The rules, by the defect each one holds shut:
  empty-region        (a) no empty visible block: a block with no text, no media and no paint that still takes room (an empty `div.bnote` under the chips), or a block with children and text that renders with no size
  repeated-text       (b) no two adjacent text blocks with the same words (a stats line drawn twice under `all`), and no row id that repeats its board (`harbor#harbor#231`)
  setting-agrees      (c) one setting, one answer: the title's scope text is the selected chips' labels, no tag repeats what the title already names, and nothing else in the header (a menu row, a check) marks a board
  untranslated        (d) with a language on, no control or menu text is still the English catalog's text of a key the language has
  link-resolves       (e) every link of the header, the chips and the menu leads to a page (200, redirects followed)
  accent-fill         (f) the Done chip is painted with the orange accent: a fill that is not clear, not the page's ground, orange, and its label reads on it (4.5 : 1)
"""
from __future__ import annotations

import html as _html
import re
from html.parser import HTMLParser

VOID = frozenset("area base br col embed hr img input link meta param source track wbr".split())
BLOCKS = frozenset("div p section nav header footer aside main article ul ol li dl form h1 h2 h3 h4 h5 h6 details summary".split())
MEDIA = frozenset("img svg input textarea select button canvas video audio iframe hr picture object embed progress meter".split())
SKIP = frozenset("script style template head title noscript".split())
CLOSES = {"li": {"li"}, "p": {"p"}, "option": {"option"}, "dt": {"dt", "dd"}, "dd": {"dt", "dd"}}


class Node:
    __slots__ = ("tag", "attrs", "kids", "parent")

    def __init__(self, tag, attrs=None, parent=None):
        self.tag, self.attrs, self.kids, self.parent = tag, dict(attrs or {}), [], parent

    def cls(self):
        return self.attrs.get("class", "").split()

    def desc(self):
        c = self.cls()
        return self.tag + ("#" + self.attrs["id"] if self.attrs.get("id") else "") + ("." + ".".join(c) if c else "")

    def path(self):
        out, n = [], self
        while n is not None and n.tag != "#root" and len(out) < 4:
            out.append(n.desc()); n = n.parent
        return " > ".join(reversed(out))

    def walk(self):
        yield self
        for k in self.kids:
            if isinstance(k, Node):
                yield from k.walk()

    def find(self, sel):
        return [n for n in self.walk() if n is not self and matches(n, sel)]

    def first(self, sel):
        got = self.find(sel)
        return got[0] if got else None


def matches(n: Node, sel: str) -> bool:
    """One compound selector: `tag`, `.class`, `#id`, `[attr]`, `[attr=value]`, in any mix (`nav.bchips`, `a[aria-current]`); `a, b` is either."""
    for part in (s.strip() for s in sel.split(",")):
        m = re.fullmatch(r"([a-z0-9]*)((?:[.#][\w-]+|\[[\w-]+(?:=[^\]]*)?\])*)", part)
        if not m:
            continue
        tag, rest = m.groups()
        if tag and n.tag != tag:
            continue
        ok = True
        for t in re.findall(r"[.#][\w-]+|\[[\w-]+(?:=[^\]]*)?\]", rest):
            if t[0] == ".": ok = ok and t[1:] in n.cls()
            elif t[0] == "#": ok = ok and n.attrs.get("id") == t[1:]
            else:
                k, _, v = t[1:-1].partition("=")
                ok = ok and k in n.attrs and (not _ or n.attrs[k] == v.strip("\"'"))
        if ok:
            return True
    return False


class _Builder(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node("#root"); self.cur = self.root

    def handle_starttag(self, tag, attrs):
        while self.cur.tag in CLOSES.get(tag, ()) and self.cur is not self.root:
            self.cur = self.cur.parent
        n = Node(tag, [(k, v if v is not None else "") for k, v in attrs], self.cur)
        self.cur.kids.append(n)
        if tag not in VOID:
            self.cur = n

    def handle_startendtag(self, tag, attrs):
        n = Node(tag, [(k, v if v is not None else "") for k, v in attrs], self.cur); self.cur.kids.append(n)

    def handle_endtag(self, tag):
        n = self.cur
        while n is not self.root and n.tag != tag:
            n = n.parent
        if n is not self.root:
            self.cur = n.parent

    def handle_data(self, data):
        self.cur.kids.append(data)


def parse(markup: str) -> Node:
    b = _Builder(); b.feed(markup); b.close(); return b.root


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def shown(n: Node) -> bool:
    """False for a node that is not drawn at all: `hidden`, a script or style, or a closed `<dialog>`, a part of a closed `<details>` that is not its summary."""
    if n.tag in SKIP or "hidden" in n.attrs or (n.tag == "dialog" and "open" not in n.attrs):      # a dialog that is not open draws nothing
        return False
    p = n.parent
    if p is not None and p.tag == "details" and "open" not in p.attrs and n.tag != "summary":
        return False
    return True


def text(n, _top=True) -> str:
    """The words a person can read in `n`: its text nodes and its shown children's, no script, no style, nothing in a closed fold."""
    if isinstance(n, str):
        return n
    if not _top and not shown(n):
        return ""
    if _top and n.tag in SKIP:
        return ""
    return "".join(text(k, False) for k in n.kids)


def vtext(n: Node) -> str:
    return norm(text(n)) if shown(n) else ""


def media(n: Node) -> bool:
    return any(k.tag in MEDIA for k in n.walk() if shown(k))


def _in_hidden(n: Node) -> bool:
    while n is not None:
        if n.tag != "#root" and not shown(n):
            return True
        n = n.parent
    return False


def _visible_nodes(root: Node):
    return (n for n in root.walk() if n is not root and not _in_hidden(n))


# ------------------------------------------------------------------------------------------------ (a) no empty visible region
def empty_regions(root: Node) -> list[str]:
    """[empty-region] in the markup: a shown block with no text, no media and no child element (a `div.bnote` with nothing in it). A block with child elements that draw nothing is the layout rule's."""
    out = []
    main = root.first("main") or root      # the page's own content: the side panel's mounts are empty until a script fills them, by design
    for n in _visible_nodes(main):
        if "attach-chips" in n.cls():
            continue    # the file chips' slot: a script fills it when a file is attached; the stylesheet hides it while empty, and empty_by_layout (a browser's measure) holds that it takes no room
        if n.tag in BLOCKS and n.tag not in ("details",) and not any(isinstance(k, Node) for k in n.kids) and not vtext(n) and not media(n) and not n.attrs.get("aria-label"):
            out.append(f"[empty-region] {n.desc()} ({n.path()}): a block with no text, no child and no media")
    return out


def empty_by_layout(rows: list[dict]) -> list[str]:
    """[empty-region] from what a browser measured (`home_look_check.LAYOUT`: one dict per candidate block, visible by `checkVisibility`): a block with no text and no media that takes vertical room
    (its height, or its margins, above 0) and paints nothing (no fill, no border, no image, no ::before/::after content); and a block with children and words that renders with no width or no height."""
    out = []
    for r in rows:
        who = f"{r['tag']}{'.' + r['cls'].replace(' ', '.') if r.get('cls') else ''} ({r.get('path', '')})"
        painted = r.get("painted") or r.get("media")
        if not r.get("text") and not painted and (r["h"] > 0.5 or r.get("mv", 0) > 0.5):
            out.append(f"[empty-region] {who}: no text, no media, nothing painted, yet {r['h']:.0f}px high with {r.get('mv', 0):.0f}px of margin")
        elif (r.get("text") or r.get("media")) and r.get("kids", 0) > 0 and (r["w"] <= 0.5 or r["h"] <= 0.5) and not (r["w"] <= 1.5 and r["h"] <= 1.5):
            out.append(f"[empty-region] {who}: has children and text but renders {r['w']:.0f} x {r['h']:.0f}px")
    return out


# ------------------------------------------------------------------------------------------------ (b) no repeated text
LEAF_TAGS = BLOCKS | {"summary"}
MIN_REPEAT = 12      # shorter text (a count `0`, a chip) may repeat: only a line of words is a repeated line


def _leaf_blocks(root: Node):
    """The shown blocks that hold text directly or through inline children, in reading order: a block with no block among its descendants."""
    for n in _visible_nodes(root):
        if n.tag in LEAF_TAGS and not any(k.tag in LEAF_TAGS and shown(k) for k in n.walk() if k is not n):
            t = vtext(n)
            if t:
                yield n, t


def repeated_text(root: Node) -> list[str]:
    """[repeated-text]: two adjacent text blocks (in reading order) with the same words, when they are a line long; and any text with a name that repeats itself before its number (`harbor#harbor#231`)."""
    out, prev = [], None
    for n, t in _leaf_blocks(root):
        if prev is not None and prev[1] == t and len(t) >= MIN_REPEAT:
            out.append(f"[repeated-text] {n.desc()} ({n.path()}) repeats the block before it ({prev[0].desc()}): {t[:80]!r}")
        prev = (n, t)
    seen = set()
    for n in _visible_nodes(root):
        for k in n.kids:
            if isinstance(k, str):
                for m in re.finditer(r"(\w+)#\1#", k):
                    if (m.group(0), n.path()) not in seen:
                        seen.add((m.group(0), n.path()))
                        out.append(f"[repeated-text] {n.desc()} ({n.path()}): the board id is shown twice: {m.group(0)!r}")
    return out


# ------------------------------------------------------------------------------------------------ (c) one setting, one answer
def _selected_chips(root: Node) -> list[Node]:
    nav = root.first("nav.bchips")
    return [a for a in nav.find("a") if "aria-current" in a.attrs] if nav else []


def settings_agree(root: Node, named: bool = True) -> list[str]:
    """[setting-agrees]: the header's title is `stackshot: <display name>` (`.acct-n`, a link to `/`), with no address anywhere in the header and no board name or tag: the chips are the page's one board
    selector (`named` is kept for callers and read by nothing). A page whose header holds the left menu's button (a member without sala) draws no title: the menu has the icon and the name. Nothing in the header (a menu row, a check mark, an aria-current or aria-selected) marks a board when the chips are there."""
    out = []
    chips = root.first("nav.bchips")
    header = root.first("header.top")
    if chips is None or header is None:
        return ["[setting-agrees] the page has no header.top or no nav.bchips: nothing to compare"]
    labels = [vtext(a) for a in _selected_chips(root)]
    acct = header.first(".acct-n")
    title = vtext(acct) if acct is not None else ""
    if not labels:
        out.append(f"[setting-agrees] nav.bchips: no chip is marked (aria-current), so the page shows no selection ({[vtext(a) for a in chips.find('a')]})")
    if header.first("#mm-show") is not None:
        if acct is not None:
            out.append(f"[setting-agrees] header .acct-n: the title says {title!r} beside the left menu's button, and that page's menu holds the name")
    elif not re.fullmatch(r"stackshot: [^@]+", title):
        out.append(f"[setting-agrees] header .acct-n: the title says {title!r}, not `stackshot: <a name>`")
    addresses = re.findall(r"[^\s@:]+@[^\s@]+", vtext(header))
    if addresses:
        out.append(f"[setting-agrees] header: {len(addresses)} email addresses are shown, and no address belongs in the title ({addresses!r})")
    for tag in header.find(".btag"):
        out.append(f"[setting-agrees] {tag.desc()} ({tag.path()}): a board tag {vtext(tag)!r} in the header, whose title names no board")
    own = set(map(id, chips.walk()))      # the chips are the one board selector: their marks are the selection
    for n in header.walk():
        if n is header or id(n) in own:
            continue
        mark = [k for k in ("aria-current", "aria-selected") if k in n.attrs]
        if "bmc" in n.cls() or "cur" in n.cls() or "✓" in norm(text(n))[:2] or mark:      # a menu is a mark whether it is open or shut
            out.append(f"[setting-agrees] {n.desc()} ({n.path()}): a mark of a selected board in the header ({mark or 'check or current row'}), beside the chips' own")
    return out


# ------------------------------------------------------------------------------------------------ (d) nothing left in English
CONTROLS = ("a", "button", "summary", "label")


def untranslated(root: Node, english: set[str], skip=lambda n: False) -> list[str]:
    """[untranslated]: `skip(node)` leaves a subtree out (a section drawn by another board's server, whose words are that server's). `english` is the English text of every key the language's catalog has (a different text from the English). A visible control, a menu row or an accessible label that is exactly one of them is English left on the page."""
    out = []
    for n in _visible_nodes(root):
        p = n
        while p is not None and not skip(p):
            p = p.parent
        if p is not None:
            continue
        if n.tag in CONTROLS or n.attrs.get("role") in ("menuitem", "button", "tab", "menu"):
            for what, val in (("text", vtext(n)), ("aria-label", norm(n.attrs.get("aria-label", ""))), ("title", norm(n.attrs.get("title", "")))):
                if val and val in english:
                    out.append(f"[untranslated] {n.desc()} ({n.path()}): {what} {val!r} is the English text of a key the language has")
    return out


# ------------------------------------------------------------------------------------------------ (e) every link resolves
def header_links(root: Node) -> list[tuple[str, str]]:
    """(who, href) of every link of the header, the chips and the menu, in the page: links and forms' actions, the fragment-only and the `javascript:` ones left out."""
    out, seen = [], set()
    parts = [n for sel in ("header.top", "nav.bchips", "nav.hcards") for n in root.find(sel)]
    for part in parts:
        for n in part.walk():
            h = n.attrs.get("href") if n.tag == "a" else n.attrs.get("action") if n.tag == "form" else None
            if h and not h.startswith(("#", "javascript:", "mailto:")) and (n.desc(), h) not in seen:
                seen.add((n.desc(), h)); out.append((f"{n.desc()} ({n.path()})", h))
    return out


def with_bare(links: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """`links` and, for each link to a board's page (`/<name>/`), the bare address too (`/<name>`): a person types it, and it is a page as well."""
    return links + [(f"{who} bare", href.rstrip("/")) for who, href in links if re.fullmatch(r"/[\w-]+/", href)]


def links_resolve(links: list[tuple[str, str]], fetch, local) -> list[str]:
    """[link-resolves]: `fetch(href)` gives the final status of a link (redirects followed) and `local(href)` says whether it is an address of this site (an `http://other` address is a problem of its own: the check follows none)."""
    out = []
    for who, href in links:
        if not local(href):
            out.append(f"[link-resolves] {who}: {href!r} leaves the site")
            continue
        try:
            status = fetch(href)
        except Exception as e:  # noqa: BLE001
            status = f"{e.__class__.__name__}"
        if status != 200:
            out.append(f"[link-resolves] {who}: {href!r} answers {status}, not a page")
    return out


# ------------------------------------------------------------------------------------------------ (f) the accent fill
def color(s: str):
    """(r, g, b, a) of a computed color: `rgb(...)`, `rgba(...)` or `color(srgb r g b / a)`; None when it is none of those."""
    s = s.strip().lower()
    m = re.fullmatch(r"rgba?\(\s*([\d.]+)[ ,]+([\d.]+)[ ,]+([\d.]+)(?:\s*[,/]\s*([\d.%]+))?\s*\)", s)
    if m:
        a = m.group(4)
        a = 1.0 if a is None else float(a[:-1]) / 100 if a.endswith("%") else float(a)
        return float(m.group(1)), float(m.group(2)), float(m.group(3)), a
    m = re.fullmatch(r"color\(srgb\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)(?:\s*/\s*([\d.%]+))?\s*\)", s)
    if m:
        a = m.group(4)
        a = 1.0 if a is None else float(a[:-1]) / 100 if a.endswith("%") else float(a)
        return float(m.group(1)) * 255, float(m.group(2)) * 255, float(m.group(3)) * 255, a
    return None


def luminance(c) -> float:
    def f(v):
        v = v / 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    return 0.2126 * f(c[0]) + 0.7152 * f(c[1]) + 0.0722 * f(c[2])


def contrast(a, b) -> float:
    la, lb = luminance(a), luminance(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


def accent_fills(chips: list[dict], scheme: str) -> list[str]:
    """[accent-fill]: each chip is {'who', 'bg', 'fg', 'ground'} (computed colors of a Done button, its label and the page's ground). The fill is opaque, differs from the ground, is orange (red above green above blue, red
    well above blue) and its label reads on it at 4.5 : 1. No chip at all is a problem too: a page with no Done chip checks nothing."""
    out = []
    if not chips:
        return [f"[accent-fill] ({scheme}) no Done chip on the page"]
    for ch in chips:
        bg, fg, ground = color(ch["bg"]), color(ch["fg"]), color(ch["ground"])
        who = f"{ch.get('who', 'button')} ({scheme})"
        if bg is None or fg is None or ground is None:
            out.append(f"[accent-fill] {who}: a color that cannot be read: bg={ch['bg']!r} fg={ch['fg']!r} ground={ch['ground']!r}")
            continue
        if ch.get("disabled") and scheme == "dark":
            continue    # by design the dark theme paints a disabled button a flat grey (--dis-bg, core/theme.css and ui/render_css.py); the light theme keeps a disabled chip orange at half strength, which the rule still holds
        if bg[3] < 0.95:
            out.append(f"[accent-fill] {who}: the fill {ch['bg']} is clear or thin (alpha {bg[3]:.2f}): the chip lost its fill")
            continue
        if bg[:3] == ground[:3]:
            out.append(f"[accent-fill] {who}: the fill {ch['bg']} is the page's own ground")
        if not (bg[0] > bg[1] > bg[2] and bg[0] - bg[2] >= 80):
            out.append(f"[accent-fill] {who}: the fill {ch['bg']} is not the orange accent")
        c = contrast(bg, fg)
        if c < 4.5:
            out.append(f"[accent-fill] {who}: the label {ch['fg']} on {ch['bg']} reads at {c:.1f} : 1, under 4.5 : 1")
    return out


def unescape(s: str) -> str:
    return _html.unescape(s)
