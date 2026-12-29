"""app_root_calls.py (web/routes): the sala app's two signed calls at the board's own address, passed through to the sala listener for the board's owner.

    POST /api/call-record      POST /api/push/unsubscribe

Unlike the sign-in and update calls (web/routes/app_passthrough.py), these two carry a signed-in app's work, so the board checks who is calling before it sends anything:
  * the owner is proven by the sala app's cookie, as for the sessions page (web/routes/sessions_proxy.py `proven_address`: the board's own sign-in first, else sala's verify, 60 seconds kept,
    `members.is_instance_admin_email` on the answer). A request that proves nobody is a 401, never the sign-in page; sala that did not answer is a 503 with the unreachable header, never a 401 (the app reads
    a 401 as a sign-out); an address that is no owner is a 403;
  * the route table below is the whole list. A request is passed on only when its path is, byte for byte, a key of TABLE and its method is the one listed; every other address under `/api/` (and the
    bare `/api`) is a 404 and nothing is sent, so no lookalike reaches a listener path nobody listed;
  * the request goes on through the relay (web/sala_relay.py): the body streamed both ways and never held, a Content-Length above the cap is a 413 before the listener is contacted, a body that is longer
    than it said is cut at the cap; the key header is the relay's own, `X-Forwarded-User` is the proven address, `X-Forwarded-For` the caller's (`sessions_proxy.forwarded_for`), and no cookie, authorization or Origin goes on;
  * a write with no Origin is accepted (the app sends none); an Origin that is present must be this server's own host, else 403 (a cross-site browser's POST), checked before sala is asked.
With no `[sala_app]` table every path here is a 404. The routes are always registered, so a change of the table needs no restart.
"""
from __future__ import annotations

from typing import Any

from starlette.requests import Request
from starlette.responses import PlainTextResponse, Response

from stackshot.core import readonly as _ro
from stackshot.core import sala_app_config as _conf
from stackshot.web import sala_relay as _relay
from stackshot.web.routes import app_passthrough as _ap
from stackshot.web.routes import sessions_proxy as _sp

_NO_STORE = {"Cache-Control": "no-store"}
FAMILY = "api"      # the first path segment this module owns (also reserved in core/board_names.py)
TABLE: dict[str, _ap.Door] = {
    "/api/call-record": _ap.Door(frozenset({"POST"}), "/api/call-record", ""),
    "/api/push/unsubscribe": _ap.Door(frozenset({"POST"}), "/api/push/unsubscribe", ""),
}


def in_family(name: str) -> bool:
    """Whether a path (no leading slash needed) starts in `api`, in any case: the page catch-all answers such a path 404 (a case or a doubled slash the routes above do not take)."""
    return name.lstrip("/").split("/", 1)[0].lower() == FAMILY


def _text(status: int, text: str, headers: dict[str, str] | None = None) -> Response:
    return PlainTextResponse(text, status_code=status, headers={**_NO_STORE, **(headers or {})})


async def root_call(request: Request) -> Response:
    s = _conf.settings()
    door = _ap.door_of(request, TABLE)
    if not s.enabled or door is None:
        return _text(404, "not found")
    if request.method not in door.methods:
        return _text(405, "method not allowed", {"Allow": ", ".join(sorted(door.methods))})
    if _relay.origin_refused(request, True):
        return _text(403, "cross-origin request refused")
    who, early = await _sp.proven_address(request, script=True)
    if early is not None:
        return early
    if not _sp.is_owner(who):
        _sp.log_refused("not_owner", request.url.path)
        return _text(403, "forbidden")
    if _ro.is_read_only():
        return _text(503, _ro.REFUSAL)
    if not who.isprintable():
        return _text(403, "forbidden")
    return await _relay.relay(request, door.upstream, _relay.Route(carve_out=True, headers=((_sp.USER_HEADER, who), *_sp.forwarded_for(request))), s)


def register(mcp: Any) -> None:
    """Add the routes, before the catch-all of board_pages: `/api` and everything under it, so nothing under it falls to the page routes (which would send a signed-out browser to the sign-in)."""
    mcp.custom_route("/api", methods=["GET", "HEAD", "POST"])(root_call)      # literal paths and methods: tests/read_only_scenario.py reads each route's declared methods from these lines
    mcp.custom_route("/api/{rest:path}", methods=["GET", "HEAD", "POST"])(root_call)
