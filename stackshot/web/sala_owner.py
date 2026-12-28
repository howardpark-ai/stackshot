"""sala_owner.py (web): the sala app's cookie as proof of who is calling, for the few pages that accept it.

    verdict = await verify(value)       # value: what the request's `__Host-sala_app` cookie holds
    verdict.kind                        # "ok" (verdict.email is sala's answer), "no" (sala says the cookie is not a sign-in) or "down" (sala did not answer: say 503, never 401)

Only web/routes/sessions_proxy.py asks, and only when the board's own sign-in (`stackshot_ui`) names nobody. The address sala gives still has to pass `members.is_admin_email` (the caller
does that, on every request: it is cheap and a member's removal shows at once). No other route reads the cookie.

How sala is asked: one `GET /app-signin/verify` to the listener `[sala_app]` names (the one of `[sessions_proxy]`, the certificate checked as the sessions page checks it), carrying the
cookie and the listener's shared key (`[sessions_proxy] key_file`, the one the relay sends: the listener answers an empty 401 to a call without it) and nothing else (no board cookie, no forwarded-for, no forwarded-user). A key file that cannot be read is "down" and nothing is sent. Sala answers 200 with the address in `X-Auth-Request-Email` and the cookie's end in `X-Auth-Request-Expires` (epoch seconds; `Verdict.expires`, None when missing or not a whole number), or 401. The wait is 3 seconds in all.
  * An answer of 200 or 401 is kept for 60 seconds under the sha256 of the cookie (never the cookie), in memory, at most `MAX_ENTRIES` of them; sala's allow-list therefore takes effect
    on the board within a minute. Calls for one cookie that arrive together make one request to sala.
  * Anything else (no connection, a timeout, a certificate that does not match, a status other than 200 or 401, a 200 with no usable address) is "down": it is never kept and never
    turns into an owner, so a request is refused (503 with `Retry-After`, because the app reads a 401 as a sign-out). The cache is never served after its 60 seconds.
  * The cookie's value goes to sala's listener and nowhere else: not into a log line, not into an answer, not into the cache key. A log line names the class of a failure only.
"""
from __future__ import annotations

import asyncio
import hashlib
import os
import sys
import time
from dataclasses import dataclass
from typing import Any

from stackshot.core import agentbox as _ab
from stackshot.core import sala_app_config as _conf
from stackshot.core import sessions_proxy_config as _sp_conf
from stackshot.web import upstream_client as _upstream

COOKIE = "__Host-sala_app"
VERIFY_PATH = "/app-signin/verify"
EMAIL_HEADER = "x-auth-request-email"
EXPIRES_HEADER = "x-auth-request-expires"
TTL_SECONDS = 60.0
TIMEOUT_SECONDS = 3.0
MAX_ENTRIES = 512
MAX_COOKIE = 4096
RETRY_AFTER_SECONDS = 5
UNREACHABLE_HEADER = ("X-Stackshot-Upstream", "sala-unreachable")


@dataclass(frozen=True)
class Verdict:
    kind: str           # "ok", "no" or "down"
    email: str = ""
    expires: int | None = None      # on "ok": when sala's cookie ends (epoch seconds, `X-Auth-Request-Expires`), None when sala sent none or none that is a whole number
    about_cookie: bool = False      # on "no": sala itself refused the cookie, not the listener's door refusing our key, nor the relay being off


NO = Verdict("no")
REFUSED = Verdict("no", about_cookie=True)
DOWN = Verdict("down")
_now = time.monotonic      # the tests move this
_cache: dict[str, tuple[float, Verdict]] = {}
_flights: dict[str, asyncio.Future[Verdict]] = {}


def enabled(settings: _conf.Settings | None = None) -> bool:
    return (settings or _conf.settings()).enabled and not _ab.withheld()      # the verify door is on the owner's machine


def cookie_of(request: Any) -> str | None:
    """The sala cookie's value: None when the request holds none, '' when it holds one that no sign-in can be (empty, too long, or not printable ASCII without white space, `;`, `,` or `"`)."""
    v = request.cookies.get(COOKIE)
    if v is None:
        return None
    if not v or len(v) > MAX_COOKIE or not v.isascii() or not v.isprintable() or any(c in ' ;,"\\' for c in v):
        return ""
    return v


def _remember(digest: str, verdict: Verdict) -> None:
    t = _now()
    if len(_cache) >= MAX_ENTRIES:
        for k in [k for k, (until, _) in _cache.items() if until <= t]:
            del _cache[k]
        while len(_cache) >= MAX_ENTRIES:
            del _cache[next(iter(_cache))]      # the oldest entry (a dict keeps insertion order)
    _cache.pop(digest, None)
    _cache[digest] = (t + TTL_SECONDS, verdict)


def forget(value: str) -> None:
    """Drop the kept answer for `value` (a sign-out through the board)."""
    _cache.pop(hashlib.sha256(value.encode("ascii", "replace")).hexdigest(), None)


async def _ask(value: str, s: _conf.Settings) -> Verdict:
    import httpx2 as httpx      # installed with the `server` extra, as the front door needs it
    from stackshot.web.routes import sessions_proxy as _sp      # here, not at the top: that module imports this one
    key = _sp.KEY.get(s.key_file)      # the listener's door answers an empty 401 to a call without the shared key, so a call that left it out would never be told a cookie is good
    if not key:
        print("sala_owner: no usable key_file, so sala is not asked", file=sys.stderr, flush=True)
        return DOWN
    try:
        client = _upstream.client(s.url, s.host, _sp._ssl_context(os.environ.get("SSL_CERT_FILE", "")))
        req = client.build_request("GET", s.url + VERIFY_PATH, headers={"host": s.host, "cookie": f"{COOKIE}={value}", _sp.KEY_HEADER: key},
                                   timeout=httpx.Timeout(TIMEOUT_SECONDS), extensions={"sni_hostname": s.host})
        resp = await asyncio.wait_for(client.send(req), TIMEOUT_SECONDS)
        if resp.status_code == 401:      # sala's verify marks its refusal `no-store`; the key door's empty 401 does not
            return REFUSED if "no-store" in resp.headers.get("cache-control", "").lower() else NO
        email = (resp.headers.get(EMAIL_HEADER) or "").strip()
        if resp.status_code == 200 and email and email.isprintable() and email.isascii():
            raw = (resp.headers.get(EXPIRES_HEADER) or "").strip()
            return Verdict("ok", email, int(raw) if raw.isascii() and raw.isdigit() and len(raw) <= 12 else None)
        print(f"sala_owner: sala's verify answered with an unusable answer (status {resp.status_code})", file=sys.stderr, flush=True)
        return DOWN
    except Exception as e:  # noqa: BLE001  (a connection, certificate or timeout failure: the class only)
        print(f"sala_owner: sala's verify did not answer ({e.__class__.__name__})", file=sys.stderr, flush=True)
        return DOWN


PREFS_PATH = "/api/prefs"
PREFS_TTL_SECONDS = 5.0      # short: a switch in the sessions app shows on the next page
_prefs_cache: dict[str, tuple[float, bool]] = {}


async def advanced_on(email: str) -> bool | None:
    """Whether `email`, an admin of the instance, has the Advanced setting on in the sessions app: its `GET /api/prefs`, asked as the relay asks it (the shared key and the person's address).
    None where there is no relay (`[sessions_proxy]` names no listener, or this machine withholds it), so no such setting; False on any failure, which leaves a line naming the class only. An answer and a failure are both kept for `PREFS_TTL_SECONDS`, so a sessions app that is down holds a page up once, not every one."""
    s = _sp_conf.settings()
    if not s.enabled or _ab.withheld():
        return None
    hit = _prefs_cache.get(email)
    if hit and hit[0] > _now():
        return hit[1]
    import httpx2 as httpx      # installed with the `server` extra, as the front door needs it
    from stackshot.web.routes import sessions_proxy as _sp      # here, not at the top: that module imports this one
    key = _sp.KEY.get(s.key_file)
    if not key:
        print("sala_owner: no usable key_file, so the Advanced setting is not asked", file=sys.stderr, flush=True)
        return False
    on = False
    try:
        client = _upstream.client(s.url, s.host, _sp._ssl_context(os.environ.get("SSL_CERT_FILE", "")))
        req = client.build_request("GET", s.url + PREFS_PATH, headers={"host": s.host, _sp.USER_HEADER: email, _sp.KEY_HEADER: key},
                                   timeout=httpx.Timeout(TIMEOUT_SECONDS), extensions={"sni_hostname": s.host})
        resp = await asyncio.wait_for(client.send(req), TIMEOUT_SECONDS)
        if resp.status_code == 200:
            on = resp.json().get("v3Advanced") is True
        else:
            print(f"sala_owner: the Advanced setting was not answered (status {resp.status_code})", file=sys.stderr, flush=True)
    except Exception as e:  # noqa: BLE001  (a connection, certificate, timeout or body failure: the class only)
        print(f"sala_owner: the Advanced setting was not answered ({e.__class__.__name__})", file=sys.stderr, flush=True)
    if len(_prefs_cache) >= MAX_ENTRIES:
        _prefs_cache.clear()
    _prefs_cache[email] = (_now() + PREFS_TTL_SECONDS, on)
    return on


async def verify(value: str, settings: _conf.Settings | None = None) -> Verdict:
    """What sala says of the cookie `value` (see the module's text). Never raises; with the relay off, or for an unusable value, "no" and nothing is sent."""
    s = settings or _conf.settings()
    if not enabled(s) or not value:
        return NO
    digest = hashlib.sha256(value.encode("ascii")).hexdigest()
    hit = _cache.get(digest)
    if hit and hit[0] > _now():
        return hit[1]
    flight = _flights.get(digest)
    if flight is not None:
        return await asyncio.shield(flight)
    flight = asyncio.get_running_loop().create_future()
    _flights[digest] = flight
    verdict = DOWN
    try:
        verdict = await _ask(value, s)
        if verdict.kind != "down":
            _remember(digest, verdict)
        return verdict
    finally:
        _flights.pop(digest, None)
        if not flight.done():
            flight.set_result(verdict)
