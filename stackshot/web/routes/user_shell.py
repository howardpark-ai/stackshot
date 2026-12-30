"""user_shell.py (web/routes): a person's shell on their own virtual machine, and on nothing else.

    GET /shell?arg=<session>        on the board's address, with [sessions_proxy] chat_at_root: the instance owner's terminal page (routes/sessions_proxy.py)
    GET /shell?arg=<session>        from the sala app (` salaapp/` in the User-Agent) on the board's browser host: first of all a 302 to the same address and query on the app host (`[sala_app] origins`, the first), where the app has its session
    GET /shell                      on the board's address: for a signed-in person with a record in `[user_vms]` (core/user_vm_config.py), a page that hands them over to their own shell address
    POST /shell/enter               on the person's shell address: takes the one-time ticket of that page and starts a shell session for this address
    HTTP and WebSocket /shell/...   on the person's shell address: passed on to the listener of their own machine

Which machine a request reaches is decided by the signed-in person alone: no address, query or header names a person or a machine. It is the record of the person who signed in, and only on that
record's own web address; every other person, the people who run the instance included, is refused before the machine is contacted. With no record nothing is served. The instance owner's
pages under `/sessions/` (routes/sessions_proxy.py) are another route with another listener and key, and this module neither reads their requests nor sends anything to their machine.

The machine's pages are its owner's to change, so they are served from an address of their own, never from the board's: a script in them holds no board sign-in. Every request for such an
address is answered here (`install`), and no board page, API or MCP route is served on it.

Tickets and shell sessions live in this process's memory: a ticket is good once and for TICKET_SECONDS, a session for SESSION_SECONDS and never longer than the board sign-in it was opened with, which is
asked again on every use (`_signed_in`). Both hold the machine record they were opened under and are refused once it differs. A sign-in that ends, by a sign-out or by another person's in its place (`signin.SIGNED_OUT`), ends all sessions of its person at once, and so does a restart. An open
socket or answer is closed with its session, and within RECHECK_SECONDS when the sign-in runs out, the record changes or the account is removed.

Each session and socket opened and each refusal is a line of the access log (`_log`), with whose shell it is and who asked, never a ticket, a session or a cookie.

To the machine go the headers it trusts, the signed-in person's address (`X-Auth-Request-Email`, which a machine set up by salamander's member install reads, and `X-Forwarded-User`) and `X-Stackshot-Proxy-Key` (that machine's own key), with `X-Forwarded-Prefix: /shell`; the browser's cookie, authorization and any
identity or key header it sent never go, and the certificate must be the record's `cert_file`.
"""
from __future__ import annotations

import asyncio
import html
import json
import os
import secrets
import ssl
import sys
import threading
import time
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any
from urllib.parse import parse_qs, urlsplit

from starlette.datastructures import Headers
from starlette.requests import HTTPConnection, Request
from starlette.responses import HTMLResponse, PlainTextResponse, RedirectResponse, Response
from starlette.websockets import WebSocket

from stackshot.web import page_title as _pt
from stackshot.core import access_log as _access
from stackshot.core import behind_door_members as _door_members
from stackshot.core import config as _cfg
from stackshot.core import frontdoor_files as _files
from stackshot.core import invites as _invites
from stackshot.core import members as _members
from stackshot.core import readonly as _ro
from stackshot.core import sala_app_config as _sala_app
from stackshot.core import sessions_proxy_config as _sp_conf
from stackshot.core import user_vm_config as _conf
from stackshot.web import upstream_client as _upstream
from stackshot.web.auth import render_cookie as _render
from stackshot.web.auth import signin as _signin
from stackshot.web.routes import sessions_proxy as _sp
from stackshot.web.ui import member_menu as _menu

PREFIX = "/shell"
EMAIL_HEADER = "X-Auth-Request-Email"      # the identity header a machine's sign-in check reads (salamander contrib/member/install.sh, SALA_OWNER_IDENTITY_HEADER)
ENTER = PREFIX + "/enter"
COOKIE = "__Host-stackshot_shell"
TICKET_SECONDS = 60
SESSION_SECONDS = 12 * 3600
MAX_PER_PERSON = 20      # open tickets or sessions of one person; the oldest goes first
MAX_BODY = 1 << 20
MAX_TICKET_BODY = 4096
RECHECK_SECONDS = 5.0
_NO_STORE = {"Cache-Control": "no-store"}
_DROP_ANSWER = _sp._DROP_ANSWER | {"clear-site-data", "strict-transport-security", "x-frame-options"}


@dataclass(frozen=True)
class Grant:
    who: str
    vm: _conf.VM    # the machine record it was opened under: any change of it ends what it holds
    until: float
    signin: str = field(repr=False)      # the board cookie it was opened with: the sign-in it lasts no longer than
    gone: asyncio.Event = field(default_factory=asyncio.Event, repr=False, compare=False)      # set when its sign-in ended: what it holds open closes at once


_lock = threading.Lock()
_tickets: dict[str, Grant] = {}
_sessions: dict[str, Grant] = {}
_ended: dict[tuple[str, float], float] = {}      # (address, issue time) of each sign-in that ended before its time -> when it runs out: its cookie, sent again, opens no shell


def _now() -> float:
    return _signin._ui_now()


def _put(store: dict[str, Grant], grant: Grant) -> str:
    token = secrets.token_urlsafe(32)
    with _lock:
        for old in [t for t, g in store.items() if g.until <= _now()]:
            del store[old]
        theirs = [t for t, g in store.items() if g.who == grant.who]
        for old in theirs[: max(0, len(theirs) - MAX_PER_PERSON + 1)]:
            del store[old]
        store[token] = grant
    return token


def _find(store: dict[str, Grant], token: str, take: bool = False) -> Grant | None:
    with _lock:
        grant = store.pop(token, None) if take else store.get(token)
    return grant if grant and grant.until > _now() else None


def signed_out(cookie: dict[str, Any]) -> None:
    """A sign-in of the board ended (`cookie`: its payload): end every ticket and shell session of its person, and let that sign-in open no other."""
    who = str(cookie.get("email") or "")
    with _lock:
        for key in [k for k, until in _ended.items() if until <= _now()]:
            del _ended[key]
        _ended[(who, cookie.get("iat") or 0)] = float(cookie.get("exp") or 0)
        for store in (_tickets, _sessions):
            for token in [t for t, g in store.items() if g.who == who]:
                store.pop(token).gone.set()


def _off() -> bool:
    """True on a board that asks for no sign-in of its own: there is nobody to tell apart, so there is no shell."""
    return _signin._ui_open() or _signin._auth_mode() == "off"


def has_shell(address: str) -> bool:
    """Whether `address` has a usable machine record, so the menu's Shell row leads to it."""
    return bool(address) and not _off() and address in _conf.table().vms


def _signed_in(who: str, signin: str) -> bool:
    """Whether the board cookie `signin` is still a sign-in of `who`: signed with the present key, not run out, and not ended by a sign-out or by another person's sign-in."""
    email, _sub, issued = _signin._ui_account_of(signin)
    return email == who and (who, issued or 0) not in _ended


def _stands(grant: Grant) -> bool | None:
    """Whether the sign-in and the account behind `grant` still give access; None when that cannot be told now."""
    if not _signed_in(grant.who, grant.signin):
        return False
    _email, sub, issued = _signin._ui_account_of(grant.signin)
    failed = _door_members.failed_reads
    holds = _invites.session_standing(grant.who, sub, issued)
    if not holds:
        return holds
    if _members.person_of_email(grant.who) or _door_members.listed(grant.who):
        return True
    return None if _door_members.failed_reads != failed else False


def _why_not(grant: Grant | None, vm: _conf.VM, none: str) -> str:
    """Why this ticket or session does not open the shell of `vm`, "" when it does; `none`: the word for one that is not there."""
    if grant is None:
        return none
    if grant.who != vm.address:
        return "not_theirs"
    if grant.vm != vm:
        return "record_changed"
    stands = _stands(grant)
    return "" if stands else "cannot_check" if stands is None else "no_access" if _signed_in(grant.who, grant.signin) else "sign_in_ended"


def _log(event: str, reason: str = "", *, account: str = "", actor: str = "") -> None:
    """The access log's line for what was opened, or for a refusal when there is a `reason`. `account`: whose shell; `actor`: who asked, where that is known. No ticket, session or cookie is ever handed in."""
    if reason:
        _access.refusal(event, reason=reason, account=account, actor=actor, board=_signin._board())
    else:
        _access.event(event, account=account, actor=actor, board=_signin._board())


def _text(status: int, text: str) -> Response:
    return PlainTextResponse(text, status_code=status, headers=_NO_STORE)


def _label() -> str:
    return _menu.label(next(r for r in _menu.rows() if r["id"] == "shell"))


def _page(body: str, status: int = 200) -> Response:
    page = (f'<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">{_pt.head(_label())}</head>'
            f"<body>{body}</body></html>")
    # `origin`: the browser then sends the board's origin with the form, which `_enter` asks for (with `no-referrer` it would send `null`)
    return HTMLResponse(page, status_code=status, headers={**_NO_STORE, "Referrer-Policy": "origin"})


def _to_app_host(request: Request) -> Response | None:
    """The 302 for the sala app's tap on a session's Shell link of the board's browser host, where the app holds no session, to the same address on the app host; else None. The app host
    keeps its own gate, so this opens nothing. The target host is the configured one, never the request's; a request on an app host is left alone, so there is no loop."""
    if request.method != "GET" or "arg" not in request.query_params or request.scope.get("board_own_address"):      # `/<name>/shell` arrives here rewritten to `/shell` (web/app.py BoardAddress)
        return None
    from stackshot.web.routes.answer_frame import app_token as _app_token      # at call time: answer_frame imports board_pages, which imports the route modules
    if not _app_token(request.headers.get("user-agent", "")).lower().startswith("salaapp/"):
        return None
    apps = [_conf.host_of(urlsplit(o).netloc) for o in _sala_app.settings().origins]
    host = _conf.host_of(request.headers.get("host") or "")
    if not apps or host in apps or host not in {urlsplit(o).netloc for o in _board_origins()}:
        return None
    query = request.scope.get("query_string", b"").decode("latin-1")      # RedirectResponse percent-encodes whatever could break a header
    return RedirectResponse(f"https://{apps[0]}{PREFIX}?{query}", status_code=302, headers=_NO_STORE)


async def shell(request: Request) -> Response:
    """`GET /shell` on the board's address. With `?arg=` while the sessions manager's pages are at the root it is the instance owner's terminal page, passed on with every check of
    `/sessions/terminal` (routes/sessions_proxy.py root_page); this way takes no query of its own.
    Before all of that, the sala app's `?arg=` on the browser host is sent to the app host (`_to_app_host`)."""
    if to_app := _to_app_host(request):
        return to_app
    if "arg" in request.query_params:
        from stackshot.web.routes import sessions_proxy as _sessions      # here, not at the top: it is that module's page
        if _sessions.chat_at_root():
            return await _sessions.root_page(request)
    if _off() or request.scope.get("board_own_address"):
        return _text(404, "not found")
    who, signin = _signin._ui_signed_address(request), request.cookies.get(_signin._UI_COOKIE, "")

    def refuse(reason: str, status: int, text: str) -> Response:
        _log("shell_open", reason, account=who, actor=who)
        return _text(status, text)
    if not who or not _signed_in(who, signin):
        if not _signin._ui_is_navigation(request):
            return refuse("signed_out", 401, "signed out: open the board in the browser to sign in again")
        return RedirectResponse("/ui/login?next=%2Fshell", status_code=302, headers=_NO_STORE)
    try:
        read_only_cookie = bool(request.scope.get(_render.MARK) or json.loads(_signin._ui_unsign(signin)).get("ro"))
    except Exception:  # noqa: BLE001
        read_only_cookie = True
    if read_only_cookie or not _signin._ui_opened_as_page(request):
        return refuse("read_only_cookie" if read_only_cookie else "not_a_page", 403, "forbidden")
    vm = _conf.table().vms.get(who)
    if vm is None:
        return refuse("no_machine", 404, "not found")
    grant = Grant(who, vm, _now() + TICKET_SECONDS, signin)
    if why := _why_not(grant, vm, ""):
        return refuse(why, 404, "not found")
    if _ro.is_read_only():
        return refuse("standby", 503, _ro.REFUSAL)
    ticket = _put(_tickets, grant)
    return _page(f'<form method="post" action="{html.escape(vm.origin + ENTER)}"><input type="hidden" name="ticket" value="{ticket}">'
                 f"<button>{html.escape(_label())}</button></form><script>document.forms[0].submit()</script>")


def _board_origins() -> set[str]:
    out = set()
    for table, key in (("auth", "base_url"), ("instance", "board_url")):
        u = urlsplit(str(_cfg.get(table, key) or ""))
        if u.scheme and u.netloc:
            out.add(f"{u.scheme}://{_conf.host_of(u.netloc)}")
    return out


def _from(conn: HTTPConnection) -> str:
    """The request's `Origin` in one spelling, "" for none."""
    u = urlsplit(conn.headers.get("origin") or "")
    return f"{u.scheme}://{_conf.host_of(u.netloc)}" if u.scheme and u.netloc else ""


def _record(conn: HTTPConnection) -> _conf.VM | None:
    """The one record whose shell address this request is for."""
    host = _conf.host_of(conn.headers.get("host") or "")
    return next((vm for vm in _conf.table().vms.values() if vm.web_host == host), None)


def _session(conn: HTTPConnection, vm: _conf.VM) -> tuple[str, Grant | None, str]:
    """(token, session, "") when the request's cookie is a live session of this address's own person, else (token, the session it is of or None, why it is refused)."""
    token = conn.cookies.get(COOKIE, "")
    grant = _find(_sessions, token)
    return token, grant, _why_not(grant, vm, "no_session")


def _signed_out_answer(conn: Request) -> Response:
    if not _signin._ui_is_navigation(conn):
        return _text(401, "signed out: open the shell from the board again")
    board = str(_cfg.get("auth", "base_url") or "").rstrip("/")
    return _page(f'<p><a href="{html.escape(board + PREFIX)}">{html.escape(_label())}</a></p>', status=401)      # a link, not a redirect: a refused cookie must not loop


async def _enter(request: Request, vm: _conf.VM) -> Response:
    """Turn the one-time ticket the board's page posts into this address's session cookie. Only a form of the board's own page is taken, so nobody can be signed in here by another page's link."""
    def refuse(reason: str, status: int, text: str, actor: str = "") -> Response:
        _log("shell_open", reason, account=vm.address, actor=actor)
        return _text(status, text)
    if request.method != "POST":
        return refuse("method", 405, "method not allowed")
    if _from(request) not in _board_origins():
        return refuse("cross_origin", 403, "cross-origin request refused")
    body = b""
    async for part in request.stream():
        body += part
        if len(body) > MAX_TICKET_BODY:
            return refuse("too_large", 413, "request too large")
    token = parse_qs(body.decode("latin-1")).get("ticket", [""])[0]
    grant = _find(_tickets, token, take=True)
    why = _why_not(grant, vm, "bad_ticket")
    if grant is None or why:
        return refuse(why, 403, "forbidden", grant.who if grant else "")
    sid = _put(_sessions, Grant(grant.who, vm, _now() + SESSION_SECONDS, grant.signin))
    # a page of this address that goes on by itself, not a redirect: a redirect keeps the board's page as the one asking (`Sec-Fetch-Site` not same-origin), so a front page that redirects would be refused
    answer = _page(f'<meta http-equiv="refresh" content="0;url={PREFIX}/"><p><a href="{PREFIX}/">{html.escape(_label())}</a></p>')
    answer.set_cookie(COOKIE, sid, max_age=SESSION_SECONDS, path="/", secure=True, httponly=True, samesite="lax")
    _log("shell_open", account=vm.address, actor=grant.who)
    return answer


def _secret(path: str) -> str:
    try:
        value = _files.read_secret(os.path.expanduser(path), "key_file")
    except _files.FileError:
        return ""
    return value if value.isascii() and not any(c.isspace() for c in value) else ""


def _key(vm: _conf.VM) -> str:
    """This machine's relay key, "" when it cannot be used: unreadable, weak, or the same as another machine's or the owner's."""
    value = _secret(vm.key_file)
    if not value:
        return ""
    others = [other.key_file for other in _conf.table().vms.values() if other.address != vm.address]
    owner = _sp_conf.settings()
    if owner.present:
        others.append(owner.key_file)
    return "" if any(_secret(path) == value for path in others) else value


@lru_cache(maxsize=256)
def _context_of(path: str, _stamp: int) -> ssl.SSLContext:
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)      # verifies the name and the chain, and starts with no trusted authority at all
    ctx.load_verify_locations(cafile=path)
    return ctx


def _context(vm: _conf.VM) -> ssl.SSLContext | None:
    """A context that trusts this machine's certificate and nothing else, or None when the file cannot be used."""
    path = os.path.expanduser(vm.cert_file)
    try:
        return _context_of(path, os.stat(path).st_mtime_ns)
    except (OSError, ssl.SSLError):
        return None


class _Open:
    """An open socket or answer: it lasts while its session, its record and its account do (`_sp._while_it_stands` reads `removed`)."""

    def __init__(self, token: str, grant: Grant, vm: _conf.VM) -> None:
        self.token, self.grant, self.vm = token, grant, vm

    def stands(self) -> bool:
        grant = _find(_sessions, self.token)
        return bool(grant and not _off() and not _ro.is_read_only() and _conf.table().vms.get(grant.who) == self.vm and _stands(grant) is not False)

    async def removed(self, what: str) -> None:
        while True:
            try:
                await asyncio.wait_for(self.grant.gone.wait(), RECHECK_SECONDS)
            except TimeoutError:
                pass
            try:
                if not self.grant.gone.is_set() and self.stands():
                    continue
            except Exception as e:  # noqa: BLE001  (no answer about the session)
                print(f"user_shell: could not check {what} ({e.__class__.__name__}), which stays open", file=sys.stderr, flush=True)
                continue
            print(f"user_shell: closed {what}: its session, record or account is gone", file=sys.stderr, flush=True)
            return


def _upstream_headers(conn: HTTPConnection, who: str, key: str) -> dict[str, str]:
    """What the machine is told about the caller, ours only: none of these is in the list of the browser's headers that go on."""
    return {EMAIL_HEADER: who, _sp.USER_HEADER: who, _sp.KEY_HEADER: key, _sp.PREFIX_HEADER: PREFIX, **dict(_sp.forwarded_for(conn))}


async def _pass_on(request: Request, vm: _conf.VM, token: str, grant: Grant, path: str) -> Response:
    def refuse(reason: str, status: int, text: str) -> Response:
        _log("shell_request", reason, account=vm.address, actor=grant.who)
        return _text(status, text)
    key, context = _key(vm), _context(vm)
    if not key or context is None or not vm.address.isprintable():
        return refuse("bad_record", 403, "forbidden")
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > MAX_BODY:
        return refuse("too_large", 413, "request too large")
    body = b""
    if request.method in _sp.BODY_METHODS:
        async for part in request.stream():
            body += part
            if len(body) > MAX_BODY:
                return refuse("too_large", 413, "request too large")
    headers = {k: v for k, v in ((n, request.headers.get(n)) for n in _sp.FORWARD) if v}
    headers.update(_upstream_headers(request, vm.address, key))
    headers["host"] = vm.host
    if request.headers.get("origin"):
        headers["origin"] = f"https://{vm.host}"
    import httpx2 as httpx
    url = vm.url + path + (("?" + request.url.query) if request.url.query else "")
    read = None if path.rstrip("/").endswith("/stream") else vm.timeout_seconds
    client = _upstream.client(vm.url, vm.host, context)
    try:
        sent = client.build_request(request.method, url, headers=headers, content=body or None, timeout=httpx.Timeout(vm.timeout_seconds, read=read), extensions={"sni_hostname": vm.host})
        resp = await client.send(sent, stream=True)
    except Exception as e:  # noqa: BLE001  (a connection, certificate or timeout failure: one sentence, the class only)
        print(f"user_shell: a machine did not answer ({e.__class__.__name__})", file=sys.stderr, flush=True)
        return _text(502, "your machine did not answer")

    async def chunks():
        try:
            async for part in resp.aiter_raw():
                yield part
        finally:
            await resp.aclose()

    out: dict[str, str] = {}
    own = f"https://{vm.host}"
    for k, v in resp.headers.items():
        low = k.lower()
        if low in _DROP_ANSWER or low.startswith("access-control-"):
            continue
        if low == "location" and (v == own or v.startswith(own + "/")):
            v = PREFIX + (v[len(own):] or "/")
        out[k] = v
    if request.method == "HEAD":
        await resp.aclose()
        answer: Response = Response(status_code=resp.status_code, headers=out)
    else:
        answer = _upstream.Relayed(resp, _sp._while_it_stands(chunks(), _Open(token, grant, vm)), status_code=resp.status_code, headers=out)
    answer.headers.append("x-frame-options", "SAMEORIGIN")
    answer.headers.append("content-security-policy", "frame-ancestors 'self'")      # beside whatever policy the machine sent: the browser holds to both
    return answer


async def _http(request: Request) -> Response:
    """Every HTTP request for a shell address."""
    vm, actor = _record(request), ""

    def refuse(reason: str, status: int, text: str) -> Response:
        _log("shell_request", reason, account=vm.address if vm else "", actor=actor)
        return _text(status, text)
    if _off():
        return _text(404, "not found")
    if _ro.is_read_only():
        return refuse("standby", 503, _ro.REFUSAL)
    path = request.url.path
    if path in ("/", PREFIX):
        return RedirectResponse(PREFIX + "/", status_code=302, headers=_NO_STORE)
    if vm is None or not path.startswith(PREFIX + "/"):
        return _text(404, "not found")
    if path == ENTER:
        return await _enter(request, vm)
    token, grant, why = _session(request, vm)
    actor = grant.who if grant else ""
    if grant is None or why:
        _log("shell_request", why, account=vm.address, actor=actor)
        return _signed_out_answer(request)
    # another site's page, a sibling shell address included, opens nothing but the front page
    opening = request.method in ("GET", "HEAD") and path == PREFIX + "/" and not request.url.query
    if request.headers.get("sec-fetch-site") in ("cross-site", "same-site") and not opening:
        return refuse("cross_origin", 403, "cross-origin request refused")
    if request.method not in _sp.METHODS:
        return refuse("method", 405, "method not allowed")
    if (request.method not in ("GET", "HEAD") or request.headers.get("origin")) and _from(request) != vm.origin:
        return refuse("cross_origin", 403, "cross-origin request refused")
    upstream = _sp._upstream_path(request, PREFIX)
    if upstream is None:
        return refuse("bad_path", 404, "not found")
    return await _pass_on(request, vm, token, grant, upstream)


async def _socket(ws: WebSocket) -> None:
    """Every WebSocket for a shell address: checked whole before it is accepted and before the machine is contacted."""
    vm = _record(ws)
    if vm is None or _off():
        return await ws.close(code=_sp.WS_CLOSE_POLICY)

    async def refuse(reason: str, actor: str = "") -> None:
        _log("shell_socket", reason, account=vm.address, actor=actor)
        await ws.close(code=_sp.WS_CLOSE_POLICY)
    if _ro.is_read_only():
        return await refuse("standby")
    if _from(ws) != vm.origin:
        return await refuse("cross_origin")
    token, grant, why = _session(ws, vm)
    if grant is None or why:
        return await refuse(why, grant.who if grant else "")
    path = _sp._upstream_path(ws, PREFIX)
    if path is None:
        return await refuse("bad_path", grant.who)
    key, context = _key(vm), _context(vm)
    if not key or context is None or not vm.address.isprintable():
        return await refuse("bad_record", grant.who)
    import websockets.asyncio.client as _wsc
    import websockets.exceptions as _wse
    query = ("?" + ws.url.query) if ws.url.query else ""
    target = urlsplit(vm.url)
    try:
        up = await _wsc.connect(f"wss://{vm.host}{path}{query}", host=target.hostname, port=target.port or 443, ssl=context, origin=f"https://{vm.host}",
                                subprotocols=list(ws.scope.get("subprotocols") or []) or None, additional_headers=_upstream_headers(ws, vm.address, key),
                                proxy=None, compression=None, max_size=None, open_timeout=vm.timeout_seconds)
    except Exception as e:  # noqa: BLE001  (a connection, certificate, handshake or timeout failure: one sentence, the class only)
        print(f"user_shell: a machine did not take the socket ({e.__class__.__name__})", file=sys.stderr, flush=True)
        return await ws.close(code=1011)
    await ws.accept(subprotocol=up.subprotocol)
    _log("shell_socket", account=vm.address, actor=grant.who)
    last = time.monotonic()
    closing = {"code": 1000}

    async def to_machine() -> None:
        nonlocal last
        while True:
            msg = await ws.receive()
            if msg["type"] == "websocket.disconnect":
                closing["code"] = _sp._ws_code(msg.get("code"))
                return
            last = time.monotonic()
            if msg.get("text") is not None:
                await up.send(msg["text"])
            elif msg.get("bytes") is not None:
                await up.send(msg["bytes"])

    async def to_browser() -> None:
        nonlocal last
        try:
            async for frame in up:
                last = time.monotonic()
                await (ws.send_text(frame) if isinstance(frame, str) else ws.send_bytes(frame))
        except _wse.ConnectionClosed:
            pass
        closing["code"] = _sp._ws_code(up.close_code)

    async def idle() -> None:
        while (left := last + _sp.WS_IDLE_SECONDS - time.monotonic()) > 0:
            await asyncio.sleep(left)

    tasks = [asyncio.ensure_future(f()) for f in (to_machine, to_browser, idle)]
    tasks.append(gone := asyncio.ensure_future(_Open(token, grant, vm).removed("a terminal socket")))
    cancelled: BaseException | None = None
    try:
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    except asyncio.CancelledError as e:      # the server is stopping: still close both sides
        cancelled = e
    if gone.done() and not gone.cancelled():
        closing["code"] = _sp.WS_CLOSE_POLICY
    for t in tasks:
        t.cancel()
    for step in (asyncio.gather(*tasks, return_exceptions=True), up.close(code=closing["code"]), ws.close(code=closing["code"])):
        try:
            await step
        except asyncio.CancelledError as e:
            cancelled = e
        except Exception:  # noqa: BLE001  (a side that is already closed)
            pass
    if cancelled is not None:
        raise cancelled


class ShellAddresses:
    """The app behind the shell addresses: a request whose `Host` a record names as its origin is answered here and never reaches the board's routes; every other request goes on untouched."""

    def __init__(self, app: Any) -> None:
        self.app = app

    def __getattr__(self, name: str):      # what the wrapper does not have itself (`state`, `router`, `routes` ...) is the app's
        return getattr(self.__dict__["app"], name)

    async def __call__(self, scope, receive, send):
        if scope.get("type") in ("http", "websocket"):
            hosts = _conf.table().origin_hosts
            if hosts and _conf.host_of(Headers(scope=scope).get("host") or "") in hosts:
                if scope["type"] == "websocket":
                    return await _socket(WebSocket(scope, receive, send))
                answer = await _http(Request(scope, receive))
                return await answer(scope, receive, send)
        return await self.app(scope, receive, send)


def install(mcp: Any) -> None:
    """Make `mcp.http_app(...)` return the app inside `ShellAddresses`, and end a person's shell sessions when they sign out."""
    plain = mcp.http_app

    def http_app(*a: Any, **kw: Any) -> Any:
        return ShellAddresses(plain(*a, **kw))
    mcp.http_app = http_app
    if signed_out not in _signin.SIGNED_OUT:
        _signin.SIGNED_OUT.append(signed_out)


def register(mcp: Any) -> None:
    """`GET /shell` on the board's address, before the catch-all of board_pages. With no record it is a 404."""
    mcp.custom_route("/shell", methods=["GET"])(shell)      # a literal path: tests/read_only_scenario.py reads each route's declared methods from this line
