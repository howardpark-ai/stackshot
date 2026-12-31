"""canvas.py (web/routes): the read routes of a canvas (docs/canvas.md).

    /canvas/<n>                       the shell on the current page (on a server that offers the `/` shell, one 302 to `/?board=<board>&canvas=<n>`, routes/my_boards.py `canvas_redirect`; the same bar and frame are drawn there)
    /canvas/<n>/versions/<id>         the shell on one version
    /canvas/<n>/revision              the id of the current page's revision (the hash of its bytes) as plain text, what an open shell asks to learn that a newer one exists
    …/raw after either                the page itself, what the shell's frame loads: the stored bytes, with a default link color and the shared tooltip added where the page needs them (service/canvas_page.py), and a decision block made live in the newest canvas of an item drawn in the panel or item page (`fit=1&decide=1`, service/decision_block.py)

And the list of them, newest updated first (`canvases_list`, drawn by ui/render_panel.py `canvases_html`):

    /canvas                           the list (on a server that offers the `/` shell, `/<board>/canvas` is one 302 to `/canvas?board=<board>`, as the Projects page moves)

All behind the board's sign-in. The shell sends a browser to sign in, as every page does; the page's own address answers a signed-out request with a plain 401, never a redirect, because it is read inside a
frame. GET and HEAD only: creating and editing a canvas through the board is refused (405) until the board takes over from the store the pages come from. What keeps a page apart from the board is the headers
web/canvas_guard.py puts on every answer under these addresses, not anything here."""
from __future__ import annotations

import re
from typing import Any

from fastmcp.exceptions import ToolError
from starlette.requests import Request
from starlette.responses import HTMLResponse, PlainTextResponse, Response

from stackshot.core import store as _store
from stackshot.core import timing as _timing
from stackshot.github import ghsync as _gh
from stackshot.model.ids import _norm_id
from stackshot.service import canvas as _canvas
from stackshot.service import canvas_page as _canvas_page
from stackshot.service import canvas_static as _static
from stackshot.service import canvas_write as _canvas_write
from stackshot.service import request_item as _request_item
from stackshot.service import store as _svcstore
from stackshot.service import translate as _translate
from stackshot.web import canvas_guard as _guard
from stackshot.web import live as _live
from stackshot.web import i18n as _i18n
from stackshot.web.auth.signin import _ui_guard
from stackshot.web.ui import canvas as _ui_canvas, under
from stackshot.web.ui import item_words as _item_words

_METHODS = ["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"]      # every one answered here, so a refusal says why
NOT_YET = "refused: canvases are not created or edited through the board before the cutover; this address reads them"


def _refused(request: Request) -> Response | None:
    if request.method not in ("GET", "HEAD"):
        return PlainTextResponse(NOT_YET, status_code=405, headers={"Allow": "GET, HEAD"})
    return None


def lookup(number: str, version: str | None) -> tuple[dict[str, Any], str | None, dict[str, Any]] | None:
    """The record, the version id (None: the current page) and the page entry `number` and `version` name; None when the number is no canvas number, the id no version id, or the store has no such page (or the canvas no current page yet).
    Shared by these routes and the canvas's view in the `/` shell (routes/my_boards.py `canvas_view`), so both tell a missing canvas the same way."""
    if not re.fullmatch(_canvas.NUMBER, number) or (version is not None and _canvas.version_time(str(version)) is None):
        return None
    rec = _canvas.read(int(number))
    if rec is None or rec["current"] is None:
        return None
    entry = rec["current"] if version is None else next((v for v in rec["versions"] if v["id"] == version), None)
    return None if entry is None else (rec, version, entry)


def _found(request: Request) -> tuple[dict[str, Any], str | None, dict[str, Any]] | None:
    """`lookup` of the number and version the request's path names."""
    return lookup(str(request.path_params.get("n") or ""), request.path_params.get("id"))


def _with_defaults(data: bytes, theme: str = "", fit: bool = False, rec: dict[str, Any] | None = None, static: bool = False) -> bytes:
    """The page as it is served: the stored bytes, the base theme stylesheet (the board's theme when `theme` names it) and where the page needs them a default link color and the shared tooltip (service/canvas_page.py).
    `fit` (the page is drawn in the board's panel, `?fit=1`) adds the script that reports its height. `rec` (the canvas's record, given for the newest canvas of an item drawn in the panel or item page, `&decide=1`,
    and only for its current page) also gives a decision block for the canvas's own item its options to pick and its memo box with the up-arrow send (service/decision_block.py).
    `static` (a page a VM-held key wrote) is given no script, and a policy of its own before anything in it, for a reader that gets the text without the board's headers."""
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return data
    out = _canvas_page.served(text, theme, fit, under(_gh.item_page("")), _ui_canvas.decision_for(rec, text) if rec is not None else None, under(_canvas.PATH + "/"), static=static)
    if static:
        out = _static.with_meta(out)
    return data if out == text else out.encode("utf-8")


def in_language(data: bytes, number: int, entry: dict[str, Any], lang: str, static: bool = False) -> bytes:
    """The `lang` copy of a page that the translator has finished (service/translate.py `canvas_page`), else the stored bytes: a page with no copy yet, or not UTF-8 text, is served as it is. The copy of a
    `static` page is held to the page's own rules (service/canvas_static.py): a model wrote it, so one that does not fit them is not served."""
    try:
        text = data.decode("utf-8")
        ko = _translate.canvas_page(number, entry["sha256"], text, lang)
    except (UnicodeDecodeError, OSError):
        return data
    if ko is None or (static and _static.scan(ko, _canvas_write.board())[0]):
        return data
    return ko.encode("utf-8")


def _shown_to(item_id: Any, viewer: str) -> bool:
    """Whether the item a canvas names is there and is `viewer`'s, alone or with others."""
    if not item_id:
        return False
    try:
        return _request_item.shown_to(_svcstore._load(_norm_id(item_id)), viewer)
    except (ToolError, OSError, ValueError):
        return False


def client_payload(number: str, locale: str = "en", viewer: str = "") -> tuple[int, dict[str, Any]]:
    """`GET /client/canvases/{n}` (routes/client_api.py): the current page of one canvas for a client caller, read only. (status, JSON body): 200 `{number, title, html}` (`locale` ko: the Korean title and page where the translator has them, the English where not), `html` the page as the raw address serves it (`_with_defaults`: the stored
    bytes with the base theme, link color and tooltip where the page needs them; an invalid byte read as U+FFFD, no decision block); 404 for a number that is no canvas number, a canvas the store lacks or one with no current page yet; 500 for a record
    or page file the store holds and cannot read. With a `viewer` (a member's name) a canvas that names no item of theirs (request_item.shown_to) is answered as one the store lacks. The page is the author's own markup: the caller draws it in a sandboxed frame without allow-same-origin, as the board's shell does."""
    n = str(number or "").strip()
    if not re.fullmatch(_canvas.NUMBER, n):
        return 404, {"error": f"no canvas {n[:80]!r}: a canvas is a number"}
    try:
        rec = _canvas.read(int(n))
        entry = None if rec is None else rec["current"]
        data = None if entry is None else _canvas.page(int(n), entry)
    except (_canvas.Unreadable, OSError) as e:
        return 500, {"error": f"canvas {n} cannot be read: {e.__class__.__name__}"}
    if rec is None or entry is None or data is None or viewer and not any(_shown_to(g, viewer) for g in (rec["item"], *(rec.get("also") or []))):
        return 404, {"error": f"no canvas {n}: the store has none, or it has no current page"}
    said = locale in _translate.LANGS
    static = _canvas.vm_written(rec)
    return 200, {"number": int(n), "title": _translate.canvas_title(int(n), rec["title"], locale) if said else rec["title"],
                 "html": _with_defaults(in_language(data, int(n), entry, locale, static) if said else data, static=static).decode("utf-8", errors="replace")}


def _not_found() -> Response:
    return PlainTextResponse("not found", status_code=404)


async def canvas_shell(request: Request):
    """The shell of a canvas or of one of its versions."""
    no = _refused(request)
    if no is not None:
        return no
    g = _ui_guard(request)
    if g is not None:
        return g
    got = _found(request)
    if got is None:
        return _not_found()
    from stackshot.web.routes import my_boards as _mb      # at the call: the route module reads the sign-in
    if (shell := _mb.canvas_redirect(request, got[0]["number"], got[1])) is not None:      # `/<board>/canvas/<n>` is `/?board=<board>&canvas=<n>` in the `/` shell, for a canvas the store has
        return shell
    with _item_words.reading(request.cookies):      # an item switched to its original takes its canvas with it
        return HTMLResponse(_ui_canvas.shell(got[0], got[1]))


async def canvas_list(request: Request):
    """The list of the board's canvases, behind the same guard as one canvas's shell."""
    no = _refused(request)
    if no is not None:
        return no
    g = _ui_guard(request)
    if g is not None:
        return g
    from stackshot.web.routes import my_boards as _mb      # at the call: the route module reads the sign-in
    if (shell := _mb.view_redirect(request, _canvas.PATH)) is not None:
        return shell
    from stackshot.web.ui import render as r2
    chips = _mb.admin_chips(request)
    return HTMLResponse(await _timing.in_thread(lambda: r2.Board(str(_store.STORE)).canvases_html(chips=chips)), headers={"Cache-Control": "no-store"})


async def canvas_raw(request: Request):
    """The page itself: the stored bytes, plus a default link color and the shared tooltip where the page needs them (_with_defaults). No media_type is set on the response, so no pass over the board's own pages (the panel, the language, the standby's banner) touches it."""
    no = _refused(request)
    if no is not None:
        return no
    if _ui_guard(request) is not None:
        return PlainTextResponse("signed out: open the board in the browser to sign in again", status_code=401)
    got = _found(request)
    data = None if got is None else _canvas.page(got[0]["number"], got[2])
    if data is None:
        return _not_found()
    theme = str(request.query_params.get("theme") or "")      # the board's theme, dark or light, when the page is drawn inside the board; anything else is the device's
    fit = request.query_params.get("fit") == "1"      # the board's panel asks for it; the shell's frame and the bare page do not
    static = _canvas.vm_written(got[0])
    asked, lang = request.query_params.get("lang"), _i18n.current()
    if asked != "original" and not (asked == "en" and lang == _translate.LANG):      # a reader gets the copy in their language where there is one; `?lang=original` (for a Korean reader also `?lang=en`) is the page as stored
        data = in_language(data, got[0]["number"], got[2], lang, static)
    decide = fit and not static and got[1] is None and request.query_params.get("decide") == "1"      # the newest canvas of an item, current page, in the board's panel or item page: the only place a block decides
    headers = {"Content-Type": "text/html; charset=utf-8", "Vary": "Cookie", "Cache-Control": "no-store", **({} if static else {_guard.SCRIPTS: "1"})}
    return Response(_with_defaults(data, theme if theme in _canvas_page.THEMES else "", fit, got[0] if decide else None, static), headers=headers)


async def canvas_revision(request: Request):
    """The revision of the current page: the hash of its bytes, as plain text. A signed-out request is a plain 401, as at the raw address (the shell asks from a script, which a redirect would not help)."""
    no = _refused(request)
    if no is not None:
        return no
    if _ui_guard(request) is not None:
        return PlainTextResponse("signed out: open the board in the browser to sign in again", status_code=401)
    got = _found(request)
    if got is not None and _live.wanted(request):
        async def look():
            if _ui_guard(request) is not None:
                return None
            now = _found(request)
            return None if now is None else (now[2]["sha256"], {"rev": now[2]["sha256"]})
        return _live.stream(look)
    return _not_found() if got is None else PlainTextResponse(got[2]["sha256"])


def register(mcp) -> None:
    """Add the routes to the server's `mcp`, before the catch-all of board_pages. Called once."""
    one = _canvas.PATH + "/{n}"
    version = one + "/versions/{id}"
    for path, handler in ((_canvas.PATH, canvas_list), (one, canvas_shell), (version, canvas_shell), (one + "/raw", canvas_raw), (version + "/raw", canvas_raw), (one + "/revision", canvas_revision)):
        mcp.custom_route(path, methods=_METHODS)(handler)
