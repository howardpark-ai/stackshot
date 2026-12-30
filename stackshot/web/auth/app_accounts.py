"""app_accounts.py (web/auth): which account an app may sign in under.

An app whose callback is on one of the full-access hosts signs in as ever. Any other app (ChatGPT, say) may sign in only under an account that `[frontdoor.members]` holds to its own backends for that
app: the answer a person gets otherwise is a page that names the account refused, and the app gets no code. The full-access hosts are the ones named here, the board's own, and `[auth] full_access_apps`
(a portal's host, for one). Everything that cannot be read is a refusal. oauth.py's provider asks here; nothing runs at import."""
from __future__ import annotations

import html
import sys
from urllib.parse import parse_qs, urlsplit

from stackshot.web import page_title as _pt
from stackshot.core import access_log as _access
from stackshot.core import config as _cfg
from stackshot.core import frontdoor_config as _fc
from stackshot.core import frontdoor_files as _files

FULL_ACCESS_HOSTS = ("claude.ai", "claude.com", "localhost", "127.0.0.1", "::1")


def host_of(redirect_uri: str) -> str:
    return urlsplit(str(redirect_uri)).hostname or ""


def full_access_hosts() -> frozenset[str]:
    """The hosts whose apps sign in under any account. A `[auth] full_access_apps` that is no list of names adds nothing."""
    more = _cfg.CFG["auth"].get("full_access_apps") or []
    if not (isinstance(more, list) and all(isinstance(x, str) for x in more)):
        print("board sign-in: [auth] full_access_apps is not a list of host names, so it is read as empty", file=sys.stderr, flush=True)
        more = []
    return frozenset((*FULL_ACCESS_HOSTS, host_of(_cfg.CFG["auth"]["base_url"]), *(x.strip().lower() for x in more))) - {""}


def _held(app: str, email: str) -> bool:
    """Whether the account of `email` is held to some backends on a connection made by the app at host `app`."""
    try:
        settings = _fc.parse()[0]
        if not (settings.members_file and settings.members):
            return False
        member = _files.member_of_address(_files.read_member_records(settings.members_file), email) or email
        rule = settings.members.get(member)
        return rule is not None and rule.only is not None and app not in rule.full_apps
    except Exception as e:  # noqa: BLE001  (a members file that cannot be read holds nobody, so the app is refused)
        print(f"board sign-in: the member rules cannot be read: {e.__class__.__name__}", file=sys.stderr, flush=True)
        return False


def may_connect(app: str, email: str, board: str = "") -> bool:
    """Whether the account of `email` may have a grant for the app at host `app`. A refusal is logged."""
    if app in full_access_hosts() or (email and _held(app, email)):
        return True
    _access.refusal("invite_refused", "refused", actor=email, account=email, board=board, reason="app_needs_member_rule")
    return False


def _page(title: str, body: str, status: int):
    from fastmcp.utilities.ui import create_secure_html_response
    page = ('<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
            f"{_pt.head(title)}</head><body><h1>{html.escape(title)}</h1>{body}</body></html>")
    return create_secure_html_response(page, status_code=status)


async def after_google(provider, response, board: str = ""):
    """What the browser gets after Google's sign-in, from what the library would send it (`response`). A full-access app's redirect is left as it is, and so is an answer that carries no code. For any other
    app the code is delivered only from a page that names the account: a held account gets the link that carries it, any other has the code deleted and is told which account was refused."""
    location = response.headers.get("location", "")
    code = (parse_qs(urlsplit(location).query).get("code") or [""])[0]
    if response.status_code != 302 or not code:
        return response
    stored = await provider._code_store.get(key=code)
    app = host_of(stored.redirect_uri) if stored else host_of(location)
    if app in full_access_hosts():
        return response
    email = ""
    try:
        claims = (await provider._token_validator.verify_token(stored.idp_tokens["access_token"])).claims or {}
        if claims.get("email_verified") is not False:
            email = str(claims.get("email") or "").strip().lower()
    except Exception as e:  # noqa: BLE001  (an account that cannot be named is refused)
        print(f"board sign-in: the account of an app's sign-in cannot be read: {e.__class__.__name__}", file=sys.stderr, flush=True)
    name = html.escape(app or "this app")
    who = f"<strong>{html.escape(email)}</strong>" if email else "an account that could not be read"
    if may_connect(app, email, board):
        page = _page("Connect this account?", f"<p>You are about to connect <strong>{name}</strong> as {who}.</p><p><a href=\"{html.escape(location)}\">Connect as this account</a></p>"
                     "<p>Not the account you meant? Close this page and start again from the app.</p>", 200)
    else:
        await provider._code_store.delete(key=code)
        page = _page("This account cannot connect this app", f"<p>You are signed in as {who}. That account may not connect <strong>{name}</strong>, so nothing was connected.</p>"
                     "<p>Start again from the app and choose the right account.</p>", 403)
    for key, value in response.raw_headers:      # the library clears its consent cookie on the redirect this page stands in for
        if key.lower() == b"set-cookie":
            page.raw_headers.append((key, value))
    return page
