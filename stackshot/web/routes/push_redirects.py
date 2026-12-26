"""push_redirects.py (web/routes): `GET /chat` and `GET /s/<name>`, the two addresses a push url of the sala app carries, redirected (302) to `/sessions/chat` and `/sessions/s/<name>`.

The name is quoted whole (no `/`, `?`, `#`, `\\`, control character or `:` survives unquoted), the path always begins `/sessions/`, so the Location names no other host, and no query is kept. `.` and `..` are a 404.
A member with a personal board of their own never gets either `/chat` answer below: theirs is that board's (web/routes/member_menu.py `chat`).
With `[sessions_proxy] chat_at_root = true` they are the manager's pages themselves (web/routes/sessions_proxy.py `root_page`) and `/sessions/chat`, `/sessions/s/<name>` are sent here (301).
The page behind them asks for the sign-in as `/sessions/` does, so these two otherwise answer the same to everyone."""
from __future__ import annotations

from typing import Any
from urllib.parse import quote

from starlette.requests import Request
from starlette.responses import PlainTextResponse, RedirectResponse, Response

from stackshot.web.routes import member_menu as _member_menu
from stackshot.web.routes import sessions_proxy as _sp

_NO_STORE = {"Cache-Control": "no-store"}


async def to_chat(request: Request) -> Response:
    if (theirs := await _member_menu.chat(request)) is not None:      # first: no such member's request goes on to the sessions manager
        return theirs
    if _sp.chat_at_root():      # `[sessions_proxy] chat_at_root`: the page is served here, not redirected
        return await _sp.root_page(request)
    return RedirectResponse("/sessions/chat", status_code=302, headers=_NO_STORE)


async def to_session(request: Request) -> Response:
    if _sp.chat_at_root():
        return await _sp.root_page(request)
    name = str(request.path_params.get("name") or "")
    if not name or name in (".", ".."):
        return PlainTextResponse("not found", status_code=404, headers=_NO_STORE)
    return RedirectResponse("/sessions/s/" + quote(name, safe=""), status_code=302, headers=_NO_STORE)


def register(mcp: Any) -> None:
    mcp.custom_route("/chat", methods=["GET", "HEAD"])(to_chat)      # literal paths and methods: tests/read_only_scenario.py reads each route's declared methods from these lines
    mcp.custom_route("/s/{name}", methods=["GET", "HEAD"])(to_session)
