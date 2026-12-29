"""app_passthrough.py (web/routes): the sala app's sign-in and update calls, passed through to the sala listener at the board's own address.

    POST /app-signin/nonce      POST /app-signin/google      POST /app-signin/pickup      GET /app-signin/signout      GET /app-update/latest      GET /app-update/apk

The board mints nothing here and checks no sign-in: these calls come from an app that has no session yet (or never will, for the update check), and the sala listener is the authority. What the
board does is carry the call over (web/sala_relay.py: the key header is the relay's own, no door header, no cookie, no Origin, the body streamed) and hold the line at the edge of it:
  * the route table below is the whole list. A request is passed on only when its path is, byte for byte, a key of TABLE (the decoded path and, where the server gives it, the raw one: an encoded
    slash or dot, a trailing slash, another case, a `;` part are each a different path) and its method is one the key lists. The relay is handed the table's own path, never the request's, so no
    prefix or lookalike can reach a listener path nobody listed. Every other address under /app-signin/ and /app-update/ (`/app-signin/verify` included; `/app-signin/start` has its own route in web/routes/app_signin_start.py) and the bare two are a 404 here;
  * `Set-Cookie` of the answer passes for the one name `__Host-sala_app`, byte for byte; any other name is dropped (the relay's rule, set on each route);
  * a write with no Origin is accepted (the app sends none); an Origin that is present must be this server's own host (the relay's carve-out). A POST body is capped at 64 KiB: a sign-in call is a
    token, not a file;
  * a per-address limit (nonce and google 10 a minute each, update calls 30 a minute together): the 11th call is a 429 with Retry-After, counted before anything is sent. The address is the
    connection's, as uvicorn gives it (`request.client`), and goes to the listener as X-Forwarded-For;
  * sign-out also deletes the board's own session cookie and the rows kept for a late board under its address, so one tap signs the app out of both. It does so whatever sala answered: leaving
    the board's session standing after a failed sign-out would be the worse mistake. It answers only what `/ui/logout` answers (a page a person opens from this origin, or by typing the
    address): another site's link, or a frame or image, is a 403 with nothing sent and nothing deleted;
  * a sign-in that succeeds (sala set its cookie) over the board session of another person ends that session, as a sign-in to the board does: one browser is never two people.
`GET /app-signin/done` is the one address answered here, not passed on: the landing page of the app's verified link, fixed and public (`_done_page`).
With no `[sala_app]` table every path here is a 404 and nothing is sent. The routes are always registered, so a change of the table needs no restart.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from html import escape
from typing import Any

from starlette.requests import Request
from starlette.responses import HTMLResponse, PlainTextResponse, Response

from stackshot.web import page_title as _pt
from stackshot.core import sala_app_config as _conf
from stackshot.service.caller_pass import RateLimit, _source
from stackshot.web import sala_owner as _sala
from stackshot.web import sala_relay as _relay
from stackshot.web.auth import signin as _signin
from stackshot.web.i18n import t
from stackshot.web.routes import sessions_proxy as _sp

SALA_COOKIE = "__Host-sala_app"
POST_BODY_CAP = 64 * 1024
_NO_STORE = {"Cache-Control": "no-store"}


@dataclass(frozen=True)
class Door:
    """One passed-through address: the methods it takes, the path asked of the listener, the limit it counts against, whether it also ends the board's own session, and whether a good answer signs somebody in."""
    methods: frozenset[str]
    upstream: str      # "": answered here (`_done_page`), nothing is asked of the listener
    bucket: str
    ends_board_session: bool = False
    signs_in: bool = False


FAMILIES = frozenset({"app-signin", "app-update"})      # the first path segments this module owns (also reserved in core/board_names.py)
TABLE: dict[str, Door] = {
    "/app-signin/nonce": Door(frozenset({"POST"}), "/app-signin/nonce", "nonce"),
    "/app-signin/google": Door(frozenset({"POST"}), "/app-signin/google", "google", signs_in=True),
    "/app-signin/pickup": Door(frozenset({"POST"}), "/app-signin/pickup", "pickup", signs_in=True),
    "/app-signin/signout": Door(frozenset({"GET", "HEAD"}), "/app-signin/signout", "", ends_board_session=True),
    "/app-signin/done": Door(frozenset({"GET", "HEAD"}), "", ""),
    "/app-update/latest": Door(frozenset({"GET", "HEAD"}), "/app-update/latest", "update"),
    "/app-update/apk": Door(frozenset({"GET", "HEAD"}), "/app-update/apk", "update"),
}
_LIMITS = {"nonce": (10, 60), "google": (10, 60), "pickup": (10, 60), "update": (30, 60)}
LIMITS: dict[str, RateLimit] = {name: RateLimit(*spec) for name, spec in _LIMITS.items()}


def in_families(name: str) -> bool:
    """Whether a path (no leading slash needed) starts in one of the two families, in any case: the page catch-all answers such a path 404 (a case or a doubled slash the routes above do not take)."""
    return name.lstrip("/").split("/", 1)[0].lower() in FAMILIES


def _text(status: int, text: str, headers: dict[str, str] | None = None) -> Response:
    return PlainTextResponse(text, status_code=status, headers={**_NO_STORE, **(headers or {})})


def door_of(request: Request, table: dict[str, Door] | None = None) -> Door | None:
    """The table's entry (`TABLE`, or the one given) for this request's path, only when the path is exactly its key: the decoded path is a key and, when the server hands over the raw one, it is the same text."""
    path = request.url.path
    door = (TABLE if table is None else table).get(path)
    if door is None:
        return None
    raw = request.scope.get("raw_path")
    if raw is not None and bytes(raw).split(b"?", 1)[0].decode("latin-1") != path:
        return None
    return door


async def _someone_else(request: Request, answer: Response) -> bool:
    """Whether `answer` signs the app in while the request's board session is not that person's, as far as sala says who it is."""
    ours = _signin._ui_signed_once(request).get("email")
    given = [v.split(b";", 1)[0].partition(b"=")[2].decode("latin-1") for k, v in answer.raw_headers if k.lower() == b"set-cookie" and v.startswith(SALA_COOKIE.encode() + b"=")]
    if not ours or not given or not given[-1]:
        return False
    verdict = await _sala.verify(given[-1] if given[-1].isascii() else "")
    return verdict.kind != "ok" or verdict.email != ours


def _done_page() -> Response:
    """The landing address of the app's verified link, for a browser that stays on it. The one-time code is after the `#`, which no browser sends, so the page is the same for everybody: no script,
    no link, nothing from elsewhere."""
    page = ('<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
            f'{_pt.head(t("app_signin.done_title"))}<p>{escape(t("app_signin.done_text"))}</p>')
    return HTMLResponse(page, headers={**_NO_STORE, "Referrer-Policy": "no-referrer", "Content-Security-Policy": "default-src 'none'; img-src 'self'"})


async def passthrough(request: Request) -> Response:
    s = _conf.settings()
    door = door_of(request)
    if not s.enabled or door is None:
        return _text(404, "not found")
    if request.method not in door.methods:
        return _text(405, "method not allowed", {"Allow": ", ".join(sorted(door.methods))})
    if door.ends_board_session and not _signin._ui_may_sign_out(request):
        return _text(403, _sp.SIGN_OUT_REFUSED)
    if not door.upstream:
        return _done_page()
    if door.bucket:
        wait = LIMITS[door.bucket].allow(_source(_sp.caller_address(request)))
        if wait:
            return _text(429, "too many calls; try again later", {"Retry-After": str(int(wait) + 1)})
    if door.ends_board_session:
        _signin.forget_kept_rows(request)      # before the relay: the rows go whatever sala answers, as the cookie does
    route = _relay.Route(carve_out=True, set_cookies=frozenset({SALA_COOKIE}), headers=_sp.forwarded_for(request))
    answer = await _relay.relay(request, door.upstream, route, replace(s, max_body_bytes=min(s.max_body_bytes, POST_BODY_CAP)))
    if door.ends_board_session or (door.signs_in and await _someone_else(request, answer)):
        _signin._ui_end_session(request, answer)
    return answer


def register(mcp: Any) -> None:
    """Add the routes, before the catch-all of board_pages: each family and its bare name, so nothing under them falls to the page routes (which would send a signed-out browser to the sign-in)."""
    mcp.custom_route("/app-signin", methods=["GET", "HEAD", "POST"])(passthrough)      # literal paths and methods: tests/read_only_scenario.py reads each route's declared methods from these lines
    mcp.custom_route("/app-signin/{rest:path}", methods=["GET", "HEAD", "POST"])(passthrough)
    mcp.custom_route("/app-update", methods=["GET", "HEAD", "POST"])(passthrough)
    mcp.custom_route("/app-update/{rest:path}", methods=["GET", "HEAD", "POST"])(passthrough)
