"""app_root_session.py (web): the board's own session for the owner who opens the board's root with the sala app's cookie, .

    grant = await grant_for(request)        # None for nearly every request; a Grant when this request may be given a session
    cookie = begin(request, grant)          # the Set-Cookie header text ("" when none is to be set); the handler already sees the session
    finish(resp, request, grant, cookie)    # puts that header on the answer

The sala app's webview opens the board's root with `__Host-sala_app` and no `stackshot_ui`. When, and only when, all of this holds, the answer to that request carries a `stackshot_ui`:
  * the method is GET or HEAD and the path is exactly `/` or `/items/<key>` at the root address (no other route, no board's own address);
  * the board asks for its own sign-in (`[auth] ui_open = false`, auth mode not off) and `[sala_app]` is a table: behind the edge's sign-in the cookie is never looked at;
  * the request holds no valid `stackshot_ui` (a valid one always wins and is never replaced) and holds the sala cookie;
  * sala's verify (web/sala_owner.py, its client, its 3 seconds) says 200 with an address that passes `members.is_admin_email` and `X-Auth-Request-Expires`, a whole number of epoch seconds;
  * the session's life is min(24 hours, that end - now), and above zero.
Anything else (no answer, 401, an address that is no owner, a missing or unreadable end, a life of zero or less) gives nothing and the page is answered as it always was (the sign-in).

The cookie is made by `signin._ui_set_session`, the function every sign-in uses (same name, flags and signature), marked `fix` so `_ui_renewed` never extends it, and it is never renewed: when it ends the sala cookie
is asked again. The sala cookie's value is not logged, not echoed, and never set on an answer. One `signin` line per session, with the address, is written as the sign-in's own is.
(`GET /chat` and `GET /s/<name>`, a push url's two addresses, are web/routes/push_redirects.py.)"""
from __future__ import annotations

import sys
from dataclasses import dataclass
from http.cookies import SimpleCookie

from starlette.responses import RedirectResponse, Response

from stackshot.core import access_log as _access
from stackshot.core import members as _members
from stackshot.web import sala_owner as _sala
from stackshot.web.auth import signin as _signin

MAX_SECONDS = 86400
CHAT_PATH = "/chat"      # where the sala app's cold start is sent (the one place the target is written)


@dataclass(frozen=True)
class Grant:
    email: str
    seconds: int


def _asked(request) -> bool:
    """The cheap part: is this request one that may be given a session at all (no call to sala)."""
    path = request.url.path
    seg = path.split("/")
    if request.method not in ("GET", "HEAD") or not (path == "/" or (len(seg) == 3 and seg[0] == "" and seg[1] == "items" and seg[2])) or request.scope.get("board_own_address"):
        return False
    if _signin._ui_open() or _signin._auth_mode() == "off" or not _sala.enabled():
        return False
    return bool(_sala.cookie_of(request)) and not _signin._ui_email(request)      # no sala cookie (the main host's case), or a valid board session of any address: nothing to do


async def grant_for(request) -> Grant | None:
    """The session this request may be given, or None. Never raises."""
    try:
        if not _asked(request):
            return None
        verdict = await _sala.verify(_sala.cookie_of(request) or "")
        if verdict.kind != "ok" or not _members.is_admin_email(verdict.email) or verdict.expires is None:
            return None
        seconds = min(MAX_SECONDS, int(verdict.expires - _signin._ui_now()))
        return Grant(verdict.email, seconds) if seconds > 0 else None
    except Exception as e:  # noqa: BLE001  (the class only: the page is answered as it would be without the cookie)
        print(f"app_root_session: no session ({e.__class__.__name__})", file=sys.stderr, flush=True)
        return None


def begin(request, grant: Grant | None) -> str:
    """Make the session cookie and show it to the handler that answers this request (it reads `request.cookies`). The text of the Set-Cookie header, or "" when the cookie does not make the address a
    signed-in one on this board (then nothing is set and the request is as it was)."""
    if grant is None:
        return ""
    scratch = Response()
    _signin._ui_set_session(scratch, grant.email, secs=grant.seconds, fixed=True)
    text = scratch.headers.get("set-cookie") or ""
    jar = SimpleCookie()
    jar.load(text)
    morsel = jar.get(_signin._UI_COOKIE)
    if morsel is None:
        return ""
    before = request.cookies.get(_signin._UI_COOKIE)
    request.cookies[_signin._UI_COOKIE] = morsel.value
    if _signin._ui_email(request) != grant.email:
        if before is None:
            request.cookies.pop(_signin._UI_COOKIE, None)
        else:
            request.cookies[_signin._UI_COOKIE] = before
        return ""
    return text


def finish(resp, request, grant: Grant | None, cookie: str):
    """`resp` with the session cookie on it, when the answer is a page (not an error, not a public cacheable file)."""
    if grant is None or not cookie or getattr(resp, "status_code", 200) >= 400 or "public" in str(resp.headers.get("cache-control") or ""):
        return resp
    resp.headers.append("set-cookie", cookie)
    _access.event("signin", "ok", actor=grant.email, account=grant.email, board=_signin._board(), detail={"via": "sala_app", "seconds": grant.seconds})
    return resp


def chat_start(request):
    """The sala app's cold start: a 302 to `CHAT_PATH` (`/chat`), or None. The installed app opens the board's root address with no path and no Referer (a web view's `loadUrl` sends none; its own Board tab opens
    the browser's address, not this one); the root is the board home, which has no app shell, so the board sends that one request to the app's own chat page. Only a GET of exactly `/` (no query) at the root
    address, `[sala_app]` on and the board's own sign-in, an app token (`salaapp/<version>`, answer_frame.app_token) in the User-Agent, no Referer, and a signed-in request (a session, or the one `begin` has just made
    from the grant: the answer's `finish` then puts that cookie on this redirect too). Anything else is None and the page is answered as it was."""
    from stackshot.web.routes.answer_frame import app_token as _app_token      # at call time: answer_frame imports board_pages, which imports this module
    if request.method != "GET" or request.url.path != "/" or request.url.query or request.headers.get("referer") is not None or request.scope.get("board_own_address"):
        return None
    if _signin._ui_open() or _signin._auth_mode() == "off" or not _sala.enabled():
        return None
    if not _app_token(request.headers.get("user-agent", "")).lower().startswith("salaapp/") or not _signin._ui_email(request):
        return None
    return RedirectResponse(CHAT_PATH, status_code=302, headers={"Cache-Control": "no-store"})
