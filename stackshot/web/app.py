"""app.py: the MCP application. `build` makes the FastMCP instance, adds the middleware in the order the server has always run them, installs the standby copy's route wrapper, and registers the board's own sign-in, the tools (web/tools/) and the routes (web/routes/), in that order.

server.py calls `build` once, at import, and keeps the result as `mcp`. What the tools and the routes need from the rest of the server (the passes, the stores, the helpers of the service areas) arrives as keyword arguments from web/wiring.py, late-bound: a callable looked up when it is called, so a suite that replaces the server's own still reaches it. This module imports nothing of server.py (web/ is one layer; CONTRIBUTING.md, Layout)."""
from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

from fastmcp import FastMCP
from mcp_types import Icon as _Icon
from starlette.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, Response
from starlette.routing import Match

from stackshot import version as _version
from stackshot.core import android_link as _android, config as _cfg, instance as _inst, invites as _invites, members as _members, readonly as _ro, readonly_standby as _standby, store as _store
from stackshot.core import behind_door as _door, frontdoor_identity as _ident, timing as _timing
from stackshot.core.instance import NAME
from stackshot.github import ghsync as _gh
from stackshot.web import i18n as _i18n, member_reach as _reach, uiprefs as _uiprefs
from stackshot.service import caller_pass as _caller_pass, member_scope as _scope, release_state as _release, review_verdicts as _review, vm_github as _vm_github
from stackshot.web import client_answer as _client_answer
from stackshot.web.compress import gzipped as _gzipped
from stackshot.web.auth import admin as _admin, oauth as _oauth, signin as _signin
from stackshot.web.auth.signin import _ui_renewed
from stackshot.web.auth import render_cookie as _render_cookie
from stackshot.web.ui import search as _ui_search
from stackshot.web import home_rows as _home_rows
from stackshot.web.board_home import _board_home_drop, use_links_open as _use_links_open, use_viewer as _use_viewer
from stackshot.web.tools.text import ZONE, _BOARD, _DESC_LINE_MAX, _DESC_MAX_LINES, _NEXT_WORDS, _SEVERAL, _WHO
from stackshot.web.tools import notes as _tool_notes
from stackshot.web.tools import brief as _tool_brief
from stackshot.web.tools import get as _tool_get
from stackshot.web.tools import files as _tool_files
from stackshot.web.tools import create as _tool_create
from stackshot.web.tools import update as _tool_update
from stackshot.web.tools import complete as _tool_complete
from stackshot.web.tools import sessions as _tool_sessions
from stackshot.web.tools import message as _tool_message
from stackshot.web.tools import route as _tool_route
from stackshot.web.tools import canvas as _tool_canvas
from stackshot.web.tools import anchors as _tool_anchors
from stackshot.web.tools import rules as _tool_rules
from stackshot.web.tools import invite as _tool_invite
from stackshot.web.tools import autonomy as _tool_autonomy
from stackshot.web.tools import start as _tool_start
from stackshot.web.tools import slack_post as _tool_slack_post
from stackshot.web import canvas_guard as _canvas_guard, delivery_gate as _delivery_gate, door_guard as _door_guard, frame_guard as _frame_guard, one_answer as _one_answer, refusal_drain as _refusal_drain, requestlog as _requestlog, stopping as _stopping
from stackshot.web.middleware import _AgentKeys, _ArgShape, _Fingerprint, _LinkIds, _MemberSources, _MembersOnly, _ReadOnly, _RefusalLog, _RetiredInputs
from stackshot.web.routes import client_api as _routes_client_api
from stackshot.web.routes import answers as _routes_answers
from stackshot.web.routes import memo_files as _routes_memo_files
from stackshot.web.routes import door_home as _routes_door_home, door_owns as _routes_door_owns, door_verify as _routes_door_verify
from stackshot.web.routes import search_json as _routes_search_json
from stackshot.web import page_notes as _page_notes
from stackshot.web import page_assets as _page_assets
from stackshot.web.routes import join as _routes_join
from stackshot.web.routes import member_menu as _routes_member_menu
from stackshot.web.routes import github_hook as _routes_github_hook
from stackshot.web.routes import my_boards as _routes_my_boards
from stackshot.web.routes import sessions_proxy as _routes_sessions_proxy
from stackshot.web.routes import user_shell as _routes_user_shell
from stackshot.web.ui import fragment as _fragment_mod
from stackshot.web.routes import app_passthrough as _routes_app_passthrough
from stackshot.web.routes import app_links as _routes_app_links
from stackshot.web.routes import app_signin_start as _routes_app_signin_start
from stackshot.web.routes import app_root_calls as _routes_app_root_calls
from stackshot.web import app_root_session as _app_root
from stackshot.web import sala_owner as _sala
from stackshot.web.routes import push_redirects as _routes_push_redirects
from stackshot.web.routes import ui_api as _routes_ui_api
from stackshot.web.routes import board_pages as _routes_board_pages
from stackshot.web.routes import answer_frame as _routes_answer_frame
from stackshot.web.routes import canvas as _routes_canvas
from stackshot.web.routes import brief as _routes_brief
from stackshot.web.routes import drive as _routes_drive

_ICON = "data:image/svg+xml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCA2NCA2NCI+PHJlY3Qgd2lkdGg9IjY0IiBoZWlnaHQ9IjY0IiByeD0iMTQiIGZpbGw9IiMxZjFmMjEiLz48cGF0aCBkPSJNMTUgMzRsMTIgMTIgMjItMjYiIGZpbGw9Im5vbmUiIHN0cm9rZT0iI2YwYTA2YSIgc3Ryb2tlLXdpZHRoPSI4IiBzdHJva2UtbGluZWNhcD0icm91bmQiIHN0cm9rZS1saW5lam9pbj0icm91bmQiLz48L3N2Zz4K"  # the board's favicon (<state>/site/favicon.svg), same mark everywhere


# the web routes of a warm standby copy. Every route registered with mcp.custom_route below goes through this wrapper (installed here,
# before the first one is declared): on the standby a request that is not a read (POST, PUT, PATCH, DELETE ...) is answered 503 with
# readonly.REFUSAL, and so is any method on /audit/now (it starts a run); a read goes on to its handler and an HTML answer gets the banner. The
# live instance runs the handler as it always did. FastMCP's own /mcp and OAuth routes are not custom routes: the tool middleware above refuses
# the writes there.
_BOARD_OF = "the members'" if _SEVERAL else f"{_members.first_name()}'s"      # whose task board the connector's instructions say it is


def _request_lang(request) -> str:
    """The language a request's page is drawn in: the signed-in person's stored choice (uiprefs.lang_of) when that language has a catalog loaded (i18n.available), else the board's default. Worked out once per
    request (kept on request.state); a visitor not signed in and a board with no locale folder read English without a second look at the catalog; a signed-in person who never picked reads the board's default (i18n.board_default: Korean when the locale folder holds a loaded ko.json, else English), and a saved choice, English included, wins."""
    try:
        got = getattr(request.state, "ui_lang", None)
        if got is not None:
            return got
        email = _signin._ui_person(request) if request.method in ("GET", "HEAD") else ""
        lang = _uiprefs.lang_of(email) if email else _i18n.DEFAULT
        lang = _i18n.norm(lang) if lang != _i18n.DEFAULT else lang
        request.state.ui_lang = lang
        return lang
    except Exception as e:  # noqa: BLE001  — a language that cannot be worked out is English, never a refused page
        print(f"page language not read: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
        return _i18n.DEFAULT


def _request_viewer(request) -> str:
    """The member a request's home is drawn for: the signed-in one on a board of several members; "" with one member, for nobody signed in and for a sign-in address no member has, who all get
    the page every member shares."""
    try:
        if request.method not in ("GET", "HEAD") or len(_members.members()) < 2:
            return ""
        p = _members.person_of_email(_signin._ui_email(request))
        return p.name if p is not None else ""
    except Exception as e:  # noqa: BLE001  — a viewer that cannot be worked out reads the shared page, never a refused one
        print(f"home viewer not read: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
        return ""


def _writer(request) -> str:
    """The viewer name a person's write is by, as `_request_viewer` names their reads: "" for one who reads the shared page."""
    try:
        if len(_members.members()) < 2:
            return ""
        p = _members.person_of_email(_signin._ui_email(request))
        return p.name if p is not None else ""
    except Exception as e:  # noqa: BLE001  — a writer that cannot be worked out: the shared page's readers wait for the draw
        print(f"home writer not read: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
        return ""


def _links_for(request) -> bool:
    """Whether this request is signed in as an admin of the instance whom its home viewer does not say so of (no viewer on a write, or an admin who is no member of this board): their session links stay."""
    try:
        email = _signin._ui_email(request)
        return bool(email) and not _scope.restricted(email) and not _scope.opens_sessions(_request_viewer(request))
    except Exception as e:  # noqa: BLE001  (an admin who cannot be told reads the names alone)
        print(f"session links not opened: {e.__class__.__name__}", file=sys.stderr, flush=True)
        return False


def _refused_page(request, missing: bool = False):
    """`my_boards.refused` in the request's own language."""
    tok = _i18n.set_current(_request_lang(request))
    try:
        return _routes_my_boards.refused(request, missing=missing)
    finally:
        _i18n.reset_current(tok)


def _fragment(request, resp):
    """A page's HTML answer marked `Vary: X-Sala-Shell` (every page answer, so no cache mixes the two forms), and, for a request with the header `X-Sala-Shell: 1`, the page's content-only fragment in place of the
    full page (ui/fragment.py, docs/board-ui.md): its validators go, the body is the fragment and `_panel_ordered` leaves it alone (no panel to order, no document to set the language on). Any other answer
    (a redirect, a 401, a page with no <main>) as it is; a page that cannot be changed is served whole, never refused for it."""
    try:
        if request.method not in ("GET", "HEAD"):
            return resp
        if _fragment_mod.wanted(request.headers) and _fragment_mod.is_signed_out(resp):      # a shell asking while signed out: a bare 401, never the sign-in page or a redirect to it (the shell handles the sign-in)
            bare = Response(status_code=401, headers={"Cache-Control": "no-store"})
            _fragment_mod.vary(bare)
            return bare
        if _fragment_mod.is_signed_out(resp):      # the sign-in redirect (or 401) a request without the header gets: it differs from the shell's bare 401, so a cache keeps the two apart
            _fragment_mod.vary(resp)
            return resp
        if not isinstance(resp, HTMLResponse) or not str(resp.media_type or "").startswith("text/html"):
            return resp
        _fragment_mod.vary(resp)
        if resp.status_code != 200 or not _fragment_mod.wanted(request.headers):
            return resp
        from stackshot.web.ui import render as r2
        page = r2.apply_panel_order(bytes(resp.body).decode("utf-8"), _uiprefs.panel_order(_signin._ui_person(request)))      # the cards a fragment keeps (/audits) come in the person's order
        out = _fragment_mod.to_fragment(page, _request_lang(request), request.url.path + ("?" + request.url.query if request.url.query else ""))
        if out is None:
            return resp
        resp.body = out.encode("utf-8")
        resp.headers["content-length"] = str(len(resp.body))
        for k in ("etag", "last-modified"):
            if k in resp.headers:
                del resp.headers[k]
        resp._ss_fragment = True
    except Exception as e:  # noqa: BLE001
        print(f"fragment not made: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    return resp


def _search_box(request, resp):
    """A page's HTML answer without the header's search box for a person who has the app's search (routes/sessions_proxy.py `has_app_search`: the owner); any other answer or person as it is. It runs
    on the whole page, before `_fragment` rewrites its scripts. A page that cannot be read is served as it was, never refused for it."""
    try:
        if request.method != "GET" or not isinstance(resp, HTMLResponse) or not str(resp.media_type or "").startswith("text/html"):
            return resp
        if not _routes_sessions_proxy.has_app_search(_signin._ui_signed_address(request)):
            return resp
        page = bytes(resp.body).decode("utf-8")
        out = _ui_search.without_box(page)
        if out != page:
            resp.body = out.encode("utf-8")
            resp.headers["content-length"] = str(len(resp.body))
    except Exception as e:  # noqa: BLE001
        print(f"search box not taken out: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    return resp


def _panel_ordered(request, resp):
    """A page's HTML answer with the side panel as the signed-in person left it: its sections in their saved order (ui/render_chrome.py apply_panel_order) and the panel closed when they closed
    it (apply_panel_open), and in their language (apply_lang: <html lang>, the page scripts' words, the fixed buttons); any other answer, a visitor not signed in and a person who never moved a
    section, closed the panel or picked a language get it as it is. The page is drawn in the default order with the panel open (the home is one kept draw per language), so both are put in on
    the way out and are in the first paint. A page that cannot be read or changed is served as it was, never refused for it."""
    try:
        if (request.method != "GET" or not isinstance(resp, HTMLResponse) or getattr(resp, "_ss_fragment", False)
                or resp.status_code != 200 or not str(resp.media_type or "").startswith("text/html")):
            return resp
        email = _signin._ui_person(request)
        from stackshot.web.ui import render as r2
        if not email:       # not signed in: nothing of a person's to put in
            return resp
        else:
            order, is_open = _uiprefs.panel_prefs(email)
            lang = _request_lang(request)
            if _uiprefs.is_default(order) and is_open and lang == _i18n.DEFAULT:
                return resp
            page = r2.apply_lang(r2.apply_panel_open(r2.apply_panel_order(bytes(resp.body).decode("utf-8"), order), is_open, lang), lang)
        resp.body = page.encode("utf-8")
        resp.headers["content-length"] = str(len(resp.body))
    except Exception as e:  # noqa: BLE001
        print(f"panel order not applied: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    return resp


def _member_menu(request, resp):
    """A page's HTML answer with the left menu in front of its frame, for a signed-in member who has no sala account (routes/member_menu.py `put`); any other answer and person as it is."""
    return _routes_member_menu.put(request, resp, _request_lang(request))


def _android_links(request, resp):
    """A page's HTML answer to an Android request with its session links plain (core/android_link.py: no target, so the installed app opens the sala app); any other answer, request or link as it is."""
    try:
        if (request.method != "GET" or not isinstance(resp, HTMLResponse) or resp.status_code != 200
                or not str(resp.media_type or "").startswith("text/html") or not _android.is_android(request.headers.get("user-agent"))):
            return resp
        page = bytes(resp.body).decode("utf-8")
        out = _android.plain_session_links(page, str(_cfg.get("client", "session_view") or ""))
        if out != page:
            resp.body = out.encode("utf-8")
            resp.headers["content-length"] = str(len(resp.body))
    except Exception as e:  # noqa: BLE001  — a page whose links cannot be changed is served as it was, never refused for it
        print(f"session links not changed: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
    return resp


_UI_WRITES = ("/items/", "/for-you/", "/landed/", "/runners/", "/prefs/")      # the write routes of the root pages: a post to one drops the kept home
_UI_WRITES_KEEP_HOME = ("/prefs/panel-open", "/prefs/lang")      # …except these: the home's draw does not depend on whether the panel is open (apply_panel_open puts it in per person on the way out) nor on whose language it is (each language has its own kept draw), so a toggle leaves the kept draws
_RO_REFUSED_PATHS = ("/audit/now",)
_RO_LIVE_ONLY = ("/runners", "/runners.json")       # these read GitHub and other machines over ssh on each request: the live board does that, a standby asks nobody


def _ro_with_banner(resp):
    """A standby copy's HTML answer with the banner under its <body ...> tag; any other answer as it is. The validators go: the page differs per request."""
    mt = str(getattr(resp, "media_type", "") or "")
    if not mt.startswith("text/html") or getattr(resp, "status_code", 200) >= 300:
        return resp
    try:
        raw = Path(resp.path).read_bytes() if isinstance(resp, FileResponse) else bytes(resp.body)
        page = _standby.with_banner(raw.decode("utf-8", "replace"), _store.STORE, ZONE)
    except Exception:  # noqa: BLE001  — a page that cannot carry the banner is served without it, never refused for it
        return resp
    drop = {"content-length", "content-type", "etag", "last-modified", "content-encoding"}
    return HTMLResponse(page, status_code=resp.status_code, headers={k: v for k, v in resp.headers.items() if k.lower() not in drop})


_custom_route_plain = None      # set by build: the route decorator FastMCP made, which the wrapper below calls


async def _held_request(request) -> bool:
    """Whether the request proves a caller who is held (service/member_scope.py `restricted`), by any of the ways a custom route takes one: the board's sign-in cookie, a machine token or a key pass
    as the bearer, the front door's signed identity, or else the sala app's cookie as sala's verify answers it (web/sala_owner.py, kept a minute)."""
    if (email := _signin._ui_email(request)) and _scope.restricted(email):
        return True
    auth = request.headers.get("authorization", "")
    if auth and (machine := _routes_client_api._client_machine(auth) or _caller_pass.pass_machine(auth)) and _scope.closed_out(_scope.MACHINE + machine):
        return True
    signed = request.headers.get(_ident.HEADER)
    if signed and (who := _door.check(signed).who) and _scope.restricted(who):
        return True
    if email or not _sala.enabled() or not (cookie := _sala.cookie_of(request)):
        return False
    verdict = await _sala.verify(cookie)
    return verdict.kind == "ok" and _scope.restricted(verdict.email)


async def _member_refusal(request, route: str):
    """The 403 for a member who is no admin of the instance on a route not opened to them (web/member_reach.py), else None. The log line names the route as declared, never
    the address asked for."""
    if route in _reach.ROUTES or not await _held_request(request):
        return None
    print(f"member refused: {request.method} {route}", file=sys.stderr, flush=True)
    words = _admin.REFUSED if route == "/audit/now" else "not open to members"      # an admin route keeps the admin guard's sentence
    return PlainTextResponse(words, status_code=403, headers={"Cache-Control": "no-store"})


def _vm_token_refusal(request, route: str):
    """The 403 for a board-held machine token on a /client route not named for it (web/member_reach.py `VM_TOKEN_ROUTES`), else None. A pass of a key is not one: it opens its own verbs."""
    if not route.startswith("/client/"):
        return None
    authorization = request.headers.get("authorization", "")
    if _caller_pass.by_name_pass(authorization) and not (_scope.BY_NAME.get() and request.method == "POST" and request.path_params.get("what") == _client_answer.VERB):      # the route's own 401 follows
        print(f"page pass refused: it opens /client/{_client_answer.VERB} at the board's name alone: {request.method} {route}", file=sys.stderr, flush=True)
    machine = _routes_client_api._client_machine(authorization, request)
    if not machine or _vm_github.delivery_key(machine) or _review.reviewer_key(machine) or _release.deployer_key(machine) or not _scope._board_only(_scope.MACHINE + machine):      # a delivery key: web/delivery_gate.py has held it to its own routes
        return None
    what = str(request.path_params.get("what", "")) if route == "/client/{what}" else route
    method = "GET" if request.method == "HEAD" else request.method
    if (method, what) in (_reach.PAGE_TOKEN_ROUTES if _routes_client_api._page_token(machine) else _reach.VM_TOKEN_ROUTES):      # the page token gets its own list in place of a VM's, never both
        return None
    said = what if route != "/client/{what}" or what in _reach.CLIENT_READS | _reach.CLIENT_WRITES else "{other}"      # a guessed name is the caller's words
    _reach.log_client_refusal(_scope.MACHINE + machine, method.lower(), said)
    return JSONResponse({"error": _reach.VM_TOKEN_CLOSED}, status_code=403, headers={"Cache-Control": "no-store"})


async def _log_member_403(request, route: str, resp) -> None:
    """The log line of a 403 a route's own guard gave a member who is no admin of the instance. The client API's one-segment route writes its own (web/routes/client_api.py).
    A `GET /client/...` that takes a machine's token alone answers a member's key pass 401: that refusal leaves its line here."""
    if resp.status_code == 401 and request.method == "GET" and route.startswith("/client/"):
        if (pm := _caller_pass.pass_machine(request.headers.get("authorization", ""))) and _caller_pass.held(pm):
            print(f"member refused: GET {route}", file=sys.stderr, flush=True)
        return
    if resp.status_code == 403 and route != "/client/{what}" and await _held_request(request):
        print(f"member refused: {request.method} {route}", file=sys.stderr, flush=True)


def _custom_route_ro(path, methods, **kw):
    route = path
    if _ro.is_read_only():       # on the standby every write method reaches the wrapper and is answered 503 with the sentence, not 405 (route table made once, at start)
        methods = list(dict.fromkeys([*methods, "POST", "PUT", "PATCH", "DELETE"]))
    deco = _custom_route_plain(path, methods=methods, **kw)

    def wrap(fn):
        import functools

        @functools.wraps(fn)
        async def guarded(request):
            if refused := _vm_token_refusal(request, route):
                return refused
            if refused := await _member_refusal(request, route):
                return refused
            path = request.url.path
            persons = request.method == "POST" and path.startswith(_UI_WRITES) and not path.startswith(_UI_WRITES_KEEP_HOME) and not path.endswith("/send-report")      # a write from a page of the board
            _timing.page(fn.__name__)
            if not _ro.is_read_only():
                grant = await _app_root.grant_for(request)      # None for nearly every request: the sala app's cookie at the root, for the owner (web/app_root_session.py)
                cookie = _app_root.begin(request, grant)
                tok = _i18n.set_current(_request_lang(request))      # the page handler draws in the person's language (i18n.current)
                try:
                    with _use_viewer(_request_viewer(request)), _use_links_open(_links_for(request)):      # …and the home as the signed-in member's (board_home.viewer)
                        resp = await fn(request)
                        await _log_member_403(request, route, resp)
                finally:
                    _i18n.reset_current(tok)
                    if persons:      # the person's next read of the rows shows it, so none drawn before is served (web/home_rows.py); however the handler ended
                        _home_rows.clear()
                        _board_home_drop(serve_behind=True, writer=_writer(request))      # and their next read of the home waits for a draw of it; others get their copy marked meanwhile
                with _timing.phase("post"):      # the rewrites of the drawn answer, gzip included
                    resp = _gzipped(request, _page_assets.externalize(request, _app_root.finish(_ui_renewed(request, _android_links(request, _member_menu(request, _panel_ordered(request, _fragment(request, _search_box(request, resp)))))), request, grant, cookie)))
                return resp
            if request.method not in ("GET", "HEAD", "OPTIONS") or path in _RO_REFUSED_PATHS:
                return PlainTextResponse(_ro.REFUSAL, status_code=503, headers={"Cache-Control": "no-store"})
            if path in _RO_LIVE_ONLY:
                return PlainTextResponse("this page reads GitHub and the other machines; on a read-only standby copy (STACKSHOT_READ_ONLY) it is on the live board.", status_code=503, headers={"Cache-Control": "no-store"})
            tok = _i18n.set_current(_request_lang(request))
            try:
                with _use_viewer(_request_viewer(request)), _use_links_open(_links_for(request)):
                    resp = await fn(request)
                    await _log_member_403(request, route, resp)
            finally:
                _i18n.reset_current(tok)
            return _gzipped(request, _page_assets.externalize(request, _ui_renewed(request, _ro_with_banner(_android_links(request, _member_menu(request, _panel_ordered(request, _fragment(request, resp))))))))
        deco(guarded)
        return fn
    return wrap


# ----------------------------------------------------------------------------- the board's address: /<board name>/...
# With [web] path_prefix set (ui.PREFIX = "/<name>"), the board's pages are also served at /<name>/..., and every other first path segment that is no route of the server is the
# address of some other board, which this server answers the way it answers a board it does not have. One pure ASGI wrapper does both, around the plain app (so the layers outside it, the
# frame guard and the request log, treat an answer from here and an answer from a route alike). With the key empty the wrapper is not installed: nothing is served differently.
_MACHINE_PATHS = frozenset({"api", "app-signin", "app-update", "mcp", "client", "ui", "frontdoor", ".well-known", "well-known", "authorize", "token", "register", "consent", "auth", "join", "healthz", "login", "verify", "keys", "hook"})   # the machines' and the sign-in's routes: only at the root address, never under a board's name (but for the board's own /<name>/client/... where [web] client_api_under_name is true)


class BoardAddress:
    """The board check of a request whose first path segment is no route of the server.

    The own prefix ("/<name>"): a signed-in member of this board gets the page, the prefix taken off the path the routes see (so every route, guard and test is the one that serves the root address).
    Anyone else, a path with a trick in it ("//", ".", "..", an encoded slash or backslash, other case) and every other first segment is one case: "no such board". Not signed in at all, a browser
    is sent to the sign-in with the address it asked for, a script gets the 401 the sign-in guard gives it; signed in, a person who is no member of this board, a board this server does not have and a
    path the board lacks all get the one 404 (the same status, headers and body: `my_boards.refused`, a page for a browser opening one, the plain `_not_found` for anything else). Root routes (the first segment is a route of the server, a page directory or a file name), the
    machines' routes and the sign-in are served as before, at the root address only. The one exception, off by default ([web] client_api_under_name): a request the router would hand to a declared
    `/client/...` route is also served under this board's own name, by the same route and its same token check, and with [web] page_token set so is `POST /keys/pass` for that one token."""

    def __init__(self, app: Any, prefix: str, aliases: tuple[str, ...] = ()):
        self.app = app
        self.prefix = prefix
        self.aliases = aliases      # other first segments that open this same board (core/board_names.py aliases): served exactly as the prefix, the same member check

    def __getattr__(self, name: str) -> Any:      # what the wrapper does not have itself (`state`, `router`, `routes` ...) is the app's
        return getattr(self.__dict__["app"], name)

    @staticmethod
    def _root_segment(first: str) -> bool:
        """True for a first segment that is no board's address: a route of the server (RESERVED), a configured page directory, or a file-like name (a board's name has no dot)."""
        from stackshot.core import board_names as _bn
        reserved = _bn.RESERVED if _routes_sessions_proxy.chat_at_root() else _bn.RESERVED - _bn.CHAT_ROOT_PAGES
        if first in reserved or first in {d.split("/", 1)[0].lower() for d in _cfg.page_dirs()}:
            return True
        return "." in first and first not in (".", "..")

    @staticmethod
    def _tricked(path: str, raw: str) -> bool:
        """A path that no browser sends and no page links to: an empty, "." or ".." part inside it, a backslash, a control character, an encoded slash, backslash or dot."""
        parts = path.split("/")[1:]
        if any(p in (".", "..") for p in parts) or any(p == "" for p in parts[:-1]) or "\\" in path or any(ord(c) < 32 or ord(c) == 127 for c in path):
            return True
        low = raw.lower()
        return "%2f" in low or "%5c" in low or "%2e" in low or "%00" in low

    def _address(self, scope: dict[str, Any]) -> tuple[str, str]:
        """("root", "") for a request this wrapper leaves alone, ("own", the path the routes see) for this board's address, ("alias", the path after it) for one of the board's aliases, ("none", "") for any other board's.
        ("join", "/join") is this board's setup page, `/<name>/join`, open to anyone on a board that can invite ([invites]): the address an invite's link names.
        ("client", "/client/...") is a call of this board's client API under its own name, only with [web] client_api_under_name true.
        ("pass", "/keys/pass") is the page token trading a claim under this board's own name, only with [web] page_token set as well."""
        path = str(scope.get("path") or "/")
        raw = bytes(scope.get("raw_path") or b"").split(b"?", 1)[0].decode("latin-1")
        if path == "/" or not path.startswith("/"):
            return "root", ""
        if path.startswith("//"):
            return "none", ""
        first = path[1:].split("/", 1)[0]
        from stackshot.core import board_names as _bn
        alias = first != self.prefix[1:] and first in _bn.aliases_of(self.prefix[1:], own=self.prefix[1:])      # a configured alias (`[board] aliases`): read live, and sent on to the own address once the caller is known to be a member
        own = first == self.prefix[1:] or first in self.aliases or alias
        if not own and self._root_segment(first) and not first.lower().startswith(self.prefix[1:] + "."):      # "<name>." is this board's name with a trick in it, no file's
            return "root", ""
        if not own or self._tricked(path, raw):
            return "none", ""
        rest = path[len(first) + 1:] or "/"
        if rest == "/join" and first == self.prefix[1:] and _invites.settings().on:
            return "join", rest
        if first == self.prefix[1:] and _cfg.web_client_api_under_name() and self._client_route(scope, rest):
            return "client", rest
        if first == self.prefix[1:] and rest == "/keys/pass" and scope.get("method") == "POST" and _cfg.web_page_token() and self._page_token_sent(scope):
            return "pass", rest
        return ("none", "") if rest.split("/")[1] in _MACHINE_PATHS else ("alias" if alias else "own", rest)

    @staticmethod
    def _page_token_sent(scope: dict[str, Any]) -> bool:
        """Whether the request's Authorization header is the page token ([web] page_token), by the name its own hash is filed under. A refusal leaves one line, with no word of what was sent."""
        from starlette.requests import Request
        machine = _routes_client_api._client_machine(Request(scope).headers.get("authorization", ""))
        if machine == _cfg.web_page_token():
            return True
        print(f"page token refused: POST /keys/pass by {'machine:' + machine if machine else 'no token of this board'}", file=sys.stderr, flush=True)
        return False

    def _client_route(self, scope: dict[str, Any], rest: str) -> str:
        """The pattern of the `/client/...` route the router would hand `rest` to, "" when it would hand it to none or to another route (so nothing but a declared client route is reached this way)."""
        inner = {**scope, "path": rest, "raw_path": rest.encode("utf-8")}
        for route in self.app.routes:
            if route.matches(inner)[0] == Match.FULL:
                pattern = str(getattr(route, "path", ""))
                return pattern if pattern.startswith("/client/") else ""
        return ""

    @staticmethod
    async def _not_found(scope: dict[str, Any], receive: Any, send: Any) -> None:
        await PlainTextResponse("not found", status_code=404)(scope, receive, send)

    async def _unknown_board(self, scope: dict[str, Any], receive: Any, send: Any, request: Any) -> None:
        """The 404 for a signed-in person at a path that names no board of theirs: `my_boards.refused`, in their language, the page every page refused on purpose shows. It holds nothing of the path, so a board
        that exists and an invented name get the same bytes. A path with a trick in it gets the plain 404."""
        path, raw = str(scope.get("path") or "/"), bytes(scope.get("raw_path") or b"").split(b"?", 1)[0].decode("latin-1")
        if path.startswith("//") or self._tricked(path, raw):
            await self._not_found(scope, receive, send)
            return
        await _refused_page(request)(scope, receive, send)

    async def _legacy(self, scope: dict[str, Any], receive: Any, send: Any) -> bool:
        """The old root address of a board page (web/legacy_redirect.py): True when this answered it. A member of the board (or anyone, where the edge decides who comes in) gets a 302 to the same address under
        the prefix, query kept; a browser not signed in gets the sign-in redirect for the new address (in the `/` shell for the address as asked, unless the query already names this board: web/legacy_redirect.py `hides`); a person signed in and on no list of this board's, a script's request and every other method get what the app says
        today, so no Location tells a non-member the board's address. With [web] legacy_redirects off a GET or HEAD of such an address is the one 404."""
        from stackshot.web import legacy_redirect as _lr
        if scope.get("method") not in ("GET", "HEAD") or not _lr.is_page(str(scope.get("path") or "")):
            return False
        if _lr.shell_page(str(scope.get("path") or ""), bytes(scope.get("query_string") or b"").decode("latin-1")):      # the shell's own address of a view is no old address: it is served, with the switch on or off
            return False
        if not _lr.enabled():
            await self._not_found(scope, receive, send)
            return True
        path = str(scope.get("path") or "")
        raw = bytes(scope.get("raw_path") or b"").split(b"?", 1)[0].decode("latin-1")
        where = None if self._tricked(path, raw) else _lr.target(scope, self.prefix)
        if where is None:
            return False
        from starlette.requests import Request
        from starlette.responses import RedirectResponse
        request = Request(scope)
        if _signin._ui_open() or _signin._auth_mode() == "off" or _signin._ui_email(request):
            resp = RedirectResponse(where, status_code=302)
        elif not _signin._ui_signed_in(request) and _signin._ui_is_navigation(request) and _signin._ui_opened_as_page(request):      # a frame (the answer frame's signed-out page, a canvas) is no page to sign in on: the app answers it as before
            from urllib.parse import quote
            query = bytes(scope.get("query_string") or b"").decode("latin-1")
            back = raw + ("?" + query if query else "") if _lr.hides(self.prefix, where, query) else where
            resp = RedirectResponse("/ui/login?next=" + quote(back, safe=""), status_code=302)
        else:
            return False
        resp.headers["Cache-Control"] = "no-store"
        await resp(scope, receive, send)
        return True

    async def _shell_view(self, scope: dict[str, Any], receive: Any, send: Any) -> bool:
        """True when this answered a shell view (`/projects?board=...` or a project's page, web/legacy_redirect.py `shell_page`; never an account view, `ACCOUNT_VIEWS`) asked by a person signed in who is no member of this board: the one 404 that
        `/<name>/audits` gives them (`_unknown_board`), so the shell's address shows a non-member nothing the board's own address does not. A member, a board with no sign-in of its own, and a person not signed in
        (the route's own sign-in answer) go on to the route."""
        from starlette.requests import Request
        from stackshot.web import legacy_redirect as _lr
        path = str(scope.get("path") or "")
        if path in _lr.ACCOUNT_VIEWS or not _lr.shell_page(path, bytes(scope.get("query_string") or b"").decode("latin-1")):      # the account's views belong to no one board: /closed asks the person's boards itself (my_boards.closed_review), /audits and /runners the admin guard
            return False
        request = Request(scope)
        if _signin._ui_open() or _signin._auth_mode() == "off" or not _signin._ui_signed_in(request) or _signin._ui_person(request):
            return False
        await self._unknown_board(scope, receive, send, request)
        return True

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return
        where, rest = self._address(scope)
        if where == "join":      # ahead of the sign-in and member check: the reader is not signed in yet
            await self.app({**scope, "path": rest, "raw_path": rest.encode("utf-8")}, receive, send)
            return
        if where in ("client", "pass"):      # ahead of the sign-in and member check too: a machine has no sign-in, and the route asks for its token as it does at the root
            _requestlog.note(scope, route=rest if where == "pass" else self._client_route(scope, rest).replace("{what}", "{other}"))      # the request log names the route as at the root; a handler that takes the verb names it
            named = _scope.BY_NAME.set(True)      # held to this board's own sessions (member_scope._board_only)
            try:
                await self.app({**scope, "path": rest, "raw_path": rest.encode("utf-8")}, receive, send)
            finally:
                _scope.BY_NAME.reset(named)
            return
        if where != "none" and scope.get("method") in ("GET", "HEAD"):      # the sala app's session (web/app_root_session.py), asked ahead of every check below that sends a browser to the sign-in
            from starlette.requests import Request
            seen = Request(scope)
            grant = await _app_root.grant_for(seen, rest if where != "root" else None)
            cookie = _app_root.begin(seen, grant)
            if cookie:
                scope = _app_root.with_cookie(scope, seen, grant, cookie)
                inner_send = send

                async def send(message: dict[str, Any]) -> None:      # noqa: F811  (the answer carries the session cookie, as `finish` puts it on a route's)
                    await inner_send(_app_root.finish_message(message, grant, cookie) if message.get("type") == "http.response.start" else message)
        if where == "root":
            if await self._legacy(scope, receive, send):
                return
            if await self._shell_view(scope, receive, send):
                return
            await self.app(scope, receive, send)
            return
        from starlette.requests import Request
        request = Request(scope)
        if _signin._ui_open() or _signin._auth_mode() == "off":      # no sign-in of the board's to read: the edge decides who gets here, and the names are the only check there is
            if where == "none":
                await self._not_found(scope, receive, send)
                return
        elif not _signin._ui_signed_in(request):
            from urllib.parse import quote
            from starlette.responses import RedirectResponse
            if scope.get("method") in ("GET", "HEAD") and (_fragment_mod.wanted(request.headers) or rest == _fragment_mod.ROUTES_PATH):      # a shell asking at this board's address (a fragment, or its route list) while signed out: the same bare 401 a page at the root gets (`_fragment`), never the sign-in redirect or a sentence
                resp = Response(status_code=401, headers={"Cache-Control": "no-store"})
            elif not _signin._ui_is_navigation(request):
                resp = PlainTextResponse("signed out: open the board in the browser to sign in again", status_code=401, headers={"Cache-Control": "no-store"})
            else:
                nxt = str(scope.get("path") or "/") + (("?" + scope["query_string"].decode("latin-1")) if scope.get("query_string") else "")
                resp = RedirectResponse("/ui/login?next=" + quote(nxt, safe=""), status_code=302)
            if scope.get("method") in ("GET", "HEAD"):
                _fragment_mod.vary(resp)      # the answer differs with the header, so no cache serves one form for the other
            await resp(scope, receive, send)
            return
        elif where == "none" or not _signin._ui_email(request):      # signed in, and no member of this board (or this is no board of this server's)
            await self._unknown_board(scope, receive, send, request)
            return
        if where == "alias":      # past the sign-in and member check above, so a non-member learns nothing of the board's name: a permanent redirect to the same path under the board's own name, query kept
            from starlette.responses import RedirectResponse
            raw = bytes(scope.get("raw_path") or b"").split(b"?", 1)[0].decode("latin-1") or str(scope.get("path") or "/")
            tail = raw[len(raw.split("/", 2)[1]) + 1:] or "/"
            query = bytes(scope.get("query_string") or b"").decode("latin-1")
            await RedirectResponse(self.prefix + tail + ("?" + query if query else ""), status_code=308)(scope, receive, send)
            return
        if rest == "/index.html" and scope.get("method") in ("GET", "HEAD"):      # the home's clean address is `<prefix>/`: a 302 (not a 301, like the old root addresses, so it can be switched off)
            from starlette.responses import RedirectResponse
            query = bytes(scope.get("query_string") or b"").decode("latin-1")
            await RedirectResponse(self.prefix + "/" + ("?" + query if query else ""), status_code=302, headers={"Cache-Control": "no-store"})(scope, receive, send)
            return
        inner = {**scope, "path": rest, "raw_path": rest.encode("utf-8"), "board_own_address": True, "board_prefix": self.prefix}      # the mark that tells `/<name>/` (this board's home) from the root `/` (the list of web/routes/my_boards.py)
        swapped = False
        canon: list[Any] = []

        async def answer(message: dict[str, Any]) -> None:
            """A text answer of 404 from a route says what is missing ("no such item", "no such file", "not found"): here it is the one 404 (`my_boards.refused`), so a member cannot tell which kind of path the board lacks either."""
            nonlocal swapped
            if message.get("type") == "http.response.start" and message.get("status") == 404 and any(
                    k.lower() == b"content-type" and v.lower().startswith(b"text/plain") for k, v in message.get("headers") or ()):
                swapped = True
                canon.append(_refused_page(Request(inner), missing=True))
                await send({"type": "http.response.start", "status": 404, "headers": canon[0].raw_headers})
            elif swapped and message.get("type") == "http.response.body":
                if not message.get("more_body"):
                    await send({"type": "http.response.body", "body": canon[0].body})
            else:
                await send(message)

        try:
            await self.app(inner, receive, answer)
        finally:
            for k in ("endpoint", "path_params"):      # the router names the route on the scope it was given: the request log outside reads it from this one (else every page under a name is "(unmatched)")
                if k in inner:
                    scope[k] = inner[k]


def install_board_address(mcp: Any) -> None:
    """Make `mcp.http_app(...)` return the app inside the board check, when [web] path_prefix names this board; with the key empty nothing is touched."""
    from stackshot.web import ui as _ui
    prefix = _ui.PREFIX
    if not prefix:
        return
    plain = mcp.http_app
    if _cfg.web_client_api_under_name():
        print(f"board address: the client API is also served at {prefix}/client/... ([web] client_api_under_name), with the token checks of /client", file=sys.stderr, flush=True)

    from stackshot.core import board_names as _bn, behind_door_settings as _door
    try:
        board = _door.settings().board
    except Exception:
        board = ""

    def http_app(*a: Any, **kw: Any) -> Any:
        return BoardAddress(plain(*a, **kw), prefix, _bn.aliases(prefix[1:], board))
    mcp.http_app = http_app


def build(
    *,
    handoff_brief,
    is_parked,
    evwait_preread,
    sender_not_owner,
    ask_after_write,
    update,
    busy_live,
    busy_read_at,
    fleet_names,
    message,
    anchor_release,
    watch_label,
    evw_boxes,
    machine_state,
    main_agent,
    client_get,
    recycle_wanted_tokens,
    answer,
    contact_label,
    runner_status,
    phase_sweep_status,
) -> FastMCP:
    """The server's MCP application, built once: the FastMCP instance with its middleware, the standby wrapper on `mcp.custom_route`, then the sign-in, the tools and the routes registered in this order (the route table's order is the order of these calls; the board pages' catch-all is last)."""
    global _custom_route_plain
    mcp = FastMCP(
        "stackshot",
        version=_version.read() or "unknown",      # serverInfo.version of the MCP initialize answer
        icons=[_Icon(src=_ICON, mime_type="image/svg+xml")],
        instructions=(
            f"{NAME} — {_BOARD_OF} task board (web UI: {_inst.BOARD_URL}). {_cfg.kind_line()} Items are HUMAN-LEVEL: a deliverable a session owns, a decision or "
            f"input {_WHO} must give, a blocker on someone outside, a handoff — never a working step. Subject = the work that closes the item, worded as a task and never as a finished state, with no tag (the group comes from the item's project); the finished outcome is the description's `Goal:` bullet. "
            f"Description = the item's background: what the item is + where it lives + what done means, as short `- ` bullets (one fact each, at most "
            f"{_DESC_MAX_LINES} lines of {_DESC_LINE_MAX} characters; parallel bullets under one parent, indented two spaces; the server refuses prose), live state only, never steps or commands for {_WHO} (those go in step). metadata.project = the item's gbrain page, projects/<slug> or infra/<slug> for a machine/service item (required; a bare slug is accepted and stored as the full key). sender = your "
            f"own session (cse_… id or name) on a create, an update, a confirm and a complete: the server records it as the item's creator ('created by' in History). mover = who moves it now (with none, the project's builder or fallback agent) (the item model, docs/design). metadata.needs = decision | external. A decision item on {_WHO}'s move (an ask written) comes off it, the server doing it in that same call, when the call changes its draft, options or ask, or a session the item names takes it over and marks it in progress, unless the call writes a fresh ask with its options. due = YYYY-MM-DD {_cfg.get('instance', 'timezone')}, only from a real deadline. next = {_NEXT_WORDS} "
            f"An update replaces only your own lines of next, and a line of yours it leaves out stays open unless marked done or dropped (clear_next=true wipes all). Ids read <board name>#<n> for a new item (its GitHub issue number; the old single-board id form still reads), {_gh.local_prefix()}#<n> for one created while "
            f"GitHub was down or the hour's writes were spent (temporary, until it takes its issue number), and <letter><n> for older items; write an id in "
            f"that shown form, never a store id such as {_gh.letter()}7. A board change that reflects a state change is matched by a project-page "
            f"update in the same turn, the page first (a page write up to five minutes before the change counts). If your session did not load {_BOARD}'s standing rulebook at start (a cloud or Cowork session), call the rules tool first and follow it: it overrides any default behaviour. A Claude Code session on the owner's machines has it already through CLAUDE.md and does not call it."
        ) + _cfg.file_pages_line() + _tool_invite.first_use(),
        auth=_oauth._auth(),
    )
    mcp.add_middleware(_requestlog.RequestRoute())      # first, so outermost: it names the request's route for the request log (web/requestlog.py), and changes nothing
    mcp.add_middleware(_Fingerprint(mcp))
    mcp.add_middleware(_LinkIds())
    # The refusal log, the members-only gate, the standby copy's read-only refusal and the retired-input refusal come after _LinkIds, in this order.
    mcp.add_middleware(_RefusalLog())
    mcp.add_middleware(_MembersOnly())
    mcp.add_middleware(_ReadOnly())
    mcp.add_middleware(_RetiredInputs())
    mcp.add_middleware(_ArgShape(mcp))
    mcp.add_middleware(_AgentKeys())    # the shadow check of the board-boundary write rule: off by default (service/agent_keys.py)
    mcp.add_middleware(_MemberSources())      # innermost: what a member who is no admin may name on a shared board (service/member_sources.py)
    _routes_sessions_proxy.install_framed_open(mcp)      # an item, canvas, Closed or Projects opened as a whole page goes to the manager's frame (chat_at_root)
    install_board_address(mcp)      # [web] path_prefix: the board's pages at /<name>/..., and the one answer for any other board's address (BoardAddress). Innermost, so the guards outside it treat its answers as a route's
    _one_answer.install(mcp)      # a request is answered once: what the app sends after a complete answer is dropped (web/one_answer.py). Inside every wrapper below, so the request log records the answer sent
    _door_guard.install(mcp)      # a board behind a front door checks the signed identity of a call to /mcp (web/door_guard.py); with no [behind_frontdoor] identity_secret_file it touches nothing. Before the request log's wrapper, so the log is the outermost and sees a refusal too
    _routes_user_shell.install(mcp)      # a request for a person's shell address ([user_vms]) is answered by web/routes/user_shell.py alone, never by a board route. Outside the board's address check; inside the frame guard
    _render_cookie.install(mcp)      # a request with a read-only render cookie is served for GET and HEAD of page views only, and refused 403 otherwise (web/auth/render_cookie.py). Inside the frame guard, so its refusals say the frame headers too
    _frame_guard.install(mcp)      # every response says that only this server's own origin may frame it (web/frame_guard.py). Around the guard above, so its refusals say it too; inside the request log
    _canvas_guard.install(mcp)      # the isolation headers of every answer under /canvas and /mockup (web/canvas_guard.py): in front of every route's sign-in guard, and around the frame guard, whose headers it replaces there
    _delivery_gate.install(mcp)      # a VM's delivery key reaches its own routes alone (web/delivery_gate.py). Around every layer and route above, so what is added there is refused it too
    _stopping.install(mcp)      # a held client poll ends at once when the server is told to stop (web/stopping.py); touches nothing else
    _refusal_drain.install(mcp)      # a status of 400 or more leaves only after the request's body is read, so the client is not reset (web/refusal_drain.py). Around every layer that refuses; inside the request log
    _timing.install(mcp)      # `Server-Timing` on page GETs and a line for a slow one (core/timing.py): around every layer above, inside the request log
    _requestlog.install(mcp)      # the HTTP app is served inside the request log's wrapper, outside every other layer
    _custom_route_plain = mcp.custom_route
    mcp.custom_route = _custom_route_ro
    _tool_notes.bind(main_agent=main_agent)
    _tool_brief.register(mcp, handoff_brief=handoff_brief, is_parked=is_parked)
    _tool_get.register(mcp)
    _tool_files.register(mcp)      # the `get_file` tool: a comment file read by a session with no token (web/tools/files.py)
    _tool_create.register(mcp, evwait_preread=evwait_preread, sender_not_owner=sender_not_owner)
    _tool_update.register(mcp, ask_after_write=ask_after_write, sender_not_owner=sender_not_owner, update=update, busy_live=busy_live, busy_read_at=busy_read_at)
    _tool_complete.register(mcp, sender_not_owner=sender_not_owner)
    _tool_sessions.register(mcp, fleet_names=fleet_names)
    _tool_message.register(mcp, message=message)
    _tool_route.register(mcp, anchor_release=anchor_release, watch_label=watch_label)
    _tool_anchors.register(mcp, evw_boxes=evw_boxes, machine_state=machine_state)
    _tool_rules.register(mcp)
    _tool_canvas.register(mcp)      # the `canvas` tool: add, update, history, undo and list of the pages the board keeps (web/tools/canvas.py)
    _tool_invite.register(mcp)      # the `invite` tool, only on a board whose [invites] names an admin (web/tools/invite.py)
    _tool_autonomy.register(mcp)      # the `autonomy` tool: a person's row of the autonomy profile, read only (web/tools/autonomy.py)
    _tool_start.register(mcp)      # the `start` tool: what a member's own chat app reads first, its role, the member's rules and what waits on them (web/tools/start.py)
    _tool_slack_post.register(mcp)      # the `slack_post` tool, only on a board whose [slack_post] names an agent (web/tools/slack_post.py)
    _signin.register(mcp)
    _routes_door_verify.register(mcp)      # `GET /frontdoor/verify` for the sign-in service, only on a board whose [behind_frontdoor] names a verify_secret_file (web/routes/door_verify.py)
    _routes_door_home.register(mcp)      # `GET /frontdoor/home-rows`: one board's home rows for one member, the read of the all-boards view at the address root (web/routes/door_home.py); only on a board that checks a front door's identity
    _routes_door_owns.register(mcp)      # `GET /frontdoor/owns`: which board an item id or a recipient belongs to, the front door's question when a call names no board and the caller is on several (web/routes/door_owns.py); only on a board that checks a front door's identity
    _routes_search_json.register_door(mcp)      # `GET /frontdoor/search`: one board's search results for one member, asked by `/search.json` of the server that answers it (web/routes/search_json.py); only on a board that checks a front door's identity
    _page_notes.register(mcp)      # `POST /frontdoor/page-written`: the front door says a brain write happened, the board commits that page (web/page_notes.py); door-internal, no tool
    _routes_client_api.register(mcp, client_get=client_get, recycle_wanted_tokens=recycle_wanted_tokens)
    _routes_answers.register(mcp, answer=answer)
    _routes_memo_files.register(mcp)      # the files of a memo-box note: upload and the two downloads (web/routes/memo_files.py)
    _routes_ui_api.register(mcp, contact_label=contact_label, runner_status=runner_status, phase_sweep_status=phase_sweep_status)
    _routes_github_hook.register(mcp)      # `POST /hook/github`: GitHub's webhook for the CI runners page, 404 until [runners] webhook_secret_file is set (web/routes/github_hook.py)
    _routes_join.register(mcp)      # `GET /join`, the setup page an invite's link names, only on a board that can invite (web/routes/join.py); before the catch-all
    _routes_member_menu.register(mcp)      # `GET /not-set-up/<row>`: the page a sala screen's row of the left menu opens for a member without sala (web/routes/member_menu.py); before the catch-all
    _routes_my_boards.register(mcp)      # `GET /boards`, the signed-in person's boards; a 404 on a board that reads no front door's members file (web/routes/my_boards.py); before the catch-all
    _routes_user_shell.register(mcp)      # `GET /shell`: a person's own machine, handed over to their shell address (web/routes/user_shell.py); before the catch-all
    _routes_sessions_proxy.register(mcp)      # `/sessions/...`: the sessions manager's pages for the board's owner, passed through to its private listener when [sessions_proxy] names one (web/routes/sessions_proxy.py); before the catch-all
    _routes_app_signin_start.register(mcp)      # `GET /app-signin/start`: the app's browser sign-in, behind the board's own login for its owner (web/routes/app_signin_start.py); before the family's pass-through
    _routes_app_passthrough.register(mcp)      # `/app-signin/{nonce,google,signout}` and `/app-update/{latest,apk}`: the sala app's sign-in and update calls, passed through to the sala listener when [sala_app] is a table; every other address under them is a 404 (web/routes/app_passthrough.py); before the catch-all
    _routes_app_root_calls.register(mcp)      # `POST /api/call-record` and `POST /api/push/unsubscribe`: the sala app's two signed calls, for the owner the sala cookie proves, passed through the relay; every other address under /api is a 404 (web/routes/app_root_calls.py); before the catch-all
    _routes_push_redirects.register(mcp)      # `GET /chat` and `GET /s/<name>`: a push url's two addresses, redirected into /sessions/ (web/routes/push_redirects.py); before the catch-all
    _routes_answer_frame.register(mcp)      # before the catch-all of board_pages, which answers the address for a person with no origin set
    _routes_canvas.register(mcp)      # before the catch-all too
    _routes_drive.register(mcp)      # `GET /drive`, the Drive opener page (web/routes/drive.py); before the catch-all too
    _page_assets.register(mcp)      # `GET /static/<hash>.js|css`, the pages' scripts and styles (web/page_assets.py); before the catch-all too
    _routes_app_links.register(mcp)      # `GET /.well-known/assetlinks.json`: Android's App Links check, no sign-in (web/routes/app_links.py); before the catch-all too
    _routes_brief.register(mcp, contact_label=contact_label)      # /items/<key>/brief, before the catch-all too
    _routes_board_pages.register(mcp, contact_label=contact_label)
    return mcp
