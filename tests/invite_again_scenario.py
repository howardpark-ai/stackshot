"""Scenario: a person removed from a board signs in afresh once invited again. One throwaway board with `[invites]` and the board's own sign-in, over real HTTP. Each sign-in goes through the
board's own endpoints (a connector: registration, the Allow page, the callback and the token exchange; the web pages: /ui/login to /ui/callback), with only Google's answers stood in for; people
are removed and invited with the `invite` tool. A web session or connector sign-in made before a removal stays ended whatever is removed and invited after it, one new invite and a new sign-in
let the person in, and nobody else is signed out.

    tests/run-suite invite_again        -> exit 0 / 1"""
import asyncio, base64, hashlib, json, os, re, secrets, sys, time
from urllib.parse import parse_qs, urlencode, urlsplit

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
import _env, _scratch
from invites_access_scenario import ADMIN, MEMBER, NEW, build, text_of
from members_only_scenario import Board

SITE = "https://board.example.com"                              # [auth] base_url as `build` writes it
APP = "https://claude.ai/api/mcp/auth_callback"                 # a connector's redirect address
SCOPES = "openid https://www.googleapis.com/auth/userinfo.email"
OLD = "old@example.com"
PEOPLE = {"admin": (ADMIN, "333"), "member": (MEMBER, "222"), "new": (NEW, "111"), "old": (OLD, "444")}
NAV = {"Sec-Fetch-Mode": "navigate"}


def stand_in_for_google():
    """Google's part of a sign-in, by the name of a person in PEOPLE: the code of its callback, the tokens that code buys and what a check of the access token says."""
    from fastmcp.server.auth import AccessToken
    from fastmcp.server.auth.oauth_proxy.upstream import AsyncOAuth2Client
    from fastmcp.server.auth.providers.google import GoogleProvider, GoogleTokenVerifier
    del GoogleProvider.verify_token      # `build` puts a table in front of the whole provider: here the provider's own check of its own token runs

    def tokens(who):
        return {"access_token": "google-access-" + who, "refresh_token": "google-refresh-" + who, "expires_in": 3600, "token_type": "Bearer", "scope": SCOPES}

    async def fetch(self, url=None, code=None, **_kw):
        return tokens(code)

    async def refresh(self, url=None, refresh_token=None, **_kw):
        return tokens(refresh_token.removeprefix("google-refresh-"))

    async def check(self, token):
        who = token.removeprefix("google-access-")
        if who not in PEOPLE:
            return None
        email, sub = PEOPLE[who]
        return AccessToken(token=token, client_id="test", scopes=SCOPES.split(), expires_at=None, claims={"email": email, "sub": sub, "email_verified": True})
    AsyncOAuth2Client.fetch_token, AsyncOAuth2Client.refresh_token, GoogleTokenVerifier.verify_token = fetch, refresh, check


def main():
    os.environ["FASTMCP_HOME"] = _scratch.mkdtemp(prefix="invite-again-oauth-")      # before fastmcp is imported: the provider's stored sign-ins stay in the scratch folder
    import httpx
    from frontdoor_board_scenario import Fixture, INITIALIZE, serve, stop
    T, members, _paths, _put = build("direct")
    conf = T / "stackshot.toml"      # the web pages need a sign-in: without this they are open to anyone, and a session would show nothing
    toml, n = re.subn(r"(?m)^\[auth\]\n", "[auth]\nui_open = false\n", re.sub(r"(?m)^ui_open = .*\n", "", conf.read_text(encoding="utf-8"))); assert n == 1
    conf.write_text(toml, encoding="utf-8")
    F = Fixture(); check = F.check
    import logging; logging.disable(logging.WARNING)
    stand_in_for_google()
    from stackshot.core import config as cfg, invites
    from stackshot.web import server
    from stackshot.web.auth import signin
    assert invites.settings().on, invites.notes()
    app = server.mcp.http_app()
    srv, th, sock, port = serve(app)
    cfg.CFG["server"].update(host="127.0.0.1", port=port)      # the web sign-in calls this server's own endpoints at this address
    base = f"http://127.0.0.1:{port}"
    B = Board(F, base + "/mcp", server.mcp.instructions[:80])
    web = httpx.Client(base_url=base, timeout=60, follow_redirects=False)

    def req(method, path, cookies=None, headers=None, **kw):
        """One request with exactly the cookies given (the board's are `Secure`, which a client keeps to itself over plain loopback)."""
        web.cookies.clear()
        h = dict(headers or {})
        if cookies:
            h["Cookie"] = "; ".join(f"{k}={v}" for k, v in cookies.items())
        r = web.request(method, path, headers=h, **kw)
        web.cookies.clear()
        return r

    def set_by(r):
        return {v.partition("=")[0]: v.partition("=")[2].split(";")[0].strip('"') for k, v in r.headers.multi_items() if k == "set-cookie"}

    def local(url):
        return url.replace(SITE, "")

    def through_google(authorize, who):
        """/authorize → /consent (the Allow page for any client but the board's own) → Google → /auth/callback → the address the client is sent back to, with its code."""
        r = req("GET", authorize)
        r = req("GET", local(r.headers["location"]))
        jar = set_by(r)
        if r.status_code == 200:
            fields = {name: re.search(rf'name="{name}" value="([^"]*)"', r.text).group(1) for name in ("txn_id", "csrf_token")}
            r = req("POST", "/consent", cookies=jar, data={**fields, "action": "approve"})
            jar.update(set_by(r))
        assert r.headers.get("location", "").startswith("https://accounts.google.com/"), (r.status_code, r.text[:300])
        state = parse_qs(urlsplit(r.headers["location"]).query)["state"][0]
        r = req("GET", "/auth/callback?" + urlencode({"code": who, "state": state}), cookies=jar)
        return local(r.headers["location"])

    def web_code(who):
        """The web pages' sign-in up to Google's answer: finishing it returns the session cookie, "" when it gives none."""
        started = req("GET", "/ui/login?next=/", headers=NAV)
        back = through_google(local(started.headers["location"]), who)
        return lambda: set_by(req("GET", back, cookies=set_by(started))).get("stackshot_ui", "")

    def web_sign_in(who):
        return web_code(who)()

    def web_status(session):
        return req("GET", "/", cookies={"stackshot_ui": session}, headers=NAV).status_code

    client_id = req("POST", "/register", json={"client_name": "A connector", "redirect_uris": [APP], "grant_types": ["authorization_code", "refresh_token"], "response_types": ["code"],
                                               "token_endpoint_auth_method": "none"}).json()["client_id"]

    def connector_code(who):
        """A connector's sign-in up to its authorization code: finishing it exchanges the code for {"access_token", "refresh_token", ...}."""
        verifier = secrets.token_urlsafe(48)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
        back = through_google("/authorize?" + urlencode({"response_type": "code", "client_id": client_id, "redirect_uri": APP, "code_challenge": challenge, "code_challenge_method": "S256",
                                                         "state": "s1", "scope": SCOPES}), who)
        code = parse_qs(urlsplit(back).query)["code"][0]

        def exchange():
            r = req("POST", "/token", data={"grant_type": "authorization_code", "code": code, "redirect_uri": APP, "client_id": client_id, "code_verifier": verifier})
            assert r.status_code == 200, (r.status_code, r.text[:300])
            return r.json()
        return exchange

    def connect(who):
        return connector_code(who)()

    def call(token, tool, args):
        async def run():
            async with B.client({"authorization": "Bearer " + token}, "legacy") as c:
                return await text_of(c, tool, args)
        try:
            return asyncio.run(run())
        except Exception as e:      # noqa: BLE001  (a caller who is not let in is refused at connect)
            return e

    def status(token):
        return req("POST", "/mcp", content=INITIALIZE, headers={"authorization": "Bearer " + token, "content-type": "application/json", "accept": "application/json, text/event-stream"}).status_code

    def reads(grant):
        return isinstance(call(grant["access_token"], "get", {"item_id": "a1"}), str)

    def refreshed(grant):
        """The access token the grant's refresh token buys now, "" when it buys none."""
        r = req("POST", "/token", data={"grant_type": "refresh_token", "refresh_token": grant["refresh_token"], "client_id": client_id})
        return r.json().get("access_token", "") if r.status_code == 200 else ""

    def ended(label, session, grant):
        check(f"{label}: the web session from before stays ended", web_status(session) == 302, web_status(session))
        check(f"{label}: the connector sign-in from before is refused, so the client signs in again", not reads(grant) and status(grant["access_token"]) == 401, status(grant["access_token"]))

    def works(label, session, grant):
        check(f"{label}: the web session opens the board", web_status(session) == 200, web_status(session))
        check(f"{label}: the connector sign-in reads the board", reads(grant), call(grant["access_token"], "get", {"item_id": "a1"}))

    def signs_in(label):
        session, grant = web_sign_in("new"), connect("new")
        works(label, session, grant)
        return session, grant

    try:
        admin = connect("admin")["access_token"]

        def invite(address, remove=False):
            r = call(admin, "invite", {"address": address, **({"remove": True} if remove else {})})
            check(f"the admin's invite of {address} (remove={remove}) is taken", isinstance(r, str) and r.startswith("Removed" if remove else ("Registered", address)), r)

        others = web_sign_in("member"), connect("member")
        works("a member who is never removed", *others)

        # ---------------------------------------------------------------- removed, invited, the unused invite removed, invited again
        invite(NEW)
        first = signs_in("an invited person")
        unused = connect("new")          # made and never used
        later = connect("new")           # made, and only its refresh token used later
        invite(NEW, remove=True)
        invite(NEW)
        invite(NEW, remove=True)
        invite(NEW)
        token = refreshed(later)
        check("invited, removed, invited, removed, invited: a refreshed token of an earlier sign-in is refused", not token or status(token) == 401, token and status(token))
        ended("... and", *first)
        check("... as is a sign-in that was made and never used", not reads(unused), status(unused["access_token"]))
        second = signs_in("one new sign-in after it, with the same account")
        ended("... and with the new sign-in made", *first)
        check("a refused earlier sign-in buys no new token", not refreshed(first[1]))

        # ---------------------------------------------------------------- one removal, one invite; a session renewed by a visit
        now = signin._ui_now
        restore_clock = _env.clock(lambda: now() + 7200, "signin")
        renewed = set_by(req("GET", "/", cookies={"stackshot_ui": second[0]}, headers=NAV)).get("stackshot_ui", "")
        restore_clock()
        check("a visit renews the session", bool(renewed) and renewed != second[0] and web_status(renewed) == 200, web_status(renewed))
        invite(NEW, remove=True)
        check("removed: neither sign-in opens the board", web_status(second[0]) == 302 and not reads(second[1]), web_status(second[0]))
        invite(NEW)
        ended("removed and invited once", *second)
        check("... the renewed session too", web_status(renewed) == 302, web_status(renewed))
        third = signs_in("one new invite is enough for the same account")

        # ---------------------------------------------------------------- a sign-in is as old as Google's answer, not as its last step
        web_begun, connector_begun = web_code("new"), connector_code("new")
        invite(NEW, remove=True)
        invite(NEW)
        session, grant = web_begun(), connector_begun()
        check("a web sign-in begun before the removal counts as made before it", not session or web_status(session) == 302, session and web_status(session))
        check("... as does a connector's", not reads(grant) and status(grant["access_token"]) == 401, status(grant["access_token"]))
        token = refreshed(grant)
        check("... its refresh token with it", not token or status(token) == 401, token and status(token))
        third = signs_in("a sign-in begun after the new invite")

        # ---------------------------------------------------------------- still on another board
        invites.join(NEW, ("barn",), str(members), "alice")
        invite(NEW, remove=True)
        invite(NEW)
        ended("removed from one board of two and invited again", *third)
        signs_in("... and a new sign-in")

        # ---------------------------------------------------------------- a cookie that carries no issue time
        undated = lambda email, sub: signin._ui_sign(json.dumps({"email": email, "exp": time.time() + 3600, **({"sub": sub} if sub else {})}))
        check("a session with no issue time holds for a member who was never removed", web_status(undated(MEMBER, "")) == 200, web_status(undated(MEMBER, "")))
        check("... and not for one who was", web_status(undated(NEW, "111")) == 302, web_status(undated(NEW, "111")))
        works("after all of that, the member who was never removed", *others)

        # ---------------------------------------------------------------- an entry as an earlier release left it after a removal
        doc = json.loads(members.read_text(encoding="utf-8"))
        doc[OLD] = {"boards": [], "emails": [OLD], "invited": {"by": "alice", "at": "2026-01-01T00:00:00+00:00", "google_sub": "", "former_subs": ["444"]}}
        members.write_text(json.dumps(doc), encoding="utf-8")
        invite(OLD)
        works("removed under an earlier release, one new invite", web_sign_in("old"), connect("old"))
        check("... and a session with no issue time from before is ended", web_status(undated(OLD, "444")) == 302, web_status(undated(OLD, "444")))

        lines = [json.loads(line) for p in sorted((T / "state/access").glob("*.jsonl")) for line in p.read_text(encoding="utf-8").splitlines()]
        check("a refused earlier sign-in leaves a line that says why", any(x["event"] == "invite_refused" and x["account"] == NEW and x["reason"] == "signed_out" for x in lines))
    finally:
        web.close()
        stop(srv, th, sock)
    print(f"invite_again: {len(F.ran) - len(F.fails)}/{len(F.ran)} passed")
    return 1 if F.fails else 0


if __name__ == "__main__":
    sys.exit(main())
