"""my_boards.py (web/routes): the person's boards at `/`, and the switcher beside the board's name that every board page carries.

`GET /`, signed in, on a board that reads its members from the front door's file: the all-boards view (web/all_boards_view.py: the totals, the compact list of boards, one merged Your move, a section per board; what each board
holds is read by web/all_boards.py, only for boards the file lists for the person), one board or several (it never jumps to a board), none is one sentence and no board name. A board that reads no members file, and one whose browser sign-in is left to the edge (`[auth] ui_open`), answers `/` with its home, as ever.
The one renderer draws the page for any scope, always at `/`: every board of the person's, `/?board=a` one board, `/?board=a,b` a combination. A chip filters in place and never changes the path; this server's own bare address `/<name>` (also `/<name>/`, the mark BoardAddress puts on the request) is a redirect to `/?board=<name>`, after its sign-in and membership check, and the board's other addresses under `/<name>/` are as before. A board the person is not on and a board there is none of get the same 404 as BoardAddress gives (`not_found`).
A page that shows boards keeps itself current (web/landing_live.py): it polls its own address and swaps what changed in place, or shows the home's "newer board" notice while the home's busy guard holds.
The Closed card of these pages opens the review (`closed_href`): plain `GET /closed` when the page shows all of the person's boards (one shell, no board in the address), `GET /closed?board=a` for one board, `GET /closed?board=a,b` for a subset, kept in the query as `/` keeps it (`closed_review`, the Closed page's New and Last 14 days sections with each board nested in them). `GET /boards` is an alias that sends the browser to `/`.

Which server answers: the board server at the root address, the one whose sign-in cookie the browser holds. The front door's app never sees a browser (the proxy sends it only /mcp, with an identity
header made from a bearer token), so the caller is known from the board's own session, and the boards are those the front door's members file lists for that sign-in address
(`behind_door_members.boards_of`, read at each request by file stamp: a member taken off a board is gone from the next request, in a session that is still open). Nothing else is read: never this board's store,
so a person sees no text that names a board they are not on.

The answer is read only: no store, no write, no cookie renewal, and `no-store` on every answer at `/`. Each row is a link to the board's home (this server's own board: its address here, `/index.html`
until `[web] path_prefix` names it; another board: `/<address>/`) labelled with the board's one name (the same as the address in the link). Every text is escaped as it is put in."""
from __future__ import annotations

import html
import re
from urllib.parse import quote

from starlette.requests import Request
from starlette.responses import HTMLResponse, PlainTextResponse, RedirectResponse, Response

from stackshot.core import behind_door_settings as _door
from stackshot.core import behind_door_members as _door_members
from stackshot.github import ghsync as _gh
from stackshot.model.ids import _ITEM_KEY
from stackshot.web import i18n as _i18n
from stackshot.web import all_boards as _all_boards
from stackshot.web import all_boards_view as _view
from stackshot.web import landing_live as _live
from stackshot.web import legacy_redirect as _legacy
from stackshot.web import ui as _ui
from stackshot.web.ui import brief_assets as _brief, explain as _xp
from stackshot.web.auth import signin as _signin

PATH = "/boards"      # the old address of the list: an alias of `/`, never under a board's prefix (core/board_names.py reserves the name)
ROOT = "/"
LOGOUT = "/ui/logout"      # the sign-in's routes sit at the server's root, never under a board's prefix: a board's own address answers only its members, and a person with no board there needs a way out too
LOGIN = "/ui/login"

_HEADERS = {
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}      # the frame guard adds the framing headers every page leaves with; the page is the shared shell, which holds the scripts and styles the other pages hold, so no stricter policy of its own


def enabled() -> bool:
    """Whether this server offers the page (and so the switcher): its members are the front door's file, and its browser sign-in is its own to ask."""
    return bool(_door.settings().members_file) and not (_signin._ui_open() or _signin._auth_mode() == "off")


_SWITCHER_JS = ("<script>(function(){if(window.__bsw)return;window.__bsw=1;function shut(e){document.querySelectorAll('details.bsw[open]').forEach(function(d){if(!e||!d.contains(e.target))d.open=false})}"
                "document.addEventListener('click',shut);document.addEventListener('keydown',function(e){if(e.key==='Escape')shut(null)})})();</script>")


def signout_row() -> str:
    """The menu's last row, a button in a form that opens the sign-out page (a GET, as the typed address is: the page refuses any other way in). `with_boards` puts the other boards in at the current row and leaves what follows it where it is."""
    return (f'<form class="bso" method="get" action="{LOGOUT}"><button type="submit" class="bmi out" role="menuitem">'
            f'<span class="bmn">{html.escape(_i18n.t("boards.signout"))}</span></button></form>')


ACCT = "\x00acct\x00"      # where the header and the tab title put the signed-in person's name: the page is drawn once for everyone, `with_account` fills it per request


def acct_slot() -> str:
    """The title's name slot as the page is drawn: `ACCT`, the neutral word in the page's language (what shows when no name is known for the person), `ACCT`. `with_account` swaps the whole slot."""
    return ACCT + html.escape(_i18n.t("boards.account"), quote=True) + ACCT


def account_title(src: str) -> str:
    """The landing page's header title, '' when this server offers no sign-in: the logo and `stackshot: <display name>` in one link to `/` (the all-boards home), in the title's own colour like the title of every other
    page. It is not a menu or a button; the way out is the icon button beside the theme and panel buttons (`logout_ui`). No board name and no address is in it; the name is the slot until `with_account` puts the person's in."""
    if not enabled():
        return ""
    return (f'<p class="site acct-n"><a href="/"><img class="logo" src="{html.escape(src, quote=True)}" alt="" aria-hidden="true">'
            f'stackshot: <span class="acct-e">{acct_slot()}</span></a></p>')


_LOGOUT_ICON = ('<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">'
                '<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/><path d="M16 17l5-5-5-5M21 12H9"/></svg>')
_LOGOUT_JS = ("<script>(function(){if(window.__lgd)return;window.__lgd=1;function dlg(){return document.getElementById('logout-dialog')}"
              "document.addEventListener('click',function(e){var t=e.target,d=dlg();if(!d||!t||!t.closest)return;"
              "if(t.closest('#logout-open')){if(d.showModal&&!d.open)d.showModal();return}"
              "if(t.closest('#logout-cancel')){d.close();return}"
              "if(t===d)d.close()})})();</script>")


def logout_ui() -> str:
    """The Log out icon button (for the icon group beside the panel and theme buttons: the same `b ico` button, a tooltip and an aria-label) and the confirm dialog it opens; '' when this server offers no sign-in.
    The dialog is a native modal `<dialog>`: Escape closes it, a click on its backdrop (the dialog element itself; its content is the inner box) and Cancel close it. The sign-out is a GET of `LOGOUT`, as the old
    menu entry was (the page refuses any other way in), made by the form of the confirm button alone: nothing else in the page is bound to it."""
    if not enabled():
        return ""
    e = lambda k: html.escape(_i18n.t(k), quote=True)
    return (f'<button type="button" class="b ico lbtn" id="logout-open" aria-label="{e("boards.signout")}" title="{e("boards.signout")}" aria-haspopup="dialog">{_LOGOUT_ICON}</button>'
            f'<dialog id="logout-dialog" class="lgd" aria-labelledby="logout-q"><div class="lgd-b"><p id="logout-q" class="lgd-q">{e("boards.logout.ask")}</p>'
            f'<div class="lgd-r"><button type="button" class="b" id="logout-cancel">{e("boards.logout.cancel")}</button>'
            f'<form class="lgd-f" method="get" action="{LOGOUT}"><button type="submit" class="b main" id="logout-confirm">{e("boards.signout")}</button></form></div></div></dialog>' + _LOGOUT_JS)


def account_name(who: str) -> str:
    """The name the signed-in person `who` (a sign-in address) is shown by: '' when the file knows none (the caller's slot then shows its neutral word). Never an address: the member's `display_name`, else the
    member's key when that is a name; a name that holds an `@` is dropped."""
    return _door_members.display_name_of(who) if who else ""


_SLOT = re.compile(re.escape(ACCT) + "(.*?)" + re.escape(ACCT), re.S)


def with_account(page: str, who: str) -> str:
    """`page` with each name slot (the header's title and the tab's) replaced by the name of the signed-in person `who`, escaped, or by the slot's own neutral word when no name is known; nobody signed in leaves the neutral word."""
    if ACCT not in page:
        return page
    name = html.escape(account_name(who), quote=True)
    return _SLOT.sub(lambda m: name or m.group(1), page)


def switcher(title: str, rows: bool = True) -> str:
    """The board switcher at the top of every board page, '' when there is no list of boards: a ▾ beside the board's name that opens a menu. Its rows are the person's boards, this board's own row
    marked as the current one (no heading line; the full list stays at `/`, which the menu does not link to). The helper sentence about boards a person is not on yet is the menu's
    tooltip (a title attribute), never a row. The header has no request, so it draws this board's row only; `with_boards` puts the person's other boards in on the way out.
    `rows` False is the menu of a page that draws the chips (the landing page): the chips are that page's one board selector and its title names what they select, so the menu holds Sign out alone,
    named for the account, with no board row and no check; it has no current row, which is also why `with_boards` leaves it as it is."""
    if not enabled():
        return ""
    e = lambda k: html.escape(_i18n.t(k), quote=True)
    if not rows:
        return (f'<details class="bsw"><summary class="bsw-b" aria-label="{e("boards.account")}">&#9662;</summary>'
                f'<div class="bmenu" role="menu">' + signout_row() + '</div></details>' + _SWITCHER_JS)
    title = _door_members.own_name() or title      # the row shows the board's name, as every other row does, never the page title (`stackshot: <name>`) the header is given
    return (f'<details class="bsw"><summary class="bsw-b" aria-label="{e("boards.switch")}">&#9662;</summary>'
            f'<div class="bmenu" role="menu" title="{e("boards.tip")}">'
            f'<a class="bmi cur" role="menuitem" aria-current="true" aria-label="{html.escape(title, quote=True)}, {e("boards.current")}" href="{html.escape(_scope_href(_door_members.own_address() or _door.settings().board), quote=True)}"><span class="bmn">{html.escape(title)}</span>'
            f'<span class="bmc" aria-hidden="true">&#10003;</span></a>' + signout_row() + '</div></details>' + _SWITCHER_JS)


_CURRENT_ROW = re.compile(r'<a class="bmi cur" role="menuitem" aria-current="true"[^>]*>.*?</a>', re.S)


def with_boards(page: str, who: str) -> str:
    """`page` with the switcher's menu listing every board the member `who` (a sign-in address) is on, this board's row (the one marked current) kept where the file puts it. The header is drawn once for
    everyone, so it holds this board's row only; this is put in on the way out of a request that has a signed-in person (as the side panel's order is). The page as it was when the menu is not there, the
    file does not list this board for the person, or their boards cannot be read."""
    m = _CURRENT_ROW.search(page) if who else None
    if m is None:
        return page
    boards = _door_members.boards_of(who) or ()
    mine = (_door.settings().board, _door_members.own_address())
    if not any(a in mine for a, _t in boards):
        return page
    rows = "".join(m.group(0) if a in mine else
                   f'<a class="bmi" role="menuitem" href="{html.escape(_scope_href(a), quote=True)}"><span class="bmn">{html.escape(t)}</span></a>' for a, t in boards)
    return page[:m.start()] + rows + page[m.end():]


def _row(name: str, title: str) -> str:
    return '<li><a href="' + html.escape(_scope_href(name), quote=True) + '">' + html.escape(title) + "</a></li>"


def _own(name: str) -> bool:
    """Whether this server serves the board `name` (its id or its address): its rows are drawn here, every other board's are placed from that board's own server."""
    return name in (_door.settings().board, _door_members.own_address())


def _item_query(request: Request) -> str:
    """`&item=<key>` for a bare board address that asks for an item (`/<name>?item=<key>`), so the redirect to `/?board=<name>` keeps the item the page opens in its brief panel on load; "" for none, a
    key the panel would not take, or an answer's `sent` marker (the panel opens no item then)."""
    q = request.query_params
    k = q.get("item") or ""
    return "&item=" + quote(k, safe="") if k and "sent" not in q and re.fullmatch(_ITEM_KEY, k) else ""


def _scope_href(name: str, base: str = ROOT) -> str:
    """Where a board's chip and header link go: the page `base` (the landing page `/`, or the Closed review `/closed`) scoped to it, `/?board=<name>`. A chip filters in place and never changes the path (the view it is tapped on), for this server's own board and every other alike."""
    return base + "?board=" + quote(name, safe="")


def closed_of(name: str) -> str:
    """Where a board's Closed page is: the `/` shell's own, `/closed?board=<name>`, for this server's board and every other alike (the board's own `/<name>/closed` is a redirect here, `closed_redirect`)."""
    return "/closed?board=" + quote(name, safe="")


def closed_href(names: list[str], every: list[str] | tuple[str, ...] = ()) -> str:
    """Where the Closed card of a page that shows the boards `names` goes: plain `/closed` when `names` are all of the person's boards (`every`), the one shell with no board in its address; `/closed?board=a` for one
    board of several, `/closed?board=a,b` for a subset (`closed_review`), the chip's current selection, kept in the query as `/` keeps it (`/?board=a,b`). Never an in-page anchor."""
    if every and set(names) >= set(every):
        return "/closed"
    return "/closed?board=" + ",".join(quote(n, safe="") for n in names)


def home_href(names: list[str], every: list[str] | tuple[str, ...] = ()) -> str:
    """Where the four section cards of the Closed review go: the `/` shell for the boards `names`, plain `/` when they are all of the person's boards (`every`), else `/?board=a,b`, kept in the query as the chips keep it; the card adds `#<section id>`."""
    if every and set(names) >= set(every):
        return "/"
    return "/?board=" + ",".join(quote(n, safe="") for n in names)


def closed_of_in(every: list[str] | tuple[str, ...]):
    """`closed_of` for a person whose boards are `every`: with one board, that board's Closed page is all of the person's, plain `/closed`."""
    return (lambda name: "/closed") if len(every) == 1 else closed_of


def own_name() -> str:
    """This server's board's name as the `/` shell writes it (`?board=<name>`)."""
    return _door_members.own_address() or _door.settings().board


def own_closed() -> str:
    """This server's board's Closed page in the shell, for a page that has no chip to ask (a board page's Closed card, the 303 after a Clear)."""
    return closed_of(own_name())


def own_view(path: str) -> str:
    """Where this server's board's view `path` (`/audits`, `/runners`, `/projects`) is in the shell: `<path>?board=<name>`, the board a query and never a path. The page itself is drawn by the board's own renderer
    (`view_redirect` sends the old `/<board><path>` here)."""
    return path + "?board=" + quote(own_name(), safe="")


def page_at(key: str) -> str:
    """Where this server's board's project page `key` (`projects/x`) is: `/<key>?board=<name>` in the shell, else under the board's prefix."""
    return own_view("/" + key) if enabled() else _ui.under("/" + key)


_SENT = re.compile(r"[A-Za-z0-9_-]{1,40}")      # an answer's notice code (`decision`, `done`, ...)


def item_at(key: str, sent: str = "") -> str:
    """Where this server's board's item `key` is in the shell: `/?board=<name>&item=<key>`, the board's page with the item's brief open on load (`_item_query`). With the `sent` code of an answer it is where an answer sent from
    a row returns to, `/?sent=<code>&item=<key>&scope=<name>`: the page keeps the board as its scope and names the item in its notice (`asked` reads `scope` once a `sent` is there)."""
    n = quote(own_name(), safe="")
    return f"/?sent={quote(sent, safe='')}&item={quote(key, safe='')}&scope={n}" if sent else f"/?board={n}&item={quote(key, safe='')}"


def item_page_at(key: str) -> str:
    """Where this server's board's item page `key` is: its address in the shell where it is offered, else under the board's prefix."""
    return item_at(key) if enabled() else _ui.under(_gh.item_page(key))


def item_redirect(request: Request, key: str) -> Response | None:
    """The answer of an item's page `/<board>/items/<key>` on a server that offers the shell: a 302 to `item_at` (its `?sent=<code>`, an answer's notice, kept), one hop, to a page that carries no mark and so never comes back. None where
    the page is drawn: no shell, or an address that is not the board's own (`/items/<key>` at the root). Only a GET gets here; the item's `/brief`, `/answer-frame` and every POST are other routes and are never moved."""
    if not enabled() or not request.scope.get("board_own_address"):
        return None
    sent = request.query_params.get("sent") or ""
    return RedirectResponse(item_at(key, sent if _SENT.fullmatch(sent) else ""), status_code=302, headers=_HEADERS)


def canvas_at(number: int | str, version: str | None = None) -> str:
    """Where this server's board's canvas `number` (or its version `version`, an id the canvas store made: digits, `T`, `.`, `Z`) is in the shell: `/?board=<name>&canvas=<n>` (`&v=<id>`), the board url-encoded. The page itself is
    still only the frame's address, the canvas's raw path under the board's name (`canvas_view`)."""
    return f"/?board={quote(own_name(), safe='')}&canvas={number}" + (f"&v={version}" if version else "")


def canvas_redirect(request: Request, number: int | str, version: str | None = None) -> Response | None:
    """The answer of a canvas's shell address `/<board>/canvas/<n>` (or `/versions/<id>`) on a server that offers the `/` shell: a 302 to `canvas_at`, one hop, to a page that carries no mark and so never comes back. None where the
    page is drawn: no shell, or an address that is not the board's own. Called only for a canvas the store has, so a canvas there is none of is the same 404 as before; the raw page, its revision, the JSON and every POST are other
    routes (or refused first) and are never moved."""
    if not enabled() or not request.scope.get("board_own_address"):
        return None
    return RedirectResponse(canvas_at(number, version), status_code=302, headers=_HEADERS)


def canvas_view(request: Request, scope: tuple[str, ...]) -> Response:
    """`GET /?board=<name>&canvas=<n>[&v=<id>]`, for a person the sign-in and the board list have let in: the canvas's bar and its one sandboxed frame (ui/canvas.py `shell` with `in_shell`), the same page the old shell address
    drew, at the `/` shell. The page's bytes are never here: the frame's address is the canvas's raw path under the board's name, which keeps its own headers (web/canvas_guard.py). This server's own board alone; any other name,
    no board named, and a canvas or version the store lacks are the one 404 `root` gives."""
    from stackshot.web.routes import canvas as _routes_canvas
    from stackshot.web.ui import canvas as _ui_canvas
    if scope != (own_name(),):
        return not_found()
    got = _routes_canvas.lookup(request.query_params.get("canvas") or "", request.query_params.get("v") or None)
    if got is None:
        return not_found()
    return HTMLResponse(_ui_canvas.shell(got[0], got[1], in_shell=True), headers=_HEADERS)


def view_redirect(request: Request, path: str) -> Response | None:
    """The answer of a board view (`/audits`, `/runners`, `/projects`, a project page `/<page key>`) that is not the page itself, on a server that offers the shell; None where the page is drawn. `GET /<board><path>` (the mark BoardAddress puts on the
    request) is a 302 to `<path>?board=<board>`, which carries no mark, so it never comes back; `<path>?board=<name>` is this server's board's own view alone, so a name that is not this board's is the one 404 `root`
    gives. With no `board=` the page is drawn as ever."""
    if not enabled():
        return None
    if request.scope.get("board_own_address"):
        return RedirectResponse(own_view(path), status_code=302, headers=_HEADERS)
    q = request.url.query
    if _legacy.names_boards(q) and {n for v in request.query_params.getlist("board") for n in v.split(",") if n} != {own_name()}:
        return not_found()
    return None


def admin_chips(request: Request) -> str:
    """The header of an admin view (Runners, Audits) drawn in the `/` shell: the row of the person's boards, this server's board marked, each chip the board's home in the shell (`/?board=<name>`), which `page_header` draws under
    the account title in place of the board's own title and ▾ menu. '' where this server offers no shell (the page keeps the board's own header) or the person's boards are not known."""
    who = _signin._ui_signed_address(request) if enabled() else None
    boards = (_door_members.boards_of(who) or ()) if who else ()
    if not boards:
        return ""
    return _view.chips([n for n, _t in boards], _scope_href, (own_name(),))


def closed_redirect(request: Request) -> Response:
    """The answer to `GET /<board>/closed` (the mark BoardAddress puts on the request) on a server that offers the shell: a 302 to `/closed?board=<board>`, or to `/closed` with the query it came with when that
    names boards (`/<board>/closed?board=a,b`). The target carries no mark, so it never comes back here."""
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


def page(boards: tuple[tuple[str, str], ...], member: bool = False, reads: list | None = None, scope: tuple[str, ...] = (), closed: bool = False) -> str:
    """The list in the shared page shell (head, fonts, colors), drawn as the search and runners pages draw theirs. The board's own header (title, search) and its side panel are drawn only
    for `member`, a person of THIS board (the home page's own check, `_signin._ui_email`); anyone else, a person of another board or of none, gets the shell with no text of this board. The header's count
    cards add up every board of the page's scope (`all_boards.totals`) and the row of board links sits under the search box; a person with no header gets both at the top of the page.
    `scope` names the boards the page shows (none: every board of the person's)."""
    from stackshot.web.ui import render as R
    title = html.escape(_i18n.t("boards.closed.title" if closed else "boards.title"))      # `closed`: the review of a combination (closed_review), the same page with a body of its own
    tab = f"stackshot: {acct_slot()}" if member and enabled() and reads and boards else title      # the tab reads like the header: `stackshot: <display name>` (with_account fills it)
    named = len(boards) > 1     # a person on several boards: the title names what the chips select (`all`, the one board, or the combination), once, and the ▾ menu holds the account alone (a person on one board keeps the instance's title and the board's tag)
    label = ", ".join(scope) if scope else _i18n.t("boards.all")
    head, board = _head(tab, brief=bool(reads and boards))      # the brief's width script goes with the rows it opens from (the all-boards view)
    top = ""
    tail = live = conn = panel = ""
    cards = chips = ""
    view = "/closed" if closed else ROOT      # the path the chips keep: the Closed review's chips stay on /closed, the home's on /
    heading = ", ".join(scope) if named and scope else ""
    if reads and boards:      # the all-boards view: the rows every board of the scope draws for the person (all_boards.py, all_boards_view.py)
        cards = board.home_counts(totals=_view.totals(reads), closed_href=closed_href(list(scope) or [n for n, _t in boards], [n for n, _t in boards]),
                                  home_href=home_href(list(scope) or [n for n, _t in boards], [n for n, _t in boards]) if closed else "")
        chips = _view.chips([n for n, _t in boards], lambda n: _scope_href(n, view), scope, _view.totals_tip(reads), view)
        body = board.sent_notes_html() + (_view.closed_body(reads, _own, closed_of_in([n for n, _t in boards])) if closed else _view.body(reads, _own, heading))
        tail = R.row_scripts(f"<script>{R._brief.JS}</script>") + (f"<script>{R._LANDED_JS}</script>" if closed else "")      # an item's title opens the side panel here, on any board's row (ui/brief_assets.py); the Closed page's own script: Clear, Clear all and Undo in place, each post to the board its form names
        panel = R._brief.panel_html()
        conn = _live.banner(board.when(board.now))
    else:
        body = f"<h1>{title}</h1>" + ("<ul>" + "".join(_row(n, t) for n, t in boards) + "</ul>" if boards else "<p>" + html.escape(_i18n.t("boards.none")) + "</p>")
    if not (member and enabled()):      # the header's ▾ menu has the Sign out item; a page with no header (a person of another board or none) or no menu (this server offers no sign-in) keeps the link here
        body += f'<p><a href="{LOGOUT}">{html.escape(_i18n.t("boards.signout"))}</a></p>'
    if conn:      # the page that shows boards keeps itself current (web/landing_live.py)
        live = _live.fingerprint(cards, chips, body) + _live.script()
    if not member:
        return head + f'{R._PANEL_BODY_CLOSED}<div id="layout"><main id="top">{conn}{cards}{chips}{body}</main></div>' + panel + _xp.SCRIPT + R._THEME_JS + R._BFCACHE_JS + tail + live + '</body></html>'
    return (head + f'{R._PANEL_BODY}<div id="layout"><main id="top">{board.page_header(counts=cards or None, chips=chips, conn=conn, board_tag=label if named else "", board_named=named)}{body}</main>' + board.panel_tail() + panel
            + R._FAB_PAIR + R._THEME_JS + R._RELOAD_JS + R._TOTOP_JS + R._BFCACHE_JS + tail + live + '</body></html>')


def signed_out_page() -> str:
    """What `/ui/logout` answers once the session is gone: the shared shell, no text of any board, one link back to the sign-in."""
    from stackshot.web.ui import render as R
    title = html.escape(_i18n.t("signout.title"))
    head, _board = _head(title)
    return (head + f'{R._PANEL_BODY_CLOSED}<div id="layout"><main id="top"><h1>{title}</h1><p>{html.escape(_i18n.t("signout.text"))}</p>'
            f'<p><a href="{LOGIN}">{html.escape(_i18n.t("signout.again"))}</a></p></main></div>' + R._THEME_JS + '</body></html>')


def _head(title: str | None, brief: bool = False):
    """The shared page shell's head (fonts, colors, both themes) with `title` already escaped (None: the Board's own, `stackshot: <name>`), and the Board that draws the rest. `brief`: the item brief's
    width script too (ui/brief_assets.py HEAD), for a page that draws the brief's panel."""
    from stackshot.core import config as _cfg, store as _store
    from stackshot.web.ui import render as R
    board = R.Board(str(_store.STORE))
    if title is None:
        title = html.escape(board.title)
    font_css = str(_cfg.get("instance", "font_css") or "")
    head = (f'<!doctype html><html lang="{html.escape(_i18n.current())}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">'
            f'<meta name="color-scheme" content="light dark"><meta name="robots" content="noindex,nofollow"><title>{title}</title>'
            f'<link rel="icon" href="{R.icon_href("favicon.svg")}" type="image/svg+xml">' + (f'<link rel="stylesheet" href="{html.escape(font_css)}">' if font_css else "")
            + R._THEME_HEAD + R._FOLD_HEAD + R._APP_HEAD + (_brief.HEAD if brief else "") + f'<style>{board._css()}{_view.CSS}</style></head>')
    return head, board


def not_found() -> Response:
    """The one answer for a board the person is not on and a board there is none of: BoardAddress's own 404 (web/app.py `_not_found`), made the same way, so `/?board=x` and `/x` tell nothing apart."""
    return PlainTextResponse("not found", status_code=404)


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
    if not enabled():
        return await _bp.board_home(request)
    own = bool(request.scope.get("board_own_address"))
    who = _signin._ui_signed_address(request)
    if not who or not _door_members.listed(who):      # no sign-in, or one whose address the file no longer lists on any board (struck out, or taken off the last board): the session has ended, as on every other page
        if not _signin._ui_is_navigation(request):
            return PlainTextResponse("signed out: open the board in the browser to sign in again", status_code=401, headers=_HEADERS)
        nxt = _ui.PREFIX + "/" if own else ROOT + ("?" + request.url.query if request.url.query else "")      # the query is kept: a combination survives sign-in (`_safe_next` lets only a path of this origin back)
        return RedirectResponse("/ui/login?next=" + quote(nxt, safe="/"), status_code=302, headers=_HEADERS)
    boards = _door_members.boards_of(who) or ()
    member = bool(_signin._ui_email(request))
    if own:      # this board's page: this board only, asked in place and nothing else; the id is the one the file lists the person on, else the one answer of a board they are not on
        mine = dict(_door_members.board_ids_of(who) or ())
        bid = _door.settings().board
        if bid not in mine:
            return not_found()
        return RedirectResponse(_scope_href(mine[bid]) + _item_query(request), status_code=302, headers=_HEADERS)      # the board's bare address is the home filtered to it, not a second page
    scope = asked(request, boards)
    if scope is None:
        return not_found()
    if "canvas" in request.query_params and "sent" not in request.query_params:      # a canvas opened in the shell: its bar and its one frame, no list of boards
        return canvas_view(request, scope)
    ids = {n: i for i, n in (_door_members.board_ids_of(who) or ())}
    reads = await _all_boards.read_all(who, frozenset(ids[n] for n in scope) if scope else None) if boards else None      # the boards of the scope, read at once; a board that fails is its own grey section
    return HTMLResponse(page(boards, member=member, reads=reads, scope=scope), headers=_HEADERS)


async def closed_review(request: Request) -> Response:
    """`GET /closed?board=a,b` (routes/ui_api.py landed_page sends it here when the query names boards): the Closed card's page for a combination: the Closed page's New and Last 14 days sections with a sub-section per named board in each
    (all_boards_view.closed_body), a Clear form per close, Clear all per board and Undo, each posting to the board the close belongs to (this server's own `/landed/clear`, another board's `/<name>/landed/clear` at the edge).
    One board is the same page with one section per list, a name that is no board of the person's the one 404 `root` gives, and a person who is signed out gets what `root` gives."""
    who = _signin._ui_signed_address(request)
    if not who or not _door_members.listed(who):
        if not _signin._ui_is_navigation(request):
            return PlainTextResponse("signed out: open the board in the browser to sign in again", status_code=401, headers=_HEADERS)
        return RedirectResponse("/ui/login?next=" + quote("/closed" + ("?" + request.url.query if request.url.query else ""), safe="/"), status_code=302, headers=_HEADERS)
    boards = _door_members.boards_of(who) or ()
    scope = asked(request, boards)      # () is plain `/closed`: every board of the person's
    shown = scope if scope else tuple(n for n, _t in boards)
    if scope is None or not shown:
        return not_found()
    ids = {n: i for i, n in (_door_members.board_ids_of(who) or ())}
    at = request.query_params.get("page", "")      # one board's Last 14 days rows are paged (`?page=2` for a person of one board, `?board=a&page=2`), home_rows.CLOSED_ROWS to a page); a combination shows each board's first
    reads = await _all_boards.read_all(who, frozenset(ids[n] for n in scope) if scope else None, int(at) if len(shown) == 1 and at.isdecimal() and len(at) < 9 else 1)
    return HTMLResponse(page(boards, member=bool(_signin._ui_email(request)), reads=reads, scope=scope, closed=True), headers={**_HEADERS, "Referrer-Policy": "same-origin"})      # same-origin: the Clear forms' 303 returns to this page and its query (`closed_back`)


async def my_boards(request: Request) -> Response:
    """`GET /boards`: the old address of the list, now `/`."""
    if not enabled():
        return PlainTextResponse("not found", status_code=404, headers=_HEADERS)
    return RedirectResponse(ROOT, status_code=302, headers=_HEADERS)


def register(mcp) -> None:
    """Add the alias route, before the catch-all of board_pages (`/` itself is registered there, with `root`). It is always registered and says 404 when `enabled()` is false, so a config change needs no restart."""
    mcp.custom_route("/boards", methods=["GET"])(my_boards)      # the literal address: the read-only suite reads each route's methods from its decorator (PATH is the same text)
