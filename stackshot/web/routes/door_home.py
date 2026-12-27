"""door_home.py (web/routes): this board's home rows for one person, `GET /frontdoor/home-rows`, the read the all-boards view at the address root makes of each board a person is on.

It is the front door's own way in, for a read: a request carries the same two things a front door's call to the board's MCP endpoint carries (`frontdoor/backend.py`), and the board checks both here as it
does there. The route exists only on a board that checks a front door's identity (`[behind_frontdoor] identity_secret_file`).
  * the signed identity (`behind_door.check`, the same secret, window and refusal sentences as the guard of the MCP path): a request with none, or one that does not verify, is HTTP 403 and the sentence;
  * the board's own bearer check (`mcp.auth.verify_token`, the check `/mcp` makes; none when the board's sign-in is off): a token the board does not take is 401 `invalid_token`;
  * membership, as `oauth._who` asks it of a tool call: the identity must be a member this board's members file lists. A person it does not list is 403 `not_member` and nothing of the board.
The answer is `home_rows.read` for that member (the home drawn for them, in the language the query `lang` names when this board has its catalog, else English): the counts of Your move, On agent, Queued for release and Waiting and each list's first rows, drawn by this board's own row renderer as markup, JSON, `no-store`; with the query `closed=0` the rows of the Closed page are left undrawn and empty, and with `cards=0` the rows of the four home lists (the counts are the same). It reads and writes nothing else, and no
answer holds the token, the secret or the identity. A failure is 503 `unavailable`, with no detail."""
from __future__ import annotations

import sys
from typing import Any

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse, PlainTextResponse, Response

from stackshot.core import behind_door as _door
from stackshot.core import behind_door_settings as _door_settings
from stackshot.core import frontdoor_identity as _ident
from stackshot.core import members as _members
from stackshot.core import timing as _timing
from stackshot.web import board_home as _board_home
from stackshot.web import home_rows as _rows
from stackshot.web import i18n as _i18n

PATH = "/frontdoor/home-rows"
_NO_STORE = {"Cache-Control": "no-store"}


def _bearer(request: Request) -> str:
    h = request.headers.get("authorization") or ""
    return h[len("bearer "):] if h.lower().startswith("bearer ") else ""


async def member_of(mcp: Any, request: Request) -> tuple[str, Response | None]:
    """(the member's key, None) for a request that carries the front door's two checks and a member this board lists; else ("", the refusal to send): 403 and the sentence for no identity or one that does not
    verify, 401 `invalid_token` for a bearer the board does not take, 403 `not_member` for a person the board does not list. The one check of every route of this kind (`home-rows`, `owns`)."""
    res = _door.check(request.headers.get(_ident.HEADER))
    if not res.who:
        return "", PlainTextResponse(res.refusal, status_code=403, headers=_NO_STORE)
    auth = getattr(mcp, "auth", None)
    if auth is not None:
        token = _bearer(request)
        at = await auth.verify_token(token) if token else None
        if at is None:
            return "", JSONResponse({"error": "invalid_token"}, status_code=401, headers=_NO_STORE)
    person = next((p for p in _members.members() if p.declared and p.name == res.who), None)      # the member's key, exactly, as a tool call asks it (oauth._who)
    if person is None:
        return "", JSONResponse({"error": "not_member"}, status_code=403, headers=_NO_STORE)
    return person.name, None


def make(mcp: Any):
    async def home_rows(request: Request) -> Response:
        _timing.page("home_rows")      # a slow answer leaves its line, as a slow page does
        try:
            who, refused = await member_of(mcp, request)
            if refused is not None:
                return refused
            viewer = who if len(_members.members()) > 1 else ""
            page = request.query_params.get("page", "")      # the page of the Last 14 days rows (home_rows.CLOSED_ROWS to a page); anything but a whole number is the first
            lang = _i18n.norm(request.query_params.get("lang", ""))      # the viewer's language, asked by the all-boards page (web/all_boards.py): one this board has a catalog for, else English
            closed_rows = request.query_params.get("closed") != "0"      # "0": the reader's page shows no row of the Closed page (the all-boards home)
            cards = request.query_params.get("cards") != "0"      # "0": the reader's page shows no row of the four home lists (the all-boards Closed page)
            def draw() -> dict[str, Any]:
                from stackshot.service import member_scope as _scope      # at the call: it reads the config's secrets path on import, which the registry's reader of this module may not have
                with _i18n.use(lang), _board_home.use_links_open(_scope.opens_sessions(who)):
                    return _rows.read(viewer, int(page) if page.isdecimal() and len(page) < 9 else 1, closed_rows, cards)
            return JSONResponse(await run_in_threadpool(draw), headers=_NO_STORE)
        except Exception as e:  # noqa: BLE001  (a read that failed says so and nothing more)
            print(f"home lists read failed: {e.__class__.__name__}", file=sys.stderr, flush=True)
            return JSONResponse({"error": "unavailable"}, status_code=503, headers=_NO_STORE)
    return home_rows


def register(mcp: Any) -> None:
    """Add the route when this board checks a front door's identity; any other board has no such route."""
    if not _door_settings.settings().identity:
        return
    mcp.custom_route(PATH, methods=["GET"])(make(mcp))      # GET only; as door_verify's, a route a normal start has not (the read-only suite's sweep reads literal addresses)
