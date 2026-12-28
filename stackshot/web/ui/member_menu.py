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
from stackshot.web.ui import joined_asset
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

# The menu's style is the file ui/static/member-menu.css, with the widths filled in here.
# #mm-show is where the side panel's button is, at the other end of the header (render_brief.py `header.top .pbtn`).
# The docked menu narrows the count cards beside a pinned panel: a label wraps and the card grows, never cut (render_brief.py a.hcard is 60 px and one line).
_CSS = (joined_asset("member-menu.css")
        .replace("@BELOW_DOCK@", f"{MENU_DOCK_PX - 0.02:g}").replace("@DOCK@", str(MENU_DOCK_PX))
        .replace("@MENU_PX@", str(_MENU_PX)).replace("@BODY_PX@", str(_MENU_PX + _GAP_PX))
        .replace("@BELOW_STRIP@", f"{_STRIP_BELOW_PX - 0.02:g}").replace("@ISTRIP@", _scoped(_ISTRIP_CSS, "body.panel-pin ")))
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
