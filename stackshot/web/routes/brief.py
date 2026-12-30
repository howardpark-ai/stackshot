"""brief.py: the route of GET /items/{key}/brief, one item's brief: the short view for deciding (the page itself is ui/brief.py).

The home page's panel reads this same route with a script's fetch (Sec-Fetch-Dest: empty) and is given the article alone; a shell's fetch of the fragment (X-Sala-Shell, ui/fragment.py) gets the whole page to cut it from; a page load gets the whole page, and in the `/` shell is sent to the item's one address, `/<board>/items/{key}`
(a fetch that names no board is sent to `/<board>/items/{key}/brief` first), which draws the same page (`drawn`, called by routes/board_pages.py). It is behind the board's sign-in exactly as the item's page is, and takes the same answer box for the viewer;
who may answer is not decided here: the form posts to the item's own answer route (routes/answers.py) with its own gates. A GET writes nothing.

`register(mcp, *, contact_label)` adds the route to the server's `mcp`; it goes before the catch-all."""
from __future__ import annotations

import re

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
from stackshot.web.ui import fragment as _fragment, item_words, under
from stackshot.core import timing as _timing


_contact_label = None      # the server's own, set by register(); no head draws the owner now, kept so the wiring stays as it was


@_timing.timed("draw", cpu=True)
def _draw(gid: str, box: dict | None, bare: bool = False, chips: str = "", counts_later: bool = False, framed: bool = False) -> str:
    """The page, or with `bare` its article alone (what the panel reads: the board's header and side panel are drawn for every other reader and thrown away by it). KeyError for an id the store does not hold."""
    from stackshot.web.ui import brief, render
    with _members.held():      # one read of the members for the whole draw, as the home's is
        board = render.Board(str(_store.STORE))
        board.admit_test_item(gid)
        return brief.article(board, gid, box)[0] if bare else brief.page(board, gid, box, chips=chips, counts_later=counts_later, framed=framed)


async def item_brief(request: Request) -> Response:
    raw = str(request.path_params.get("key") or "")
    gid = _item_gid(raw) if re.fullmatch(_ITEM_KEY, raw) else ""
    if not gid:
        return PlainTextResponse("no such item", status_code=404)
    at = _gh.href_id(gid)      # one address per item, the item page's: an old form of an id goes to it, the query kept
    if at != raw:
        q = request.url.query
        return _my_boards.before_move(request) or RedirectResponse(under(_gh.item_page(at, "/brief")) + (f"?{q}" if q else ""), status_code=301)
    g = _ui_guard(request)
    if g is not None:
        return g
    shell = _fragment.wanted(request.headers)      # a shell's fetch of the fragment: a script's fetch too, but the fragment is cut from the whole page, at this address
    bare = not shell and request.headers.get("sec-fetch-dest") == "empty"      # a script's fetch (the home panel); a page load, a frame or a client that says nothing gets the whole page
    if _my_boards.enabled():
        if not bare and not shell and not _my_boards.render_read(request):      # in the shell the full view is the item's own address
            return _my_boards.full_redirect(request, at)
        if not request.scope.get("board_own_address"):      # a fetch for the fragment or the article: the same page at the address that names the board
            return _my_boards.full_redirect(request, at, "/brief")
    return await drawn(request, gid, bare)


async def drawn(request: Request, gid: str, bare: bool = False, counts_later: bool = False) -> Response:
    """The item's full view (or with `bare` its article), drawn off the event loop. The caller has passed the sign-in."""
    with _timing.write("item_panel" if bare else "item_full", request.scope.get(_timing.ARRIVED), _timing.ITEM_PARTS) as timed:
        box = _answer_box(request, _signin._ui_email(request), gid)
        _timing.sign_in_done()
        try:
            with _timing.part("chips"):
                marks = _my_boards.admin_chips(request, mark=False)
            framed = request.headers.get("sec-fetch-dest") == "iframe"      # a shell's frame: only this origin may frame a page (web/frame_guard.py)
            with item_words.reading(request.cookies):      # the thread the page is drawn in takes the context along
                page = await _timing.in_thread(_draw, gid, box, bare, marks, counts_later, framed)
        except KeyError:
            if timed is not None:
                timed.refused = True
            return PlainTextResponse("no such item", status_code=404)
        return HTMLResponse(page, headers={"Cache-Control": "no-store"})


def register(mcp, *, contact_label) -> None:
    global _contact_label
    _contact_label = contact_label
    mcp.custom_route("/items/{key}/brief", methods=["GET"])(item_brief)
