"""all_boards_view.py (web): the markup of the all-boards page at the address root (routes/my_boards.py puts it in the page shell; the data is web/all_boards.py).

The rows are the boards' own. Each board's server draws the rows of its home page (web/home_rows.py, over the front door's read), and this module only places them: it points their addresses
at the board they came from (`place`), makes their ids unique on a page that holds several boards, and groups them. It draws no row itself, so a row here is the row of the board's own home:
the decision cards, the note box with its Confirm button and Send arrow, the Done chip, the item link. Top to bottom:

  1. the header (routes/my_boards.py): the five count cards, each the sum of what the boards that answered counted: four a link to their list on this page, Closed (with its "N new") a link to the review page, since this page holds no
     closed rows (`closed_body` draws that page's two sections, New and Last 14 days, for a combination, a sub-section per board in each); then the row of board links (`chips`);
  2. one section per state in the home page's order (Your move, On agent, Queued for release, Waiting), each with the home page's own heading (ui/render_chrome.py `state_fold`: the h2, the chevron, the count, which is the sum over the
     boards shown) and, inside it, one foldable sub-section per board that has rows in that state (ui/groups.py `fold_block`, the h3 a scope group uses: the board's name and its count in that state, key `home.<state>.<board>`), the
     rows of the board's own list in the list's own order. A board with nothing in a state has no sub-section there. A page of one board draws the rows under the state heading with no board sub-section;
  3. a board that did not answer and has no earlier read is a grey section after the states, with its name and a short reason, no count and no rows.
A board that cannot be reached, or is slow to answer, is named in a notice at the top of the list (`notice`); one with an earlier read keeps its counts and rows, and each of its sub-sections says when they are from (`_last_known`); neither is drawn while that read is only seconds old (`all_boards.Read.quiet`). While a board has no data, a sum that would read 0 is drawn as UNKNOWN.

Every text goes through the string table and is escaped as it is put in; every explanation is a "?" control, never a title or an inline sentence."""
from __future__ import annotations

import html
import re
from typing import Callable
from urllib.parse import quote

from stackshot.github import ghsync as _gh
from stackshot.model.ids import _ITEM_KEY
from stackshot.web import all_boards as _ab
from stackshot.web import home_rows as _rows
from stackshot.web import i18n as _i18n
from stackshot.web.ui import explain as _xp
from stackshot.web.ui import kit as _kit


HEADER_CSS = """
nav.bchips{display:flex;flex-wrap:wrap;align-items:center;gap:8px;margin:10px 0 0;padding:0}nav.bchips a.bchip{display:inline-flex;align-items:center;max-width:100%;padding:3px 12px;border:1px solid var(--line);border-radius:999px;color:var(--fg);font-size:14px;line-height:22px;overflow-wrap:anywhere}
nav.bchips a.bchip:hover{border-color:var(--acc)}nav.bchips a.bchip[aria-current]{border-color:var(--acc);color:var(--acc);font-weight:600}
header.top .site .btag{margin-left:8px;padding:0 8px;border:1px solid var(--acc);border-radius:10px;color:var(--acc);font-size:12px;font-weight:600;line-height:18px;vertical-align:middle;overflow-wrap:anywhere}
header.top .hbar:has(.acct-n){padding-right:calc(16px + var(--ico))}header.top .acct-n{overflow-wrap:anywhere}header.top .acct-n,header.top .acct-n a{color:var(--fg)}
header.top{margin-bottom:12px}main .hcards{margin-top:0}nav.bchips .xp{align-self:center;margin:-8px 0}nav.bchips .btail{display:flex;align-items:center;gap:8px;max-width:100%}
"""

_BODY_CSS = """
section.bsec{margin:0 0 8px}
section.bsec>.bhead{position:sticky;top:var(--hdr,0px);z-index:6;display:flex;align-items:center;flex-wrap:wrap;gap:2px 12px;margin:12px 0 6px;padding:6px 0;background:var(--bg);border-bottom:1px solid var(--line)}
section.bsec>.bhead h2.bname{font-size:17px;margin:0;border:0;padding:0;overflow-wrap:anywhere}section.bsec>.bhead .xp{margin-left:-6px}
section.bsec.empty>.bhead h2.bname{color:var(--mut);font-weight:400}section.bsec.empty>.bhead h2.bname a{color:var(--mut)}
section.bsec.off{opacity:.78}section.bsec.off h2.bname{color:var(--mut)}section.bsec.off p.why{margin:0 0 4px;color:var(--mut);font-size:13px}
#boards details.sfold>summary>h3.iscope{border-bottom-color:var(--line)}
"""
CSS = HEADER_CSS + _BODY_CSS      # the all-boards page adds all of it to its own head; the other pages that draw the shell header carry HEADER_CSS alone (ui/render_panel.py page_header)

# A tap on a count card opens that state's section (the page's folds keep their own state otherwise) and brings it into view.
JS = ("<script>(function(){function go(id,e){var s=document.getElementById(id),d=s&&s.querySelector(':scope>details.fold');if(!d)return false;d.open=true;"
      "if(e)e.preventDefault();s.scrollIntoView({block:'start'});if(history.replaceState)history.replaceState(null,'','#'+id);return true}"
      "document.addEventListener('click',function(e){var a=e.target.closest&&e.target.closest('nav.hcards a[href^=\"#\"]');if(a)go(a.getAttribute('href').slice(1),e)});"
      "if(location.hash)go(location.hash.slice(1),null)})();</script>")

_ANCHOR = {"your-move": "your-move", "agents": "agents-at-work", "release": "queued-release", "waiting": "waiting-list"}      # the home page's section ids, which its count cards link to
_KIND = {"your-move": _kit.YOUR_MOVE, "agents": _kit.AGENT, "release": _kit.RELEASE, "waiting": _kit.WAITING}
_WHY = {_ab.SLOW: "boards.state.slow", _ab.CLOSED: "boards.state.closed", _ab.REFUSED: "boards.state.refused", _ab.AWAY: "boards.state.away", _ab.ERROR: "boards.state.error"}
UNKNOWN = chr(0x2013)      # the dash a count is drawn as when it is not known
_e = html.escape


def _t(key: str, **kw: object) -> str:
    return _i18n.t(key, **kw)


# ----------------------------------------------------------------------------- placing a board's rows
_RID = re.compile(r'(<span class="ir-id">)([^<]*)')


def with_board(name: str, text: str) -> str:
    """An item id as this page writes it, `<name>#<n>`, the board's name once: the row's text is `#<n>` while the board has no name of its own, `<name>#<n>` once it has (ui/render_state.py shown), or a bare id."""
    rest = text[len(name) + 1:] if text.startswith(name + "#") else text.removeprefix("#")
    return _e(name) + "#" + rest
_SHARED = re.compile(r"/(?:(?:favicon\.(?:svg|ico)|manifest\.webmanifest|apple-touch-icon\.png|icon-(?:192|512|maskable-512)\.png|robots\.txt)|fonts/[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)+)(?:[?#]|$)")      # the files every board serves at the root address, each by its whole path (web/auth/signin.py _UI_PUBLIC); a row names none of them today. A bare word first segment (/favicon/x, /icons/items/1) can be a board's name, so it is never one of them


def _unprefixed(value: str, prefix: str) -> str:
    """`value`, an address a board's row carries, without the board's own address prefix."""
    if prefix and (value == prefix or value.startswith((prefix + "/", prefix + "?", prefix + "#"))):
        return value[len(prefix):] or "/"
    return value


def _address(value: str, name: str, prefix: str, link: bool = True) -> str:
    """`value`, an address a board's row carries, as it is here: `/<name>` + the address the board drew without its own prefix. Left as they are: a shared file, and the board's canvas in the `/` shell (the canvas line,
    `/?board=<name>&canvas=<n>`, written `&amp;` in the row), which is an address of the root already: under `/<name>` that board would answer it with its home. A page-local `#x` is the caller's; a protocol-relative `//host` never comes here (home_rows.parse refuses its row)."""
    value = _unprefixed(value, prefix)
    return value if link and (_SHARED.match(value) or value.startswith(f"/?board={quote(name, safe='')}&amp;canvas=")) else "/" + name + value      # a form action is always the board's own, never a shared file


_ITEMS = _gh.item_page("")      # "/items/", the one spelling (ghsync.item_page)
_ITEM_PAGE = re.compile(re.escape(_ITEMS) + _ITEM_KEY)      # an item's page address, whole: not its `/brief`, `/answer` or `/files`, which stay at the board's path


def item_href(name: str, key: str) -> str:
    """An item's address, written for an attribute: `/<board>/items/<key>`, its full view. The board is always named, this server's own as much as another's, on every row kind and every page that lists
    items: two boards each have a `7`. The board in the address says where the item lives and never sets the home page's chip. A plain click on a row's own title opens the side panel instead
    (ui/brief_assets.py). The one place an item's address is made here (`item_links` and the placed rows of another board both come through it)."""
    return "/" + quote(name, safe="") + _gh.item_page(quote(key, safe=""))


def item_links(markup: str, name: str, prefix: str) -> str:
    """`markup` (drawn by a board's own renderer, with `prefix`) with each link to an item's page (`<a href="<prefix>/items/<id>">`) written as its address in the shell (`item_href`); where `markup` is a whole page with the side panel and the panel has no board name yet, the panel gets `name`."""
    def one(m: re.Match) -> str:
        return m.group(1) + item_href(name, m.group(2)) + '"'
    out = re.sub(r'(<a\s(?:[^<>]*?\s)?href=")' + re.escape(prefix + _ITEMS) + _ITEM_KEY + '"', one, markup)
    return re.sub(r'(<aside id="brief"(?:(?! data-own=)[^<>])*?)( hidden>)', lambda m: m.group(1) + ' data-own="' + html.escape(name, quote=True) + '"' + m.group(2), out, count=1)      # a whole page: its side panel is told the board these links name (ui/brief_assets.py reads a link that names it as the page's own key)


def place(markup: str, name: str, prefix: str, foreign: bool) -> str:
    """One row of the board `name`, as the board drew it (with `prefix`, its own address prefix), placed on this page.
    The id reads `<name>#<n>`. A board this server does not serve (`foreign`): the row is read by home_rows.parse, the reading home_rows.valid checked, and written back from those tokens alone, never
    from its markup; a row parse refuses is not placed (""). Its item, project and form addresses become `/<name>/...` (the board's own address at the edge), each form is told its board (`data-base`,
    where the page's script asks for the form's token, and `data-board`, where the answer takes the page back to), and every id is prefixed with the board's name, since two boards each have an item
    with the same number."""
    if not foreign:
        return _RID.sub(lambda m: m.group(1) + with_board(name, m.group(2)), item_links(markup, name, prefix))
    toks = _rows.parse(markup)
    if toks is None:
        return ""
    out, rid, undrawn = [], False, False
    for t in toks:
        if rid:      # the text after <span class="ir-id">: the id, which reads <name>#<n>
            rid = False
            if isinstance(t, str):
                out.append(with_board(name, t))
                continue
            out.append(_e(name) + "#")
        if undrawn:      # the words of the one-line row home_rows draws for a row it cannot keep: in this page's language
            undrawn = False
            if isinstance(t, str):
                out.append(_e(_t("boards.row.undrawn")))
                continue
        if isinstance(t, str):
            out.append(t)
        elif isinstance(t, _rows.End):
            out.append(f"</{t.tag}>")
        else:
            out.append(_start(t, name, prefix))
            rid = t.tag == "span" and t.attrs == (("class", "ir-id"),)
            undrawn = t.tag == "span" and t.attrs == (("class", _rows.UNDRAWN),)
    return "".join(out)


_IDREF = ("id", "for", "aria-controls", "aria-describedby", "aria-labelledby", "data-xp")


def _start(t: _rows.Start, name: str, prefix: str) -> str:
    """A start tag of a foreign row, written from its token: every form told its board first (the page's script posts a token only where this page wrote the board's name), then the row's own attributes
    in their order, an address under `/<name>` and an id under `<name>--`. home_rows.parse has refused a value with `"`, `<`, `>` or (outside free text) `&`, so each is written back as it came."""
    parts = [f' data-base="/{name}" data-board="{name}"'] if t.tag == "form" else []
    row = t.tag == "li" and any(k == "class" and (v or "").split()[:1] == ["irow"] for k, v in t.attrs)      # a row: the panel's script reads its board after the row's attributes (ui/brief_assets.py keyOf) and opens the item on it
    title = t.tag == "a" and ("class", "ir-link") in t.attrs      # the item's title opens the side panel on this page, so it does not leave for a tab of its own
    for k, v in t.attrs:
        if title and k in ("target", "rel"):
            continue
        if v is not None and k in ("href", "action"):
            at = _ITEM_PAGE.fullmatch(_unprefixed(v, prefix)) if k == "href" and t.tag == "a" and v.startswith("/") else None      # a link to an item's page opens it in the shell (`item_href`)
            v = item_href(name, at.group(1)) if at else f"#{name}--{v[1:]}" if v.startswith("#") else _address(v, name, prefix, k == "href") if v.startswith("/") else v
        elif v is not None and k in _IDREF:
            v = f"{name}--{v}"
        parts.append(f" {k}" if v is None else f' {k}="{v}"')
    if row:
        parts.append(f' data-bd="{name}"')
    return f"<{t.tag}{''.join(parts)}{'/' if t.void else ''}>"


# ----------------------------------------------------------------------------- the pieces
def totals_tip(reads: list[_ab.Read]) -> str:
    """The "?" that says what the header cards add up, for a page of several boards ('' for one: its cards are the board's own counts, so there is nothing to explain)."""
    if len(reads) < 2:
        return ""
    off = sum(1 for r in reads if r.data is None)
    return _xp.explain("totals", _t("boards.tip_total") + (" " + _t("boards.total_off", n=off) if off else ""), _t("boards.title"))


def chips(names: list[str], href_of: Callable[[str], str], current: tuple[str, ...] = (), tip: str = "", all_href: str = "/") -> str:
    """The row of board links under the header's search box: `all` (the page it is on, `all_href`: `/` on the home, `/closed` on the Closed review: a chip changes the selection and never the view) and one plain link to each of the person's boards (`names`, the file's order), those in `current` marked (none is all;
    one board is the page, several a combination). The links are the same on every page that draws the row, so a chip is one tap from any scope to any other. `tip` (totals_tip) is the row's last item."""
    def one(href: str, label: str, mark: str) -> str:
        return f'<a class="bchip" href="{_e(href, quote=True)}"{" aria-current=" + chr(34) + mark + chr(34) if mark else ""}>{_e(label)}</a>'
    mark = "page" if len(current) == 1 else "true"
    row = [one(all_href, _t("boards.all"), "" if current else "page")] + [one(href_of(n), n, mark if n in current else "") for n in names]
    if tip: row[-1] = f'<span class="btail">{row[-1]}{tip}</span>'  # one flex item, so the "?" never wraps to a line of its own
    return f'<nav class="bchips" aria-label="{_e(_t("boards.title"), quote=True)}">' + "".join(row) + "</nav>"


def _count(n: int, reads: list[_ab.Read]) -> int | str:
    """`n`, a sum over the boards of `reads`, as drawn: a 0 that leaves a board out is not a count."""
    return n or (UNKNOWN if any(r.data is None for r in reads) else 0)


def totals(reads: list[_ab.Read]) -> dict[str, int | str]:
    """all_boards.totals for the header cards; `new` stays a number, its badge is drawn only above 0."""
    return {k: v if k == "new" else _count(v, reads) for k, v in _ab.totals(reads).items()}


def notice(reads: list[_ab.Read], when: Callable[[float], str]) -> str:
    """The boards not read just now, in the page's connection-notice style: those that cannot be reached (shown from an earlier read, then those with no data), then those only slow to answer, each shown one with the time it sent what is shown (`when` words it)."""
    def line(text: str) -> str:
        return f'<div class="conn down bdown" role="status"><span class="c-down">{_e(text)}</span></div>'

    reads = [r for r in reads if not r.quiet]
    down = [r for r in reads if r.state in _ab.UNREACHABLE and r.state != _ab.SLOW]
    out = "".join(line(_t("boards.down_last", board=r.name, at=when(r.at))) for r in down if r.data is not None)
    names = [r.name for r in down if r.data is None]
    if names:
        out += line(_t("boards.down_unknown", boards=", ".join(names)))
    out += "".join(line(_t("boards.slow_kept", board=r.name, at=when(r.at))) for r in reads if r.state == _ab.SLOW and r.data is not None)
    names = [r.name for r in reads if r.state == _ab.SLOW and r.data is None]
    if names:
        out += line(_t("boards.slow_unknown", boards=", ".join(names)))
    return out


def _last_known(rd: _ab.Read, when: Callable[[float], str]) -> str:
    """The line over what a sub-section draws from an earlier read ('' for a board read just now)."""
    return "" if rd.at is None or rd.quiet or rd.state not in _ab.UNREACHABLE else f'<p class="lnote lastk">{_e(_t("boards.last_known", at=when(rd.at)))}</p>'


def off_section(rd: _ab.Read, extra: str = "") -> str:
    """A board that did not answer: the grey section with its name and the reason, no count and no row (`extra`, markup after the reason: the review page's link to the board's own Closed page)."""
    tip = _xp.explain("off-" + rd.name, _t("boards.tip_off"), rd.name)
    return (f'<section id="{_e("board-" + rd.name, quote=True)}" class="bsec off"><div class="bhead"><h2 class="bname">{_e(rd.name)}</h2>{tip}</div>'
            f'<p class="why">{_e(_t(_WHY.get(rd.state, "boards.state.error")))}</p>{extra}</section>')


def state_section(which: str, reads: list[_ab.Read], foreign_of: Callable[[str], bool], when: Callable[[float], str]) -> str:
    """One state: the home page's heading (state_fold) with the count over every board of `reads` that answered, then one sub-section per board that holds rows in this state (fold_block, the scope group's markup,
    open, key `home.<section id>.<board>`), the board's rows as its own list drew them. A state no board holds anything in is its heading with the count 0 (UNKNOWN while a board has no data) and nothing under it. With one board on the page there
    is no sub-section: its rows sit under the heading."""
    from stackshot.web.ui import groups as _grp, render_chrome as _chrome
    sid = _ANCHOR[which]
    shown = [rd for rd in reads if rd.data is not None and rd.data["counts"][which]]
    blocks = []
    for rd in shown:
        rows = [place(m, rd.name, rd.data["prefix"], foreign_of(rd.name)) for m in rd.data["lists"][which]]
        inner = _last_known(rd, when) + (_kit.rows(rows) if rows else "")
        blocks.append(inner if len(reads) == 1 else _grp.fold_block(f"home.{sid}.{rd.name}", rd.name, rd.data["counts"][which], inner))
    return _chrome.state_fold(sid, _kit.title(_KIND[which]), _count(sum(rd.data["counts"][which] for rd in shown), reads), "".join(blocks), which)


_KEY = re.compile(r'data-key="([^"]*)"')


def _clear_at(rd: _ab.Read, own: bool) -> str:
    """Where a board's Clear all posts: that board's own `/landed/clear`, this server's under the prefix its rows were drawn with, another board's through the edge at `/<name>/landed/clear`, as its rows' own forms are placed."""
    return rd.data["prefix"] + "/landed/clear" if own else "/" + rd.name + "/landed/clear"


def _clear_all(rd: _ab.Read, rows: list[str], own: bool) -> str:
    """The board's Clear all: one form that carries the keys of the closes drawn under it, and so clears this board's closes only (a close that lands after the page was drawn is not in it)."""
    keys = ",".join(html.unescape(k) for m in rows for k in _KEY.findall(m))
    return (f'<form class="lmark" method="post" action="{_e(_clear_at(rd, own), quote=True)}"><input type="hidden" name="keys" value="{_e(keys, quote=True)}">'
            f'<button type="submit" class="b">{_e(_t("closed.clear_all"))}</button></form>')


def closed_body(reads: list[_ab.Read], own_of: Callable[[str], bool], closed_of: Callable[[str], str], when: Callable[[float], str], heading: str = "") -> str:
    """The review page's main content for the boards of a combination (`/closed?board=a,b`): the sections of one board's own Closed page, New (its count, a Clear form per close, Clear all, Undo from the page's script) and
    Last 14 days (the Completed list), the heading of each the board page's own (ui/render_chrome.py `new_head`, `completed_head`), and inside each one foldable sub-section per board that holds rows there (fold_block, key
    `closed.new.<board>`, `closed.completed.<board>`), as the state sections of `body` nest boards. The rows are the board's own (home_rows.py `landed` and `closed` lists), placed as `place` places a home row; each
    close's Clear form posts to that close's board (`own_of`: this server's `/landed/clear`, another board's `/<name>/landed/clear` at the edge), and a board's Clear all carries that board's keys only. A board that sends
    no New rows (an older release) or more closes than it sent keeps a link to its own Closed page (`closed_of(name)`), where the rest is; a board that did not answer is its grey section with the same link."""
    from stackshot.web.ui import groups as _grp, render_chrome as _chrome
    own = {rd.name: own_of(rd.name) for rd in reads}
    new_blocks, done_blocks, n_new, n_done = [], [], 0, 0

    def link(rd: _ab.Read, key: str) -> str:
        return f'<p class="bnote"><a href="{_e(closed_of(rd.name), quote=True)}">{_e(_t(key))}</a></p>'
    def pager(rd: _ab.Read, shut: int) -> str:
        """Newer and Older under one board's Last 14 days rows, each a link to `/closed?board=<name>&page=N` (the board's page N of `_rows.CLOSED_ROWS` rows; the page the board drew is `closed_page` in its answer, absent from a
        board of an older release, which draws its first rows only: no pager then). At an edge the missing one is plain, dimmed text."""
        at, pages = rd.data.get("closed_page"), _rows.pages_of(shut)
        if type(at) is not int or pages < 2:
            return ""
        href = lambda p: _e(closed_of(rd.name) + (("&" if "?" in closed_of(rd.name) else "?") + f"page={p}" if p > 1 else "") + "#completed", quote=True)
        side = lambda word, p, rel: f'<a class="pg" rel="{rel}" href="{href(p)}">{_e(_t(word))}</a>' if p else f'<span class="pg off" aria-disabled="true">{_e(_t(word))}</span>'
        return (f'<nav class="lpager" aria-label="{_e(_t("closed.pager"))}">{side("closed.newer", at - 1 if at > 1 else 0, "prev")}<span class="lpos">{_e(_t("closed.page_of", page=at, pages=pages))}</span>'
                f'{side("closed.older", at + 1 if at < pages else 0, "next")}</nav>')
    def none(cls: str, key: str) -> str:
        return "" if any(r.data is None for r in reads) else f'<p class="{cls}">{_e(_t(key))}</p>'

    for rd in (r for r in reads if r.data is not None):
        new, shut = rd.data["new"], rd.data["counts"][_rows.CLOSED]
        n_new, n_done = n_new + new, n_done + shut
        if new:
            sent = [place(m, rd.name, rd.data["prefix"], not own[rd.name]) for m in rd.data["lists"].get(_rows.LANDED, [])]
            sent = [m for m in sent if m]
            inner = (_clear_all(rd, sent, own[rd.name]) if sent else "") + _kit.rows(sent) + (link(rd, "boards.closed.open") if len(sent) < new else "")
            new_blocks.append(_grp.fold_block(f"closed.new.{rd.name}", rd.name, new, _last_known(rd, when) + inner))
        if shut:
            rows = [place(m, rd.name, rd.data["prefix"], not own[rd.name]) for m in rd.data["lists"][_rows.CLOSED]]
            rows = [m for m in rows if m]
            pg = pager(rd, shut) if len(reads) == 1 else ""      # one board: its Last 14 days list in pages (the pager); a combination keeps the link to the board's own page
            done_blocks.append(_grp.fold_block(f"closed.completed.{rd.name}", rd.name, shut, _last_known(rd, when) + _kit.rows(rows) + (pg or (link(rd, "boards.closed.older") if len(rows) < shut else ""))))
    new_sec = f'<section id="new" class="lnew">{_chrome.new_head(_count(n_new, reads))}' + ("".join(new_blocks) or none("lnote", "closed.new_none")) + "</section>"
    done_sec = f'<section id="completed" class="lcompleted">{_chrome.completed_head(_count(n_done, reads))}' + ("".join(done_blocks) or none("empty", "page.none")) + "</section>"
    off = "".join(off_section(rd, link(rd, "boards.closed.open")) for rd in reads if rd.data is None)
    return f'<h1 class="sr">{_e(heading or _t("boards.closed.title"))}</h1><div id="boards">' + notice(reads, when) + new_sec + done_sec + off + "</div>"


def body(reads: list[_ab.Read], own_of: Callable[[str], bool], when: Callable[[float], str], heading: str = "") -> str:
    """The page's main content under the header, for the `reads` (all_boards.read_all) of the page's scope, every board of the person's or the one or few it names: the four state sections, then the boards that did not
    answer. `own_of(name)` whether this server serves the board, `heading` the page's one h1 (the list's title unless the page is scoped)."""
    states = "".join(state_section(w, reads, lambda n: not own_of(n), when) for w in _rows.LISTS)
    return (f'<h1 class="sr">{_e(heading or _t("boards.title"))}</h1><div id="boards">' + notice(reads, when) + states + "".join(off_section(r) for r in reads if r.data is None) + "</div>" + JS)
