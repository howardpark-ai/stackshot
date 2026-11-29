"""my_boards.py (web/routes): `GET /boards`, the one screen of the boards the signed-in person is on, and the link to it that every board page carries.

Which server answers: the board server at the root address, the one whose sign-in cookie the browser holds. The front door's app never sees a browser (the proxy sends it only /mcp, with an identity
header made from a bearer token), so the caller of this page is known from the board's own session, and the boards are those the front door's members file lists for that sign-in address
(`behind_door.boards_of`, read at each request by file stamp: a member taken off a board is gone from the next request, in a session that is still open).

The page is read only: no store, no write, no cookie renewal. Each row is a link to `/<name>/` with the board's title (`[[frontdoor.backends]] title`, else its name). A person on no board gets one sentence
and no board name. A board that does not read its members from a front door's file, and one whose browser sign-in is left to the edge (`[auth] ui_open`), has no such page and no link. Every text is escaped as it is put in."""
from __future__ import annotations

import html

from starlette.requests import Request
from starlette.responses import HTMLResponse, PlainTextResponse, RedirectResponse, Response

from stackshot.core import behind_door as _door
from stackshot.web import i18n as _i18n
from stackshot.web.auth import signin as _signin

PATH = "/boards"      # the root address, never under a board's prefix: it is no board's page (core/board_names.py reserves the name)

_HEADERS = {
    "Cache-Control": "no-store",
    "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
    "X-Frame-Options": "DENY",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}
_STYLE = ("body{margin:0 auto;max-width:42rem;padding:1.25rem;font:16px/1.55 system-ui,-apple-system,sans-serif}"
          "h1{font-size:1.35rem}li{margin:.4rem 0;overflow-wrap:anywhere}@media(prefers-color-scheme:dark){body{background:#16171a;color:#e6e6e6}a{color:#8ab4f8}}")


def enabled() -> bool:
    """Whether this server offers the page (and so the link): its members are the front door's file, and its browser sign-in is its own to ask."""
    return bool(_door.settings().members_file) and not (_signin._ui_open() or _signin._auth_mode() == "off")


def link() -> str:
    """The link every board page carries at its top, '' when there is no page."""
    return f'<a class="myb" href="{PATH}">{html.escape(_i18n.t("boards.title"))}</a>' if enabled() else ""


def _row(name: str, title: str) -> str:
    return '<li><a href="/' + html.escape(name, quote=True) + '/">' + html.escape(title) + "</a></li>"


def page(boards: tuple[tuple[str, str], ...]) -> str:
    title = html.escape(_i18n.t("boards.title"))
    body = "<ul>" + "".join(_row(n, t) for n, t in boards) + "</ul>" if boards else "<p>" + html.escape(_i18n.t("boards.none")) + "</p>"
    return (f'<!doctype html><html lang="{html.escape(_i18n.current())}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
            f'<meta name="robots" content="noindex"><title>{title}</title><style>{_STYLE}</style></head><body><h1>{title}</h1>{body}</body></html>')


async def my_boards(request: Request) -> Response:
    if not enabled():
        return PlainTextResponse("not found", status_code=404, headers=_HEADERS)
    who = _signin._ui_signed_address(request)
    if not who:
        if not _signin._ui_is_navigation(request):
            return PlainTextResponse("signed out: open the board in the browser to sign in again", status_code=401, headers=_HEADERS)
        return RedirectResponse("/ui/login?next=" + PATH, status_code=302, headers=_HEADERS)
    return HTMLResponse(page(_door.boards_of(who) or ()), headers=_HEADERS)


def register(mcp) -> None:
    """Add the route, before the catch-all of board_pages. It is always registered and says 404 when `enabled()` is false, so a config change needs no restart."""
    mcp.custom_route("/boards", methods=["GET"])(my_boards)      # the literal address: the read-only suite reads each route's methods from its decorator (PATH is the same text)
