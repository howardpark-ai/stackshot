"""my_boards.py (web/routes): the person's boards at `/`.

`GET /`, signed in, on a board that reads its members from the front door's file: the all-boards view (web/all_boards_view.py: the totals, the compact list of boards, one merged Your move, a section per board; what each board
holds is read by web/all_boards.py, only for boards the file lists for the person), one board or several (it never jumps to a board), none is one sentence and no board name. A board that reads no members file, and one whose browser sign-in is left to the edge (`[auth] ui_open`), answers `/` with its home, as ever.
The one renderer draws the page for any scope, always at `/`: every board of the person's, `/?board=a` one board, `/?board=a,b` a combination. A chip filters in place and never changes the path; this server's own bare address `/<name>` (also `/<name>/`, the mark BoardAddress puts on the request) is a redirect to `/?board=<name>`, after its sign-in and membership check, and the board's other addresses under `/<name>/` are as before. A board the person is not on and a board there is none of get the same 404 as BoardAddress gives (`not_found`).
A page that shows boards keeps itself current (web/landing_live.py): its event stream says when it changed, and it swaps the changed parts in place, or shows the home's "newer board" notice while the home's busy guard holds.
The Closed card of these pages opens the review (`closed_href`): plain `GET /closed` when the page shows all of the person's boards (one shell, no board in the address), `GET /closed?board=a` for one board, `GET /closed?board=a,b` for a subset, kept in the query as `/` keeps it (`closed_review`, the Closed page's New and Last 14 days sections with each board nested in them). `GET /boards` is an alias that sends the browser to `/`.

Which server answers: the board server at the root address, the one whose sign-in cookie the browser holds. The front door's app never sees a browser (the proxy sends it only /mcp, with an identity
header made from a bearer token), so the caller is known from the board's own session, and the boards are those the front door's members file lists for that sign-in address
(`behind_door_members.boards_of`, read at each request by file stamp: a member taken off a board is gone from the next request, in a session that is still open). Nothing else is read: never this board's store,
so a person sees no text that names a board they are not on.

The answer is read only: no store write (all_boards.py keeps each board's counts in the state folder), no cookie renewal, and `no-store` on every answer at `/`. Each row is a link to the board's home (this server's own board: its address here, `/index.html`
until `[web] path_prefix` names it; another board: `/<address>/`) labelled with the board's one name (the same as the address in the link). Every text is escaped as it is put in."""
from __future__ import annotations

import functools
import html
import json
import re
from typing import Callable
from urllib.parse import quote

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import HTMLResponse, PlainTextResponse, RedirectResponse, Response

from stackshot.web import page_title as _pt
from stackshot.core import behind_door_settings as _door
from stackshot.core import behind_door_members as _door_members
from stackshot.core import config as _cfg
from stackshot.core import members as _core_members
from stackshot.web import i18n as _i18n
from stackshot.web import all_boards as _all_boards
from stackshot.web import all_boards_view as _view
from stackshot.web import home_rows as _rows
from stackshot.web import landing_live as _live
from stackshot.web import live as _push
from stackshot.web import uiprefs as _uiprefs
from stackshot.web import requestlog as _requestlog
from stackshot.web import legacy_redirect as _legacy
from stackshot.web import ui as _ui
from stackshot.web.ui import brief_assets as _brief, colortool as _ct, explain as _xp
from stackshot.web.auth import signin as _signin
from stackshot.web.routes.my_boards_links import (      # noqa: F401  the moved names, still read as `my_boards.<name>` by the renderers, the routes and the tests
    PATH, ROOT, LOGOUT, LOGIN, _HEADERS, enabled,
    account_title,
    account_name, _scope_href, closed_of, closed_href,
    home_href, closed_of_in, own_name, own_closed, own_view, page_at,
    _SENT, render_read, bare_item, item_at, own_item, shell_item, unprefixed_item, item_page_at, item_redirect, canvas_at, canvas_redirect,
    full_redirect, named_boards, resolve_board, needs_board, sent_at, own_home, is_own_scope, elsewhere, before_move,
    log_board_page, rootward,
)
from stackshot.core import timing as _timing


def _row(name: str, title: str) -> str:
    return '<li><a href="' + html.escape(_scope_href(name), quote=True) + '">' + html.escape(title) + "</a></li>"


def _own(name: str) -> bool:
    """Whether this server serves the board `name` (its id or its address): its rows are drawn here, every other board's are placed from that board's own server."""
    return name in (_door.settings().board, _door_members.own_address())


def canvas_view(request: Request, scope: tuple[str, ...]) -> Response:
    """`GET /?board=<name>&canvas=<n>[&v=<id>]`, for a person the sign-in and the board list have let in: the canvas's bar and its one sandboxed frame (ui/canvas.py `shell` with `in_shell`), the same page the old shell address
    drew, at the `/` shell. The page's bytes are never here: the frame's address is the canvas's raw path under the board's name, which keeps its own headers (web/canvas_guard.py). This server's own board is drawn here. Another board of
    the person's keeps its canvases in its own server, not this one: a well-formed number (and version) is one 302 to that board's own address with `?at=board`, the mark `canvas_redirect` there reads as "draw it here" so it never comes
    back, and that server tells a canvas it lacks as the old address does. No board named, a malformed number or version, a name that is none of the person's, and any other board for a render cookie (it opens its own board's pages only) are the one 404 `root` gives."""
    from stackshot.service import canvas as _canvas
    from stackshot.web.routes import canvas as _routes_canvas
    from stackshot.web.ui import canvas as _ui_canvas
    if elsewhere(scope) and not render_read(request):      # a board of the person's that another server holds: its store is there, so the page is drawn at that board's own address (`canvas_redirect` draws it there and does not come back)
        n, v = request.query_params.get("canvas") or "", request.query_params.get("v") or None
        if not re.fullmatch(_canvas.NUMBER, n) or (v is not None and _canvas.version_time(v) is None):
            return not_found(request)
        return RedirectResponse(f"/{quote(scope[0], safe='')}/canvas/{n}" + (f"/versions/{v}" if v else "") + "?at=board", status_code=302, headers=_HEADERS)
    if scope != (resolve_board(request),):
        return not_found(request)
    got = _routes_canvas.lookup(request.query_params.get("canvas") or "", request.query_params.get("v") or None)
    if got is None:
        return not_found(request)
    from stackshot.web.ui import item_words as _item_words
    with _item_words.reading(request.cookies):      # an item switched to its original takes its canvas with it
        return HTMLResponse(_ui_canvas.shell(got[0], got[1], in_shell=True), headers=_HEADERS)


def view_redirect(request: Request, path: str) -> Response | None:
    """The answer of a board view (`/projects`, a project page `/<page key>`; `/audits` and `/runners` are account views, see `account_redirect`) that is not the page itself, on a server that offers the shell; None where the page is drawn. `GET /<board><path>` (the mark BoardAddress puts on the
    request) is a 302 to `<path>?board=<board>`, which carries no mark, so it never comes back; `<path>?board=<name>` is this server's board's own view alone, so a name that is not this board's is the one 404 `root`
    gives. With no `board=` the request named no board and none is picked: a 302 to `/`, every board (`needs_board`)."""
    if not enabled():
        return None
    if request.scope.get("board_own_address"):
        if request.query_params.get("at") == "board" or render_read(request):      # `at=board`: the root's server sent the person here for a board it does not hold (`elsewhere_view`), never sent back; a render cookie reads the board's own page (my_boards_links.render_read)
            return None
        return RedirectResponse(own_view(path), status_code=302, headers=_HEADERS)
    return needs_board(request)


def account_redirect(request: Request, path: str) -> Response | None:
    """The answer of an account view (`/runners`, `/audits`) that is not the page itself, on a server that offers the shell; None where the page is drawn. These pages belong to the account, not to a board, so no board is ever picked
    for them: `GET /<board><path>` (the mark BoardAddress puts on the request) and `<path>?board=<name>` (any name, in any list) are a 302 to the plain `<path>`, which carries neither, so it never comes back. A blank `board=` names none."""
    if not enabled():
        return None
    if request.scope.get("board_own_address") or _legacy.names_boards(request.url.query):
        return RedirectResponse(path, status_code=302, headers=_HEADERS)
    return None


def admin_chips(request: Request, mark: bool = True) -> str:
    """The header of a board view drawn in the `/` shell (Projects, a project's page, Search): the row of the person's boards, this server's board marked, each chip the board's home in the shell (`/?board=<name>`), which `page_header` draws under
    the account title in place of the board's own title and ▾ menu. '' where this server offers no shell (the page keeps the board's own header) or the person's boards are not known."""
    who = _signin._ui_signed_address(request) if enabled() else None
    boards = (_door_members.boards_of(who) or ()) if who else ()
    if not boards:
        return ""
    named = resolve_board(request) if mark else ""      # the chip marked is the board the request named, none for a request that named none and on an item's page (`mark=False`: its board is where it lives, not a filter)
    return _view.chips([n for n, _t in boards], _scope_href, (named,) if named else ())


def closed_redirect(request: Request) -> Response:
    """The answer to `GET /<board>/closed` (the mark BoardAddress puts on the request) on a server that offers the shell: a 302 to `/closed?board=<board>`, or to `/closed` with the query it came with when that
    names boards (`/<board>/closed?board=a,b`). The target carries no mark, so it never comes back here. Only the board's own address gets here (`/closed` at the root is every board)."""
    q = request.url.query
    return RedirectResponse("/closed?" + q if _legacy.names_boards(q) else own_closed(), status_code=302, headers=_HEADERS)


def closed_back(request: Request) -> str:
    """Where the 303 after a Clear goes: the Closed page the form was posted from (the browser's Referer, which the Closed page sends to its own origin only), kept with its boards and its page: plain `/closed` (or
    `/closed?page=2`) for all of the person's boards, `/closed?board=a,b` or `/closed?board=a&page=2` for a subset; plain `/closed` when the request carries no such page. Built here from the names and the page
    number alone, so it always starts with `/closed`."""
    from urllib.parse import parse_qs, urlsplit
    try:
        ref = urlsplit(request.headers.get("referer") or "")
        q = parse_qs(ref.query)
    except ValueError:
        return "/closed"
    if ref.path != "/closed":
        return "/closed"
    names = [n for v in q.get("board", []) for n in v.split(",") if n]
    who = _signin._ui_signed_address(request)
    every = [n for n, _t in (_door_members.boards_of(who) or ())] if who else []
    base = closed_href(names, every) if names else "/closed"
    page = (q.get("page") or [""])[0]
    return base + (("&" if "?" in base else "?") + f"page={page}" if page.isdecimal() and len(page) < 9 and page != "1" else "")


def _keep_scope(scope: tuple[str, ...]) -> str:
    """The script that keeps the chip the person is on (`a,b`, "" for all) in this browser. An item's page reads it for its links home (ui/brief.py) and never writes it."""
    return f"<script>(function(s){{try{{sessionStorage.setItem('ssScope',s);localStorage.setItem('ssScope',s)}}catch(e){{}}}})({json.dumps(','.join(scope))})</script>"


@_timing.timed("draw", cpu=True)
def page(boards: tuple[tuple[str, str], ...], member: bool = False, reads: list | None = None, scope: tuple[str, ...] = (), closed: bool = False) -> str:
    """The list in the shared page shell (head, fonts, colors) and the one page frame every page has: header, content, side panel. What the frame holds of THIS board (its search box, its panel's sections, its address
    in the scripts) is drawn only for `member`, a person of this board (the home page's own check, `_signin._ui_email`); anyone else, a person of another board or of none, gets the same frame with nothing of this
    board in it: the account's title, no search box, a panel with no sections. The header's count cards add up every board of the page's scope (`all_boards.totals`) and the row of board links sits under them.
    `scope` names the boards the page shows (none: every board of the person's)."""
    with _core_members.held():
        return _page(boards, member, reads, scope, closed, functools.cache(_own))      # `_own` is asked for every row: one read of the board's address for each board's name


def _page(boards: tuple[tuple[str, str], ...], member: bool, reads: list | None, scope: tuple[str, ...], closed: bool, _own: Callable[[str], bool]) -> str:
    from stackshot.web.ui import render as R
    title = html.escape(_i18n.t("boards.closed.title" if closed else "boards.title"))      # `closed`: the review of a combination (closed_review), the same page with a body of its own
    named = len(boards) > 1     # a person on several boards: the title names what the chips select (`all`, the one board, or the combination), once, and the ▾ menu holds the account alone (a person on one board keeps the instance's title and the board's tag)
    label = ", ".join(scope) if scope else _i18n.t("boards.all")
    name = scope[0] if len(scope) == 1 else ""      # the one board the page shows; none or several is a page of no board
    head, board = _head(_i18n.t("boards.closed.title") if closed else "" if name else _i18n.t("boards.title"), name, brief=bool(reads and boards))      # the brief's width script goes with the rows it opens from (the all-boards view)
    board.no_board = not member or not is_own_scope(scope)      # a page that names not exactly this board (or is for someone who is no member of it) draws no search over, and no Projects of, one board
    top = ""
    tail = live = conn = panel = ""
    cards = chips = ""
    view = "/closed" if closed else ROOT      # the path the chips keep: the Closed review's chips stay on /closed, the home's on /
    heading = ", ".join(scope) if named and scope else ""
    if reads and boards:      # the all-boards view: the rows every board of the scope draws for the person (all_boards.py, all_boards_view.py)
        cards = board.home_counts(totals=_view.totals(reads), closed_href=closed_href(list(scope) or [n for n, _t in boards], [n for n, _t in boards]),
                                  home_href=home_href(list(scope) or [n for n, _t in boards], [n for n, _t in boards]) if closed else "")
        chips = _view.chips([n for n, _t in boards], lambda n: _scope_href(n, view), scope, _view.totals_tip(reads), view)
        body = board.sent_notes_html(prefix=None if member else "") + (_view.closed_body(reads, _own, closed_of_in([n for n, _t in boards]), board.when) if closed else _view.body(reads, _own, board.when, heading))
        tail = _keep_scope(scope) + R.row_scripts(f"<script>{R._brief.JS}</script>") + (f"<script>{R._LANDED_JS}</script>" if closed else "")      # an item's title opens the side panel here, on any board's row (ui/brief_assets.py); the Closed page's own script: Clear, Clear all and Undo in place, each post to the board its form names
        panel = R._brief.panel_html(next((r.name for r in reads if _own(r.name)), ""))      # the name this server's own rows' links carry (a page of other boards only has none: every row is placed and names its board)
        conn = _live.banner(board.when(board.now))
    else:
        body = f"<h1>{title}</h1>" + ("<ul>" + "".join(_row(n, t) for n, t in boards) + "</ul>" if boards else "<p>" + html.escape(_i18n.t("boards.none")) + "</p>")
    if not (member and enabled()):      # the header's ▾ menu has the Sign out item; a person of another board or none, and a server that offers no sign-in, keep the link here
        body += f'<p><a href="{LOGOUT}">{html.escape(_i18n.t("boards.signout"))}</a></p>'
    if conn:      # the page that shows boards keeps itself current (web/landing_live.py)
        live = _live.fingerprint(cards, chips, body) + _live.script()
    if member:
        header = board.page_header(counts=cards or None, chips=chips, chips_css=False, conn=conn, board_tag=label if named else "", board_named=named)
        frame_end = board.panel_tail()
    else:      # `counts` given (never None, which reads this board's) and empty blocks: nothing of this board is read for someone who is no member of it
        header = board.page_header(counts=cards, chips=chips, chips_css=False, conn=conn, account=True)
        frame_end = board.panel_tail(blocks=dict.fromkeys(_uiprefs.PANEL_SECTIONS, ""))
    after = frame_end + panel + ("" if member else _ct.NO_SAVED) + R._FAB_PAIR + R._THEME_JS + R._RELOAD_JS + R._TOTOP_JS + R._BFCACHE_JS + tail + live + '</body></html>'
    if not member:      # the head and the scripts hold this board's address: taken out, the content left as it is
        head, after = rootward(head), rootward(after)
    return head + R._frame_open() + header + body + '</main>' + after


def signed_out_page() -> str:
    """What `/ui/logout` answers once the session is gone: the shared shell, no text of any board, one link back to the sign-in."""
    from stackshot.web.ui import render as R
    title = html.escape(_i18n.t("signout.title"))
    head, _board = _head(_i18n.t("signout.title"))
    return (rootward(head) + R._frame_open(pinned=False) + f'<h1>{title}</h1><p>{html.escape(_i18n.t("signout.text"))}</p>'
            f'<p><a href="{LOGIN}">{html.escape(_i18n.t("signout.again"))}</a></p></main></div>' + R._THEME_JS + '</body></html>')


def _head(page_name: str, board_name: str = "", brief: bool = False):
    """The shared page shell's head (fonts, colors, both themes) titled `page_name` of board `board_name` (web/page_title.py), and the Board that draws the rest. `brief`: the item brief's
    width script too (ui/brief_assets.py HEAD), for a page that draws the brief's panel."""
    from stackshot.core import store as _store
    from stackshot.web.ui import render as R
    board = _rows.kept_board() or R.Board(str(_store.STORE))      # `/` has just loaded the store for its own rows: the same Board draws the page around them
    font_css = str(_cfg.get("instance", "font_css") or "")
    head = (f'<!doctype html><html lang="{html.escape(_i18n.current())}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">'
            f'<meta name="color-scheme" content="light dark"><meta name="robots" content="noindex,nofollow">{_pt.head(page_name, board_name)}'
            + (f'<link rel="stylesheet" href="{html.escape(font_css)}">' if font_css else "")
            + R._THEME_HEAD + R._FOLD_HEAD + R._APP_HEAD + (_brief.HEAD if brief else "") + f'<style>{board._css()}{_view.CSS}</style></head>')
    return head, board


def opens_a_page(request: Request) -> bool:
    """Whether the request is a browser opening a page: what a refusal answers with `refusal_page`, and anything else (a script, a write, a sub-resource) in plain text."""
    return request.method in ("GET", "HEAD") and "text/html" in request.headers.get("accept", "") and _signin._ui_is_navigation(request)


def refusal_page(words: tuple[str, str], status: int = 404) -> Response:
    """A refusal in the board's own look, with a way back to `/`. `words`: the catalog keys of its title and its one sentence."""
    from stackshot.web.ui import render as R
    title, say, link = (html.escape(_i18n.t(k)) for k in (*words, "boards.unknown.link"))
    font_css = str(_cfg.get("instance", "font_css") or "")
    page = (f'<!doctype html><html lang="{html.escape(_i18n.current())}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">'
            f'<meta name="color-scheme" content="light dark"><meta name="robots" content="noindex,nofollow">{_pt.head(_i18n.t(words[0]), inline=True)}'
            + (f'<link rel="stylesheet" href="{html.escape(font_css)}">' if font_css else "")
            + f'<style>{R.Board._css(None)}</style></head>' + R._frame_open(pinned=False)
            + f'<header class="top"><div class="hbar"><p class="site"><a href="/"><img class="logo" src="{R.icon_href("favicon.svg")}" alt="" aria-hidden="true">stackshot</a></p></div></header>'
            + f'<h1>{title}</h1><p>{say}</p><p><a href="/">{link}</a></p></main></div></body></html>')
    return HTMLResponse(page, status_code=status, headers=_HEADERS)


def refused(request: Request, missing: bool = False, headers: dict[str, str] | None = None) -> Response:
    """The one 404 of a page refused on purpose. A browser opening a page gets `refusal_page`; anything else the plain "not found" (`headers` on that one).
    The page's words depend on the language alone, never on who asked or what was asked, so a board or an item that exists and one that does not are answered alike. `missing`: the words for a path under a board's own
    address (a page or an item there is none of), which name no board."""
    if not opens_a_page(request):
        return PlainTextResponse("not found", status_code=404, headers=headers)
    return refusal_page(("notfound.title", "notfound.text") if missing else ("boards.unknown.title", "boards.unknown"))


def not_found(request: Request) -> Response:
    """The one answer for a board the person is not on and a board there is none of: the one BoardAddress gives (web/app.py `_unknown_board`), so `/?board=x` and `/x` tell nothing apart."""
    return refused(request)


def asked(request: Request, boards: tuple[tuple[str, str], ...]) -> tuple[str, ...] | None:
    """The boards `?board=a,b` names, in the file's order: () for no list (every board), None when one name is no board of the person's (a name that is none anywhere, and a board they are not on, alike).
    A `sent` in the query makes `board` the marker of an answer sent from a row (the row's script writes `?sent=..&item=..&board=<name>`), not a scope; the combination the answer was sent from is kept in `scope`, read as `board` is."""
    q = request.query_params
    values = q.getlist("scope" if "sent" in q else "board")      # `?board=a&board=b` is `?board=a,b`; with a `sent` the marker holds `board`, and the combination the page was sent from rides in `scope`
    if not any(values):
        return ()
    names = {n for n in ",".join(values).split(",")}
    return tuple(n for n, _t in boards if n in names) if names <= {n for n, _t in boards} else None


async def root(request: Request) -> Response:
    """`GET /` and `GET /<name>`. On a board with no list (or one whose sign-in is the edge's): the home page, as ever. Else the landing page, drawn by one renderer for any scope: at `/` every board of the
    person's, the one board `?board=a` names, or the combination `?board=a,b` names, all drawn in place; at this board's own address (`/<name>` or `/<name>/`, the mark BoardAddress puts on the request) a redirect to `/?board=<name>`.
    alone. The sentence when the person is on no board."""
    from stackshot.web.routes import board_pages as _bp
    if not enabled() or (render_read(request) and request.scope.get("board_own_address")):      # a render cookie reads the board's own home at `/<name>/`, not its place in the shell (my_boards_links.render_read)
        return await _bp.board_home(request)
    own = bool(request.scope.get("board_own_address"))
    who = _signin._ui_signed_address(request)
    if not who or not _door_members.listed(who):      # no sign-in, or one whose address the file no longer lists on any board (struck out, or taken off the last board): the session has ended, as on every other page
        _ended(who)
        if not _signin._ui_is_navigation(request):
            return PlainTextResponse("signed out: open the board in the browser to sign in again", status_code=401, headers=_HEADERS)
        nxt = _ui.PREFIX + "/" if own else ROOT + ("?" + request.url.query if request.url.query else "")      # the query is kept: a combination survives sign-in (`_safe_next` lets only a path of this origin back)
        return RedirectResponse("/ui/login?next=" + quote(nxt, safe="/"), status_code=302, headers=_HEADERS)
    boards = _door_members.boards_of(who) or ()
    member = bool(_signin._ui_email(request))
    if bare_item(request):      # `?item=<key>` with no board before it is malformed: the one 404, the item is never looked for on a default board
        return not_found(request)
    if own:      # this board's page: this board only, asked in place and nothing else; the id is the one the file lists the person on, else the one answer of a board they are not on
        mine = dict(_door_members.board_ids_of(who) or ())
        bid = _door.settings().board
        if bid not in mine:
            return not_found(request)
        return RedirectResponse(own_item(request) or _scope_href(mine[bid]), status_code=302, headers=_HEADERS)      # the board's bare address is the home filtered to it, not a second page
    if (to := shell_item(request, {n for n, _t in boards})):      # the older `/?item=<board>/<key>`: the item's one address, its full view
        return RedirectResponse(to, status_code=302, headers=_HEADERS)
    scope = asked(request, boards)
    if scope is None:
        return not_found(request)
    if _push.wanted(request):
        return _stream(request, closed=False)
    if "canvas" in request.query_params and "sent" not in request.query_params:      # a canvas opened in the shell: its bar and its one frame, no list of boards
        return canvas_view(request, scope)
    ids = {n: i for i, n in (_door_members.board_ids_of(who) or ())}
    _rows.keep_board()
    reads = await _all_boards.read_all(who, frozenset(ids[n] for n in scope) if scope else None, fresh=_fresh(request), closed_rows=False, session=_signin._ui_session_of(request)) if boards else None      # the boards of the scope, read at once; a board that fails is its own grey section
    if request.query_params.get("part") == "counts":      # the cards an item's page asks for (ui/brief.py `_COUNTS_JS`), whichever board serves that page: this server is the one that can read them all
        return HTMLResponse(await run_in_threadpool(_counts, reads or []), headers=_HEADERS)
    if request.query_params.get("part") == "rows":      # the rows of a state the page was drawn without (ui/static/lazy-rows.js): the same sign-in, boards and reads as the page, this request's own
        which = request.query_params.get("list") or ""
        if which not in _view.LAZY:
            return not_found(request)
        return HTMLResponse(await run_in_threadpool(rows_part, reads or [], which), headers=_HEADERS)
    drawn = await _timing.in_thread(page, boards, member=member, reads=reads, scope=scope)      # off the event loop: the server answers its other requests while the page is built
    return HTMLResponse(drawn, headers=_HEADERS)


def rows_part(reads: list, which: str) -> str:
    """The rows of the state `which`, the ones `page` leaves out for the same reads (all_boards_view.state_rows)."""
    from stackshot.core import store as _store
    from stackshot.web.ui import render as R
    with _core_members.held():
        board = _rows.kept_board() or R.Board(str(_store.STORE))
        own = functools.cache(_own)
        return _view.state_rows(which, reads, lambda n: not own(n), board.when)


def _counts(reads: list) -> str:
    """The header's count cards, the ones `page` draws for the same reads, then the notice of each board whose counts in them are from an earlier read."""
    from stackshot.core import store as _store
    from stackshot.web.ui import render as R
    board = _rows.kept_board() or R.Board(str(_store.STORE))
    return board.home_counts(totals=_view.totals(reads), closed_href="/closed", home_href="/") + _view.notice([r for r in reads if r.data is not None], board.when)


def _fresh(request: Request) -> bool:
    """The page's script has sent an answer (web/landing_live.py, ui/brief_assets.py): another board may have recorded it, which this server's kept reads do not show."""
    return request.headers.get("x-stackshot-fresh") == "1"


def _ended(who: str) -> None:
    """A session that is no member's any more: the rows kept for its address are deleted."""
    if who:
        _all_boards.forget(who)


def _stream(request: Request, closed: bool) -> Response:
    """The landing page's stream (web/landing_live.py): the fingerprint of the page this person would be drawn now, and the panel's state."""
    async def look():
        from stackshot.web.routes import board_pages as _bp
        who = _signin._ui_signed_address(request)
        if not who or not _door_members.listed(who):
            _ended(who)
            return None
        boards = _door_members.boards_of(who) or ()
        scope = asked(request, boards)
        if scope is None:
            return None
        member = bool(_signin._ui_email(request))
        at = request.query_params.get("page", "") if closed else ""
        number = int(at) if len(scope or boards) == 1 and at.isdecimal() and len(at) < 9 else 1
        ids = {n: i for i, n in (_door_members.board_ids_of(who) or ())}

        async def drawn():
            _rows.keep_board()
            reads = await _all_boards.read_all(who, frozenset(ids[n] for n in scope) if scope else None, number, closed_rows=closed, cards=not closed, session=_signin._ui_session_of(request)) if boards else None
            return _live.version(await run_in_threadpool(page, boards, member=member, reads=reads, scope=scope, closed=closed))      # off the event loop, as for a page view

        v = await _push.shared(("landing", who, member, scope, closed, number, _i18n.current()), _live.LOOK_S, drawn)
        key, extra = await _bp.panel_state(request)
        return (v, key), {"v": v, **extra}

    return _push.stream(look)


async def closed_review(request: Request) -> Response:
    """`GET /closed?board=a,b` (routes/ui_api.py landed_page sends it here when the query names boards): the Closed card's page for a combination: the Closed page's New and Last 14 days sections with a sub-section per named board in each
    (all_boards_view.closed_body), a Clear form per close, Clear all per board and Undo, each posting to the board the close belongs to (this server's own `/landed/clear`, another board's `/<name>/landed/clear` at the edge).
    One board is the same page with one section per list, a name that is no board of the person's the one 404 `root` gives, and a person who is signed out gets what `root` gives."""
    who = _signin._ui_signed_address(request)
    if not who or not _door_members.listed(who):
        _ended(who)
        if not _signin._ui_is_navigation(request):
            return PlainTextResponse("signed out: open the board in the browser to sign in again", status_code=401, headers=_HEADERS)
        return RedirectResponse("/ui/login?next=" + quote("/closed" + ("?" + request.url.query if request.url.query else ""), safe="/"), status_code=302, headers=_HEADERS)
    boards = _door_members.boards_of(who) or ()
    scope = asked(request, boards)      # () is plain `/closed`: every board of the person's
    shown = scope if scope else tuple(n for n, _t in boards)
    if scope is None or not shown:
        return not_found(request)
    ids = {n: i for i, n in (_door_members.board_ids_of(who) or ())}
    if _push.wanted(request):
        return _stream(request, closed=True)
    at = request.query_params.get("page", "")      # one board's Last 14 days rows are paged (`?page=2` for a person of one board, `?board=a&page=2`), home_rows.CLOSED_ROWS to a page); a combination shows each board's first
    _rows.keep_board()
    reads = await _all_boards.read_all(who, frozenset(ids[n] for n in scope) if scope else None, int(at) if len(shown) == 1 and at.isdecimal() and len(at) < 9 else 1, fresh=_fresh(request), cards=False, soft=_signin._ui_is_navigation(request), session=_signin._ui_session_of(request))      # the page's own live fetch waits for every board, so it swaps a late one in
    member = bool(_signin._ui_email(request))
    if not member:
        log_board_page(who, "ok", "own_boards_closed")
    drawn = await _timing.in_thread(page, boards, member=member, reads=reads, scope=scope, closed=True)
    _requestlog.note(request, times=_timing.phases())      # the draw's time on the request log's line, so a slow one can be read back
    return HTMLResponse(drawn, headers={**_HEADERS, "Referrer-Policy": "same-origin"})      # same-origin: the Clear forms' 303 returns to this page and its query (`closed_back`)


async def my_boards(request: Request) -> Response:
    """`GET /boards`: the old address of the list, now `/`."""
    if not enabled():
        return PlainTextResponse("not found", status_code=404, headers=_HEADERS)
    return RedirectResponse(ROOT, status_code=302, headers=_HEADERS)


def register(mcp) -> None:
    """Add the alias route, before the catch-all of board_pages (`/` itself is registered there, with `root`). It is always registered and says 404 when `enabled()` is false, so a config change needs no restart."""
    mcp.custom_route("/boards", methods=["GET"])(my_boards)      # the literal address: the read-only suite reads each route's methods from its decorator (PATH is the same text)
