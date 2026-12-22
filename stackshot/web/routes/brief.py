"""brief.py: the route of GET /items/{key}/brief, one item's brief: the short view for deciding (the page itself is ui/brief.py).

The home page's panel reads this same route with a script's fetch (Sec-Fetch-Dest: empty) and is given the article alone; a page load gets the whole page, and in the `/` shell is sent to the item's one address, `/<board>/items/{key}`,
which draws the same page (`drawn`, called by routes/board_pages.py). It is behind the board's sign-in exactly as the item's page is, and takes the same answer box for the viewer;
who may answer is not decided here: the form posts to the item's own answer route (routes/answers.py) with its own gates. A GET writes nothing.

`register(mcp, *, contact_label)` adds the route to the server's `mcp`; it goes before the catch-all."""
from __future__ import annotations

import re

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import HTMLResponse, PlainTextResponse, RedirectResponse, Response

from stackshot.core import members as _members
from stackshot.core import store as _store
from stackshot.github import ghsync as _gh
from stackshot.model.ids import _ITEM_KEY, _item_gid
from stackshot.web.auth import signin as _signin
from stackshot.web.auth.signin import _ui_guard
from stackshot.web.routes import my_boards as _my_boards
from stackshot.web.routes.board_pages import _answer_box
from stackshot.web.ui import item_words, under


_contact_label = None      # the server's own, set by register(); no head draws the owner now, kept so the wiring stays as it was


def _draw(gid: str, box: dict | None, bare: bool = False, chips: str = "", counts_later: bool = False) -> str:
    """The page, or with `bare` its article alone (what the panel reads: the board's header and side panel are drawn for every other reader and thrown away by it). KeyError for an id the store does not hold."""
    from stackshot.web.ui import brief, render
    with _members.held():      # one read of the members for the whole draw, as the home's is
        board = render.Board(str(_store.STORE))
        return brief.article(board, gid, box)[0] if bare else brief.page(board, gid, box, chips=chips, counts_later=counts_later)


def _draw_counts(viewer: str) -> str:
    from stackshot.web import home_rows
    from stackshot.web.ui import brief, render
    data = home_rows.read(viewer)      # the rows and counts the home reads, from the copy it keeps
    return brief.counts(render.Board(str(_store.STORE)), data)


async def counts(request: Request) -> Response:
    """The count cards an item's page asks for after it is drawn (ui/brief.py `_COUNTS_JS`): the home's numbers for the signed-in person. The caller has passed the sign-in."""
    from stackshot.web import home_rows
    viewer = home_rows.viewer_of(_signin._ui_signed_address(request) or "")
    return HTMLResponse(await run_in_threadpool(_draw_counts, viewer), headers={"Cache-Control": "no-store"})


async def item_brief(request: Request) -> Response:
    raw = str(request.path_params.get("key") or "")
    gid = _item_gid(raw) if re.fullmatch(_ITEM_KEY, raw) else ""
    if not gid:
        return PlainTextResponse("no such item", status_code=404)
    at = _gh.href_id(gid)      # one address per item, the item page's: an old form of an id goes to it, the query kept
    if at != raw:
        q = request.url.query
        return RedirectResponse(under(_gh.item_page(at, "/brief")) + (f"?{q}" if q else ""), status_code=301)
    g = _ui_guard(request)
    if g is not None:
        return g
    bare = request.headers.get("sec-fetch-dest") == "empty"      # a script's fetch (the home panel); a page load, a frame or a client that says nothing gets the whole page
    if not bare and _my_boards.enabled() and not _my_boards.render_read(request):      # in the shell the full view is the item's own address
        return _my_boards.full_redirect(request, at)
    if (every := _my_boards.needs_board(request)) is not None:      # an article fetch at a bare `/items/<key>/brief` names no board
        return every
    return await drawn(request, gid, bare)


async def drawn(request: Request, gid: str, bare: bool = False, counts_later: bool = False) -> Response:
    """The item's full view (or with `bare` its article), drawn off the event loop. The caller has passed the sign-in."""
    box = _answer_box(request, _signin._ui_email(request), gid)
    try:
        with item_words.reading(request.cookies):      # the thread the page is drawn in takes the context along
            page = await run_in_threadpool(_draw, gid, box, bare, _my_boards.admin_chips(request, mark=False), counts_later)
    except KeyError:
        return PlainTextResponse("no such item", status_code=404)
    return HTMLResponse(page, headers={"Cache-Control": "no-store"})


def register(mcp, *, contact_label) -> None:
    global _contact_label
    _contact_label = contact_label
    mcp.custom_route("/items/{key}/brief", methods=["GET"])(item_brief)
