"""all_boards_view.py (web): the markup of the all-boards page at the address root (routes/my_boards.py puts it in the page shell; the data is web/all_boards.py).

The rows are the boards' own. Each board's server draws the rows of its home page (web/home_rows.py, over the front door's read), and this module only places them: it points their addresses
at the board they came from (`place`), makes their ids unique on a page that holds several boards, and groups them. It draws no row itself, so a row here is the row of the board's own home:
the decision cards, the note box with its Send, the Done chip, the item link. Top to bottom:

  1. the header (routes/my_boards.py): the five count cards, each the sum of what the boards that answered counted: four a link to their list on this page, Closed (with its "N new") a link to the review page, since this page holds no
     closed rows (`closed_body` draws that page's sections for a combination); then the row of board links (`chips`);
  2. one section per board in the members file's order, each with a sticky header (the board's name) over its Your move, On agent, Queued for release and Waiting lists, the
     rows of each in the list's own order; a board with nothing open keeps its name, muted; a board that did not answer is a grey section with its name and a short reason, no count and no rows.

Every text goes through the string table and is escaped as it is put in; every explanation is a "?" control, never a title or an inline sentence."""
from __future__ import annotations

import html
import re
from typing import Callable

from stackshot.web import all_boards as _ab
from stackshot.web import home_rows as _rows
from stackshot.web import i18n as _i18n
from stackshot.web.ui import explain as _xp
from stackshot.web.ui import kit as _kit

LIST_OPEN = 10      # rows of On agent and Waiting shown before "Show N more": a board's queue is as long as the board's, and the next board starts below it. Your move and Queued for release show every row.
_ALL_SHOWN = ("your-move", "release")

CSS = """
nav.bchips{display:flex;flex-wrap:wrap;align-items:center;gap:8px;margin:10px 0 0;padding:0}nav.bchips a.bchip{display:inline-flex;align-items:center;max-width:100%;padding:3px 12px;border:1px solid var(--line);border-radius:999px;color:var(--fg);font-size:14px;line-height:22px;overflow-wrap:anywhere}
nav.bchips a.bchip:hover{border-color:var(--acc)}nav.bchips a.bchip[aria-current]{border-color:var(--acc);color:var(--acc);font-weight:600}
header.top .site .btag{margin-left:8px;padding:0 8px;border:1px solid var(--acc);border-radius:10px;color:var(--acc);font-size:12px;font-weight:600;line-height:18px;vertical-align:middle;overflow-wrap:anywhere}
header.top{margin-bottom:12px}main .hcards{margin-top:0}nav.bchips .xp{align-self:center;margin:-8px 0}
section.bsec{margin:0 0 8px}
section.bsec>.bhead{position:sticky;top:var(--hdr,0px);z-index:6;display:flex;align-items:center;flex-wrap:wrap;gap:2px 12px;margin:12px 0 6px;padding:6px 0;background:var(--bg);border-bottom:1px solid var(--line)}
section.bsec>.bhead h2.bname{font-size:17px;margin:0;border:0;padding:0;overflow-wrap:anywhere}section.bsec>.bhead .xp{margin-left:-6px}
section.bsec.empty>.bhead h2.bname{color:var(--mut);font-weight:400}section.bsec.empty>.bhead h2.bname a{color:var(--mut)}
section.bsec.off{opacity:.78}section.bsec.off h2.bname{color:var(--mut)}section.bsec.off p.why{margin:0 0 4px;color:var(--mut);font-size:13px}
section.bsec details.fold.sub{margin:6px 0}section.bsec details.fold.sub>summary{font-size:15px}
section.bsec details.more{margin-top:8px}section.bsec details.more>summary{cursor:pointer;color:var(--mut);font-size:13px}
section.bsec p.empty{color:var(--mut);margin:8px 0}
"""

# A tap on a count card opens that list on every board and brings the first board that has rows in it into view (the page's folds keep their own state otherwise).
JS = ("<script>(function(){function go(id,e){var all=[].slice.call(document.querySelectorAll('details.fold[data-list=\"'+id+'\"]'));if(!all.length)return false;all.forEach(function(d){d.open=true});"
      "var d=all.filter(function(x){return x.querySelector('li.irow')})[0]||all[0];if(e)e.preventDefault();d.scrollIntoView({block:'start'});if(history.replaceState)history.replaceState(null,'','#'+id);return true}"
      "document.addEventListener('click',function(e){var a=e.target.closest&&e.target.closest('nav.hcards a[href^=\"#\"]');if(a)go(a.getAttribute('href').slice(1),e)});"
      "if(location.hash)go(location.hash.slice(1),null)})();</script>")

_ANCHOR = {"your-move": "your-move", "agents": "agents-at-work", "release": "queued-release", "waiting": "waiting-list"}      # the home page's section ids, which its count cards link to
_KIND = {"your-move": _kit.YOUR_MOVE, "agents": _kit.AGENT, "release": _kit.RELEASE, "waiting": _kit.WAITING}
_EMPTY = {"your-move": "home.empty.your_move", "agents": "home.empty.agents", "release": "home.empty.release", "waiting": "home.empty.waiting"}
_WHY = {_ab.SLOW: "boards.state.slow", _ab.CLOSED: "boards.state.closed", _ab.REFUSED: "boards.state.refused", _ab.AWAY: "boards.state.away", _ab.ERROR: "boards.state.error"}
_e = html.escape


def _t(key: str, **kw: object) -> str:
    return _i18n.t(key, **kw)


# ----------------------------------------------------------------------------- placing a board's rows
_RID = re.compile(r'(<span class="ir-id">)([^<]*)')


def with_board(name: str, text: str) -> str:
    """An item id as this page writes it, `<name>#<n>`, the board's name once: the row's text is `#<n>` while the board has no name of its own, `<name>#<n>` once it has (render.py shown), or a bare id."""
    rest = text[len(name) + 1:] if text.startswith(name + "#") else text.removeprefix("#")
    return _e(name) + "#" + rest
_SHARED = re.compile(r"/(?:(?:favicon\.(?:svg|ico)|manifest\.webmanifest|apple-touch-icon\.png|icon-(?:192|512|maskable-512)\.png|robots\.txt)|fonts/[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)+)(?:[?#]|$)")      # the files every board serves at the root address, each by its whole path (web/auth/signin.py _UI_PUBLIC); a row names none of them today. A bare word first segment (/favicon/x, /icons/items/1) can be a board's name, so it is never one of them


def _address(value: str, name: str, prefix: str, link: bool = True) -> str:
    """`value`, an address a board's row carries, as it is here: `/<name>` + the address the board drew without its own prefix. A page-local `#x` is the caller's; a protocol-relative `//host` never comes here (home_rows.parse refuses its row)."""
    if prefix and (value == prefix or value.startswith((prefix + "/", prefix + "?", prefix + "#"))):
        value = value[len(prefix):] or "/"
    return value if link and _SHARED.match(value) else "/" + name + value      # a form action is always the board's own, never a shared file


def place(markup: str, name: str, prefix: str, foreign: bool) -> str:
    """One row of the board `name`, as the board drew it (with `prefix`, its own address prefix), placed on this page.
    The id reads `<name>#<n>`. A board this server does not serve (`foreign`): the row is read by home_rows.parse, the reading home_rows.valid checked, and written back from those tokens alone, never
    from its markup; a row parse refuses is not placed (""). Its item, project and form addresses become `/<name>/...` (the board's own address at the edge), each form is told its board (`data-base`,
    where the page's script asks for the form's token, and `data-board`, where the answer takes the page back to), and every id is prefixed with the board's name, since two boards each have an item
    with the same number."""
    if not foreign:
        return _RID.sub(lambda m: m.group(1) + with_board(name, m.group(2)), markup)
    toks = _rows.parse(markup)
    if toks is None:
        return ""
    out, rid = [], False
    for t in toks:
        if rid:      # the text after <span class="ir-id">: the id, which reads <name>#<n>
            rid = False
            if isinstance(t, str):
                out.append(with_board(name, t))
                continue
            out.append(_e(name) + "#")
        if isinstance(t, str):
            out.append(t)
        elif isinstance(t, _rows.End):
            out.append(f"</{t.tag}>")
        else:
            out.append(_start(t, name, prefix))
            rid = t.tag == "span" and t.attrs == (("class", "ir-id"),)
    return "".join(out)


_IDREF = ("id", "for", "aria-controls", "aria-describedby", "aria-labelledby", "data-xp")


def _start(t: _rows.Start, name: str, prefix: str) -> str:
    """A start tag of a foreign row, written from its token: every form told its board first (the page's script posts a token only where this page wrote the board's name), then the row's own attributes
    in their order, an address under `/<name>` and an id under `<name>--`. home_rows.parse has refused a value with `"`, `<`, `>` or (outside free text) `&`, so each is written back as it came."""
    parts = [f' data-base="/{name}" data-board="{name}"'] if t.tag == "form" else []
    for k, v in t.attrs:
        if v is not None and k in ("href", "action"):
            v = f"#{name}--{v[1:]}" if v.startswith("#") else _address(v, name, prefix, k == "href") if v.startswith("/") else v
        elif v is not None and k in _IDREF:
            v = f"{name}--{v}"
        parts.append(f" {k}" if v is None else f' {k}="{v}"')
    return f"<{t.tag}{''.join(parts)}{'/' if t.void else ''}>"


def _more(rows: list[str], which: str) -> str:
    """The rows of one list: every one for Your move and Queued for release, else the first LIST_OPEN and the rest in a fold whose summary says how many more (a click opens it)."""
    if which in _ALL_SHOWN or len(rows) <= LIST_OPEN:
        return _kit.rows(rows)
    return (_kit.rows(rows[:LIST_OPEN]) + f'<details class="more"><summary>{_e(_t("boards.more", n=len(rows) - LIST_OPEN))}</summary>' + _kit.rows(rows[LIST_OPEN:]) + "</details>")


# ----------------------------------------------------------------------------- the pieces
def totals_tip(reads: list[_ab.Read]) -> str:
    """The "?" that says what the header cards add up, for a page of several boards ('' for one: its cards are the board's own counts, so there is nothing to explain)."""
    if len(reads) < 2:
        return ""
    off = sum(1 for r in reads if not r.ok)
    return _xp.explain("totals", _t("boards.tip_total") + (" " + _t("boards.total_off", n=off) if off else ""), _t("boards.title"))


def chips(names: list[str], href_of: Callable[[str], str], current: tuple[str, ...] = (), tip: str = "") -> str:
    """The row of board links under the header's search box: `all` (the page at `/`) and one plain link to each of the person's boards (`names`, the file's order), those in `current` marked (none is all;
    one board is the page, several a combination). The links are the same on every page that draws the row, so a chip is one tap from any scope to any other. `tip` (totals_tip) is the row's last item."""
    def one(href: str, label: str, mark: str) -> str:
        return f'<a class="bchip" href="{_e(href, quote=True)}"{" aria-current=" + chr(34) + mark + chr(34) if mark else ""}>{_e(label)}</a>'
    mark = "page" if len(current) == 1 else "true"
    return (f'<nav class="bchips" aria-label="{_e(_t("boards.title"), quote=True)}">' + one("/", _t("boards.all"), "" if current else "page")
            + "".join(one(href_of(n), n, mark if n in current else "") for n in names) + tip + "</nav>")


def totals(reads: list[_ab.Read]) -> dict[str, int]:
    return _ab.totals(reads)


def _head(rd: _ab.Read, href_of: Callable[[str], str]) -> str:
    """A board's sticky header: its name, a link to the board's home, and nothing else. The four counts are not repeated here: the header cards above add them up and each list's summary below carries
    the board's own."""
    link = f'<a href="{_e(href_of(rd.name), quote=True)}">{_e(rd.name)}</a>'
    return f'<div class="bhead"><h2 class="bname">{link}</h2></div>'


def board_section(rd: _ab.Read, href_of: Callable[[str], str], foreign: bool, solo: bool = False) -> str:
    """One board: its sticky header (the name only) over its four lists, or, for a board that did not answer, the grey section with the reason and nothing else. `solo` (the page shows this board alone): the header's
    name is the page's title already, so the section draws no header of its own."""
    sid = "board-" + rd.name
    name = _e(rd.name)
    if not rd.ok:
        tip = _xp.explain("off-" + rd.name, _t("boards.tip_off"), rd.name)
        return (f'<section id="{_e(sid, quote=True)}" class="bsec off"><div class="bhead"><h2 class="bname">{name}</h2>{tip}</div>'
                f'<p class="why">{_e(_t(_WHY.get(rd.state, "boards.state.error")))}</p></section>')
    c, lists, prefix = rd.data["counts"], rd.data["lists"], rd.data["prefix"]
    head = "" if solo else _head(rd, href_of)
    if not any(c[k] for k in _rows.LISTS):
        return f'<section id="{_e(sid, quote=True)}" class="bsec empty">{head}<p class="empty">{_e(_t("boards.empty"))}</p></section>'
    parts = []
    for which in _rows.LISTS:
        rows = [place(m, rd.name, prefix, foreign) for m in lists[which]]
        inner = _more(rows, which) if rows else f'<p class="empty">{_e(_t(_EMPTY[which]))}</p>'
        fold = _e(sid + "-" + which, quote=True)
        parts.append(f'<details class="fold sub" id="{fold}" data-list="{_ANCHOR[which]}" data-fold="{fold}"{" open" if which in _ALL_SHOWN and rows else ""}>'
                     f'<summary>{_e(_kit.title(_KIND[which]))} <span class="count">{c[which]}</span></summary>{inner}</details>')
    return f'<section id="{_e(sid, quote=True)}" class="bsec">{head}{"".join(parts)}</section>'


def closed_body(reads: list[_ab.Read], closed_of: Callable[[str], str], heading: str = "") -> str:
    """The review page's main content for the boards of a combination (`/closed?board=a,b`): one section per board with the board's new closes and its closes of the last 14 days, and one link to that board's
    own Closed page (`closed_of(name)`), where its New section is cleared (a Clear form per close, Clear all, Undo). The forms are the board's own, so another board's are never drawn or posted from here;
    a board that did not answer is its grey section with the same link."""
    out = []
    for rd in reads:
        name = _e(rd.name)
        link = f'<p class="bnote"><a href="{_e(closed_of(rd.name), quote=True)}">{_e(_t("boards.closed.open"))}</a></p>'
        sid = _e("board-" + rd.name, quote=True)
        if not rd.ok:
            out.append(f'<section id="{sid}" class="bsec off"><div class="bhead"><h2 class="bname">{name}</h2></div><p class="why">{_e(_t(_WHY.get(rd.state, "boards.state.error")))}</p>{link}</section>')
            continue
        new, n = rd.data["new"], rd.data["counts"][_rows.CLOSED]
        bits = f'<span class="call"><b>{new}</b> {_e(_t("home.new_word").strip())}</span><span><b>{n}</b> {_e(_kit.word(_kit.CLOSED))}</span>'
        out.append(f'<section id="{sid}" class="bsec{"" if new or n else " empty"}"><div class="bhead"><h2 class="bname"><a href="{_e(closed_of(rd.name), quote=True)}">{name}</a></h2>{bits}</div>{link}</section>')
    return f'<h1 class="sr">{_e(heading or _t("boards.closed.title"))}</h1><div id="boards">' + "".join(out) + "</div>"


def body(reads: list[_ab.Read], href_of: Callable[[str], str], own_of: Callable[[str], bool], heading: str = "") -> str:
    """The page's main content under the header, for the `reads` (all_boards.read_all) of the page's scope, every board of the person's or the one or few it names: one section per board. `href_of(name)` is a board's
    home link, `own_of(name)` whether this server serves it, `heading` the page's one h1 (the list's title unless the page is scoped)."""
    return (f'<h1 class="sr">{_e(heading or _t("boards.title"))}</h1><div id="boards">'
            + "".join(board_section(r, href_of, not own_of(r.name), len(reads) == 1) for r in reads) + "</div>" + JS)
