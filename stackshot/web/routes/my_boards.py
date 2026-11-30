"""my_boards.py (web/routes): `GET /boards`, the one screen of the boards the signed-in person is on, and the link to it that every board page carries.

Which server answers: the board server at the root address, the one whose sign-in cookie the browser holds. The front door's app never sees a browser (the proxy sends it only /mcp, with an identity
header made from a bearer token), so the caller of this page is known from the board's own session, and the boards are those the front door's members file lists for that sign-in address
(`behind_door_members.boards_of`, read at each request by file stamp: a member taken off a board is gone from the next request, in a session that is still open).

The page is read only: no store, no write, no cookie renewal. Each row is a link to the board's home (this server's own board: its address here, `/` until `[web] path_prefix` names it; another board: `/<name>/`) with the board's title (`[[frontdoor.backends]] title`, else its name). A person on no board gets one sentence
and no board name. A board that does not read its members from a front door's file, and one whose browser sign-in is left to the edge (`[auth] ui_open`), has no such page and no link. Every text is escaped as it is put in."""
from __future__ import annotations

import html

from starlette.requests import Request
from starlette.responses import HTMLResponse, PlainTextResponse, RedirectResponse, Response

from stackshot.core import behind_door_settings as _door
from stackshot.core import behind_door_members as _door_members
from stackshot.web import i18n as _i18n
from stackshot.web import ui as _ui
from stackshot.web.auth import signin as _signin

PATH = "/boards"      # the root address, never under a board's prefix: it is no board's page (core/board_names.py reserves the name)

_HEADERS = {
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}      # the frame guard adds the framing headers every page leaves with; the page is the shared shell, which holds the scripts and styles the other pages hold, so no stricter policy of its own


def enabled() -> bool:
    """Whether this server offers the page (and so the link): its members are the front door's file, and its browser sign-in is its own to ask."""
    return bool(_door.settings().members_file) and not (_signin._ui_open() or _signin._auth_mode() == "off")


def link() -> str:
    """The link every board page carries at its top, '' when there is no page."""
    return f'<a class="myb" href="{PATH}">{html.escape(_i18n.t("boards.title"))}</a>' if enabled() else ""


def _href(name: str) -> str:
    """Where a board's home is. This server's own board is at `under("/")`: the root address today, `/<name>/` once `[web] path_prefix` names it (the per-board address of docs/front-door.md).
    Any other board has no address on this server, and is a link to `/<name>/`, the address the edge gives it."""
    return _ui.under("/") if name == _door.settings().board else "/" + name + "/"


def _row(name: str, title: str) -> str:
    return '<li><a href="' + html.escape(_href(name), quote=True) + '">' + html.escape(title) + "</a></li>"


def page(boards: tuple[tuple[str, str], ...], member: bool = False) -> str:
    """The list in the shared page shell (head, fonts, colors), drawn as the search and runners pages draw theirs. The board's own header (title, counts, search) and its side panel are drawn only
    for `member`, a person of THIS board (the home page's own check, `_signin._ui_email`); anyone else, a person of another board or of none, gets the shell with no text of this board."""
    from stackshot.core import config as _cfg, store as _store
    from stackshot.web.ui import render as R
    board = R.Board(str(_store.STORE))
    title = html.escape(_i18n.t("boards.title"))
    body = "<ul>" + "".join(_row(n, t) for n, t in boards) + "</ul>" if boards else "<p>" + html.escape(_i18n.t("boards.none")) + "</p>"
    font_css = str(_cfg.get("instance", "font_css") or "")
    head = (f'<!doctype html><html lang="{html.escape(_i18n.current())}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">'
            f'<meta name="color-scheme" content="light dark"><meta name="robots" content="noindex,nofollow"><title>{title}</title>'
            f'<link rel="icon" href="{R.icon_href("favicon.svg")}" type="image/svg+xml">' + (f'<link rel="stylesheet" href="{html.escape(font_css)}">' if font_css else "")
            + R._THEME_HEAD + R._FOLD_HEAD + R._APP_HEAD + f'<style>{board._css()}</style></head>')
    if not member:
        return head + f'{R._PANEL_BODY_CLOSED}<div id="layout"><main id="top"><h1>{title}</h1>{body}</main></div>' + R._THEME_JS + R._BFCACHE_JS + '</body></html>'
    return (head + f'{R._PANEL_BODY}<div id="layout"><main id="top">{board.page_header()}<h1>{title}</h1>{body}</main>' + board.panel_tail()
            + R._FAB_PAIR + R._THEME_JS + R._RELOAD_JS + R._TOTOP_JS + R._BFCACHE_JS + '</body></html>')


async def my_boards(request: Request) -> Response:
    if not enabled():
        return PlainTextResponse("not found", status_code=404, headers=_HEADERS)
    who = _signin._ui_signed_address(request)
    if not who:
        if not _signin._ui_is_navigation(request):
            return PlainTextResponse("signed out: open the board in the browser to sign in again", status_code=401, headers=_HEADERS)
        return RedirectResponse("/ui/login?next=" + PATH, status_code=302, headers=_HEADERS)
    return HTMLResponse(page(_door_members.boards_of(who) or (), member=bool(_signin._ui_email(request))), headers=_HEADERS)


def register(mcp) -> None:
    """Add the route, before the catch-all of board_pages. It is always registered and says 404 when `enabled()` is false, so a config change needs no restart."""
    mcp.custom_route("/boards", methods=["GET"])(my_boards)      # the literal address: the read-only suite reads each route's methods from its decorator (PATH is the same text)
