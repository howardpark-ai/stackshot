"""oauth.py: the MCP sign-in provider: `_env` (a secret read from the environment), `_auth` (the auth object the MCP server is built with, from `signin._auth_mode()`; None when the mode is off)
and `_who` (the signed-in identity, allow-listed).

The module needs nothing of server.py (a module here cannot import it, and it runs as `__main__`): it reads the config, the auth mode (`signin.py`) and the board's own client check
(`_ui_is_board_client`, signin.py's). web/app.py calls `_auth()` where it builds `mcp = FastMCP(..., auth=_auth())`, and every tool asks `oauth._who()` through the module, so a suite that
replaces `_who` sets it here. Nothing in this module calls `_who` or `_env` through a name a suite replaces."""
from __future__ import annotations

import os
import sys

from fastmcp.exceptions import ToolError

from stackshot.core import access_log as _access
from stackshot.core import behind_door as _door
from stackshot.core import behind_door_settings as _door_settings
from stackshot.core import config as _cfg
from stackshot.core import frontdoor_identity as _ident
from stackshot.core import invites as _invites
from stackshot.core import members as _members
from stackshot.web import page_title as _pt
from stackshot.web.auth import app_accounts as _apps
from stackshot.web.auth import signin as _signin
from stackshot.web.auth.signin import _ui_is_board_client


APP_KEY = "stackshot_app"      # in a grant's stored token data: the host of the callback address it was made with


def _env(key: str) -> str:
    """A secret from the environment (secrets/oauth.env): STACKSHOT_<key>, or the older BOARD_MCP_ spelling."""
    return os.environ.get("STACKSHOT_" + key) or os.environ.get("BOARD_MCP_" + key) or ""


def _barred(claims: dict) -> str:
    """Why the registrations refuse the sign-in a verified token's claims describe (a key of `frontdoor_identity.REFUSALS`, "" when none does; core/invites.py). The
    board's machine token is no Google sign-in, so no registration speaks of it."""
    if claims.get("via") == "portal":
        return ""
    return _invites.admit(claims.get("email"), claims.get("sub"), claims.get("email_verified"))


def _redirect_uris() -> list[str]:
    """The redirect URIs a client may ask for: [auth] allowed_client_redirect_uris and the board's own callback, and those of the apps the setup page names
    (`invites.APP_REDIRECT_URIS`) where `invites.takes_app_sign_ins`."""
    out = list(_cfg.CFG["auth"].get("allowed_client_redirect_uris") or []) + [str(_cfg.CFG["auth"]["base_url"]).rstrip("/") + "/ui/callback"]
    if _invites.takes_app_sign_ins():
        out += [u for u in _invites.APP_REDIRECT_URIS if u not in out]
        _access.event("app_callbacks", "ok", board=_signin._board(), reason="invites_on" if _invites.settings().on else "first_board")      # once a start: the provider is built once
    return out


def _asked_among_others() -> bool:
    """Whether the request in hand is the sign-in service's token check, signed, saying it has other boards to ask (`behind_door.ASKING_OTHERS_HEADER`). Anyone else who sends the header changes nothing."""
    try:
        from fastmcp.server.dependencies import get_http_request
        req = get_http_request()
        return bool(req.headers.get(_door.ASKING_OTHERS_HEADER) and req.url.path.endswith("/frontdoor/verify") and _door_settings.settings().verify
                    and _door.check_verify(req.headers.get(_door.VERIFY_HEADER)).who)
    except Exception:  # noqa: BLE001 — no request in hand: the refusal is written
        return False


def _auth():
    mode = _signin._auth_mode()
    if mode == "off":
        return None
    if mode != "google":
        raise SystemExit(f"unknown auth mode {mode!r}")
    env_file = _cfg.secrets("oauth.env")
    if env_file.exists():
        for ln in env_file.read_text(encoding="utf-8").splitlines():
            if "=" in ln and not ln.lstrip().startswith("#"):
                k, v = ln.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"'))
    cid, sec = _env("GOOGLE_CLIENT_ID"), _env("GOOGLE_CLIENT_SECRET")
    if not (cid and sec):
        raise SystemExit(f"auth=google but STACKSHOT_GOOGLE_CLIENT_ID/SECRET not set (env file {env_file})")
    from fastmcp.server.auth import AccessToken
    from fastmcp.server.auth.providers.google import GoogleProvider
    scopes = ["openid", "https://www.googleapis.com/auth/userinfo.email"]
    machine = _env("PORTAL_TOKEN").strip()          # the MCP portal's machine token (Cloudflare) — optional
    identity = _cfg.CFG["auth"].get("portal_identity")
    if not identity:
        mine = _members.emails()
        identity = mine[0] if mine or not _door_settings.settings().members else ""      # only a board that reads its members from a front door may list nobody at its start; any other still fails here as before

    class _Provider(GoogleProvider):
        """Google OAuth for every client (claude.ai, panes) PLUS one machine bearer token for the MCP portal:
        the portal's API sync only re-lists an upstream whose credential the portal holds itself, and a per-user OAuth
        grant is not that. The token stands for the owner (`auth.portal_identity`); the direct OAuth path is untouched."""
        async def verify_token(self, token: str):
            import hmac
            from stackshot.service import agent_keys as _keys      # at the call: a heavy module (the key store and what it judges a sender by)
            if _keys.is_key(token):
                # An agent key (`ssk_...`): signed in by the board's own key store (service/agent_keys.py `sign_in`) and by nothing else, and only with `[agent_keys] mode` observe or enforce; otherwise (and for a key the
                # store does not hold) it is refused, never passed on to the Google check below and never taken for the machine token or the owner: a key is nobody's Google token and does not leave the board.
                from stackshot.service import member_scope as _scope      # at the call, as the key store above
                got = _keys.sign_in(token, owns=_scope.owns_agent, others=_asked_among_others())
                if got is None:
                    return None
                marked = {**({"member": got.member} if got.member else {}), **({"vm_held": True} if got.vm_held else {})}      # for the front door only (web/routes/door_verify.py): on this board the agent is the agent, marked or not
                return AccessToken(token=token, client_id="agent-key", scopes=scopes, expires_at=None,
                                   claims={"via": _ident.KEY_VIA, "agent": got.agent, "board": got.board, "sid": got.sid, **marked})
            # compared as bytes: compare_digest raises TypeError on text with a non-ASCII character, which any client can send, and the app answered 500 instead of 401
            if machine and len(machine) >= 32 and hmac.compare_digest(token.encode("utf-8", "surrogatepass"), machine.encode("utf-8", "surrogatepass")):
                return AccessToken(token=token, client_id="mcp-portal", scopes=scopes, expires_at=None,
                                   claims={"email": identity, "via": "portal"})
            return await super().verify_token(token)

        async def exchange_authorization_code(self, client, authorization_code):
            """The grant a code buys, dated when the code was issued and not when it is exchanged: the time a removal is measured against (`load_access_token`). A grant that
            cannot be dated so is not given out."""
            code = await self._code_store.get(key=authorization_code.code)
            got = await super().exchange_authorization_code(client, authorization_code)
            key = (await self._jti_mapping_store.get(key=self.jwt_issuer.verify_token(got.access_token)["jti"])).upstream_token_id
            held, ttl = await self._upstream_token_store.ttl(key=key)
            held.created_at = code.created_at
            app = _apps.host_of(code.redirect_uri)      # where the code was delivered: the server checked it against the allowlist, so a client cannot claim another's
            held.raw_token_data = {**held.raw_token_data, APP_KEY: app}      # a refresh merges into raw_token_data, so it stays
            await self._upstream_token_store.put(key=key, value=held, ttl=ttl)
            return got

        async def load_access_token(self, token: str):
            """A token this server issued, checked as FastMCP checks it, and then against the removal of its address: a sign-in made before that is over (core/invites.py `signed_out`),
            so its stored grant is deleted, which also ends its refresh token, and the client signs in afresh. A grant's time is that of its authorization code; a refresh keeps it."""
            got = await super().load_access_token(token)
            if got is None:
                return None
            made = key = app = None
            try:
                key = (await self._jti_mapping_store.get(key=self.jwt_issuer.verify_token(token)["jti"])).upstream_token_id
                held = await self._upstream_token_store.get(key=key)
                made = held.created_at
                app = held.raw_token_data.get(APP_KEY)
                if app:
                    got = got.model_copy(update={"claims": {**(got.claims or {}), "app": app}})
            except Exception as e:  # noqa: BLE001  — no time to read (a library that changed): refused below only for an address that has been removed
                print(f"board sign-in: a grant's time cannot be read: {e.__class__.__name__}", file=sys.stderr, flush=True)
            email = str((got.claims or {}).get("email") or "").strip().lower()
            if app is not None and not _apps.may_connect(app, email, _door_settings.settings().board):      # the rules as they are now: a rule taken away ends the app's use
                return None
            if not _invites.signed_out(email, made):
                return got
            _access.refusal("invite_refused", "refused", actor=email, account=email, board=_door_settings.settings().board, reason="signed_out")
            if key:
                await self._upstream_token_store.delete(key=key)
            return None

        def get_routes(self, *args, **kwargs):
            """The library's sign-in routes, with the pages it draws itself (the Allow page, its error pages) titled and iconed as every other page (web/page_title.py)."""
            routes = super().get_routes(*args, **kwargs)
            for route in routes:
                if getattr(route, "app", None) is not None:
                    route.app = _pt.restamped(route.app)
            return routes

        async def _handle_idp_callback(self, request):
            """Google's answer. An app outside the full-access hosts gets its code only under an account that is held for it, from a page that names the account (app_accounts.py)."""
            return await _apps.after_google(self, await super()._handle_idp_callback(request), _door_settings.settings().board)

        async def _show_consent_page(self, request):
            """The Allow page is for a third-party client (claude.ai, a connector, anything that registered itself): it is the page that tells the person which client is asking.
            The board's own sign-in is this server asking itself, so it goes straight on to Google, and only for the one client the board registered for itself (_UI_CLIENT)
            with its own callback (/ui/callback). The rest of the protection stays: the consent binding cookie is set as the Allow page's approval sets it and is checked at the
            Google callback, and the code goes to /ui/callback, which takes it only from the browser that holds the signed flow cookie of a sign-in started by /ui/login
            (its state, and the PKCE verifier the code is exchanged with). Any other client, a board look-alike registered with the same callback included, still gets the Allow page."""
            try:
                txn_id = request.query_params.get("txn_id") or ""
                txn = await self._transaction_store.get(key=txn_id) if txn_id else None
                if txn is not None and _ui_is_board_client(txn.client_id, txn.client_redirect_uri):
                    import secrets as _s
                    from starlette.responses import RedirectResponse
                    txn.consent_token = _s.token_urlsafe(32)
                    await self._transaction_store.put(key=txn_id, value=txn, ttl=15 * 60)
                    resp = RedirectResponse(url=self._build_upstream_authorize_url(txn_id, txn.model_dump()), status_code=302)
                    self._set_consent_binding_cookie(request, resp, txn_id, txn.consent_token)
                    return resp
            except Exception as e:  # noqa: BLE001  — anything unexpected (a library that changed) falls back to the Allow page, never to no check
                print(f"board sign-in: Allow page kept: {e.__class__.__name__}: {e}", file=sys.stderr, flush=True)
            return await super()._show_consent_page(request)

    p = _Provider(
        client_id=cid,
        client_secret=sec,
        base_url=_cfg.CFG["auth"]["base_url"],
        required_scopes=scopes,
        allowed_client_redirect_uris=_redirect_uris(),
        # consent keeps the refresh token coming; select_account makes Google ask which account, so a browser with one session does not sign in as it unasked
        extra_authorize_params={"prompt": "consent select_account"},
    )
    from stackshot.web.auth.cimd import _harden_cimd   # retry claude.ai's metadata fetch and serve the last good document when it fails
    mgr = getattr(p, "_cimd_manager", None)
    f = getattr(mgr, "_fetcher", None)
    if f is not None:
        _harden_cimd(f, _cfg.state("cimd"))
    return p


AGENT_LABEL = _ident.AGENT_LABEL


def _agent() -> str:
    """The agent that signed in by its key on this request, "" when none did: behind a front door the identity the door signed for this board (the guard checked it), else the claims of the board's own bearer. An
    agent counts only while the key store still holds, for this board, the very key it signed in with (`agent_keys.still_signed_in`: a revoked key, a key issued again and mode off end it, each with one
    refusal line); a signed identity of another board than this one counts for nothing (one `wrong-board` line)."""
    from stackshot.service import agent_keys as _keys
    name = sid = ""
    if _door_settings.settings().identity:
        try:
            from fastmcp.server.dependencies import get_http_request
            got = _ident.agent_of(_door.caller_of(get_http_request().scope))
        except Exception:  # noqa: BLE001 — no request in hand: no agent
            got = None
        if got and got[0].casefold() != _keys.board().casefold():
            _keys._refused(_keys.WRONG_BOARD, _keys._name(got[1]), _keys._name(got[0]))
        elif got:
            name, sid = got[1], got[2]
    else:
        try:
            from fastmcp.server.dependencies import get_access_token
            claims = getattr(get_access_token(), "claims", None) or {}
        except Exception:  # noqa: BLE001 — no request in hand: no agent
            claims = {}
        if claims.get("via") == _ident.KEY_VIA and isinstance(claims.get("agent"), str) and isinstance(claims.get("sid"), str):
            name, sid = claims["agent"], claims["sid"]
    return name if name and _keys.still_signed_in(name, sid) else ""


def _own_only() -> bool:
    """Whether the request in hand is of a connection the front door holds to some backends (`behind_door.OWN_KEY`, put by the guard from the signed identity)."""
    try:
        from fastmcp.server.dependencies import get_http_request
        return bool(get_http_request().scope.get(_door.OWN_KEY))
    except RuntimeError:
        return False


def _who() -> str:
    """The signed-in identity, allow-listed; '' when auth is off.

    On a board behind a front door (`[behind_frontdoor] identity_secret_file`) the caller is the identity the front door signed for this request (the guard of web/door_guard.py verified it and
    put it on the request's scope), whatever the sign-in mode: a request the guard did not pass has none and is refused, and an identity the board's members do not list is refused. The identity is
    the member's key in the front door's file (an address, or a name), matched exactly; the answer is one of the person's sign-in addresses, which is what the rest of the board reads
    (the signed identity itself for a person the file gives no address)."""
    if _door_settings.settings().identity:
        try:
            from fastmcp.server.dependencies import get_http_request
            who = _door.caller_of(get_http_request().scope)
        except RuntimeError:
            who = ""
        if not who:
            raise ToolError(_door.NO_IDENTITY)
        if _ident.agent_of(who):      # an agent signed in by its key: no member and no owner, whatever the members list holds
            name = _agent()
            if not name:
                raise ToolError("Refused: this agent key is not accepted on this board.")
            return AGENT_LABEL + name
        person = next((p for p in _members.members() if p.declared and p.name == who), None)      # the front door signs the member's key, exactly: never an alias or an address, which could be someone else's
        if not person:
            raise ToolError(f"Refused: {who} is not allowed on this board")
        return who if who in person.emails or not person.emails else person.emails[0]      # the address the rest of the board knows the person by (`signed_in` reads it)
    if _signin._auth_mode() == "off":
        return ""
    from fastmcp.server.dependencies import get_access_token
    tok = get_access_token()
    claims = getattr(tok, "claims", None) or {}
    if claims.get("via") == _ident.KEY_VIA:      # an agent signed in by its key (verify_token above): not a member, never the owner
        name = _agent()
        if not name:
            raise ToolError("Refused: this agent key is not accepted on this board.")
        return AGENT_LABEL + name
    email = claims.get("email", "")
    if not _members.person_of_email(email):
        raise ToolError(f"Refused: {email or 'unknown identity'} is not allowed on this board")
    why = _barred(claims)
    if why:
        raise ToolError(f"Refused: {email} is not let in. {_ident.REFUSALS[why]}")
    return email
