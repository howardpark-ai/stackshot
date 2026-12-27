"""my_boards_links.py (web/routes): the addresses and the account slot of the `/` shell, the part of routes/my_boards.py that the page renderers and the other routes read.

The address constants (`PATH`, `ROOT`, `LOGIN`, `LOGOUT`), `enabled()` (whether this server offers the shell), the account slot in a page's title (`acct_slot`, `account_title`, `with_account`), the Log out button, and the helpers that say where a board's
views, items, canvases and Closed page are in the shell (`_scope_href`, `closed_href`, `own_view`, `item_at`, ...) and the one-hop redirects to them. Nothing here draws the all-boards page or answers `/`: that is routes/my_boards.py, which names every one of these again
so `my_boards.enabled` and the rest keep working for their callers. This module reads only the front door's settings and members and the sign-in, so an edit to the page or to `root` does not reach the code that imports it."""
from __future__ import annotations

import html
import re
from urllib.parse import quote, urlencode

from starlette.requests import Request
from starlette.responses import RedirectResponse, Response

from stackshot.core import access_log as _access
from stackshot.core import behind_door_settings as _door
from stackshot.core import behind_door_members as _door_members
from stackshot.github import ghsync as _gh
from stackshot.model.ids import _ITEM_KEY
from stackshot.service import canvas as _canvas
from stackshot.web import i18n as _i18n
from stackshot.web import ui as _ui
from stackshot.web.auth import RENDER_COOKIE_MARK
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
    """Whether this server offers the page (and so the shell): its members are the front door's file, and its browser sign-in is its own to ask."""
    return bool(_door.settings().members_file) and not (_signin._ui_open() or _signin._auth_mode() == "off")

ACCT = "\x00acct\x00"      # where the header and the tab title put the signed-in person's name: the page is drawn once for everyone, `with_account` fills it per request


def acct_slot() -> str:
    """The title's name slot as the page is drawn: `ACCT`, the neutral word in the page's language (what shows when no name is known for the person), `ACCT`. `with_account` swaps the whole slot."""
    return ACCT + html.escape(_i18n.t("boards.account"), quote=True) + ACCT


def account_title(src: str) -> str:
    """The landing page's header title, '' when this server offers no sign-in: the logo and `stackshot: <display name>` in one link to `/` (the all-boards home), in the title's own colour like the title of every other
    page. It is not a menu or a button; the way out is the sala app account popup. No board name and no address is in it; the name is the slot until `with_account` puts the person's in."""
    if not enabled():
        return ""
    return (f'<p class="site acct-n"><a href="/"><img class="logo" src="{html.escape(src, quote=True)}" alt="" aria-hidden="true">'
            f'stackshot: <span class="acct-e">{acct_slot()}</span></a></p>')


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
    """This server's board's name as the `/` shell writes it (`?board=<name>`). Read only in this module (tests/no_board_picked_scenario.py lints it): a route takes the board a request named from `resolve_board`, and the link builders
    below run only for a page drawn for a request that named the board."""
    return _door_members.own_address() or _door.settings().board


def panel_board() -> str:
    """This server's board's name for the side panel's script (`data-own` on the panel): the board its rows' item links name, where the board has a members file (the front door's); "" where it has none (no shell, no board name in any address, the panel reads a bare id)."""
    return own_name() if _door.settings().members_file else ""      # not `enabled()`: that asks the sign-in too, and a page of the shell drawn with the sign-in off (a check, a script) still carries board-naming links


def named_boards(request: Request) -> set[str]:
    """The names a request's `?board=` carries (`a,b` and a repeated `board=` alike); blank values name none."""
    return {n for v in request.query_params.getlist("board") for n in v.split(",") if n}


def resolve_board(request: Request) -> str:
    """The one place a request becomes a board: this server's board's name when the request named it, by its address (`/<board>/...`, the mark BoardAddress puts on the request) or by `?board=<name>` alone; "" for a request
    that named no board, or another board than this one's. Nothing else picks: no default, no first of a list, no board remembered from an earlier visit. A page that needs a board and gets "" shows every board (`needs_board`)."""
    if request.scope.get("board_own_address"):
        return own_name()
    return own_name() if named_boards(request) == {own_name()} else ""


def render_read(request: Request) -> bool:
    """True for a request carrying this board's own read-only render cookie, which web/auth/render_cookie.py has checked (known to this board, not revoked, not expired, a page view). Such a request is answered at
    the board's own address, not moved to the `/` shell: the shell is the server at `/` (another board's, with its own cookie file), which refuses this board's cookie."""
    return bool(request.scope.get(RENDER_COOKIE_MARK))


def needs_board(request: Request) -> Response | None:
    """The answer of a page that draws one board's view, for a request that did not name the board by its address, on a server that offers the shell; None where the page is drawn: no shell, or the request names this board (by its
    address, which the page moves to the shell itself, or by `?board=`). A request that names no board is a 302 to `/`, every board, never to one of them; a name that is not this board's is the one refusal `root` gives."""
    if not enabled() or request.scope.get("board_own_address"):
        return None
    named = named_boards(request)
    if not named:
        return RedirectResponse(ROOT, status_code=302, headers=_HEADERS)
    if named == {own_name()}:
        return None
    from stackshot.web.routes import my_boards as _mb      # at the call: the page module imports this one
    return _mb.refused(request)


_ELSEWHERE = ("/projects", "/open", "/search", "/canvas")      # the root views of one board (a project's page is one too): another board's is drawn by that board's own server


def _one_board_view(path: str) -> bool:
    from stackshot.web import legacy_redirect as _legacy
    return path in _ELSEWHERE or _legacy.is_project_page(path)


def log_board_page(who: str, outcome: str, reason: str) -> None:
    """One access-log line an hour per person and reason: a page was opened or refused for `who`, a signed-in person who is no member of this server's board. The line names the member's key, never an address."""
    key = _door_members.member_key_of(who)
    key = "" if "@" in key else key
    if _access.hourly(f"board_page:{who}:{reason}"):
        _access.event("board_page", outcome, actor=key, account=key, board=_door.settings().board, reason=reason)


def elsewhere_view(request: Request) -> Response | None:
    """`GET /projects?board=<name>` (also `/open`, `/search`, `/canvas` and a project's page) for a board of the person's that another server holds: the links that board's pages draw land here, on the server at the root, which holds
    none of its rows. A 302 to the same view at that board's own address with `?at=board`, the mark `view_redirect` there reads as "draw it here", so it never comes back. None for every other request, a board that is not
    the person's among them: that one gets this server's own answer."""
    if not enabled() or request.method not in ("GET", "HEAD") or request.scope.get("board_own_address") or render_read(request):
        return None
    path, named = request.url.path, named_boards(request)
    if len(named) != 1 or named == {own_name()} or not _one_board_view(path):
        return None
    name = next(iter(named))
    who = _signin._ui_signed_address(request)
    if not who or name not in {n for n, _t in (_door_members.boards_of(who) or ())}:
        return None
    if not _signin._ui_email(request):
        log_board_page(who, "ok", "sent_to_board")
    query = urlencode([("at", "board"), *((k, v) for k, v in request.query_params.multi_items() if k not in ("board", "at"))])
    return RedirectResponse(f"/{quote(name, safe='')}{quote(path)}?{query}", status_code=302, headers=_HEADERS)


def not_this_board(request: Request, who: str) -> Response:
    """The answer of a page of this server's board for `who`, listed on other boards only. A root view that names no board goes to `/`, their own boards, as `needs_board` sends a member of this one; everything else is
    refused (`my_boards.refused`), one answer whatever was asked. The canvas list is refused as one canvas is, never sent to `/`."""
    path = request.url.path
    if (enabled() and request.method in ("GET", "HEAD") and not request.scope.get("board_own_address") and not named_boards(request)
            and (path == "/index.html" or (_one_board_view(path) and path != _canvas.PATH))):
        return RedirectResponse(ROOT, status_code=302, headers=_HEADERS)
    log_board_page(who, "refused", "not_a_member")
    from stackshot.web.routes import my_boards as _mb      # at the call: the page module imports this one
    return _mb.refused(request, headers={"Cache-Control": "no-store"})


def rootward(code: str) -> str:
    """`code` (a page's head, frame or scripts, never its content) with this server's board's address taken out of the addresses in it, for a page drawn for a person who is no member of this board: `'/<name>/...'` is
    `'/...'`, the root, where the same routes answer for them, so the page names no board they are not on. As it is on a server with no `[web] path_prefix`."""
    prefix = _ui.PREFIX
    if not prefix:
        return code
    for q in ("'", '"'):
        code = code.replace(f"{q}{prefix}/", f"{q}/").replace(f"{q}{prefix}{q}", q + q)
    return code.replace(prefix.replace("/", "\\/") + "\\/", "\\/")


def own_closed() -> str:
    """This server's board's Closed page in the shell, for a page that has no chip to ask (a board page's Closed card, the 303 after a Clear)."""
    return closed_of(own_name())


def own_view(path: str) -> str:
    """Where this server's board's view `path` (`/projects`, a project's page) is in the shell: `<path>?board=<name>`, the board a query and never a path. The page itself is drawn by the board's own renderer
    (`view_redirect` sends the old `/<board><path>` here). The account's views (`/audits`, `/runners`) pick no board: their address is `path` as it is."""
    if path in ("/audits", "/runners"):
        return path
    return path + "?board=" + quote(own_name(), safe="")


def page_at(request: Request, key: str) -> str:
    """Where project page `key` (`projects/x`) is for a request: `/<key>?board=<name>` in the shell when the request named the board, plain `/` (every board) when it did not, else under the board's prefix."""
    if not enabled():
        return _ui.under("/" + key)
    return own_view("/" + key) if resolve_board(request) else ROOT


_SENT = re.compile(r"[A-Za-z0-9_-]{1,40}")      # an answer's notice code (`decision`, `done`, ...)


def item_at(key: str) -> str:
    """Where this server's board's item `key` is: `/<name>/items/<key>`, its full view. The board in the path says where the item lives and nothing else: following it leaves the home page's board chip as it was
    (the chip is the person's click or a `?board=` they wrote)."""
    return f"/{quote(own_name(), safe='')}{_gh.item_page(quote(key, safe=''))}"


def unprefixed_item(request: Request, name: str) -> str:
    """The path `name` of a catch-all request as the page routes read it. A server with the shell and no `[web] path_prefix` has no BoardAddress, so `<board>/items/...`, the address the links carry, is
    served here: `items/...`, the request marked as BoardAddress marks it. Every other path is `name` as it is."""
    rest = unprefixed_rest(name)
    if not rest:
        return name
    request.scope["board_own_address"] = True
    return rest


def unprefixed_rest(name: str) -> str:
    """`items/...` for the path `<board>/items/...` of this server's board, on a server with the shell and no `[web] path_prefix`; else "" (`unprefixed_item`, and the render cookie's check of the same address)."""
    head, _, rest = name.partition("/")
    if _ui.PREFIX or not f"/{rest}".startswith(_gh.item_page("")) or not enabled() or head != own_name():
        return ""
    return rest


def shell_item(request: Request, names: set[str]) -> str:
    """Where the older address `/?item=<name>/<key>` goes: `/<name>/items/<key>`, for a board `name` of the person's (`names`); "" where `/` itself answers it: an answer's `sent` marker, a board that is not
    theirs, a key that is none, and a script's fetch (Sec-Fetch-Dest: empty): the home's live update reads the address the side panel wrote and needs the home back."""
    q = request.query_params
    name, _, key = (q.get("item") or "").partition("/")
    if "sent" in q or name not in names or not re.fullmatch(_ITEM_KEY, key) or request.headers.get("sec-fetch-dest") == "empty":
        return ""
    return f"/{quote(name, safe='')}{_gh.item_page(quote(key, safe=''))}"


def own_item(request: Request) -> str:
    """Where `/<name>?item=<name>/<key>` (an older item address, its path the board's) goes: `item_at(key)`, `/<name>/items/<key>`, which sets no board chip; "" for any other `item` (a bare key is `_item_query`'s),
    another board's name, a key the panel would not take, or an answer's `sent` marker (the panel opens no item then)."""
    q = request.query_params
    name, _, key = (q.get("item") or "").partition("/")
    return item_at(key) if name == own_name() and "sent" not in q and re.fullmatch(_ITEM_KEY, key) else ""


def bare_item(request: Request) -> bool:
    """True for a `?item=<key>` that names no board (`/?item=2373`, `/<name>?item=a2`): on a server that offers the shell an item's address is `?item=<board>/<key>`, and one without the board is malformed, never read as this
    server's own board's. False for no `item`, an answer's notice (`sent` is there: the item is shown in the notice and nothing is opened, the board is the `board`/`scope` marker) and an address that names a board."""
    q = request.query_params
    if "item" not in q or "sent" in q:
        return False
    return not q.get("item", "").partition("/")[0] or "/" not in q.get("item", "")


def sent_at(request: Request, key: str, sent: str) -> str:
    """Where an answer sent from no page of the shell returns to: the item's full view with its notice (`/<name>/items/<key>?sent=<code>`) when the request named the board, else `/?sent=<code>&item=<key>`: every
    board (a notice, no item opens; the page's script names the board in the link it draws)."""
    if resolve_board(request):
        return item_at(key) + "?sent=" + quote(sent, safe="")
    return f"/?sent={quote(sent, safe='')}&item={quote(key, safe='')}"      # a notice, not an item address: it opens nothing, and the redirect names no board the request did not (the page's script links the item through its own board's name, `data-own`)


def before_move(request: Request) -> Response | None:
    """The sign-in's answer ahead of a redirect from an older page address, where the new one carries the board's name (the shell, or a path prefix): a Location would tell it to someone who may not see the board.
    None where the person may see it, and where the new address names no board: that move stays ahead of the sign-in."""
    return _signin._ui_guard(request) if enabled() or _ui.PREFIX else None


def item_page_at(request: Request, key: str) -> str:
    """Where item page `key` is for a request: `item_at` where the shell is offered, else under the board's prefix."""
    if not enabled():
        return _ui.under(_gh.item_page(key))
    return item_at(key)


def elsewhere(scope) -> bool:
    """True for a page whose scope is exactly one board that is not this server's: its pages and canvases are another server's."""
    return len(tuple(scope)) == 1 and tuple(scope) != (own_name(),)


def is_own_scope(scope) -> bool:
    """True for a page whose scope is exactly this server's board (`/?board=<name>`): the one page of the shell that may draw one board's search and Projects."""
    return tuple(scope) == (own_name(),)


def own_home() -> str:
    """This board's page in the shell, `/?board=<name>`, for a page drawn for a request that named the board."""
    return _scope_href(own_name())


def full_redirect(request: Request, key: str, tail: str = "") -> Response:
    """To `/<board>/items/<key><tail>`, the query kept but `board`; another board's name is the one refusal. A path, never absolute. With no `tail` it is also where `/items/<key>/brief`, the full view's older address, goes."""
    if named_boards(request) - {own_name()}:
        from stackshot.web.routes import my_boards as _mb      # at the call: the page module imports this one
        return _mb.refused(request)
    q = urlencode([(k, v) for k, v in request.query_params.multi_items() if k != "board"])
    return RedirectResponse(item_at(key) + tail + (f"?{q}" if q else ""), status_code=302, headers=_HEADERS)


def item_redirect(request: Request, key: str) -> Response | None:
    """An item's one address on a server that offers the shell is `/<board>/items/<key>`. None there (the page is drawn) and on a server with no shell. `/items/<key>` with no board folder is a 302 to this server's
    board's address, its query kept but `board`; a `board=` naming another board is the one refusal. The `Location` is a path, never absolute: an app that rewrites item links for its own host must stay on that host."""
    if not enabled() or request.scope.get("board_own_address"):
        return None
    return full_redirect(request, key)


def canvas_at(number: int | str, version: str | None = None) -> str:
    """Where this server's board's canvas `number` (or its version `version`, an id the canvas store made: digits, `T`, `.`, `Z`) is in the shell: `/?board=<name>&canvas=<n>` (`&v=<id>`), the board url-encoded. The page itself is
    still only the frame's address, the canvas's raw path under the board's name (`canvas_view`)."""
    return f"/?board={quote(own_name(), safe='')}&canvas={number}" + (f"&v={version}" if version else "")


def canvas_redirect(request: Request, number: int | str, version: str | None = None) -> Response | None:
    """The answer of a canvas's shell address `/<board>/canvas/<n>` (or `/versions/<id>`) on a server that offers the `/` shell: a 302 to `canvas_at`, one hop, to a page that carries no mark and so never comes back. None where the
    page is drawn: no shell, or an address that is not the board's own. Called only for a canvas the store has, so a canvas there is none of is the same 404 as before; the raw page, its revision, the JSON and every POST are other
    routes (or refused first) and are never moved."""
    if not enabled():
        return None
    if not request.scope.get("board_own_address"):
        return needs_board(request)
    if request.query_params.get("at") == "board":      # the `/` shell's server sent the person here for a board it does not hold (`canvas_view`): the page is drawn at this address, never sent back
        return None
    if render_read(request):      # a render cookie reads the canvas page at the board's own address (my_boards_links.render_read)
        return None
    return RedirectResponse(canvas_at(number, version), status_code=302, headers=_HEADERS)
