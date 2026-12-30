"""tests/frontdoor_member_rules_scenario.py: `[frontdoor.members]`, the tools a member is not offered and the backends a connection is held to (docs/front-door.md), offline and hermetic.

Two stand-in boards, two stand-in brains and the front door run in this process on 127.0.0.1 ephemeral ports; the test plays the reverse proxy (it sets the identity header) and the client.
Then the path the app takes to that header: the grant the board's sign-in stores, the board's token check, the sign-in service. Every server and the temp folder are removed at the end, pass or fail.

    tests/run-suite frontdoor_member_rules        → exit 0 / 1
"""
import asyncio, json, os, pathlib, re, socket, sys, threading, time
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
import _instance, _scratch, _env

tmp = _scratch.mkdtemp(prefix="memberrules-"); T = pathlib.Path(tmp)
toml = _instance.apply(_instance.base_toml())
_env.write(tmp, toml, rulebook=False, rules=False, timezone=None)
os.environ.update(HOME=tmp)

fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}: {str(got)[:600]}")

import uvicorn
from fastmcp import Client, FastMCP
from fastmcp.client.transports import StreamableHttpTransport
from fastmcp.exceptions import ToolError
from fastmcp.server.dependencies import get_http_headers
from starlette.responses import JSONResponse

from stackshot.core import frontdoor_config as fc, frontdoor_identity as ident, frontdoor_signin_config as sc
from stackshot.frontdoor import app as fdapp, backend as fdback, config as fdconf, signin
from stackshot.service import member_scope as ms

def secret_file(name, value):
    p = T / name
    fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f: f.write(value + "\n")
    return str(p)

SECRET = "identity-secret-0123456789abcdef"
ident_file = secret_file("identity.key", SECRET)
token_file = secret_file("backend.token", "BACKEND-0123456789abcdef")
members_path = T / "members.json"
members_path.write_text(json.dumps({"pat": ["team", "team-brain", "own", "own-brain"], "sam": ["team", "team-brain", "own"],
                                    "alex": {"boards": ["team", "team-brain", "own", "own-brain"], "admin": True}}))
CALLS = []      # (backend, tool) of every call that reached a backend

# ------------------------------------------------------------------------------------------------ stand-ins
class Server:
    def __init__(self, app):
        self.sock = socket.socket(); self.sock.bind(("127.0.0.1", 0)); self.port = self.sock.getsockname()[1]
        self.srv = uvicorn.Server(uvicorn.Config(app, log_level="warning", lifespan="on", timeout_graceful_shutdown=3))
        self.th = threading.Thread(target=lambda: self.srv.run(sockets=[self.sock]), daemon=True)
    def start(self):
        self.th.start()
        for _ in range(200):
            if self.srv.started: return self
            time.sleep(0.05)
        raise RuntimeError("stand-in server did not start")
    def stop(self):
        self.srv.should_exit = True; self.th.join(15)
        try: self.sock.close()
        except OSError: pass
    @property
    def url(self): return f"http://127.0.0.1:{self.port}"

def signed():
    return ident.verify(SECRET.encode(), get_http_headers(include_all=True).get(ident.HEADER))

def backend(name, tools):
    m = FastMCP(name)
    for tool in tools:
        def make(tool=tool):
            def fn(item_id: str = "", to: str = "") -> str:
                CALLS.append((name, tool))
                return json.dumps({"backend": name, "tool": tool, "signed": signed()})
            fn.__name__ = tool
            return fn
        m.tool(make())
    @m.custom_route("/healthz", methods=["GET"])
    async def healthz(request):
        return JSONResponse({"ok": True})
    return m.http_app()

BOARD_TOOLS = ("get", "create", "message", "invite")
BRAIN_TOOLS = ("query", "remember", "edit_page", "put_raw_data", "put_skill", "delete_skill", "delete_page", "forget", "forget_fact", "learned_undo")
LOSSY = {"put_raw_data", "put_skill", "delete_skill", "delete_page", "forget", "forget_fact", "learned_undo"}
SERVERS = {n: Server(backend(n, BRAIN_TOOLS if n.endswith("brain") else BOARD_TOOLS)) for n in ("team", "team-brain", "own", "own-brain")}

FULL = ["claude.ai", "portal"]
RULE = {"withheld_tools": ["delete_page", "forget", "forget_fact", "invite"], "only_backends": ["own", "own-brain"], "full_access_apps": FULL}

def cfg(members=None, **over):
    entries = []
    for n, s in SERVERS.items():
        e = {"name": n, "kind": "brain" if n.endswith("brain") else "board", "url": s.url + "/mcp", "health_url": s.url + "/healthz", "token_file": token_file}
        if n.endswith("brain"): e["board"] = n.removesuffix("-brain")
        entries.append(e)
    table = {"identity_header": "x-forwarded-user", "identity_secret_file": ident_file, "members_file": str(members_path), "backends": entries, **over}
    if members is not None: table["members"] = members
    return {"frontdoor": table}

# ------------------------------------------------------------------------------------------------ the config
def config_part():
    good, notes = fc.parse(cfg({"pat": RULE}))
    check("config: a good table is read, with no note and nothing that blocks", notes == [] and fc.blocking(good) == [] and good.members["pat"].only == {"own", "own-brain"}
          and good.members["pat"].full_apps == set(FULL) and "forget" in good.members["pat"].withheld, (notes, good.members))
    check("config: no table holds nobody", fc.parse(cfg())[0].members == {} and fc.blocking(fc.parse(cfg())[0]) == [])
    bad = {"members is a list": [1], "an entry is text": {"pat": "x"}, "an unknown key": {"pat": {"withheld": ["forget"]}}, "a tool list that is text": {"pat": {"withheld_tools": "forget"}},
           "a tool name with a space": {"pat": {"withheld_tools": ["for get"]}}, "an unknown backend": {"pat": {"only_backends": ["own", "nope"]}}, "no backend at all": {"pat": {"only_backends": []}},
           "apps with no hold": {"pat": {"full_access_apps": ["claude.ai"]}}, "an app that is a URL": {"pat": {**RULE, "full_access_apps": ["https://claude.ai/"]}}}
    for label, table in bad.items():
        s, notes = fc.parse(cfg(table))
        check(f"config: {label} blocks the start", bool(fc.blocking(s)) and bool(notes), (notes, s.members))
    check("config: a member the members file does not list is a start fault", bool(fdconf.member_rule_faults(fc.parse(cfg({"nobody": RULE}))[0])) and fdconf.member_rule_faults(good) == [])

# ------------------------------------------------------------------------------------------------ the front door
def front_part(door_url):
    def client(identity):
        return Client(StreamableHttpTransport(door_url + "/mcp", headers={"x-forwarded-user": identity}), mode="legacy")

    async def listed(identity):
        async with client(identity) as c:
            return {t.name for t in await c.list_tools()}, c.initialize_result.instructions or ""

    async def call(identity, tool, **args):
        async with client(identity) as c:
            try:
                return True, json.loads((await c.call_tool(tool, args)).content[0].text)
            except ToolError as e:
                return False, str(e)

    def run(coro): return asyncio.run(coro)

    held, full = "!app:chatgpt.com|pat", "!app:claude.ai|pat"
    for label, identity in (("an app not in the list", held), ("no app at all", "pat"), ("an app of the list", full), ("a member with no rule", "sam")):
        names, text = run(listed(identity))
        withheld = names & {"delete_page", "forget", "forget_fact", "invite"}
        if identity == "sam":
            check("list: a member with no rule who is no admin keeps invite and is not offered the rest", withheld == {"invite"} and {"get", "query"} <= names, names)
            continue
        check(f"list: {label}: the withheld tools are not listed, the rest are", not withheld and {"get", "message", "query"} <= names, names)
        check(f"instructions: {label}: the other board is {'named' if identity == full else 'not named'}", ("team" in text) == (identity == full), text)
        before = len(CALLS)
        for tool in ("delete_page", "forget", "forget_fact", "invite"):
            ok, got = run(call(identity, tool))
            check(f"call: {label}: {tool} is refused", not ok and "not offered" in got, got)
        check(f"call: {label}: none of them reached a backend", len(CALLS) == before, CALLS[before:])

    for label, identity in (("chatgpt", held), ("an unstamped grant", "pat")):
        before = len(CALLS)
        for what, tool, args in (("the board argument", "get", {"board": "team"}), ("an item id of the other board", "get", {"item_id": "team#1"}),
                                 ("an item id of the other board with its own board named", "get", {"item_id": "team#1", "board": "own"}),
                                 ("the board argument of a brain tool", "query", {"board": "team"}), ("a message to the other board", "message", {"board": "team", "to": "x"})):
            ok, got = run(call(identity, tool, **args))
            check(f"held ({label}): {what} is refused", not ok, got)
        check(f"held ({label}): nothing reached the other board or its brain", not [c for c in CALLS[before:] if c[0].startswith("team")], CALLS[before:])
        ok, got = run(call(identity, "get", item_id="own#1"))
        check(f"held ({label}): its own board answers, signed as a held caller", ok and got["backend"] == "own" and got["signed"] == ident.own_only("pat"), got)
        ok, got = run(call(identity, "query"))
        check(f"held ({label}): its own brain answers, signed as the member", ok and got["backend"] == "own-brain" and got["signed"] == "pat", got)
    ok, got = run(call(full, "get", board="team"))
    check("full app: the other board answers, signed as the member", ok and got["backend"] == "team" and got["signed"] == "pat", got)
    ok, got = run(call(held, "get", board="team"))
    check("held after full: a list kept for the full connection does not serve the held one", not ok, got)
    ok, got = run(call("!app:claude.ai|sam", "get", board="team"))
    check("a member with no rule is as before whatever the app", ok and got["signed"] == "sam", got)

    # what every member who is no admin is held to, with nothing written for them: `sam` has no rule, `alex` is an admin
    names, _ = run(listed("sam"))
    check("default: an ordinary member lists none of the tools that lose or plant, and keeps create, remember, edit_page", not names & LOSSY and {"create", "remember", "edit_page", "message"} <= names, names)
    before = len(CALLS)
    for tool in sorted(LOSSY):
        ok, got = run(call("sam", tool))
        check(f"default: an ordinary member's call of {tool} is refused", not ok and "not offered" in got, got)
    check("default: none of them reached a backend", len(CALLS) == before, CALLS[before:])
    for tool in ("create", "remember", "edit_page"):
        ok, got = run(call("sam", tool, board="team"))
        check(f"default: an ordinary member's {tool} still works", ok and got["tool"] == tool and got["signed"] == "sam", got)
    names, _ = run(listed("alex"))
    check("default: an admin lists every tool", LOSSY <= names, names)
    for tool in ("put_raw_data", "delete_page"):
        ok, got = run(call("alex", tool, board="team"))
        check(f"default: an admin's {tool} works", ok and got["tool"] == tool, got)

def default_part(door):
    agent = lambda member="": ident.agent("own", "bot", "1", member)
    check("default: an agent marked as an ordinary member's own is held like them", ident.agent_of(agent("sam")) and "put_skill" in door.withheld(agent("sam")))
    check("default: an unmarked agent, and an admin's own, are not touched", ident.agent_of(agent()) and door.withheld(agent()) == door.withheld(agent("alex")) == frozenset())
    check("default: a caller the members file does not list is left to the membership refusal", door.withheld("new.member@example.test") == frozenset())
    before = members_path.read_text()
    try:
        members_path.write_text(json.dumps({**json.loads(before), "new.member@example.test": ["own"]}))
        check("default: a member added later is held with nothing written for them", "put_skill" in door.withheld("new.member@example.test"))
    finally:
        members_path.write_text(before)
    off = fdapp.build(fc.parse(cfg(member_withheld_tools=[]))[0])[1]
    check("default: member_withheld_tools = [] turns it back", off.withheld("sam") == frozenset())
    s, notes = fc.parse(cfg(member_withheld_tools="put_skill"))
    check("default: a member_withheld_tools that is no list blocks the start and withholds the built-in list", bool(fc.blocking(s)) and bool(notes) and "put_skill" in s.member_withheld, notes)
    unmarked = T / "unmarked.json"
    unmarked.write_text(json.dumps({"first": ["own"], "second": ["own"]}))
    plain = fdapp.build(fc.parse(cfg(members_file=str(unmarked)))[0])[1]
    check("default: with nobody marked admin, the first member is the admin", plain.withheld("first") == frozenset() and "put_skill" in plain.withheld("second"))
    unmarked.write_text("not json")
    lost = fdapp.build(fc.parse(cfg(members_file=str(T / "absent.json")))[0])[1]
    check("default: a members file that cannot be read withholds", "put_skill" in lost.withheld("first"))

# ------------------------------------------------------------------------------------------------ the board's side of a held connection
def scope_part():
    real = ms._members.is_instance_admin_email
    try:
        ms._members.is_instance_admin_email = lambda who: True
        caller = ms.CALLER.set("admin@example.test")
        try:
            check("board: an admin of the instance is not held", not ms.restricted("admin@example.test"))
            own = ms.OWN_ONLY.set(True)
            try:
                check("board: on a held connection the caller is held to the board's own, admin or not", ms.restricted("admin@example.test"))
                check("board: what is asked about another name is answered as ever", not ms.restricted("other@example.test"))
            finally:
                ms.OWN_ONLY.reset(own)
        finally:
            ms.CALLER.reset(caller)
    finally:
        ms._members.is_instance_admin_email = real

# ------------------------------------------------------------------------------------------------ the grant, the token check, the sign-in service
def grant_part():
    from fastmcp.server.auth import AccessToken
    from fastmcp.server.auth.oauth_proxy.models import ClientCode
    from mcp.server.auth.provider import AuthorizationCode
    from mcp.shared.auth import OAuthClientInformationFull
    from starlette.requests import Request
    from stackshot.web.auth import oauth
    from stackshot.web.routes import door_verify as dv
    env = {"STACKSHOT_AUTH": "google", "STACKSHOT_GOOGLE_CLIENT_ID": "client.example.test", "STACKSHOT_GOOGLE_CLIENT_SECRET": "not-a-real-secret-0123456789"}
    os.environ.update(env)
    try:
        provider = oauth._auth()
    finally:
        os.environ["STACKSHOT_AUTH"] = "off"
    provider.set_mcp_path("/mcp")
    check("google: the sign-in asks for the account chooser and still for consent", provider._extra_authorize_params.get("prompt") == "consent select_account"
          and provider._extra_authorize_params.get("access_type") == "offline", provider._extra_authorize_params)

    async def upstream(token):
        return AccessToken(token=token, client_id="google", scopes=["openid"], claims={"email": "pat@example.test"})
    provider._token_validator.verify_token = upstream

    async def grant(uri):
        code = f"code-{len(uri)}-{time.time()}"
        await provider._code_store.put(key=code, value=ClientCode(code=code, client_id="c", redirect_uri=uri, code_challenge="x", code_challenge_method="S256", scopes=["openid"],
                                                                  idp_tokens={"access_token": "up", "refresh_token": "r", "expires_in": 3600, "scope": "openid"}, expires_at=time.time() + 60, created_at=time.time()), ttl=60)
        client = OAuthClientInformationFull(client_id="c", redirect_uris=[uri])
        got = await provider.exchange_authorization_code(client, AuthorizationCode(code=code, scopes=["openid"], expires_at=time.time() + 60, client_id="c", code_challenge="x",
                                                                                   redirect_uri=uri, redirect_uri_provided_explicitly=True))
        return got.access_token

    async def both():
        token = await grant("https://chatgpt.com/connector_platform_oauth_redirect")
        return token, await provider.verify_token(token)
    token, seen = asyncio.run(both())
    check("grant: a token carries the host its code was delivered to", seen is not None and seen.claims.get("app") == "chatgpt.com", seen and seen.claims)

    dv._challenge = lambda *a, **kw: ""
    route = dv.make(type("M", (), {"auth": provider})())
    real_check, dv._door.check_verify = dv._door.check_verify, lambda v: type("R", (), {"who": "token-check", "why": ""})()
    try:
        ans = asyncio.run(route(Request({"type": "http", "method": "GET", "path": "/frontdoor/verify", "query_string": b"", "headers": [(b"authorization", f"Bearer {token}".encode())]})))
    finally:
        dv._door.check_verify = real_check
    check("token check: the board's answer says the app", ans.status_code == 200 and json.loads(ans.body) == {"email": "pat@example.test", "via": "google", "app": "chatgpt.com"}, (ans.status_code, ans.body))

def session_part():
    """A browser already signed in to the board (the operator's session cookie) starts an app's sign-in: the cookie signs nothing in. The Allow page is shown, and the account is Google's to ask."""
    import base64, hashlib, html, urllib.parse
    import httpx2 as httpx
    from starlette.applications import Starlette
    from stackshot.web.auth import oauth, signin as web_signin
    os.environ.update(STACKSHOT_AUTH="google", STACKSHOT_GOOGLE_CLIENT_ID="client.example.test", STACKSHOT_GOOGLE_CLIENT_SECRET="not-a-real-secret-0123456789")
    try:
        provider = oauth._auth()
    finally:
        os.environ["STACKSHOT_AUTH"] = "off"
    provider.set_mcp_path("/mcp")
    base = str(provider.base_url).rstrip("/")
    back = "https://claude.ai/api/mcp/auth_callback"      # a callback every board takes as shipped

    async def drive():
        app = Starlette(routes=provider.get_routes("/mcp"))
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=base) as c:
            reg = await c.post("/register", json={"redirect_uris": [back], "token_endpoint_auth_method": "none"})
            c.cookies.set(web_signin._UI_COOKIE, web_signin._ui_sign(json.dumps({"email": "operator@example.test", "exp": time.time() + 600, "iat": time.time()})))
            challenge = base64.urlsafe_b64encode(hashlib.sha256(b"v" * 48).digest()).rstrip(b"=").decode()
            start = await c.get("/authorize", params={"response_type": "code", "client_id": reg.json()["client_id"], "redirect_uri": back, "state": "s", "code_challenge": challenge,
                                                      "code_challenge_method": "S256", "resource": base + "/mcp"})
            page = await c.get(start.headers["location"])
            form = {k: html.unescape(v) for k, v in re.findall(r'name="(txn_id|csrf_token)" value="([^"]*)"', page.text)}
            yes = await c.post(start.headers["location"].split("?")[0], data={**form, "action": "approve"})
            return start, page, yes
    start, page, yes = asyncio.run(drive())
    check("existing session: the app's sign-in goes to the Allow page, not back to the app", start.status_code == 302 and "/consent" in start.headers["location"], (start.status_code, start.headers.get("location"), start.text))
    check("existing session: the Allow page waits for an answer and names no one as signed in", page.status_code == 200 and 'value="approve"' in page.text and "operator@example.test" not in page.text, (page.status_code, page.text[:300]))
    to = urllib.parse.urlsplit(yes.headers.get("location", ""))
    check("existing session: Allow goes to Google's account chooser, with no code for the app", yes.status_code == 302 and to.hostname == "accounts.google.com"
          and urllib.parse.parse_qs(to.query).get("prompt") == ["consent select_account"] and "login_hint" not in to.query, (yes.status_code, yes.headers.get("location"), yes.text[:300]))

CHATGPT = "https://chatgpt.com/connector_platform_oauth_redirect"
CLAUDE = "https://claude.ai/api/mcp/auth_callback"

def account_rules():
    """The board's config says which account is held: `pat` by his rule, `op` by none."""
    from stackshot.core import config as cfg_mod
    path = T / "account-members.json"
    boards = ["team", "team-brain", "own", "own-brain"]
    path.write_text(json.dumps({"pat": {"boards": boards, "emails": ["pat@example.test"]}, "op": {"boards": boards, "emails": ["op@example.test"]}}))
    cfg_mod.CFG["frontdoor"] = cfg({"pat": RULE}, members_file=str(path))["frontdoor"]

def account_part():
    """An app outside the full-access hosts gets a code only under a held account: the whole sign-in, with Google's two answers stood in for."""
    import base64, contextlib, hashlib, html, urllib.parse
    import httpx2 as httpx
    from starlette.applications import Starlette
    from stackshot.core import config as cfg_mod
    from stackshot.web.auth import app_accounts, oauth
    from fastmcp.server.auth import AccessToken
    os.environ.update(STACKSHOT_AUTH="google", STACKSHOT_GOOGLE_CLIENT_ID="client.example.test", STACKSHOT_GOOGLE_CLIENT_SECRET="not-a-real-secret-0123456789")
    try:
        provider = oauth._auth()
    finally:
        os.environ["STACKSHOT_AUTH"] = "off"
    provider.set_mcp_path("/mcp")
    if CHATGPT not in provider._allowed_client_redirect_uris:
        provider._allowed_client_redirect_uris.append(CHATGPT)
    base = str(provider.base_url).rstrip("/")
    account = {}

    class Google:
        async def fetch_token(self, **kw):
            return {"access_token": "up-" + account["email"], "refresh_token": "r", "expires_in": 3600, "scope": "openid", "token_type": "Bearer"}

    @contextlib.asynccontextmanager
    async def upstream_client():
        yield Google()

    async def who(token):
        return AccessToken(token=token, client_id="google", scopes=provider.required_scopes, claims={"email": token.removeprefix("up-")})
    provider._upstream_oauth_client = upstream_client
    provider._token_validator.verify_token = who

    async def sign_in(email, back):
        """(the answer after Google, the client's registration, the PKCE verifier) of one whole sign-in."""
        account["email"] = email
        app = Starlette(routes=provider.get_routes("/mcp"))
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=base) as c:
            reg = (await c.post("/register", json={"redirect_uris": [back], "token_endpoint_auth_method": "none"})).json()
            verifier = "v" * 48
            challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
            start = await c.get("/authorize", params={"response_type": "code", "client_id": reg["client_id"], "redirect_uri": back, "state": "s", "code_challenge": challenge,
                                                      "code_challenge_method": "S256", "resource": base + "/mcp"})
            page = await c.get(start.headers["location"])
            form = {k: html.unescape(v) for k, v in re.findall(r'name="(txn_id|csrf_token)" value="([^"]*)"', page.text)}
            await c.post(start.headers["location"].split("?")[0], data={**form, "action": "approve"})
            done = await c.get("/auth/callback", params={"code": "google-code", "state": form["txn_id"]})
            link = next((html.unescape(u) for u in re.findall(r'href="([^"]*)"', done.text) if u.startswith(back)), done.headers.get("location", ""))
            code = (urllib.parse.parse_qs(urllib.parse.urlsplit(link).query).get("code") or [""])[0]
            token = None
            if code:
                got = await c.post("/token", data={"grant_type": "authorization_code", "code": code, "client_id": reg["client_id"], "redirect_uri": back, "code_verifier": verifier})
                token = got.json().get("access_token")
            return done, code, token and await provider.verify_token(token), token

    done, code, seen, _ = asyncio.run(sign_in("op@example.test", CHATGPT))
    check("account: an account with no rule is refused for ChatGPT, on a page that names it", done.status_code == 403 and "op@example.test" in done.text and "right account" in done.text, (done.status_code, done.headers.get("location"), done.text[:300]))
    check("account: the refused sign-in gives ChatGPT no code and no token", not code and seen is None and "location" not in done.headers and "chatgpt.com/connector_platform_oauth_redirect" not in done.text, (code, done.text[:300]))
    done, code, seen, token = asyncio.run(sign_in("pat@example.test", CHATGPT))
    check("account: the held account is shown by name before ChatGPT gets the code", done.status_code == 200 and "pat@example.test" in done.text and "chatgpt.com" in done.text and "location" not in done.headers, (done.status_code, done.text[:300]))
    check("account: and its link connects", seen is not None and seen.claims.get("app") == "chatgpt.com", seen and seen.claims)
    frontdoor = cfg_mod.CFG.pop("frontdoor")
    try:
        check("account: with the rule gone the grant no longer answers", asyncio.run(provider.verify_token(token)) is None)
    finally:
        cfg_mod.CFG["frontdoor"] = frontdoor
    check("account: with the rule back it answers again", asyncio.run(provider.verify_token(token)) is not None)
    done, code, seen, _ = asyncio.run(sign_in("op@example.test", CLAUDE))
    check("account: an account with no rule signs in from claude.ai as before, with no page", done.status_code == 302 and done.headers["location"].startswith(CLAUDE + "?") and seen is not None, (done.status_code, done.text[:300]))

    check("account: a portal's host is full-access once [auth] full_access_apps names it", not app_accounts.may_connect("portal.example.test", "op@example.test"))
    cfg_mod.CFG["auth"]["full_access_apps"] = ["portal.example.test"]
    try:
        check("account: and then it is", app_accounts.may_connect("portal.example.test", "op@example.test"))
        cfg_mod.CFG["auth"]["full_access_apps"] = "chatgpt.com"
        check("account: a full_access_apps that is no list adds nothing", not app_accounts.may_connect("chatgpt.com", "op@example.test") and not app_accounts.may_connect("portal.example.test", "op@example.test"))
    finally:
        del cfg_mod.CFG["auth"]["full_access_apps"]

def plain_part():
    backends = fdback.Backends(SETTINGS); backends.signed_as = ident.own_only
    hdr, _ = backends.http_headers("own", "pat")
    check("the front door's own reads and notes to a board sign the member as they are, not as a held connection", ident.verify(SECRET.encode(), hdr[ident.HEADER]) == "pat", hdr.get(ident.HEADER, "")[:40])

def signin_part():
    settings, _ = sc.parse({"frontdoor_signin": {"board_verify_url": "http://127.0.0.1:1/frontdoor/verify", "verify_secret_file": secret_file("verify.key", "verify-secret-0123456789abcdef"),
                                                  "members_file": str(members_path)}})
    class Svc(signin.Service):
        answer = {}
        async def _get(self, url, headers): return 200, "", json.dumps(self.answer).encode()
    svc = Svc(settings, object(), frozenset({"pat"}))
    def ask(**d):
        Svc.answer = d
        return asyncio.run(svc.ask_board("http://b/", "s", "ya29.x", "main"))
    check("sign-in service: the app of the answer goes with the address", ask(email="pat@example.test", via="google", app="chatgpt.com") == ("ok", "!app:chatgpt.com|pat@example.test"))
    check("sign-in service: an answer with no app, or one that is no host, is the address alone", ask(email="pat@example.test", via="google") == ("ok", "pat@example.test")
          and ask(email="pat@example.test", via="google", app="a|b") == ("ok", "pat@example.test"))
    check("sign-in service: an address in the shape of the front door's own identities is no address", ask(email="!app:claude.ai|pat@example.test", via="google")[0] == "down")
    check("identity: the app is taken off as it was put on", ident.app_of(ident.with_app("claude.ai", "pat")) == ("claude.ai", "pat") and ident.app_of("pat") == ("", "pat")
          and ident.own_only_of(ident.own_only("pat")) == "pat" and ident.own_only_of("pat") == "")

config_part()
scope_part()
started = []
try:
    for s in SERVERS.values():
        started.append(s.start())
    SETTINGS, NOTES = fc.parse(cfg({"pat": RULE}))
    front, door = fdapp.build(SETTINGS)
    fd = Server(fdapp.asgi_app(front, door)); started.append(fd.start())
    front_part(fd.url)
    default_part(door)
    account_rules()
    grant_part()
    signin_part()
    session_part()
    account_part()
    plain_part()
finally:
    for s in reversed(started):
        s.stop()

print(f"frontdoor_member_rules: {len(ran) - len(fails)} of {len(ran)} checks passed")
sys.exit(1 if fails else 0)
