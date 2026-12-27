"""member_menu.py (web/ui): the left menu stackshot draws itself, for a member who has no sala account.

Sala draws the owner's left menu around a stackshot page in a frame, and nobody else loads sala's script. The rows here are sala's all the same: they are read from shared/sala-menu.json, which
tools/sync_sala_menu.py writes from sala's source, and this file holds no list of its own. It draws what it is given; who gets the menu and where each row goes is routes/member_menu.py.

Docked at the left from MENU_DOCK_PX; below that a button at the left of the page's header, opposite the side panel's, opens it as a drawer (the browser's own popover: no script, closed by a
tap outside or Esc)."""
from __future__ import annotations

import json
from typing import Callable

from stackshot import paths as _paths
from stackshot.web import i18n as _i18n
from stackshot.web.ui.render_chrome import _scoped
from stackshot.web.ui.render_css import _ISTRIP_CSS
from stackshot.web.ui.render_parts import _ITEM_PIN_STRIP_PX
from stackshot.web.ui.render_text import esc

GROUPS: list[dict] = json.loads((_paths.ROOT / "shared" / "sala-menu.json").read_text(encoding="utf-8"))["groups"]
MENU_DOCK_PX = 1100      # below it the menu would leave the page too narrow beside a pinned panel
_MENU_PX, _GAP_PX, _BODY_SIDE_PX = 216, 16, 16
_HEADINGS = {"board": "menu.group.board", "sessions": "menu.group.sessions"}
# A row's name in the catalog, by the row's id in the record: written out, so the catalog's check finds each key asked for (tests/locale_scenario.py)
# The name is sala's, but for a row stackshot has a page for, which drops sala's "(in preparation)" (the mark of a row greyed there)
_NAMES = {"search": "menu.search", "chat": "menu.chat", "open": "menu.open", "done": "menu.done", "projects": "menu.projects", "canvas": "menu.canvas",
          "overview": "menu.overview", "jobs": "menu.jobs", "shell": "menu.shell"}
_STRIP_BELOW_PX = _ITEM_PIN_STRIP_PX + _MENU_PX + _GAP_PX - _BODY_SIDE_PX      # the item page's two columns need this width once the menu takes its own

_CSS = (
    "#mm-show{position:absolute;top:12px;left:16px;z-index:1}"      # where the side panel's button is, at the other end of the header (render_brief.py `header.top .pbtn`)
    "@media(max-width:600px){#mm-show{top:16px;left:0}}"
    f"@media(max-width:{MENU_DOCK_PX - 0.02:g}px){{header.top>.hbar,header.top>h1,header.top>p.site{{padding-left:calc(var(--ico,44px) + 8px)}}header.top>.hbar{{min-height:var(--ico,44px)}}}}"
    "#mm{position:fixed;inset:0 auto 0 0;box-sizing:border-box;width:min(260px,82vw);height:100%;max-height:none;margin:0;border:0;border-right:1px solid var(--line);background:var(--bg);color:var(--fg);"
    "padding:calc(8px + env(safe-area-inset-top)) 8px calc(16px + env(safe-area-inset-bottom)) max(8px,env(safe-area-inset-left));overflow-y:auto;overscroll-behavior:contain;flex-direction:column}"
    "#mm:popover-open{display:flex}#mm::backdrop{background:var(--scrim)}"
    ".mm-g{display:flex;flex-direction:column;flex-shrink:0}.mm-g+.mm-g{margin-top:6px;padding-top:4px;border-top:1px solid var(--line)}"
    ".mm-h{margin:0;padding:6px 8px 2px;font-size:12px;font-weight:600;color:var(--mut)}"
    ".mm-r{display:flex;align-items:center;gap:10px;min-height:44px;padding:2px 8px;border-radius:8px;color:var(--fg);text-decoration:none;font-size:15px;line-height:1.25}"
    ".mm-r svg{flex:none;color:var(--mut)}.mm-r[aria-current]{background:var(--card);font-weight:600}.mm-off{color:var(--mut);opacity:.6}"
    "@media(hover:hover){a.mm-r:hover{background:var(--card)}}"
    f"@media(min-width:{MENU_DOCK_PX}px){{#mm-show{{display:none}}#mm{{display:flex;width:{_MENU_PX}px;z-index:10}}html body{{padding-left:{_MENU_PX + _GAP_PX}px}}"
    # the docked menu narrows the count cards beside a pinned panel: a label wraps and the card grows, never cut (render_brief.py a.hcard is 60 px and one line)
    "html a.hcard{height:auto;min-height:60px;align-content:start;padding-block:7px}html a.hcard span{white-space:normal}}"
    f"@media(min-width:{MENU_DOCK_PX}px) and (max-width:{_STRIP_BELOW_PX - 0.02:g}px){{{_scoped(_ISTRIP_CSS, 'body.panel-pin ')}}}"
)
_BARS = ('<svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" aria-hidden="true">'
         '<path d="M4 6.5h16M4 12h16M4 17.5h16"/></svg>')


ADMIN_ONLY = ("machines", "usage")      # sala's screens for admins only: not in the record, and the route logs who asks for one (routes/member_menu.py)


def rows() -> list[dict]:
    return [r for g in GROUPS for r in g["rows"]]


def label(row: dict) -> str:
    """A row's name in the request's language; a row sala gained since the catalog last did keeps sala's English."""
    key = _NAMES.get(row["id"])
    return _i18n.t(key) if key else row["label"]


def _row(row: dict, href: str, here: str) -> str:
    inner = (f'<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{row["icon"]}</svg>'
             f'<span>{esc(label(row))}</span>')
    if not href:
        return f'<span class="mm-r mm-off" id="mm-{row["id"]}" role="link" aria-disabled="true">{inner}</span>'
    current = ' aria-current="page"' if row["id"] == here else ""
    return f'<a class="mm-r" id="mm-{row["id"]}" href="{esc(href)}"{current}>{inner}</a>'


def draw(href_of: Callable[[dict], str], here: str = "") -> tuple[str, str]:
    """(the button that opens the menu, for the page's header; the menu and its style, for before the page's frame). `href_of(row)` is where a row goes, "" for a greyed one; `here` is the
    id of the row the page is."""
    groups = []
    for g in GROUPS:
        head = _HEADINGS.get(g["id"])
        head = _i18n.t(head) if head else g["heading"]
        groups.append('<div class="mm-g">' + (f'<p class="mm-h">{esc(head)}</p>' if head else "") + "".join(_row(r, href_of(r), here) for r in g["rows"]) + "</div>")
    return (f'<button type="button" class="b ico" id="mm-show" popovertarget="mm" aria-label="{esc(_i18n.t("menu.show"))}">{_BARS}</button>',
            f'<style>{_CSS}</style><nav id="mm" popover aria-label="{esc(_i18n.t("menu.name"))}">{"".join(groups)}</nav>')
