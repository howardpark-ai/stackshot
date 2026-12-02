"""all_boards_view.py (web): the markup of the all-boards view at the address root (routes/my_boards.py puts it in the page shell; the data is web/all_boards.py).

It is drawn from the home page's own parts: the folds (`details.fold` under a `section`), the item row (`ui/kit.py row`: the card with the list's colored edge, the id and
title, the age) and the "?" control (`ui/explain.py`, a click or tap opens it). Top to bottom:

  1. the totals: Your move, On agent and Waiting, each the sum of the counts the boards that answered gave;
  2. the compact list of the person's boards (one link each to the board's home), the list this page has always held;
  3. Your move, one list for every board that answered, oldest first (the home page's order), each row with its board's name above the title and the link to the item on its own board;
  4. one section per board in the members file's order: the board's name over its On agent and Waiting folds, each with its count and its first LIST_OPEN rows, the rest behind a "Show N more" fold.
     A board that did not answer is a grey section with its name and a short reason, no count and no rows; the rest of the page is as read.

Every text goes through the string table and is escaped as it is put in; every explanation is a "?" control, never a title or an inline sentence."""
from __future__ import annotations

import html
import time
from typing import Callable

from stackshot.web import all_boards as _ab
from stackshot.web import home_lists as _lists
from stackshot.web import i18n as _i18n
from stackshot.web.ui import explain as _xp
from stackshot.web.ui import kit as _kit

LIST_OPEN = 5      # rows of a list shown before "Show N more": the home page's lists are as long as the board's queue, a section of one of several boards would bury the next one

CSS = """
p.btot{display:flex;flex-wrap:wrap;gap:8px;margin:0}p.btot a.btc{display:inline-block;padding:6px 12px;border:1px solid var(--line);border-left:3px solid var(--t-wait);border-radius:10px;background:var(--card);color:var(--fg);font-size:15px;line-height:22px}
p.btot a.btc b{font-size:17px;font-variant-numeric:tabular-nums}p.btot a.btc.call{border-left-color:var(--t-you)}p.btot a.btc:hover{border-color:var(--acc)}
.bstrip{margin:8px 0 4px}.bstrip ul{list-style:none;margin:0;padding:0;display:flex;flex-wrap:wrap;gap:4px 14px}.bstrip li{margin:0}
section.bsec>h2.bname{font-size:17px;margin:28px 0 8px}section.bsec h2 .count{margin-left:6px}
section.bsec.off{opacity:.78}section.bsec.off h2.bname{color:var(--mut)}section.bsec.off p.why{margin:0 0 4px;color:var(--mut);font-size:13px}
section.bsec details.fold.sub{margin:6px 0}section.bsec details.fold.sub>summary{font-size:15px}
section.bsec details.more{margin-top:8px}section.bsec details.more>summary{cursor:pointer;color:var(--mut);font-size:13px}
section.bsec p.empty,section#your-move p.empty{color:var(--mut);margin:8px 0}
.bhead-line{display:flex;align-items:center;gap:4px;flex-wrap:wrap}
"""

_EDGE = {"your-move": _kit.YOUR_MOVE, "agents": _kit.AGENT, "waiting": _kit.WAITING}
_WHY = {_ab.SLOW: "boards.state.slow", _ab.CLOSED: "boards.state.closed", _ab.REFUSED: "boards.state.refused", _ab.AWAY: "boards.state.away", _ab.ERROR: "boards.state.error"}
_e = html.escape


def _t(key: str, **kw: object) -> str:
    return _i18n.t(key, **kw)


def _age(since: int, now: float, colored: bool) -> str:
    """A row's age as the home page's word (9m, 3h, 2d) in its quiet slot, amber past two days and red past five on Your move (home.age_class)."""
    if not since:
        return ""
    from stackshot.web import home as _home
    from stackshot.web.ui import render as R
    secs = max(now - since, 0)
    cls = _home.age_class(secs) if colored else ""
    return f'<span class="ir-age{" " + cls if cls else ""}">{_e(R.dur(secs))}</span>'


def _row(which: str, r: dict, href: str, now: float, board_html: str = "") -> str:
    return _kit.row(href=href, rid=r["id"], title=r["subject"], age_html=_age(r["since"], now, which == "your-move"), li_class="hrow", project_html=board_html,
                    edge=_EDGE[which], new_tab=False)


def _board_line(name: str, href: str) -> str:
    return _kit.project_line(href, name)


def _more(rows: list[str]) -> str:
    """The rows of one list: the first LIST_OPEN, the rest in a fold whose summary says how many more (a click opens it)."""
    if len(rows) <= LIST_OPEN:
        return _kit.rows(rows)
    rest = len(rows) - LIST_OPEN
    return (_kit.rows(rows[:LIST_OPEN]) + f'<details class="more"><summary>{_e(_t("boards.more", n=rest))}</summary>' + _kit.rows(rows[LIST_OPEN:]) + "</details>")


def _fold(sid: str, h2: str, body: str, is_open: bool, aside: str = "", cls: str = "") -> str:
    return (f'<section id="{_e(sid, quote=True)}" class="bsec{" " + cls if cls else ""}"><details class="fold" data-fold="{_e(sid, quote=True)}"{" open" if is_open else ""}>'
            f'<summary>{h2}</summary>{body}</details>{aside}</section>')


def totals_line(totals: dict[str, int]) -> str:
    """The three totals as three links to their lists on this page, each a number and the list's own word (the count cards of the home page are the board's own header's, and show this board's counts)."""
    def one(href: str, cls: str, kind: str, n: int) -> str:
        return f'<a class="btc{cls}" href="{href}"><b>{n}</b> {_e(_kit.title(kind))}</a>'
    return (f'<p class="btot" id="totals" aria-label="{_e(_t("boards.totals"), quote=True)}">'
            + one("#your-move", " call", _kit.YOUR_MOVE, totals["your-move"]) + one("#boards", "", _kit.AGENT, totals["agents"]) + one("#boards", "", _kit.WAITING, totals["waiting"]) + "</p>")


def merged_your_move(reads: list[_ab.Read], href_of: Callable[[str], str], item_of: Callable[[str, str], str], totals: dict[str, int], now: float) -> str:
    """The one Your move list: every row of every board that answered, oldest first (a row with no time last), each tagged with its board's name and linking to the item on that board."""
    tip = _xp.explain("your-move-all", _t("boards.tip_move"), _kit.title(_kit.YOUR_MOVE))
    pairs = [(r["since"] or float("inf"), i, rd, r) for i, rd in enumerate(reads) if rd.ok for r in rd.data["lists"]["your-move"]]
    pairs.sort(key=lambda p: (p[0], p[1]))
    h2 = f'<h2>{_e(_kit.title(_kit.YOUR_MOVE))} <span class="count">{totals["your-move"]}</span></h2>'
    if not pairs:
        body = f'<p class="empty">{_e(_t("home.empty.your_move"))}</p>'
    else:
        body = _more([_row("your-move", r, item_of(rd.name, r["path"]), now, _board_line(rd.name, href_of(rd.name))) for _s, _i, rd, r in pairs])
        left = totals["your-move"] - len(pairs)
        if left > 0:
            body += f'<p class="empty">{_e(_t("boards.cut", n=left))}</p>'
    return _fold("your-move", h2, body, True, aside=tip)


def board_section(rd: _ab.Read, href_of: Callable[[str], str], item_of: Callable[[str, str], str], now: float) -> str:
    """One board: its name over its On agent and Waiting lists, or, for a board that did not answer, the grey section with the reason and nothing else."""
    sid = "board-" + rd.name
    name = _e(rd.name)
    if not rd.ok:
        tip = _xp.explain("off-" + rd.name, _t("boards.tip_off"), rd.name)
        return (f'<section id="{_e(sid, quote=True)}" class="bsec off"><div class="bhead-line"><h2 class="bname">{name}</h2>{tip}</div>'
                f'<p class="why">{_e(_t(_WHY.get(rd.state, "boards.state.error")))}</p></section>')
    link = f'<a href="{_e(href_of(rd.name), quote=True)}">{name}</a>'
    parts = []
    for which, kind, key in (("agents", _kit.AGENT, "home.empty.agents"), ("waiting", _kit.WAITING, "home.empty.waiting")):
        n, rows = rd.data["counts"][which], rd.data["lists"][which]
        h = f'<span class="count">{n}</span>'
        inner = _more([_row(which, r, item_of(rd.name, r["path"]), now) for r in rows]) if rows else f'<p class="empty">{_e(_t(key))}</p>'
        parts.append(f'<details class="fold sub" data-fold="{_e(sid + "-" + which, quote=True)}"{" open" if 0 < n <= LIST_OPEN else ""}><summary>{_e(_kit.title(kind))} {h}</summary>{inner}</details>')
    mine = rd.data["counts"]["your-move"]
    tip = _xp.explain("board-" + rd.name, _t("boards.tip_board", n=mine), rd.name)
    return (f'<section id="{_e(sid, quote=True)}" class="bsec"><div class="bhead-line"><h2 class="bname">{link}</h2>{tip}</div>' + "".join(parts) + "</section>")


def body(reads: list[_ab.Read], href_of: Callable[[str], str], item_of: Callable[[str, str], str], now: float | None = None) -> str:
    """The page's main content under its title, for the person's `reads` (all_boards.read_all). `href_of(name)` is a board's home link, `item_of(name, path)` the link to the item at `path` on that board."""
    now = time.time() if now is None else now
    tot = _ab.totals(reads)
    off = sum(1 for r in reads if not r.ok)
    note = _xp.explain("totals", _t("boards.tip_total") + (" " + _t("boards.total_off", n=off) if off else ""), _t("boards.title"))
    strip = '<div class="bstrip" role="group" aria-label="' + _e(_t("boards.title"), quote=True) + '"><ul>' + "".join(f'<li><a href="{_e(href_of(r.name), quote=True)}">{_e(r.name)}</a></li>' for r in reads) + "</ul></div>"
    sections = "".join(board_section(r, href_of, item_of, now) for r in reads)
    return (f'<div class="bhead-line">{totals_line(tot)}{note}</div>{strip}' + merged_your_move(reads, href_of, item_of, tot, now)
            + f'<div id="boards">{sections}</div>')
