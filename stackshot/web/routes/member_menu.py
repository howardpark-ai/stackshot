"""member_menu.py (web/routes): who gets stackshot's own left menu, where its rows go, and the not-set-up page of sala's screens.

The menu is for a signed-in member of a board (this one or another) who has no sala account. The sala app's pages are the instance owner's alone (members.is_instance_admin_email, the rule of
routes/sessions_proxy.py), so that is who has one: the owner keeps sala's menu and gets nothing from here. The rows are sala's (ui/member_menu.py). A row stackshot has a page for goes to it; a row
that is one of sala's screens goes to `/not-set-up/<row>`, a page of two lines. Chat is the exception: its page is at `/chat` itself, where the Chat row goes, and `/<board>/chat` on a member's own
personal board sends them there. The Shell row of a person with a machine of their own leads to `/shell` (routes/user_shell.py). Nothing here reads a board's items, and nothing here links, proxies
or passes on a sala screen or the owner's shell.

The frame is the owner's: at the menu's head its fold button, the icon and the person's account name (the header's `stackshot: <name>` title is taken out), at its foot the account row, whose popup
holds the sign-in address, the theme, the language and sign out."""
from __future__ import annotations

import html
import re
import sys
from urllib.parse import quote

from starlette.requests import Request
from starlette.responses import HTMLResponse, RedirectResponse, Response

from stackshot.core import behind_door_members as _door_members
from stackshot.core import boards as _boards
from stackshot.core import config as _cfg
from stackshot.core import members as _members
from stackshot.core import personal_boards as _personal
from stackshot.core import timing as _timing
from stackshot.web import i18n as _i18n
from stackshot.web import ui as _ui
from stackshot.web.auth import admin as _admin
from stackshot.web.auth import render_cookie as _render
from stackshot.web.auth import signin as _signin
from stackshot.web.routes import my_boards as _mb
from stackshot.web.routes import my_boards_links as _links
from stackshot.web.routes import user_shell as _shell
from stackshot.web.ui import member_menu as _menu
from stackshot.web.ui import render_chrome as _chrome

PATH = "/not-set-up/"
CHAT = "/chat"      # a member's chat, at the root for every member without sala
_NO_STORE = {"Cache-Control": "no-store"}
# The rows stackshot has a page for: the row's id -> (the page, whether the `/` shell draws it for one board only, so with none to name it goes to `/`, every board)
_VIEWS = {"search": ("/search", True), "open": ("/open", True), "done": ("/closed", False), "projects": ("/projects", True), "canvas": ("/canvas", True)}
_HEADER = '<header class="top">'      # where a page's header starts (render_panel.py `page_header`)
_ACCOUNT_TITLE = re.compile(r'<(p|h1) class="site acct-n">.*?</\1>', re.S)      # the header's `stackshot: <name>` (my_boards_links.account_title): the menu holds the icon and the name instead
_OLD_SIGN_OUT = re.compile(rf'<p><a href="{_links.LOGOUT}">[^<]*</a></p>')      # the all-boards page's own sign-out link (routes/my_boards.py): the account popup has it
_SIGN_IN_PAGES = ("/ui/", "/app-signin/", "/app-update/")      # the sign-in's own pages carry no menu (the signed-out page still sends the cookie it deletes)


def member(request: Request) -> str:
    """The signed-in person the menu is for, "" for anyone else: nobody signed in, the instance's owner, a person on no board (a brain is no board), a render cookie (it reads one board's pages,
    it is no person's visit)."""
    if _signin._ui_open() or _signin._auth_mode() == "off" or request.scope.get(_render.MARK):
        return ""
    who = _signin._ui_person(request)
    if not who or _members.is_instance_admin_email(who):
        return ""
    return who if _signin._ui_email(request) or _door_members.boards_of(who) else ""


def _board(request: Request, who: str) -> str:
    """The board the rows of a one-board page name: the one the request named, else the person's only one; "" when neither, never one picked among several."""
    theirs = [name for name, _label in (_door_members.boards_of(who) or ())]
    own = _links.resolve_board(request)
    named = {own} if own else _links.named_boards(request)
    if len(named) == 1 and named <= set(theirs):
        return next(iter(named))
    return theirs[0] if len(theirs) == 1 else ""


def _own_board(who: str) -> str:
    """The person's own personal board, by its address name (`personal_boards.held_by`); "" when they have none, or more than one."""
    held = _personal.held_by(_door_members.everyone(), _personal.kinds_in(str(_boards.boards_dir()), _cfg.CFG)).get(_door_members.member_key_of(who), ())
    own = [name for board, name in (_door_members.board_ids_of(who) or ()) if board in held]
    return own[0] if len(own) == 1 else ""


def _href(row: dict, board: str, own: str, shell: bool = False) -> str:
    """Where a row goes, "" for one with no page (it is drawn greyed). `board` is `_board`'s; with none, a page drawn for one board only opens the person's `own`. Chat is `CHAT` for everyone; Shell is the person's own machine when `shell` says they have one (routes/user_shell.py)."""
    if row["id"] == "chat":
        return CHAT
    if row["id"] == "shell" and shell:
        return _shell.PREFIX
    if row["kind"] == "screen":
        return _chrome._at(PATH + row["id"])
    if row["id"] not in _VIEWS:
        return ""
    path, one_board = _VIEWS[row["id"]]
    if not _links.enabled():
        return _ui.under(path)
    to = board or (own if one_board else "")
    if to:
        return path + "?board=" + quote(to, safe="")
    return _links.ROOT if one_board else path


def _here(request: Request) -> str:
    """The id of the row the request's page is, "" for a page that is no row's."""
    if request.url.path == CHAT:
        return "chat"
    head, _, last = request.url.path.rstrip("/").rpartition("/")
    if head.endswith(PATH.rstrip("/")):
        return last
    return next((rid for rid, (path, _one) in _VIEWS.items() if path == "/" + last), "")


def _account(who: str) -> dict:
    """What the menu's account row shows and where it sends: the person's address and name, sign out, and the language's save address on each server that draws their pages (the root's and each of their boards')."""
    theirs = ["/" + quote(name, safe="") + "/prefs/lang" for name, _label in (_door_members.boards_of(who) or ())]
    return {"email": who, "name": _links.account_name(who) or _i18n.t("boards.account"), "out": _links.LOGOUT, "saves": ["/prefs/lang", *theirs]}


def put(request: Request, resp, lang: str):
    """`resp` with the menu in front of the page's frame and its button in the page's header, for a whole page a browser opens for a member without sala; any other answer as it is (a fragment, a frame's load, a script's
    fetch, a refusal). A page that cannot be changed is served as it was, never refused for it."""
    try:
        if (request.method != "GET" or not isinstance(resp, HTMLResponse) or resp.status_code != 200 or getattr(resp, "_ss_fragment", False)
                or not str(resp.media_type or "").startswith("text/html") or request.url.path.startswith(_SIGN_IN_PAGES)
                or not _signin._ui_opened_as_page(request) or not (who := member(request))):
            return resp
        page = bytes(resp.body).decode("utf-8")
        if _chrome.LAYOUT not in page or _HEADER not in page:
            return resp
        board = _board(request, who)
        own = _own_board(who)
        shell = _shell.has_shell(who)
        with _i18n.use(lang):
            from stackshot.web.ui import render as R      # at the call, as `_soon` does
            button, menu = _menu.draw(lambda row: _href(row, board, own, shell), _account(who), R.icon_href("favicon.svg"), _here(request))
        page = _OLD_SIGN_OUT.sub("", _ACCOUNT_TITLE.sub("", page, count=1), count=1)
        resp.body = page.replace(_chrome.LAYOUT, menu + _chrome.LAYOUT, 1).replace(_HEADER, _HEADER + button, 1).encode("utf-8")
        resp.headers["content-length"] = str(len(resp.body))
    except Exception as e:  # noqa: BLE001
        print(f"member menu not put in: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    return resp


async def not_set_up(request: Request) -> Response:
    """`GET /not-set-up/<row>`: the row's name and that it is not set up yet and comes with the person's own machine. For a member without sala only; the owner, an unknown row and, under a
    board's address, a person who is no member of that board get the one refusal, and a signed-out browser goes to the sign-in."""
    own = request.scope.get("board_own_address")
    if own or not _signin._ui_person(request):
        if (guard := _signin._ui_guard(request)) is not None:
            return guard
    if request.path_params["row"] in _menu.ADMIN_ONLY:      # refused to everyone here (the admins have sala's own screens), and each non-admin's ask is logged
        who = _signin._ui_person(request) or ""
        if not (who and _members.is_instance_admin_email(who)):
            _admin.log_refusal(who, request.path_params["row"])
        return _mb.refused(request, missing=True, headers=_NO_STORE)
    row = next((r for r in _menu.rows() if r["kind"] == "screen" and r["id"] == request.path_params["row"]), None)
    if row is None or not member(request):
        return _mb.refused(request, missing=True, headers=_NO_STORE)
    return await _soon(request, row)


async def chat(request: Request) -> Response | None:
    """`GET /chat` for a member without sala: the root address answers the not-set-up chat page, and the own personal board's `/<board>/chat` is a 302 to it. None for everyone else and on every other
    board's address, which answer as they did (routes/push_redirects.py)."""
    if not (who := member(request)):
        return None
    if not request.scope.get("board_own_address"):
        return await _soon(request, next(r for r in _menu.rows() if r["id"] == "chat"))
    own = _own_board(who)
    if not own or own != _links.resolve_board(request):
        return None
    return RedirectResponse(CHAT, status_code=302, headers=_NO_STORE)


async def _soon(request: Request, row: dict) -> Response:
    """The page that says `row` is not set up yet."""
    mine = bool(_signin._ui_email(request))

    def page() -> str:
        from stackshot.web.ui import render as R
        name = _menu.label(row)
        head, _board_drawn = _mb._head(html.escape(name))
        frame = (R._frame_open(pinned=False)
                 + f'<header class="top"><div class="hbar"><p class="site"><a href="{R._landing()}"><img class="logo" src="{R.icon_href("favicon.svg")}" alt="" aria-hidden="true">stackshot</a></p></div></header>')
        if not mine:      # no member of this server's board: its address is in no address of the page
            head, frame = _links.rootward(head), _links.rootward(frame)
        return head + frame + f'<h1>{html.escape(name)}</h1><p>{html.escape(_i18n.t("menu.soon", name=name))}</p></main></div>' + R._THEME_JS + "</body></html>"
    return HTMLResponse(await _timing.in_thread(page), headers=_NO_STORE)


def register(mcp) -> None:
    mcp.custom_route("/not-set-up/{row}", methods=["GET"])(not_set_up)      # a literal path: tests/read_only_scenario.py reads each route's declared methods from this line
