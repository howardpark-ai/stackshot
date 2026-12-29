"""member_menu.py (web/ui): the left menu stackshot draws itself, for a member who has no sala account.

Sala draws the owner's left menu around a stackshot page in a frame, and nobody else loads sala's script. This menu is that frame for everyone else: at the top the fold button, the stackshot
icon and the account's name; the rows; at the foot the account row, whose popup holds the sign-in address, the theme, the language and sign out. The rows and the popup's entries are one list
for every role, read from shared/sala-menu.json, which tools/sync_sala_menu.py writes from sala's source; an entry marked `admin` there is never drawn here. It draws what it is given; who
gets the menu and where each row goes is routes/member_menu.py.

Docked at the left from MENU_DOCK_PX, where the fold button narrows it to its icons (the choice is kept in this browser); below that a button at the left of the page's header, opposite the
side panel's, opens it as a drawer (the browser's own popover, closed by the fold button, a tap outside or Esc)."""
from __future__ import annotations

import json
from typing import Callable

from stackshot import paths as _paths
from stackshot.web import i18n as _i18n
from stackshot.web.ui import joined_asset
from stackshot.web.ui.render_chrome import _scoped
from stackshot.web.ui.render_css import _ISTRIP_CSS
from stackshot.web.ui.render_js import _THEME_KEY
from stackshot.web.ui.render_parts import _ITEM_PIN_STRIP_PX
from stackshot.web.ui.render_text import esc

GROUPS: list[dict] = json.loads((_paths.ROOT / "shared" / "sala-menu.json").read_text(encoding="utf-8"))["groups"]
MENU_DOCK_PX = 1100      # below it the menu would leave the page too narrow beside a pinned panel
_MENU_PX, _GAP_PX, _BODY_SIDE_PX = 216, 16, 16
_HEADINGS = {"board": "menu.group.board", "sessions": "menu.group.sessions"}
# A row's name in the catalog, by the row's id in the record: written out, so the catalog's check finds each key asked for (tests/locale_scenario.py)
# The name is sala's, but for a row stackshot has a page for, which drops sala's "(in preparation)" (the mark of a row greyed there)
_NAMES = {"search": "menu.search", "chat": "menu.chat", "open": "menu.open", "done": "menu.done", "projects": "menu.projects", "canvas": "menu.canvas",
          "overview": "menu.overview", "jobs": "menu.jobs", "shell": "menu.shell", "theme": "menu.theme", "language": "menu.language", "signOut": "menu.sign_out"}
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
_FOLD = '<rect x="3.5" y="4.5" width="17" height="15" rx="2"/><path d="M9.5 4.5v15"/>'      # sala's own fold icon
# The menu's script, ui/static/member-menu.js, on one line: the fold, the theme and the language. It takes no `//` comment.
_JS = joined_asset("member-menu.js").replace("@DOCK@", str(MENU_DOCK_PX)).replace("@THEME_KEY@", _THEME_KEY)


ADMIN_ONLY = tuple(r["id"] for g in GROUPS for r in g["rows"] if r.get("admin"))      # marked in the record: never drawn here, and the route refuses and logs who asks for one (routes/member_menu.py)


def rows() -> list[dict]:
    """A member's rows of the menu, in order: every row of the record that is not the admins' and no entry of the account popup."""
    return [r for g in GROUPS if g["id"] != "foot" for r in g["rows"] if not r.get("admin")]


def foot() -> list[dict]:
    """A member's entries of the account popup."""
    return [r for g in GROUPS if g["id"] == "foot" for r in g["rows"] if not r.get("admin")]


def label(row: dict) -> str:
    """A row's name in the request's language; a row sala gained since the catalog last did keeps sala's English."""
    key = _NAMES.get(row["id"])
    return _i18n.t(key) if key else row["label"]


def _svg(icon: str, size: int = 20) -> str:
    return f'<svg viewBox="0 0 24 24" width="{size}" height="{size}" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{icon}</svg>'


def _row(row: dict, href: str, here: str) -> str:
    inner = f'{_svg(row["icon"])}<span class="mm-l">{esc(label(row))}</span>'
    if not href:
        return f'<span class="mm-r mm-off" id="mm-{row["id"]}" role="link" aria-disabled="true">{inner}</span>'
    current = ' aria-current="page"' if row["id"] == here else ""
    return f'<a class="mm-r" id="mm-{row["id"]}" href="{esc(href)}"{current}>{inner}</a>'


def _theme(row: dict) -> str:
    words = {"system": _i18n.t("menu.theme.system"), "light": _i18n.t("menu.theme.light"), "dark": _i18n.t("menu.theme.dark")}
    data = "".join(f' data-{k}="{esc(v)}"' for k, v in words.items())
    return (f'<button type="button" class="mm-a" id="mm-theme">{_svg(row["icon"])}<span class="mm-l">{esc(_i18n.t("menu.theme"))}</span>'
            f'<span class="mm-v"{data}>{esc(words["system"])}</span></button>')


def _language(row: dict, saves: list[str]) -> str:
    now = _i18n.current()
    picks = "".join(f'<button type="button" class="mm-lang" data-lang="{code}" aria-pressed="{str(code == now).lower()}">{code.upper()}</button>' for code in _i18n.available())
    return (f'<div class="mm-a" id="mm-language" data-save="{esc(" ".join(saves))}" data-failed="{esc(_i18n.t("menu.language.failed"))}">{_svg(row["icon"])}'
            f'<span class="mm-l">{esc(_i18n.t("menu.language"))}</span>{picks}</div><p class="mm-who" id="mm-said" role="status"></p>')


def _account(account: dict) -> str:
    """The account row at the menu's foot and its popup. `account`: `email`, `name`, `out` (where sign out goes), `saves` (where the language is saved: one address per server that draws this person's pages)."""
    parts = {"theme": _theme, "language": lambda r: _language(r, account["saves"]),
             "signOut": lambda r: f'<a class="mm-a" id="mm-signOut" href="{esc(account["out"])}">{_svg(r["icon"])}<span class="mm-l">{esc(_i18n.t("menu.sign_out"))}</span></a>'}
    entries = "".join(parts[r["id"]](r) for r in foot())
    name = account["name"]
    return (f'<div class="mm-foot"><button type="button" class="mm-a" id="mm-acc" popovertarget="mm-pop" aria-label="{esc(_i18n.t("menu.account", name=name))}">'
            f'<span class="mm-av" aria-hidden="true">{esc(name[:1].upper())}</span><span class="mm-l">{esc(name)}</span></button>'
            f'<div id="mm-pop" popover><p class="mm-who" id="mm-email">{esc(account["email"])}</p>{entries}</div></div>')


def draw(href_of: Callable[[dict], str], account: dict, mark: str, here: str = "") -> tuple[str, str]:
    """(the button that opens the menu, for the page's header; the menu with its style and script, for before the page's frame). `href_of(row)` is where a row goes, "" for a greyed one;
    `account` is `_account`'s; `mark` the stackshot icon's address; `here` the id of the row the page is."""
    groups = []
    for g in GROUPS:
        theirs = [r for r in g["rows"] if not r.get("admin")]
        if g["id"] == "foot" or not theirs:
            continue
        head = _HEADINGS.get(g["id"])
        head = _i18n.t(head) if head else g["heading"]
        groups.append('<div class="mm-g">' + (f'<p class="mm-h">{esc(head)}</p>' if head else "") + "".join(_row(r, href_of(r), here) for r in theirs) + "</div>")
    top = (f'<div class="mm-head"><button type="button" class="mm-a" id="mm-fold" aria-label="{esc(_i18n.t("menu.fold"))}" aria-expanded="true">{_svg(_FOLD)}</button>'
           f'<a class="mm-mark" href="/"><img src="{esc(mark)}" width="24" height="24" alt=""><span class="mm-l">{esc(account["name"])}</span></a></div>')
    return (f'<button type="button" class="b ico" id="mm-show" popovertarget="mm" aria-label="{esc(_i18n.t("menu.show"))}">{_BARS}</button>',
            f'<style>{_CSS}</style><nav id="mm" popover aria-label="{esc(_i18n.t("menu.name"))}">{top}{"".join(groups)}{_account(account)}</nav><script>{_JS}</script>')
