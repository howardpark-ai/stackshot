"""Every page of the web site is titled and iconed as stackshot (web/page_title.py).

A page of no board reads "<page> - stackshot", a page of a board "<page> - <board> - stackshot", an item, a brief and a canvas give their id and title as <page>, and a board's home has no page name of its
own. The route table of the built app is walked, not a list of pages kept here: every route is asked as a member who owns the instance, as a member who does not, and by nobody, and every HTML page any of them
answers must have such a title and the stackshot icon. A GET route that answers no page must be named below with the reason, so a new route cannot slip through. The same walk is made in English and, with a
ko.json in place, in Korean, and again as a shell's fragment, whose data-title is the tab title. No server, no network: the app in-process over fixture data in a scratch folder.

    tests/run-suite page_titles        -> exit 0 / 1"""
import os, sys
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
import base64, html, json, logging, pathlib, re, subprocess, time
import _scratch, _instance

tmp = _scratch.mkdtemp(prefix="page-titles-"); T = pathlib.Path(tmp)
import _env

BASE = "https://board.example.invalid"
ADA, DEE, ZED = "ada@example.invalid", "dee@example.invalid", "zed@example.invalid"      # the owner; a member who is not; a person listed only on a board that is not this server's
NAMES = ("Ada Lune", "Dee Quill", "Zed Moss")
BOARD = "meadow"
MEMBERS = T / "members.json"
MEMBERS.write_text(json.dumps({"ada": {"boards": [BOARD, "orchard"], "emails": [ADA], "display_name": NAMES[0]},
                               "dee": {"boards": [BOARD], "emails": [DEE], "display_name": NAMES[1]},
                               "zed": {"boards": ["orchard"], "emails": [ZED], "display_name": NAMES[2]}}), encoding="utf-8")
(T / "verify").write_text("v" * 64)

toml = _instance.apply(_instance.base_toml())
toml = _instance.set_person(toml, "ada")
for pat, rep in ((r'(?m)^board_url = "[^"]*"', f'board_url = "{BASE}"'), (r'(?m)^base_url = "[^"]*"', f'base_url = "{BASE}"'),
                 (r'(?m)^emails = \[[^\]]*\]', f'emails = ["{ADA}"]'), (r'(?m)^ui_open = true', 'ui_open = false'), (r'(?m)^panel = true', 'panel = false'), (r'(?m)^write = false ', 'write = true ')):
    toml, n = re.subn(pat, rep, toml); assert n == 1, pat
toml += f'''
[behind_frontdoor]
members_file = "{MEMBERS}"
board_name = "{BOARD}"
verify_secret_file = "{T / "verify"}"

[invites]
admins = ["ada"]

[frontdoor]
identity_header = "x-forwarded-user"
members_file = "{MEMBERS}"

[[frontdoor.backends]]
name = "{BOARD}"
url = "http://127.0.0.1:8010/mcp"
token_file = "{tmp}/secrets/meadow-token"

[[frontdoor.backends]]
name = "orchard"
url = "http://127.0.0.1:8011/mcp"
token_file = "{tmp}/secrets/orchard-token"
'''
_env.write(tmp, toml, sessions="a")
os.environ.update(STACKSHOT_AUTH="google", STACKSHOT_GOOGLE_CLIENT_ID="client.example.invalid", STACKSHOT_GOOGLE_CLIENT_SECRET="x" * 24, FASTMCP_HOME=str(T / "fastmcp"))
for d in ("store/a", "fleet/a", "state/anchors", "brain/projects", "secrets", "touch", "a", "locale"): (T / d).mkdir(parents=True, exist_ok=True)
SESSION = "00000000-0000-4000-8000-000000000001"
now = time.time()
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "box-a", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({SESSION: {"name": "alpha-build", "machine": "a", "seen": now}}))
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "work", "tags": [], "type": "project", "session": "alpha-build",
    "agents": {"alpha-build": "builds it"}, "back_agents": {"alpha-build": "builds it"}, "status": "active", "board": [], "board_open": 0}}}))
(T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")
(T / "store/a/1.json").write_text(json.dumps({"id": "1", "subject": "Water the <beds> & pots", "description": "- A fixture item.", "status": "open", "updated": now - 3600, "state_updated": now - 3600,
                                              "confirmed": now - 3600, "metadata": {"owner": SESSION, "project": "projects/alpha", "mover": "alpha-build", "next": "alpha-build: build it"}}))
(T / "store/next-id").write_text("40"); (T / "store/anchors.json").write_text("{}")
git = lambda *a: subprocess.run(["git", "-C", f"{tmp}/store", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)
git("init", "-q"); git("add", "-A"); git("commit", "-q", "-m", "fixture")
logging.disable(logging.INFO)
fails, ran = [], []


def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""), flush=True)


from stackshot.web import server
from stackshot.core import config as _cfg
from stackshot.service import store as _svcstore, writes as _writes, canvas_write
from stackshot.web import i18n as _i18n, uiprefs as _uiprefs
from stackshot.web.auth import app_accounts as _apps, signin as _signin
from stackshot.web.routes import app_passthrough as _passthrough, join as _join, user_shell as _shell

_env.no_publish()
_signin._ui_client_id = lambda: "test-client"      # the sign-in's own registration is a network call this suite never makes
_env.sign_in("google")
with _writes.ITEM_LOCK:
    _writes.save("a1", _svcstore._load("a1"))
canvas_write.add(f'<!doctype html><title>what its author wrote</title><a href="{BASE}/items/a1">{BOARD}#1</a><p>a canvas page</p>', title="Seed <map>", session="alpha-build")
_uiprefs.set_frame_origins(ADA, ["https://app.example.invalid"])      # the answer frame is drawn only for a person who allowed one

from starlette.routing import Route, WebSocketRoute
from starlette.testclient import TestClient

app = server.mcp.http_app()
COOKIE = {e: _signin._ui_sign(json.dumps({"email": e, "exp": time.time() + 3600})) for e in (ADA, DEE, ZED)}
BROWSER = {"accept": "text/html,application/xhtml+xml", "sec-fetch-mode": "navigate", "sec-fetch-dest": "document", "sec-fetch-site": "none"}

# the value a route's parameter is asked with; a route with a parameter that is not here fails the walk
PARAMS = {"key": ["a1", "projects/alpha"], "name": ["chat", "a1"], "row": ["chat", "overview"], "rest": ["done", "x"], "what": ["board"], "n": ["1"], "id": ["x"], "version": ["x"], "token": ["x"],
          "number": ["1"], "lane": ["x"], "machine": ["a"]}
# the paths of the catch-all route: the files and pages it names by their whole path
CATCH_ALL = ["items/a1", "projects/alpha", f"{BOARD}/items/a1", f"{BOARD}/items/a1/brief", f"projects/alpha?board={BOARD}", f"{BOARD}/", BOARD, f"{BOARD}/projects/alpha", "nothing-here", "favicon.svg", "board.md", "healthz"]
QUERIES = {"/": ["", f"?board={BOARD}", f"?board={BOARD},orchard", f"?board={BOARD}&canvas=1", "?board=nosuch"], "/closed": ["", f"?board={BOARD}"], "/search": ["", f"?board={BOARD}", f"?board={BOARD}&q=<b>"],
           "/projects": ["", f"?board={BOARD}"], "/open": ["", f"?board={BOARD}"], "/canvas": [f"?board={BOARD}"], "/drive": ["", "?id=abc"], "/index.html": ["", f"?board={BOARD}"],
           "/review-verdicts/allow": ["", "?repo=example-owner/stackshot&patch_id=" + "a" * 40],      # the owner's button is drawn only for a change the address names
           "/consent": ["", "?txn_id=none"],"/authorize": ["", "?client_id=none&redirect_uri=https://x.example.invalid/cb&response_type=code&code_challenge=abc&code_challenge_method=S256&state=s"], "/auth/callback": ["", "?code=x&state=none"]}
_RELAY = "passed on to the sessions manager's listener: its pages are its own, and none is configured here"
# a GET route that answers no page of this site, and why. A route that is not here and answers no page fails the walk.
NO_PAGE = {
    "/.well-known/assetlinks.json": "JSON", "/.well-known/oauth-authorization-server": "JSON", "/.well-known/oauth-protected-resource/mcp": "JSON", "/mcp": "the MCP endpoint",
    "/render-stamp": "JSON", "/search.json": "JSON", "/open.json": "JSON", "/runners.json": "JSON", "/audit/status": "JSON", "/answer-tokens": "JSON", "/colors/combos": "JSON",
    "/client/colors/combos": "JSON", "/frontdoor/verify": "JSON", "/open-counts.json": "JSON", "/fragment-routes.json": "JSON", "/client/items/{key}": "JSON", "/client/canvases/{n}": "JSON", "/client/{what}": "JSON", "/client/items/{key}/files/{id}/{name}": "a file",
    "/items/{key}/files/{id}/{name}": "a file", "/static/{name}": "a script or a style", "/landed": "a redirect", "/boards": "a redirect", "/ui/login": "a redirect to Google", "/ui/callback": "plain text",
    "/chat": "a redirect or the chat page of the sessions manager", "/s/{name}": "a redirect", "/audit/now": "JSON", "/door/verify": "JSON", "/door/owns": "JSON", "/door/home": "JSON",
    "/shell": "plain text with no machine configured (its page is asked below)", "/app-signin/start": _RELAY, "/api": _RELAY, "/api/{rest:path}": _RELAY, "/app-update": _RELAY,
    "/app-update/{rest:path}": _RELAY, "/app-signin": _RELAY, "/app-signin/{rest:path}": _RELAY + " (its landing page is asked below)", "/sessions": _RELAY, "/sessions/{rest:path}": _RELAY,
    **{p: _RELAY for p in ("/overview", "/machines", "/usage", "/new", "/side", "/find", "/harness", "/board", "/jobs", "/jobs/{name}", "/jobs/{name}/on/{machine}", "/lane/{lane}")},
    "/canvas/{n}/raw": "the canvas's own document, as its author wrote it", "/canvas/{n}/versions/{id}/raw": "the canvas's own document, as its author wrote it",
    "/canvas/{n}/revision": "JSON", "/canvas/{n}.json": "JSON", "/canvas/{n}/versions/{id}": "no version here",
}
# the canvas's own document is the author's, never retitled
NOT_OURS = re.compile(r"/canvas/\d+(/versions/[^/]+)?/raw$")


def paths(route):
    """The concrete addresses a route is asked at, or None when a parameter of it has no value here."""
    template = route.path
    if template == "/{name:path}":
        return ["/" + p for p in CATCH_ALL]
    out = [template]
    for whole, name in re.findall(r"(\{(\w+)(?::\w+)?\})", template):
        values = PARAMS.get(name)
        if values is None:
            return None
        if template.startswith("/routing/"):
            values = ["projects/alpha"]
        out = [p.replace(whole, v, 1) for p in out for v in values]
    return [p + q for p in out for q in QUERIES.get(template, [""])]


TITLE = re.compile(r"<title>(.*?)</title>", re.S)
ICON = re.compile(r'<link rel="icon" href="([^"]*)"')
FORM = re.compile(r"(?:(?!stackshot).+ - )?stackshot")


def is_page(r):
    return r.headers.get("content-type", "").startswith("text/html")


def icon_allowed(policy, href):
    """Whether a page sent with this Content-Security-Policy may load the icon its link names (a file of the site's, served over https, or one inside the page)."""
    rules = {w[0]: w[1:] for w in (part.split() for part in policy.split(";")) if w}
    sources = rules.get("img-src", rules.get("default-src"))
    return sources is None or bool(({"data:"} if href.startswith("data:") else {"'self'", "https:", "*"}) & set(sources))


def judge(where, text, policy=""):
    """The page's title, after the checks every page of the site passes."""
    head = text.split("<body", 1)[0]
    titles = TITLE.findall(head)
    check(f"{where}: one title", len(titles) == 1, titles)
    title = html.unescape(titles[0]) if titles else ""
    check(f"{where}: the title is `<page> - stackshot` or `<page> - <board> - stackshot`",
          bool(FORM.fullmatch(title)) and "stackshot:" not in title and "· stackshot" not in title and not any(n in title for n in NAMES), title)
    icons = ICON.findall(head)
    inline = "data:image/svg+xml;base64," + base64.b64encode((pathlib.Path(STACK) / "icons" / "favicon.svg").read_bytes()).decode()
    check(f"{where}: the stackshot icon", len(icons) == 1 and (icons[0] == inline or re.sub(r"\?.*", "", icons[0]).endswith("/favicon.svg")), icons)
    check(f"{where}: the page's policy lets the browser load the icon", icon_allowed(policy, icons[0] if icons else ""), policy)
    shown = re.findall(r'<(?:h1|p) class="site[^"]*">(.*?)</(?:h1|p)>', text, re.S)
    check(f"{where}: the header's title names no `stackshot: <x>`", not any("stackshot:" in html.unescape(re.sub(r"<[^>]*>", "", s)) for s in shown), shown)
    check(f"{where}: no `stackshot: <person>` anywhere", not any(re.search(rf"stackshot: (<[^>]*>)?{n}", text) for n in (*NAMES, "Account")), title)
    return title


def walk(c, lang):
    """Ask every route of the table as each person; {(route, who, address): title} of every page answered."""
    seen = {}
    routes = [r for r in app.routes if not isinstance(r, WebSocketRoute)]
    check("the route table is walked", len(routes) > 60, len(routes))
    for route in sorted(routes, key=lambda r: getattr(r, "path", "") == "/ui/logout"):      # the sign-out last: it ends the sign-ins it is asked with
        check(f"{route!r} is a plain route this walk reads", isinstance(route, Route))
        if not isinstance(route, Route):
            continue
        asked = paths(route)
        check(f"{route.path}: a value for each parameter (PARAMS)", asked is not None, route.path)
        methods = route.methods or {"GET"}
        method = "GET" if "GET" in methods else sorted(methods)[0]
        pages = 0
        for path in asked or ():
            for who in (ADA, DEE, ZED, None):
                c.cookies.clear()
                if who: c.cookies.set(_signin._UI_COOKIE, COOKIE[who])
                r = c.request(method, path, headers=BROWSER, follow_redirects=False)
                if NOT_OURS.search(path.split("?")[0]):
                    continue
                where = f"[{lang}] {method} {path} as {who and who.split('@')[0]} ({r.status_code})"
                full = None
                if is_page(r):
                    pages += 1
                    full = seen[(route.path, who, path)] = judge(where, r.text, r.headers.get("content-security-policy", ""))
                    if 'class="btag"' in r.text:      # the sheet is in the page or in a file it links (web/page_assets.py)
                        sheets = "".join(c.get(href).text for href in re.findall(r'<link rel="stylesheet" href="([^"]*/static/[^"]*)"', r.text))
                        check(f"{where}: a page that draws the board's tag carries the tag's rule", "header.top .site .btag{" in r.text + sheets)
                frag = c.request(method, path, headers={**BROWSER, "X-Sala-Shell": "1"}, follow_redirects=False)      # the brief is a whole page for a shell alone
                if is_page(frag) and "data-ss-fragment" in frag.text[:200]:
                    pages += 1
                    got = html.unescape(re.search(r'data-title="([^"]*)"', frag.text)[1])
                    if full is None:
                        seen[(route.path, who, path)] = got
                        check(f"{where}: a shell's fragment is titled as the site's pages are", bool(FORM.fullmatch(got)) and "stackshot:" not in got, got)
                    else:
                        check(f"{where}: a shell's fragment carries the tab title", got == full, got)
        if method == "GET":
            check(f"{route.path}: a GET route answers a page, or NO_PAGE says why it has none", pages or route.path in NO_PAGE, route.path)
    return seen


def drawn(c, lang):
    """The pages no request here reaches (they need a machine, an app's sign-in or a board that can invite), asked of the function that draws them."""
    pages = {"the Shell entry page": _shell._page("<p></p>").body.decode(),
             "the app's sign-in landing page": _passthrough._done_page().body.decode(),
             "the page that connects an account": _apps._page("Connect this account?", "<p></p>", 200).body.decode(),
             "the setup page": _join.page("https://board.example.invalid/mcp")}
    policies = {"the app's sign-in landing page": _passthrough._done_page().headers.get("content-security-policy", ""),
                "the page that connects an account": _apps._page("x", "", 200).headers.get("content-security-policy", "")}
    return {name: judge(f"[{lang}] {name}", text, policies.get(name, "")) for name, text in pages.items()}


def allow_page(c, lang):
    """The sign-in library's Allow page, which only a registered client's authorization request reaches."""
    c.cookies.clear()
    back = "https://claude.ai/api/mcp/auth_callback"
    client = c.post("/register", json={"redirect_uris": [back], "client_name": "A third client", "token_endpoint_auth_method": "none"}).json()
    r = c.get("/authorize", params={"client_id": client.get("client_id"), "redirect_uri": back, "response_type": "code", "code_challenge": "a" * 43, "code_challenge_method": "S256", "state": "s"}, follow_redirects=False)
    r = c.get(r.headers.get("location", "/consent"), headers=BROWSER, follow_redirects=False)
    check(f"[{lang}] the Allow page is drawn", r.status_code == 200 and "<form" in r.text and is_page(r), (r.status_code, r.text[:200]))
    judge(f"[{lang}] the Allow page", r.text, r.headers.get("content-security-policy", ""))


def expect(seen, extra, lang):
    """The exact titles of the pages a person knows."""
    t = lambda key, **f: _i18n.t(key, lang, **f)
    on = lambda page: f"{page} - {BOARD} - stackshot"
    off = lambda page: f"{page} - stackshot"
    want = {("/", ADA, "/"): off(t("boards.title")), ("/", ADA, f"/?board={BOARD}"): off(BOARD), ("/", ADA, f"/?board={BOARD},orchard"): off(t("boards.title")),
            ("/closed", ADA, "/closed"): off(t("boards.closed.title")), ("/closed", ADA, f"/closed?board={BOARD}"): on(t("boards.closed.title")),
            ("/open", ADA, f"/open?board={BOARD}"): on(t("open.title")), ("/projects", ADA, f"/projects?board={BOARD}"): on(t("projects.title")),
            ("/canvas", ADA, f"/canvas?board={BOARD}"): on(t("canvas.list_title")), ("/search", ADA, f"/search?board={BOARD}"): on(t("search.heading")),
            ("/search", ADA, f"/search?board={BOARD}&q=<b>"): on(f"<b> · {t('search.heading')}"), ("/audits", ADA, "/audits"): off(t("audit.title")),
            ("/runners", ADA, "/runners"): off(t("runners.heading")), ("/drive", ADA, "/drive"): off(t("drive.title")),
            ("/{name:path}", ADA, f"/{BOARD}/items/a1"): on("a1 · Water the <beds> & pots"),
            ("/not-set-up/{row}", DEE, "/not-set-up/chat"): off(t("menu.chat"))}
    for key, title in want.items():
        check(f"[{lang}] {key[2]}: {title}", seen.get(key) == title, seen.get(key))
    titles = set(seen.values())
    for title in (on("work/Alpha"), off(t("boards.unknown.title")), off(t("signout.title"))):
        check(f"[{lang}] some page is titled {title}", title in titles, sorted(titles))
    check(f"[{lang}] the item's brief keeps its id and title first", on("a1 · Water the <beds> & pots") in [v for k, v in seen.items() if k[2].endswith("/brief")],
          [v for k, v in seen.items() if k[2].endswith("/brief")])
    check(f"[{lang}] the canvas keeps its number and title first", on(f"{t('canvas.name', n=1)} · Seed <map>") in titles, sorted(titles))
    check(f"[{lang}] the answer frame, asked at its bare address, names no board", off(t("frame.title")) in titles, sorted(titles))
    check(f"[{lang}] the Shell entry, the app's sign-in and the setup page",
          extra["the Shell entry page"] == off(t("menu.shell")) and extra["the app's sign-in landing page"] == off(t("app_signin.done_title")) and extra["the setup page"] == off(t("join.title")), extra)


with TestClient(app, base_url=BASE, raise_server_exceptions=False) as c:
    for lang in ("en", "ko"):
        if lang == "ko":
            words = {k: "KO " + _i18n.EN[k] for k in ("boards.title", "boards.closed.title", "state.closed", "open.title", "projects.title", "canvas.list_title", "canvas.name", "search.heading", "audit.title",
                                                        "runners.heading", "drive.title", "menu.chat", "menu.shell", "frame.title", "join.title", "signout.title", "boards.unknown.title", "app_signin.done_title")}
            (T / "locale/ko.json").write_text(json.dumps(words), encoding="utf-8")
            _cfg.CFG.setdefault("ui", {})["locale_dir"] = str(T / "locale")
            COOKIE.update({e: _signin._ui_sign(json.dumps({"email": e, "exp": time.time() + 3600, "iat": time.time() + 5})) for e in (ADA, DEE, ZED)})
        allow_page(c, lang)      # before the walk, whose sign-out ends the sign-ins
        seen = walk(c, lang)
        with _i18n.use(lang):
            expect(seen, drawn(c, lang), lang)
    icon = c.get("/favicon.svg")
    check("the icon the pages name is served", icon.status_code == 200 and "svg" in icon.headers.get("content-type", ""), icon.status_code)

# a title's board is the one the request names (routes/my_boards_links.py resolve_board): the answer frame answers at an address that names none, or the other board on this server's front door
from stackshot.web import page_title as _page_title
with TestClient(app, base_url=BASE, follow_redirects=False) as c:
    fresh = _signin._ui_sign(json.dumps({"email": ADA, "exp": time.time() + 3600, "iat": time.time() + 10}))      # the walk's sign-out ended the earlier sign-ins

    def frame_at(addr):
        r = c.get(addr, headers={**BROWSER, "cookie": f"{_signin._UI_COOKIE}={fresh}"})
        found = TITLE.search(r.text)
        return html.unescape(found[1]) if found else (r.status_code, r.text[:200])
    for addr, want in ((f"/items/a1/answer-frame?lang=en&board={BOARD}", f"{_i18n.t('frame.title', 'en')} - {BOARD} - stackshot"),
                       ("/items/a1/answer-frame?lang=en", f"{_i18n.t('frame.title', 'en')} - stackshot"), ("/items/a1/answer-frame?lang=en&board=orchard", f"{_i18n.t('frame.title', 'en')} - stackshot")):
        got = frame_at(addr)
        check(f"{addr}: titled with the board the request names, and no other", got == want, got)
check("a draw behind no request (the home's background draw) is titled with this server's board", _page_title.board_name() == BOARD, _page_title.board_name())

# every file that writes a whole page takes its title and icon from web/page_title.py, the pages no walk can reach among them
for path in sorted((pathlib.Path(STACK) / "stackshot").rglob("*.py")):
    source = path.read_text(encoding="utf-8")
    rel = path.relative_to(STACK).as_posix()
    if rel == "stackshot/web/page_title.py":
        continue
    if re.search(r"""['"]<!doctype html>""", source, re.I):
        check(f"{rel}: a page it writes is titled by page_title.head", "_pt.head(" in source, rel)
    check(f"{rel}: writes no <title> of its own", not re.search(r"""['">]<title>\{""", source), rel)

print(f"page_titles: {len(ran) - len(fails)}/{len(ran)} checks passed" + (f"; FAILED {len(fails)}" if fails else ""))
sys.exit(1 if fails else 0)
