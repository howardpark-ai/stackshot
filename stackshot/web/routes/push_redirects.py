"""push_redirects.py (web/routes): `GET /chat` and `GET /s/<name>`, the two addresses a push url of the sala app carries, redirected (302) to `/sessions/chat` and `/sessions/s/<name>`.

The name is quoted whole (no `/`, `?`, `#`, `\\`, control character or `:` survives unquoted), the path always begins `/sessions/`, so the Location names no other host, and no query is kept. `.` and `..` are a 404.
The page behind them asks for the sign-in as `/sessions/` does, so these two answer the same to everyone."""
from __future__ import annotations

from typing import Any
from urllib.parse import quote

from starlette.requests import Request
from starlette.responses import PlainTextResponse, RedirectResponse, Response

_NO_STORE = {"Cache-Control": "no-store"}


async def to_chat(request: Request) -> Response:
    return RedirectResponse("/sessions/chat", status_code=302, headers=_NO_STORE)


async def to_session(request: Request) -> Response:
    name = str(request.path_params.get("name") or "")
    if not name or name in (".", ".."):
        return PlainTextResponse("not found", status_code=404, headers=_NO_STORE)
    return RedirectResponse("/sessions/s/" + quote(name, safe=""), status_code=302, headers=_NO_STORE)


def register(mcp: Any) -> None:
    mcp.custom_route("/chat", methods=["GET", "HEAD"])(to_chat)      # literal paths and methods: tests/read_only_scenario.py reads each route's declared methods from these lines
    mcp.custom_route("/s/{name}", methods=["GET", "HEAD"])(to_session)
