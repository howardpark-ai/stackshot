"""app_signin_start.py (web/routes): the browser half of the sala app's sign-in, through the board's own login.

    GET /app-signin/start      (the page the app opens in a browser tab; `POST /app-signin/pickup`, which the app calls next, is a plain pass-through in web/routes/app_passthrough.py)

The board's sign-in is the gate here, and the board answers for it to the sala listener:
  * an owner signed in to the board (its own cookie `stackshot_ui`, `members.is_instance_admin_email`) has the request passed on through the relay (web/sala_relay.py) to the same path on the listener: the key
    header is the relay's own, `X-Forwarded-User` is the owner's address, the query is kept, no cookie and no Origin goes on. The listener's answer (its 303 to the app's own address scheme, its
    cookies named in no list) is handed back as it came: the board rewrites no Location and sets no cookie here;
  * a browser that is signed out is sent to `/ui/login?next=<this address with its query>` (the board's usual redirect, `signin._ui_guard`), and the sign-in returns to the start address; a script's
    request (a fetch, a frame) gets the plain 401 instead;
  * a signed-in address that is no owner is a 403, and nothing is sent;
  * the session made for the sala app's cookie (marked `fix`, web/app_root_session.py) is a 403: the code is for a browser's own sign-in.
Only the exact path and the GET method are served (a lookalike, or a spelling the decoded path hides, is a 404 and nothing is sent). With no `[sala_app]` table the path is a 404. The route is
always registered, so a change of the table needs no restart.
"""
from __future__ import annotations

from typing import Any

from starlette.requests import Request
from starlette.responses import PlainTextResponse, Response

from stackshot.core import sala_app_config as _conf
from stackshot.web import sala_relay as _relay
from stackshot.web.auth import signin as _signin
from stackshot.web.routes import app_passthrough as _ap
from stackshot.web.routes import sessions_proxy as _sp

PATH = "/app-signin/start"
TABLE: dict[str, _ap.Door] = {PATH: _ap.Door(frozenset({"GET"}), PATH, "")}
_NO_STORE = {"Cache-Control": "no-store"}


def _text(status: int, text: str) -> Response:
    return PlainTextResponse(text, status_code=status, headers=_NO_STORE)


async def start(request: Request) -> Response:
    s = _conf.settings()
    door = _ap.door_of(request, TABLE)
    if not s.enabled or door is None:
        return _text(404, "not found")
    early = _signin._ui_guard(request)      # signed out: the login for a browser (next = path and query as asked), the plain 401 for a script
    if early is not None:
        _sp.log_refused("signed_out" if early.status_code in (302, 401) else "not_member", PATH)
        return early
    who = _signin._ui_email(request)
    if not _sp.is_owner(who) or not who.isprintable():
        _sp.log_refused("not_owner", PATH)
        return _text(403, "forbidden")
    if not _signin._ui_browser_address(request):
        _sp.log_refused("app_cookie_refused", PATH)
        return _text(403, _sp.SIGN_IN_START_REFUSED)
    headers = ((_sp.USER_HEADER, who), *_sp.forwarded_for(request))
    return await _relay.relay(request, door.upstream, _relay.Route(headers=headers, methods=("GET",)), s)


def register(mcp: Any) -> None:
    """Add the route before `app_passthrough`'s catch-all of the family, which would answer this path 404."""
    mcp.custom_route("/app-signin/start", methods=["GET"])(start)      # literal path and method: tests/read_only_scenario.py reads each route's declared methods from these lines
