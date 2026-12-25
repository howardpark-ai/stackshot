"""Scenario test for a member of a shared board only signing in with a browser (web/auth/signin.py, web/app.py BoardAddress, web/ui/render_home.py) — made-up data, temp folders, the routes through
Starlette's test client, no live store, no network.

Two boards on one host address, one process each: the FIRST (the root address, the one the browser's sign-in goes to; member `ada`) and the SHARED one at `/team/` (its only member a made-up name that holds
markup). They read one members file and hold one `ui-session.key`. This process is the first board and signs people in; a child of it is the shared board and is given the cookie the sign-in made.

Covers:
  * sign-in: a member of the shared board only is signed in by the first board and sent back to the page asked for, with a line in the access log; an unknown account, a person on no board and a person
    listed on a brain only are refused (403, no cookie) with a line;
  * that member opens the shared board and its item, sees nothing of the first board anywhere on the first board's addresses, and is refused there (404, never a redirect back to the sign-in);
  * the other board's member is refused on the shared board;
  * the member's name, which holds markup, is text on every page;
  * the apps' sign-in: every member's app signs in at the first board, so it takes the callbacks of Claude Code, ChatGPT and Cursor with no `[invites]`, and no other host's; the
    person still meets the consent page (a third process: the first board's config with its own OAuth server, a made-up Google client);
  * the setup page an invite's link names: on a shared board that can invite it is `/team/join`, open with no sign-in; the first board, with no `[invites]`, has no such page.

    tests/run-suite shared_member_signin        → exit 0 / 1"""
import html, json, logging, os, pathlib, re, subprocess, sys, time
from urllib.parse import parse_qs, urlsplit

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _page_files, _scratch, _instance
sys.path.insert(0, STACK)
ROLE = os.environ.get("SHARED_SIGNIN_ROLE", "first")
tmp = os.environ.get("SHARED_SIGNIN_DIR") or _scratch.mkdtemp(prefix="shared-signin-"); T = pathlib.Path(tmp)
BOARD = "https://board.example.org"
APP_URIS = ("http://localhost:53117/callback", "http://127.0.0.1:40000/callback", "https://chatgpt.com/connector_platform_oauth_redirect", "http://localhost:8787/callback",
            "https://www.cursor.com/agents/mcp/oauth/callback")
ADA, BEA, EVE = "member-a@example.org", "member-b@example.org", "stranger@example.org"
CYD, GUS = "member-c@example.org", "member-d@example.org"      # on no board, and on a brain only
NAME = "bea<img src=x>"
MARK = "<img src=x>"
FIRST_WORDS = ("FIRSTWORD", "Firstproject")
SHARED_WORD = "SHAREDWORD"
NAV = {"accept": "text/html", "sec-fetch-mode": "navigate", "sec-fetch-dest": "document", "sec-fetch-site": "none"}
MEMBERS = T / "members.json"
BUILD_S = "00000000-0000-4000-8000-000000000001"
now = time.time()
D = T / ROLE
FIRST = ROLE != "shared"      # "apps" is the first board again, started with its OAuth server
if ROLE == "first":
    MEMBERS.write_text(json.dumps({"ada": {"boards": ["main"], "emails": [ADA]}, NAME: {"boards": ["team"], "emails": [BEA]},
                                   "cyd": {"boards": [], "emails": [CYD]}, "gus": {"boards": ["brain"], "emails": [GUS]}}), encoding="utf-8")
    (T / "secrets").mkdir()
    (T / "secrets/ui-session.key").write_bytes(os.urandom(32))      # the one key both boards hold
    (T / "secrets/verify.key").write_text("made-up-verify-secret-0123456789abcdef\n"); os.chmod(T / "secrets/verify.key", 0o600)

toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", f"{D}"), ("store", f"{D}/store"), ("markdown", f"{D}/board.md"), ("brain", f"{D}/brain"),
                 ("state", f"{D}/state"), ("secrets", f"{T}/secrets"), ("project_touch", f"{D}/touch"), ("rules", f"{D}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', lambda m: f'{key} = "{val}"', toml); assert n == 1, key
toml = _instance.set_person(toml, "ada")
board_url = BOARD if FIRST else f"{BOARD}/team"
for pat, rep in ((r'(?m)^prefixes = .*$', 'prefixes = ["[work] "]'), (r'(?m)^board_url = "[^"]*"', f'board_url = "{board_url}"'), (r'(?m)^base_url = "[^"]*"', f'base_url = "{BOARD}"'),
                 (r'(?m)^ui_open = true', 'ui_open = false'), (r'(?m)^panel = true', 'panel = false')):
    toml, n = re.subn(pat, rep, toml); assert n == 1, pat
toml += f'''
[behind_frontdoor]
members_file = "{MEMBERS}"
board_name = "{"main" if FIRST else "team"}"
verify_secret_file = "{T}/secrets/verify.key"
'''
if FIRST:
    toml += f'''
[frontdoor]
identity_header = "x-forwarded-user"
members_file = "{MEMBERS}"

[[frontdoor.backends]]
name = "main"
url = "http://127.0.0.1:9/mcp"
token_file = "{T}/secrets/main-token"

[[frontdoor.backends]]
name = "team"
url = "http://127.0.0.1:9/mcp"
token_file = "{T}/secrets/team-token"

[[frontdoor.backends]]
name = "brain"
kind = "brain"
url = "http://127.0.0.1:9/mcp"
token_file = "{T}/secrets/brain-token"
'''
else:      # the shared board can invite (the first board has no [invites]); nobody is invited
    toml += f'''
[invites]
admins = ["{NAME}"]

[web]
path_prefix = "team"
'''
(D).mkdir()
(D / "stackshot.toml").write_text(toml, encoding="utf-8")
(D / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{D}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{D}/fleet"); os.environ.pop("STACKSHOT_URL", None)
if ROLE == "apps":
    del os.environ["STACKSHOT_AUTH"]
    os.environ.update(STACKSHOT_GOOGLE_CLIENT_ID="test-client-id", STACKSHOT_GOOGLE_CLIENT_SECRET="test-secret")
for d in ("store/a", "fleet/a", "state/anchors", "brain/projects", "touch"): (D / d).mkdir(parents=True)
(D / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "box-a", "claude": "1.0.0"}))
(D / "fleet/a/sessions.json").write_text(json.dumps({BUILD_S: {"name": "alpha-build", "machine": "a", "seen": now}}))
PROJECT = "Firstproject" if FIRST else "Alpha"
(D / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": PROJECT, "name": PROJECT, "org": "work", "tags": [], "type": "project", "session": "alpha-build",
    "agents": {"alpha-build": "builds it"}, "back_agents": {"alpha-build": "builds it"}, "status": "active", "board": [], "board_open": 0}}}))
(D / "brain/projects/alpha.md").write_text(f"---\ntitle: {PROJECT}\n---\n\n# {PROJECT}\n")


def item(i, subject, **meta):
    (D / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[work] {subject}", "description": "- A fixture item.", "status": "open", "updated": now - 3600,
                                                     "state_updated": now - 3600, "confirmed": now - 3600, "metadata": {"owner": BUILD_S, "project": "projects/alpha", **meta}}))


if FIRST:
    item(1, "FIRSTWORD item", needs=["decision"], ask="Decide: FIRSTWORD now · Recommend: yes · Stakes: low · By: Fri", mover="ada", next="ada: answer the ask above")
else:      # a wait on a list with a relay line (it names the member who relays), an ask of the member, and a plain relay wait
    item(1, "SHAREDWORD list", mover=NAME, wait_kind="list", wait_mode="all", until="2099-01-01", waits=[{"kind": "relay", "event": "the vendor answers"}, {"kind": "time", "until": "2099-01-01"}], next=f"{NAME}: pass the answer on")
    item(2, "SHAREDWORD ask", needs=["decision"], ask="Decide: SHAREDWORD now · Recommend: yes · Stakes: low · By: Fri", mover=NAME, next=f"{NAME}: answer the ask above")
    item(3, "SHAREDWORD relay", mover=NAME, wait_kind="relay", wait_event="the vendor answers", until="2099-01-01", next=f"{NAME}: pass the answer on")
(D / "store/next-id").write_text("40"); (D / "store/anchors.json").write_text("{}")
git = lambda *a: subprocess.run(["git", "-C", f"{D}/store", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)
git("init", "-q"); git("add", "-A"); git("commit", "-q", "-m", "fixture")
logging.disable(logging.INFO)
fails, ran = [], []


def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {ROLE}: {name}" + (f": {str(got)[:600]}" if got is not None else ""), flush=True)


from stackshot.core import invites as _invites
if ROLE == "shared":      # an invite asks for Google sign-in; the environment's "off" still keeps the server's own OAuth from starting
    _invites._auth_mode = lambda cfg: "google"
from stackshot.web import server, all_boards as _ab
from stackshot.core import access_log as _al
from stackshot.service import store as _svcstore, writes as _writes
from stackshot.web import publish as _web_publish
from stackshot.web.auth import signin as _signin
from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route

_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
_ab.TIMEOUT_SECONDS = 5.0
_signin._auth_mode = lambda: "google"      # the sign-in is asked for, as on a live host (the environment's "off" is for the server's own OAuth, which this suite never starts)
with _writes.ITEM_LOCK:
    for p in sorted((D / "store/a").glob("*.json")):
        _writes.save(f"a{p.stem}", _svcstore._load(f"a{p.stem}"))
from starlette.testclient import TestClient

app = server.mcp.http_app()


def pages(c, cookie, start):
    """{path: answer} of every page reached from `start` with the session `cookie`: each link to a page of this board, followed once."""
    seen, todo = {}, list(start)
    while todo and len(seen) < 60:
        path = todo.pop(0)
        if path in seen:
            continue
        c.cookies.clear(); c.cookies.set(_signin._UI_COOKIE, cookie)
        r = seen[path] = c.get(path, headers=NAV, follow_redirects=True)
        if r.headers.get("content-type", "").startswith("text/html"):
            for h in re.findall(r'href="(/team/[^"#]*)"', r.text):
                h = html.unescape(h)
                if not re.search(r"/(static|ui|files)/|\.(svg|png|json|css|js)\b", h):
                    todo.append(h)
    return seen


if ROLE == "first":
    lines = []
    _al._journal = lambda text: lines.append(text)
    CLAIMS = {}

    class _Auth:      # the server's token check, for the made-up token `_ui_http` below hands out
        async def verify_token(self, token):
            return type("Token", (), {"claims": {"email": CLAIMS["email"], "sub": "sub-" + CLAIMS["email"], "email_verified": True}})()

    _signin._SERVER["mcp"] = type("Server", (), {"auth": _Auth()})()
    _signin._ui_client_id = lambda: "test-client"
    _signin._ui_http = lambda method, path, data, form=False: (200, {"access_token": "made-up"})

    def sign_in(c, email, nxt):
        """The browser's sign-in from `/ui/login` to the callback's answer, Google's part made up."""
        c.cookies.clear(); CLAIMS["email"] = email; del lines[:]
        r = c.get("/ui/login", params={"next": nxt}, headers=NAV, follow_redirects=False)
        assert r.status_code == 302, (r.status_code, r.text)
        state = parse_qs(urlsplit(r.headers["location"]).query)["state"][0]
        r = c.get("/ui/callback", params={"code": "made-up", "state": state}, headers=NAV, follow_redirects=False)
        return r, r.cookies.get(_signin._UI_COOKIE)

    def logged(email, outcome):
        return [json.loads(x.split(" ", 1)[1]) for x in lines if x.startswith("access ") and '"signin"' in x and email in x and f'"outcome":"{outcome}"' in x]

    with _page_files.whole(TestClient(app, base_url=BOARD, raise_server_exceptions=False)) as c:
        r, bea = sign_in(c, BEA, "/team/")
        check("a member of the shared board only is signed in and sent back to the page asked for", r.status_code == 302 and r.headers["location"] == "/team/" and bool(bea), (r.status_code, r.headers.get("location"), r.text[:200]))
        check("...with a line in the access log, saying they are no member of this board", [x["reason"] for x in logged(BEA, "ok")] == ["other_board"], lines)
        for who, email in (("an unknown account", EVE), ("a person on no board", CYD), ("a person listed on a brain only", GUS)):
            r, got = sign_in(c, email, "/team/")
            check(f"{who} is refused at sign-in, with no cookie", r.status_code == 403 and not got, (r.status_code, r.text[:200]))
            check(f"{who}: the refusal is in the access log", len(logged(email, "refused")) == 1, lines)
        r, ada = sign_in(c, ADA, "/")
        check("the first board's member signs in as before", r.status_code == 302 and bool(ada) and [x["reason"] for x in logged(ADA, "ok")] == [""], (r.status_code, r.text[:200], lines))
        if bea:
            def as_bea(path, **headers):
                c.cookies.clear(); c.cookies.set(_signin._UI_COOKIE, bea)
                return c.get(path, headers={**NAV, **headers}, follow_redirects=False)

            own = c
            for path in ("/", "/closed", "/search.json?q=FIRSTWORD", "/projects", "/projects/alpha", "/items/a1", "/index.html", "/audits", "/runners", "/sessions", "/main/", "/main/items/a1", "/brief/a1", "/answer-frame/a1"):
                r = as_bea(path)
                check(f"the shared board's member sees nothing of the first board at {path}", not any(w in r.text for w in FIRST_WORDS) or (path.startswith("/search") and r.text.count("FIRSTWORD") <= 1), (r.status_code, r.text[:300]))
                check(f"...and is never sent back to the sign-in from {path}", "/ui/login" not in r.headers.get("location", ""), (r.status_code, r.headers.get("location")))
                check(f"...and no markup of the member's name is on {path}", MARK not in r.text, r.text[max(r.text.find(MARK) - 200, 0):][:400])
            for path in ("/items/a1", "/main/", "/main/items/a1"):
                r = as_bea(path)
                check(f"the shared board's member is refused at {path}", r.status_code == 404, (r.status_code, r.headers.get("location")))
            r = as_bea("/projects")
            check("a bare /projects names no board and goes to `/`", r.status_code == 302 and r.headers.get("location") == "/", (r.status_code, r.headers.get("location")))
            r = as_bea("/")
            check("their list of boards opens", r.status_code == 200, (r.status_code, r.headers.get("location")))
        c.cookies.clear(); c.cookies.set(_signin._UI_COOKIE, ada or "")
        r = c.get("/items/a1", headers=NAV)
        check("the first board's member reads the first board", r.status_code == 200 and "FIRSTWORD" in r.text, (r.status_code, r.text[:200]))
        r = c.get("/join", headers=NAV, follow_redirects=False)
        check("the first board has no setup page: it has no [invites]", r.status_code == 404, r.status_code)
    a = subprocess.run([sys.executable, os.path.abspath(__file__)], env={**os.environ, "SHARED_SIGNIN_ROLE": "apps", "SHARED_SIGNIN_DIR": tmp}, capture_output=True, text=True, timeout=600)
    print((a.stdout + a.stderr)[-6000:])
    check("the apps' sign-in checks", a.returncode == 0, a.returncode)
    r = subprocess.run([sys.executable, os.path.abspath(__file__)], env={**os.environ, "SHARED_SIGNIN_ROLE": "shared", "SHARED_SIGNIN_DIR": tmp, "SHARED_SIGNIN_COOKIES": json.dumps({"bea": bea or "", "ada": ada or ""})},
                       capture_output=True, text=True, timeout=600)
    print((r.stdout + r.stderr)[-6000:])
    check("the shared board's checks", r.returncode == 0, r.returncode)
elif ROLE == "apps":
    import base64, hashlib
    with TestClient(app, base_url=BOARD, raise_server_exceptions=False) as c:
        def asks(uri):
            """Whether the sign-in takes `uri` from an app that registered itself with it: on to the consent page."""
            reg = c.post("/register", json={"client_name": "t", "redirect_uris": [uri], "grant_types": ["authorization_code", "refresh_token"], "response_types": ["code"], "token_endpoint_auth_method": "none"})
            if reg.status_code not in (200, 201):
                return False
            challenge = base64.urlsafe_b64encode(hashlib.sha256(b"v" * 50).digest()).decode().rstrip("=")
            q = {"response_type": "code", "client_id": reg.json()["client_id"], "redirect_uri": uri, "code_challenge": challenge, "code_challenge_method": "S256", "state": "x"}
            a = c.get("/authorize", params=q, follow_redirects=False)
            return a.status_code in (302, 303) and "/consent" in a.headers.get("location", "")

        check("the first board has no [invites]", not _invites.settings().on and not _invites.wanted(), _invites.settings())
        kept = [json.loads(x) for f in (D / "state/access").glob("*.jsonl") for x in f.read_text(encoding="utf-8").splitlines()]
        got = [{k: v for k, v in x.items() if k != "ts"} for x in kept if x["event"] == "app_callbacks"]
        check("taking the apps' callbacks is one line in the access log, naming no person", got == [{"event": "app_callbacks", "outcome": "ok", "actor": "", "account": "", "board": "main", "reason": "first_board", "changes": []}], got)
        check("the first board's sign-in takes claude.ai's callback", asks("https://claude.ai/api/mcp/auth_callback"))
        for uri in APP_URIS:
            check(f"a member's app signs in at the first board: {uri}", asks(uri))
        for uri in ("https://evil.example/callback", "http://localhost.evil.example/callback", "http://localhost:53117/other"):
            check(f"and no other address is taken: {uri}", not asks(uri))
else:
    cookies = json.loads(os.environ["SHARED_SIGNIN_COOKIES"])
    if not cookies["bea"]:      # the sign-in gave none (the first board's check above fails then): sign one by hand, so what the pages show is checked anyway
        cookies["bea"] = _signin._ui_sign(json.dumps({"email": BEA, "exp": time.time() + 600}))
    with _page_files.whole(TestClient(app, base_url=BOARD, raise_server_exceptions=False)) as c:
        c.cookies.clear()
        r = c.get("/team/join", headers=NAV, follow_redirects=False)
        check("the shared board's setup page opens with no sign-in", r.status_code == 200 and f"{BOARD}/mcp" in r.text, (r.status_code, r.headers.get("location")))
        check("...and holds no item and no member", SHARED_WORD not in r.text and "bea" not in r.text, r.text[:300])
        check("an invite's link names it", _invites.settings().link == f"{BOARD}/team/join", _invites.settings().link)
        r = c.get("/team/", headers=NAV, follow_redirects=False)
        check("signed out, the board itself still asks for the sign-in", r.status_code == 302 and r.headers["location"].startswith("/ui/login"), (r.status_code, r.headers.get("location")))
        got = pages(c, cookies["bea"], ["/team/", "/team/index.html", "/team/closed", "/team/projects", "/team/projects/alpha", "/team/items/a1", "/team/items/a2", "/team/items/a3", "/team/search?q=SHAREDWORD"])
        for path in ("/team/", "/team/items/a1", "/team/items/a2"):
            check(f"the member opens {path}", got[path].status_code == 200 and SHARED_WORD in got[path].text, (got[path].status_code, got[path].text[:200]))
        for path, r in got.items():
            check(f"the member's name is text on {path}", MARK not in r.text, r.text[max(r.text.find(MARK) - 300, 0):][:600])
        from stackshot.web.routes import my_boards as _mb      # a render's read draws the item's whole page, where the wait's lines say who a relay goes to; in the shell the address shows the brief
        _mb.render_read = lambda request: True
        c.cookies.clear(); c.cookies.set(_signin._UI_COOKIE, cookies["bea"])
        for path in ("/team/items/a1", "/team/items/a2", "/team/items/a3"):
            r = c.get(path, headers=NAV, follow_redirects=False)
            check(f"the member's name is text on the whole page at {path}", r.status_code == 200 and MARK not in r.text, (r.status_code, r.text[max(r.text.find(MARK) - 300, 0):][:600]))
            if path == "/team/items/a1":
                subs = re.findall(r'<span class="wsub">(.*?)</span>', r.text, re.S)
                check("the relay line of a list wait shows the name", any(html.escape(NAME) in x for x in subs), subs)
        c.cookies.clear(); c.cookies.set(_signin._UI_COOKIE, cookies["ada"])
        for path in ("/team/", "/team/items/a1"):
            r = c.get(path, headers=NAV, follow_redirects=False)
            check(f"the other board's member is refused at {path}", r.status_code == 404 and SHARED_WORD not in r.text, (r.status_code, r.text[:200]))

print(f"{ROLE}: {len(ran) - len(fails)} of {len(ran)} checks passed")
sys.exit(1 if fails else 0)
