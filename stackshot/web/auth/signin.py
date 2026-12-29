"""signin.py: the board's own sign-in: [auth] ui_open and ui_session_days, the signed session and flow cookies (key, signature, renewal), who is signed in, the guard a page asks, the board's
own OAuth client (its registration, its callback, how it is told apart from any other client), the files a signed-out page may fetch, and the three routes /ui/login, /ui/callback and
/ui/logout (with `_ui_exchange`, which verifies the token with the server's `mcp.auth`). `_auth_mode`, which the guard and the server both read, is here too.

The module cannot import server.py, which imports it, so it has no `mcp` of its own: `register(mcp)` is called once by server.py, where the routes were declared, and adds the three routes in
that order. A suite that pins the sign-in's clock (`_ui_now`), replaces its call to the server's own OAuth endpoints (`_ui_http`, `_ui_client_id`) or the token exchange (`_ui_exchange`), or sets the
auth mode (`_auth_mode`) sets it on this module, the one place the readers look it up. What server.py's own routes read (`_ui_guard`, `_ui_email`, `_ui_open`, `_ui_renewed`, `_ui_key`, the public
files) it imports from here."""
from __future__ import annotations
from stackshot.core import timing as _timing

import json
import os
import sys
import time
from typing import Any

from starlette.requests import Request
from starlette.responses import PlainTextResponse

from stackshot import paths as _paths
from stackshot.core import access_log as _access
from stackshot.core import behind_door_members as _door_members
from stackshot.core import behind_door_settings as _door
from stackshot.core import config as _cfg
from stackshot.core import frontdoor_identity as _ident
from stackshot.core import invites as _invites
from stackshot.core import local_socket
from stackshot.core import members as _members
from stackshot.web import render as _rmod
from stackshot.core.instance import NAME


def _auth_mode() -> str:
    return os.environ.get("STACKSHOT_AUTH") or os.environ.get("BOARD_MCP_AUTH") or str(_cfg.CFG["auth"]["mode"])


# ----------------------------------------------------------------------------- the board's own sign-in, step e)
# [auth] ui_open = true (today): the web UI is served to whoever reaches it, and the edge decides who that is (Cloudflare
# Access in front of the hostname). ui_open = false: the server asks for a sign-in itself, with the OAuth it already runs
# for /mcp — the board is one more client of its own /authorize, so no second OAuth app and no new redirect URI at Google.
# The signed-in address is kept in a signed cookie; only the members' addresses ([[members]] emails) get in.
def _ui_open() -> bool:
    return bool(_cfg.get("auth", "ui_open", default=True))


def _ui_days() -> int:
    return int(_cfg.get("auth", "ui_session_days") or 30)


_UI_COOKIE, _UI_FLOW = "stackshot_ui", "stackshot_ui_flow"
# The installed app's PNG icons, committed in the checkout's icons/ (rebuilt from _ICON by stackshot/tools/make_icons.py, which also writes icons/favicon.svg, served beside them): name → (px, purpose)
_APP_ICONS = {"icon-192.png": (192, "any"), "icon-512.png": (512, "any"), "icon-maskable-512.png": (512, "maskable"), "apple-touch-icon.png": (180, "any")}
_APP_ICON_DIR = _paths.ROOT / "icons"
_FONT_PATHS = frozenset("fonts/" + n for n in _rmod.FONT_SLICES)     # the bundled font slices (OFL), from the checkout like the icons
_UI_PUBLIC = {"healthz", "healthz.json", "robots.txt", "favicon.svg", "favicon.ico", "manifest.webmanifest", *_APP_ICONS, *_FONT_PATHS}   # never behind the sign-in (a signed-out page that shows code asks for it too)
_UI_CLIENT: dict[str, str] = {}                                             # the board's own OAuth client, registered once per run


def _ui_key() -> bytes:
    """The cookie-signing key, <secrets>/ui-session.key (made on first use, 0600)."""
    p = _cfg.secrets("ui-session.key")
    try:
        return p.read_bytes()
    except Exception:
        import secrets as _s
        p.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(str(p), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(_s.token_bytes(32))
        return p.read_bytes()


def _ui_sign(payload: str) -> str:
    import base64, hashlib, hmac
    b = base64.urlsafe_b64encode(payload.encode()).decode().rstrip("=")
    return b + "." + hmac.new(_ui_key(), b.encode(), hashlib.sha256).hexdigest()


def _ui_unsign(value: str) -> str:
    """The payload of a cookie this server signed, '' for anything else."""
    import base64, hashlib, hmac
    b, _, sig = str(value or "").partition(".")
    if not b or not hmac.compare_digest(sig, hmac.new(_ui_key(), b.encode(), hashlib.sha256).hexdigest()):
        return ""
    try:
        return base64.urlsafe_b64decode(b + "=" * (-len(b) % 4)).decode()
    except Exception:
        return ""


def _board() -> str:
    """The board this server is: its name in the front door's members file, else the instance's name (what the access log writes as `board`)."""
    try:
        return _door.settings().board or NAME
    except Exception:  # noqa: BLE001
        return NAME


def _ui_now() -> float:
    """The clock the board's sign-in reads (a test pins it)."""
    return time.time()


@_timing.timed("auth")
def _ui_session(request: Request) -> dict[str, Any]:
    """The board's session cookie as it stands: its payload when this server signed it, the address is still allowed and it has not run out, else {}."""
    try:
        d = json.loads(_ui_unsign(request.cookies.get(_UI_COOKIE, "")) or "{}")
    except Exception:
        return {}
    if not isinstance(d, dict):
        return {}
    email = str(d.get("email") or "")
    good = _members.person_of_email(email) and float(d.get("exp") or 0) > _ui_now() and _invites.session_holds(email, str(d.get("sub") or ""), d.get("iat"))
    if good:
        _timing.signed_in()
    return d if good else {}


@_timing.timed("auth")
def _ui_signed_in(request: Request) -> bool:
    """True when the request carries a sign-in this server signed that has not run out, whoever the address is: a person signed in to the host, member of this board or not. The board
    check of an address with a board's name in it (web/app.py BoardAddress) tells a caller who is not signed in at all from one who is signed in and not on the board."""
    try:
        d = json.loads(_ui_unsign(request.cookies.get(_UI_COOKIE, "")) or "{}")
        return isinstance(d, dict) and bool(d.get("email")) and float(d.get("exp") or 0) > _ui_now()
    except Exception:
        return False


def _ui_browser_address(request: Request) -> str:
    """`_ui_signed_address` for a sign-in a person made at the sign-in page, '' for the `fix` session the server made for the sala app's cookie (web/app_root_session.py): what one of the app's
    credentials gave must not give it the next one."""
    return "" if _ui_signed_once(request).get("fix") else _ui_signed_address(request)


@_timing.timed("auth")
def _ui_signed_address(request: Request) -> str:
    """The address of a sign-in this server signed that has not run out, '' when there is none, whatever board the address is on (the host's sign-in, as `_ui_signed_in` says). An invited address
    needs its account still (`session_holds`). Who the address is, and which boards it is on, is for the caller to ask the members file."""
    try:
        d = json.loads(_ui_unsign(request.cookies.get(_UI_COOKIE, "")) or "{}")
        email = str(d.get("email") or "") if isinstance(d, dict) else ""
        good = bool(email) and float(d.get("exp") or 0) > _ui_now() and _invites.session_holds(email, str(d.get("sub") or ""), d.get("iat"))
        if good:
            _timing.signed_in()
        return email if good else ""
    except Exception:
        return ""


def _ui_cookie_account(request: Request) -> tuple[str, str, Any]:
    """`_ui_account_of` the request's session cookie."""
    return _ui_account_of(request.cookies.get(_UI_COOKIE, ""))


def _ui_account_of(value: str) -> tuple[str, str, Any]:
    """(address, Google account id, issue time) of an unexpired session cookie this server signed, else ('', '', None). It reads no members: whether the sign-in still holds is `_ui_signed_address`'s answer."""
    try:
        d = json.loads(_ui_unsign(value) or "{}")
        return (str(d.get("email") or ""), str(d.get("sub") or ""), d.get("iat")) if d.get("exp", 0) > _ui_now() else ("", "", None)
    except Exception:
        return "", "", None


def _ui_email(request: Request) -> str:
    """Who is signed in to the board, '' when nobody (no cookie, a forged or expired one, an address no longer allowed)."""
    return str(_ui_session(request).get("email") or "")


def _ui_person(request: Request) -> str:
    """The signed-in person: a member of this board, or listed on another one; '' for anyone else. For what belongs to the person (their language, their panel settings, their name), never for what this board holds (`_ui_email`)."""
    if who := _ui_email(request):
        return who
    who = _ui_signed_address(request)
    return who if who and _door_members.listed(who) else ""


def _ui_set_session(resp, email: str, sub: str = "", secs: int | None = None, fixed: bool = False, issued: float | None = None, *, request: Request) -> None:
    """Put the board's session cookie on a response: signed, for [auth] ui_session_days from now (`secs` instead when given). `sub`: the Google account's id, kept for an invited address.
    `request`: the one being answered. A signed cookie of another person in it is replaced by this one, which ends that person's sign-in in this browser (`_ui_tell_signed_out`).
    `fixed`: the session is marked `fix`, and `_ui_renewed` never extends it (web/app_root_session.py, a session that lasts no longer than the sala app's own sign-in).
    `issued`: when the sign-in was made (now unless given), which a removal is measured against (core/invites.py `session_standing`); a renewal keeps it."""
    if _ui_signed_once(request).get("email", email) != email:
        _ui_tell_signed_out(request)
    secs = 86400 * _ui_days() if secs is None else int(secs)
    resp.set_cookie(_UI_COOKIE, _ui_sign(json.dumps({"email": email, "exp": _ui_now() + secs, "iat": _ui_now() if issued is None else issued, **({"sub": sub} if sub else {}), **({"fix": 1} if fixed else {})})), max_age=secs,
                    httponly=True, secure=str(_cfg.CFG["auth"]["base_url"]).startswith("https"), samesite="lax", path="/")


def _ui_is_navigation(request: Request) -> bool:
    """True when a person's browser is opening the page (Sec-Fetch-Mode: navigate), or the client says nothing about it (a tool); False for a script's fetch() or a
    sub-resource. A navigation can be sent to the sign-in; a script's request cannot use that, it needs the plain 401."""
    mode = request.headers.get("sec-fetch-mode")
    return not mode or mode == "navigate"


def _ui_opened_as_page(request: Request) -> bool:
    """True unless the browser says the answer is loaded into something else (Sec-Fetch-Dest: iframe, image, empty ...). A client that sends no such header counts as a page."""
    return request.headers.get("sec-fetch-dest", "document") == "document"


def _ui_framed_from_elsewhere(request: Request) -> bool:
    """True for a frame that another origin sent to this address. A canvas runs in a sandboxed frame, so its origin is none of the board's: what it opens is this."""
    return request.headers.get("sec-fetch-dest") in ("iframe", "frame") and request.headers.get("sec-fetch-site") == "cross-site"


# A visit restarts the session's days. The cookie is written again only when it has used up an hour of them, so a burst of page loads does not set a cookie on each.
_UI_RENEW_AFTER = 3600


def _ui_renewed(request: Request, resp):
    """The response with the session cookie renewed when the request is a visit by someone signed in: a GET that a browser opens as a page (not a script's fetch, so a tab left polling
    does not keep a session alive on its own), with a session that is still good (an expired one never comes back; a removed address is not renewed). Not on /ui/, /app-signin/ or /app-update/ (the sign-in's own routes:
    logout deletes the cookie), not on a failed answer, not on a public cacheable file, and not in a frame another origin sent here (a canvas)."""
    try:
        if (request.method != "GET" or _ui_open() or _auth_mode() == "off" or request.url.path.startswith(("/ui/", "/app-signin/", "/app-update/"))
                or request.url.path.strip("/") in _UI_PUBLIC or not _ui_is_navigation(request) or _ui_framed_from_elsewhere(request) or getattr(resp, "status_code", 200) >= 400
                or "public" in str(resp.headers.get("cache-control") or "")):
            return resp
        d = _ui_session(request)
        if d and not d.get("ro") and not d.get("fix") and float(d["exp"]) - _ui_now() <= 86400 * _ui_days() - _UI_RENEW_AFTER:      # a read-only render cookie (web/auth/render_cookie.py) is never renewed: it keeps its own 30 days and is never replaced by a full session; a `fix` session (web/app_root_session.py) keeps its own end
            _ui_set_session(resp, str(d["email"]), str(d.get("sub") or ""), issued=d.get("iat") or 0, request=request)
            if _access.once("renew:" + str(d["email"])):      # a person's visits renew the session often: one line an hour
                _access.event("session_renew", "ok", actor=str(d["email"]), account=str(d["email"]), board=_board())
    except Exception as e:  # noqa: BLE001
        print(f"sign-in not renewed: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
        _access.refusal("session_renew", "error", board=_board(), reason=e.__class__.__name__)
    return resp


def _ui_guard(request: Request):
    """None when the request may see the board, else the way to the sign-in: a redirect for a page the browser is opening, a plain 401 for a script's request (a page's script
    that follows a redirect would run the sign-in again and again from a tab nobody is looking at). A person who is signed in and listed on a board, but no member of this one, is
    never sent to sign in again (it would only bring them back here): a root view that is theirs goes to where their boards are, anything else of this board is refused (my_boards_links.not_this_board).
    A root view of another board of the person's, a member of this one or not, goes to that board's own server (my_boards_links.elsewhere_view)."""
    if _ui_open() or _auth_mode() == "off":
        return None
    from stackshot.web.routes import my_boards_links as _links      # at the call: the route module reads the sign-in, which is this one
    if (there := _links.elsewhere_view(request)) is not None:
        return there
    if _ui_email(request):
        return None
    who = _ui_signed_address(request)
    if who and _door_members.listed(who):
        return _links.not_this_board(request, who)
    if not _ui_is_navigation(request):
        return PlainTextResponse("signed out: open the board in the browser to sign in again", status_code=401, headers={"Cache-Control": "no-store"})
    from urllib.parse import quote
    from starlette.responses import RedirectResponse
    nxt = request.url.path + (("?" + request.url.query) if request.url.query else "")
    return RedirectResponse("/ui/login?next=" + quote(nxt, safe=""), status_code=302)       # the path as asked: sign-in comes back to the page it started from

def _ui_http(method: str, path: str, data: dict[str, Any], form: bool = False) -> tuple[int, dict[str, Any]]:
    """One call to this server's own OAuth endpoints, over its local port, or its socket when [server] socket is set."""
    import urllib.error, urllib.parse, urllib.request
    url = f"http://{_cfg.CFG['server'].get('host', '127.0.0.1')}:{_cfg.CFG['server'].get('port', 8020)}{path}"
    body = urllib.parse.urlencode(data).encode() if form else json.dumps(data).encode()
    req = urllib.request.Request(url, data=body, method=method, headers={"Content-Type": "application/x-www-form-urlencoded" if form else "application/json"})
    try:
        with local_socket.urlopen(req, 20, path=local_socket.own()) as r:      # never the port while the server is on its socket: another account can take it and read the code and verifier
            return r.status, json.loads(r.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read().decode() or "{}")
        except Exception:
            return e.code, {}
    except Exception as e:  # noqa: BLE001
        return 0, {"error": str(e)[:160]}


def _ui_redirect_uri() -> str:
    return str(_cfg.CFG["auth"]["base_url"]).rstrip("/") + "/ui/callback"


def _ui_client_id() -> str:
    """The board's own OAuth client at this server (dynamic registration, once, then kept in <state>/ui-client-id: this server keeps its registered clients and its codes on disk, so a sign-in that a restart
    cut in two still finds its client; a saved id this server no longer knows is registered anew)."""
    if not _UI_CLIENT.get("id"):
        import asyncio
        try:
            saved = _cfg.state("ui-client-id").read_text().strip()
            if saved and asyncio.run(_SERVER["mcp"].auth.get_client(saved)) is not None:
                _UI_CLIENT["id"] = saved
                return saved
        except Exception:  # noqa: BLE001  — no saved id, or none that can be checked: register again
            pass
        status, d = _ui_http("POST", "/register", {"client_name": f"{NAME} board", "redirect_uris": [_ui_redirect_uri()], "grant_types": ["authorization_code", "refresh_token"],
                                                    "response_types": ["code"], "token_endpoint_auth_method": "none"})
        if status not in (200, 201) or not d.get("client_id"):
            raise RuntimeError(f"the board could not register with its own sign-in service [{status}]: {str(d)[:160]}")
        _UI_CLIENT["id"] = str(d["client_id"])
        try:
            p = _cfg.state("ui-client-id"); p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(_UI_CLIENT["id"])
        except OSError:
            pass                                                            # not kept: the next run registers again, as before
    return _UI_CLIENT["id"]


def _ui_is_board_client(client_id: str, redirect_uri: str) -> bool:
    """True for the one client the board registered for its own sign-in in this run, asking for its own callback; a client that merely looks like it is not."""
    cid = _UI_CLIENT.get("id")
    return bool(cid) and str(client_id) == cid and str(redirect_uri) == _ui_redirect_uri()


_SERVER: dict[str, Any] = {}                                                # the server's `mcp`, set once by register(): _ui_exchange verifies the token with its `auth`


def _ui_exchange(code: str, verifier: str) -> tuple[str, str, str]:
    """An authorization code → (the address that signed in, '' when the exchange or the token does not hold; the Google account's id; why a registration refuses that
    sign-in, '' when none does)."""
    import asyncio
    from stackshot.web.auth import oauth as _oauth      # at the call: that module imports this one
    status, d = _ui_http("POST", "/token", {"grant_type": "authorization_code", "code": code, "redirect_uri": _ui_redirect_uri(),
                                             "client_id": _ui_client_id(), "code_verifier": verifier}, form=True)
    tok = str(d.get("access_token") or "") if status == 200 else ""
    if not tok:
        return "", "", ""
    claims = getattr(asyncio.run(_SERVER["mcp"].auth.verify_token(tok)), "claims", None) or {}
    email = str(claims.get("email") or "")
    return email, str(claims.get("sub") or ""), _oauth._barred(claims) if _may_sign_in(email) else ""


def _may_sign_in(email: str) -> bool:
    """Whether this server signs the address in: a member of this board, or of another board of the members file (never of brains alone). Where several boards share one web
    address the first board signs people in for all of them; what a session then opens is each board's own member check (`_ui_session`)."""
    return bool(_members.person_of_email(email) or _door_members.board_ids_of(email))


def _safe_next(v) -> str:
    """The page sign-in returns to: `v` when it is a path on this board, else "/". A path starts with exactly one "/" and holds no backslash and no control character, also once percent-decoded
    (a browser reads "/\\host" and "//host" as another site's address)."""
    import re
    from urllib.parse import unquote
    v = str(v or "/")
    for s in (v, unquote(v)):
        if not s.startswith("/") or s.startswith("//") or re.search(r"[\\\x00-\x1f\x7f]", s):
            return "/"
    from stackshot.web import legacy_redirect as _lr      # a stale link: an old root page address (before the prefix) returns to the same page under it
    from stackshot.web import ui as _ui
    return _lr.moved(_ui.PREFIX, v) or v


def _landing() -> str:
    """Where sign-in returns to when no page was asked for: always "/", which is the person's list of boards, or their one board, or the home page on a board with no such list (web/routes/my_boards.py)."""
    return "/"


async def ui_login(request: Request):
    """Start the board's sign-in: send the browser to this server's own /authorize (which hands on to Google)."""
    import base64, hashlib, secrets as _s
    from urllib.parse import urlencode
    from starlette.concurrency import run_in_threadpool
    from starlette.responses import RedirectResponse
    if _ui_open() or _auth_mode() == "off":
        return RedirectResponse("/", status_code=302)
    if not _ui_is_navigation(request) or not _ui_opened_as_page(request):      # a script's request, or a frame's, starts nothing: no OAuth transaction, and no flow cookie that would replace the one of a sign-in under way in another tab
        return PlainTextResponse("signed out: open the board in the browser to sign in again", status_code=401, headers={"Cache-Control": "no-store"})
    nxt = _safe_next(request.query_params.get("next")) if request.query_params.get("next") else _landing()
    try:
        cid = await run_in_threadpool(_ui_client_id)
    except Exception as e:  # noqa: BLE001
        return PlainTextResponse(f"sign-in is not available: {e}", status_code=503)
    verifier = _s.token_urlsafe(48); state = _s.token_urlsafe(16)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    q = urlencode({"response_type": "code", "client_id": cid, "redirect_uri": _ui_redirect_uri(), "code_challenge": challenge, "code_challenge_method": "S256",
                   "state": state, "scope": "openid https://www.googleapis.com/auth/userinfo.email"})
    r = RedirectResponse(str(_cfg.CFG["auth"]["base_url"]).rstrip("/") + "/authorize?" + q, status_code=302)
    r.set_cookie(_UI_FLOW, _ui_sign(json.dumps({"state": state, "verifier": verifier, "next": nxt, "exp": _ui_now() + 600})), max_age=600,
                 httponly=True, secure=str(_cfg.CFG["auth"]["base_url"]).startswith("https"), samesite="lax", path="/ui")
    return r


async def ui_callback(request: Request):
    """The sign-in's callback (`_ui_callback`); a failure that would answer 500 leaves one error line first (the exception's class name only)."""
    try:
        return await _ui_callback(request)
    except Exception as e:  # noqa: BLE001
        _access.refusal("signin", "error", board=_board(), reason=e.__class__.__name__)
        raise


async def _ui_callback(request: Request):
    """Finish the board's sign-in: the code this server's /authorize sent back becomes a signed session cookie."""
    from starlette.concurrency import run_in_threadpool
    from starlette.responses import RedirectResponse
    try:
        flow = json.loads(_ui_unsign(request.cookies.get(_UI_FLOW, "")) or "{}")
    except Exception:
        flow = {}
    code, state = str(request.query_params.get("code") or ""), str(request.query_params.get("state") or "")
    bad = ("no_code" if not code else "no_flow" if not flow else "bad_state" if state != flow.get("state") else "flow_expired" if float(flow.get("exp") or 0) < _ui_now() else "")
    if bad:
        _access.refusal("signin", "refused", board=_board(), reason=bad)
        return PlainTextResponse("sign-in failed: this link is not part of a sign-in that started here (or it took longer than ten minutes). Open the board again.", status_code=400)
    email, sub, why = await run_in_threadpool(_ui_exchange, code, str(flow.get("verifier") or ""))
    if not email:       # the exchange gave no address (this server answered the code with a refusal, as it does for a code a restart cut off): nobody was refused
        _access.refusal("signin", "error", board=_board(), reason="exchange_failed")
        return PlainTextResponse("sign-in was interrupted (the board restarted): open the board again to sign in: /ui/login", status_code=400, headers={"Cache-Control": "no-store"})
    if not _may_sign_in(email):
        _access.refusal("signin", "refused", actor=email, account=email, board=_board(), reason="not_member")
        return PlainTextResponse(f"{email} is not allowed on this board", status_code=403)
    if why:
        _access.refusal("signin", "refused", actor=email, account=email, board=_board(), reason=why)
        return PlainTextResponse(f"{email} is not let in. {_ident.REFUSALS[why]}", status_code=403)
    r = RedirectResponse(_safe_next(flow.get("next")), status_code=302)
    _ui_set_session(r, email, _invites.session_account(email, sub), request=request)
    r.delete_cookie(_UI_FLOW, path="/ui")
    _access.event("signin", "ok", actor=email, account=email, board=_board(), reason="" if _members.person_of_email(email) else "other_board")
    return r


def forget_kept_rows(request: Request) -> str:
    """The session this request carries is being ended: the rows kept for a late board under its address are deleted (web/kept_rows.py). -> the address, '' when the request carries no sign-in of ours."""
    who = _ui_signed_address(request) or str(_ui_session(request).get("email") or "")
    if who:
        from stackshot.web import all_boards as _all_boards
        _all_boards.forget(who, _ui_session_of(request))
    return who


def _ui_session_of(request: Request) -> float:
    """Which sign-in the request's cookie is: when it was made (a renewal keeps it, a new sign-in has its own)."""
    return _ui_signed_once(request).get("iat") or 0


def _ui_signed_once(request: Request) -> dict[str, Any]:
    """The payload of a session cookie this server signed for an address, run out or not, {} for none or anything else. Only for ending what that person has open: it lets nobody in."""
    try:
        d = json.loads(_ui_unsign(request.cookies.get(_UI_COOKIE, "")) or "{}")
    except Exception:
        return {}
    return d if isinstance(d, dict) and d.get("email") else {}


SIGNED_OUT: list = []      # called with the payload of the session cookie whose sign-in ended (web/routes/user_shell.py ends that person's shell sessions)


def _ui_tell_signed_out(request: Request) -> None:
    """The sign-in in this request's signed cookie has ended: the rows kept for a late board under its address are deleted (web/kept_rows.py), and `SIGNED_OUT` is told whose it was."""
    if d := _ui_signed_once(request):
        from stackshot.web import all_boards as _all_boards
        _all_boards.forget(str(d["email"]), _ui_session_of(request))
        for told in SIGNED_OUT:
            told(d)


def _ui_end_session(request: Request, resp) -> None:
    """End the request's sign-in on a response: its cookie is deleted, and what the person has open ends. With `_ui_set_session` the only code that writes or deletes the board's cookie, so no way to
    sign in or out can leave the person before it something open (tests/user_shell_scenario.py looks for others)."""
    _ui_tell_signed_out(request)
    resp.delete_cookie(_UI_COOKIE, path="/")


def _ui_may_sign_out(request: Request) -> bool:
    """Whether a sign-out's GET is one a person opens: a whole page, from this origin or a typed address (or a client that says neither). Another site's link, a sister origin's, a frame or an image is not."""
    return _ui_opened_as_page(request) and request.headers.get("sec-fetch-site", "none") in ("none", "same-origin")


async def ui_logout(request: Request):
    """Sign out: only when a person opens the address (typed, or a link on the board itself)."""
    if not _ui_may_sign_out(request):
        return PlainTextResponse("not signed out: to sign out, type this address into the browser's address bar", status_code=403, headers={"Cache-Control": "no-store"})
    from starlette.responses import HTMLResponse
    from stackshot.web.routes import my_boards as _mb
    who = forget_kept_rows(request)
    if who and _access.hourly("signout:" + who):      # a visit with no session of ours signs nobody out: no line; a cookie that stays valid is not a line for each visit: one an hour per account
        _access.event("signout", "ok", actor=who, account=who, board=_board())
    r = HTMLResponse(_mb.signed_out_page(), headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer"})
    _ui_end_session(request, r)
    return r


def register(mcp) -> None:
    """Add the three sign-in routes to the server's `mcp`, in the order they were declared in server.py. Called once."""
    _SERVER["mcp"] = mcp
    mcp.custom_route("/ui/login", methods=["GET"])(ui_login)
    mcp.custom_route("/ui/callback", methods=["GET"])(ui_callback)
    mcp.custom_route("/ui/logout", methods=["GET"])(ui_logout)
