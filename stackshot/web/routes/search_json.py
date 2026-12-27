"""search_json.py (web/routes): `GET /search.json?q=<words>[&limit=N]`, the search of /search as data over every board the signed-in person is on, and `GET /frontdoor/search`, the read one board's server
makes of another for it (web/search_json.py holds both halves; docs/client-contract.md says the shape).

`/search.json` takes the browser's sign-in cookie, or the sala app's cookie on the check of app_root_session.py, and answers 401 without either, never a redirect (503 while sala cannot be reached to check the app's cookie). `/frontdoor/search` takes the front door's two checks and a listed member (door_home.member_of), and exists
only on a board that checks a front door's identity."""
from __future__ import annotations

import sys
from functools import partial
from typing import Any

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse, PlainTextResponse, Response

from stackshot.core import behind_door_members as _members
from stackshot.core import behind_door_settings as _door_settings
from stackshot.core import store as _store
from stackshot.service import member_scope as _scope
from stackshot.web import app_root_session as _app_root
from stackshot.web import board_home as _board_home
from stackshot.web import i18n as _i18n
from stackshot.web import sala_owner as _sala
from stackshot.web import search_json as _sj
from stackshot.web import uiprefs as _uiprefs
from stackshot.web.auth import signin as _signin
from stackshot.web.routes import door_home as _home
from stackshot.web.routes import my_boards_links as _links

_NO_STORE = {"Cache-Control": "no-store"}


def _own(q: str, limit: int, viewer: str) -> dict[str, Any]:
    from stackshot.web.ui import render as R
    return _sj.own(R.Board(str(_store.STORE)), q, limit, _sj.held_viewer(viewer))


async def search_json(request: Request) -> Response:
    q, limit = _sj.query_of(request.query_params.get("q")), _sj.limit_of(request.query_params.get("limit"))
    shell = _links.enabled()
    opened = _signin._ui_open() or _signin._auth_mode() == "off"
    who = "" if opened else _signin._ui_signed_address(request) if shell else _signin._ui_email(request)
    lang = _i18n.current()
    if not who and not opened:      # the sala app's webview holds its own cookie and no session: its owner is answered in their own language
        who = await _app_root.owner_of(request)
        if who is None:      # not a 401: the app reads that as a sign-out
            return PlainTextResponse("sala did not answer", status_code=503, headers={**_NO_STORE, "Retry-After": str(_sala.RETRY_AFTER_SECONDS), _sala.UNREACHABLE_HEADER[0]: _sala.UNREACHABLE_HEADER[1]})
        if who:
            chosen = _uiprefs.lang_of(who)
            lang = _i18n.norm(chosen) if chosen != _i18n.DEFAULT else chosen
    if not (opened or (who and (not shell or _members.listed(who)))):
        return PlainTextResponse("signed out: open the board in the browser to sign in again", status_code=401, headers=_NO_STORE)
    own = partial(_own, viewer=who or _signin._ui_email(request))      # an open board asks no sign-in, and judges a member who has one by it
    # The app's cookie makes no session, so nothing above has said who reads: an admin of the instance keeps the links.
    with _i18n.use(lang), _board_home.use_links_open(_board_home.links_open() or bool(who) and not _scope.restricted(who)):
        got = await (_sj.every_board(who, own, q, limit) if shell else _sj.this_board(own, q, limit))
    return JSONResponse(got, headers=_NO_STORE)


def register_door(mcp: Any) -> None:
    """Add `/frontdoor/search` when this board checks a front door's identity; any other board has no such route."""
    if not _door_settings.settings().identity:
        return

    async def found(request: Request) -> Response:
        try:
            who, refused = await _home.member_of(mcp, request)
            if refused is not None:
                return refused
            q, limit = _sj.query_of(request.query_params.get("q")), _sj.limit_of(request.query_params.get("limit"))
            lang = _i18n.norm(request.query_params.get("lang", ""))

            def search() -> dict[str, Any]:
                with _i18n.use(lang), _board_home.use_links_open(_scope.opens_sessions(who)):
                    return {"total": 0, "results": [], "building": False} if _sj.problem_of(q) else _own(q, limit, who)
            return JSONResponse(await run_in_threadpool(search), headers=_NO_STORE)
        except Exception as e:  # noqa: BLE001  (a read that failed says so and nothing more)
            print(f"search read failed: {e.__class__.__name__}", file=sys.stderr, flush=True)
            return JSONResponse({"error": "unavailable"}, status_code=503, headers=_NO_STORE)

    mcp.custom_route(_sj.PATH, methods=["GET"])(found)
