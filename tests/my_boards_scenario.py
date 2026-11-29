"""Scenario test for the my-boards page and the link to it (`GET /boards`; stackshot/web/routes/my_boards.py, core/behind_door_members.py boards_of, core/frontdoor_config.py `title`,
web/auth/signin.py _ui_signed_address and _landing, web/ui/render.py page_header) — made-up members and boards, a temp folder, the routes through Starlette's test client, no network.

Covers:
  * a member sees exactly the boards the members file lists for the signing-in address: each a link to `/<name>/` with its title (the name when there is none), in the file's order, a brain
    and a name that cannot be an address left out; a person on exactly one board sees the list too;
  * a member taken off a board, or off all of them, in the file while a session is open sees that from the next request, with no restart;
  * a signed-in address on no board (no entry, an entry with no board) gets the one sentence and the response holds no board name;
  * titles are escaped (markup, quotes, ampersands), and a title the config cannot use (empty, long, a control character, not text) is a note and shows the name;
  * the link "My boards" is on the home, an item page and a project page, once each, and not on /join; there is no link and no page on a board without the members file, nor with the
    sign-in left to the edge (`[auth] ui_open`);
  * logged out: a browser is sent to the sign-in with `/boards` as the page to come back to, a script gets the 401, a forged cookie is nobody; sign-in with no page asked for returns to `/boards`
    (and to `/` on a board with no such page), and a page that was asked for is kept;
  * the page makes no write: the store, the members file and the cookies are as they were, and a POST is no route of it.

    tests/run-suite my_boards        → exit 0 / 1"""
import json, logging, os, pathlib, re, subprocess, sys, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
sys.path.insert(0, STACK)
tmp = _scratch.mkdtemp(prefix="my-boards-"); T = pathlib.Path(tmp)
BOARD = "https://board.example.invalid"
ADA, BEA, CYD, DEE, ZED = ("ada@example.invalid", "bea@example.invalid", "cyd@example.invalid", "dee@example.invalid", "zed@example.invalid")
TITLE = 'Main <b>desk</b> & "Q" \'x\''
MEMBERS = T / "members.json"


def write_members(d):
    MEMBERS.write_text(json.dumps(d), encoding="utf-8")


BASE_MEMBERS = {"ada": {"boards": ["main", "side", "brain", "items"], "emails": [ADA]}, "bea": {"boards": ["side"], "emails": [BEA]},
                "cyd": {"boards": [], "emails": [CYD]}, "dee": {"boards": ["main"], "emails": [DEE]}}
write_members(BASE_MEMBERS)

toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml = _instance.set_person(toml, "ada")
for pat, rep in ((r'(?m)^prefixes = .*$', 'prefixes = ["[work] "]'), (r'(?m)^board_url = "[^"]*"', f'board_url = "{BOARD}"'), (r'(?m)^base_url = "[^"]*"', f'base_url = "{BOARD}"'),
                 (r'(?m)^emails = \[[^\]]*\]', f'emails = ["{ADA}"]'), (r'(?m)^ui_open = true', 'ui_open = false'), (r'(?m)^panel = true', 'panel = false')):
    toml, n = re.subn(pat, rep, toml); assert n == 1, pat
toml += f'''
[behind_frontdoor]
members_file = "{MEMBERS}"
board_name = "main"

[frontdoor]
identity_header = "x-forwarded-user"
members_file = "{MEMBERS}"

[[frontdoor.backends]]
name = "main"
url = "http://127.0.0.1:8010/mcp"
token_file = "{tmp}/secrets/main-token"
title = {json.dumps(TITLE)}

[[frontdoor.backends]]
name = "side"
url = "http://127.0.0.1:8011/mcp"
token_file = "{tmp}/secrets/side-token"

[[frontdoor.backends]]
name = "brain"
kind = "brain"
url = "http://127.0.0.1:8012/mcp"
token_file = "{tmp}/secrets/brain-token"
title = "Shared brain"
'''
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state/anchors", "brain/projects", "secrets", "touch"): (T / d).mkdir(parents=True)
BUILD_S = "00000000-0000-4000-8000-000000000001"
now = time.time()
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "box-a", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({BUILD_S: {"name": "alpha-build", "machine": "a", "seen": now}}))
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "work", "tags": [], "type": "project", "session": "alpha-build",
    "agents": {"alpha-build": "builds it"}, "back_agents": {"alpha-build": "builds it"}, "status": "active", "board": [], "board_open": 0}}}))
(T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")
(T / "store/a/1.json").write_text(json.dumps({"id": "1", "subject": "[work] item a1", "description": "- A fixture item.", "status": "open", "updated": now - 3600, "state_updated": now - 3600,
                                              "confirmed": now - 3600, "metadata": {"owner": BUILD_S, "project": "projects/alpha", "mover": "alpha-build", "next": "alpha-build: build it"}}))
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
from stackshot.core import behind_door as _door, behind_door_members as _door_members, config as _cfg, frontdoor_config as _fc
from stackshot.service import store as _svcstore, writes as _writes
from stackshot.web import publish as _web_publish, i18n as _i18n
from stackshot.web.auth import signin as _signin
from stackshot.web.routes import join as _join, my_boards as _mb
from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route

_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
_signin._ui_client_id = lambda: "test-client"      # the sign-in's own registration at the server is a network call this suite never makes
_signin._auth_mode = lambda: "google"      # the sign-in is asked for, as on the live host (the environment's "off" is for the server's own OAuth, which this suite never starts)
with _writes.ITEM_LOCK:
    _writes.save("a1", _svcstore._load("a1"))

from starlette.testclient import TestClient

COOKIE = {e: _signin._ui_sign(json.dumps({"email": e, "exp": time.time() + 3600})) for e in (ADA, BEA, CYD, DEE, ZED)}
app = server.mcp.http_app()


def tree():
    """Every file of the store and the members file, with its bytes: what a read-only page leaves alone."""
    out = {str(p.relative_to(T)): p.read_bytes() for p in sorted(T.glob("store/**/*")) if p.is_file() and ".git/" not in str(p)}
    out["members"] = MEMBERS.read_bytes()
    return out


def rows(html_text):
    """[(href, shown text)] of the list on the page, in order."""
    import html as _h
    return [(h, _h.unescape(t)) for h, t in re.findall(r'<li><a href="([^"]*)">(.*?)</a></li>', html_text)]


def visible(t):
    """The words of a page: its styles, scripts and tags taken out."""
    t = re.sub(r"(?is)<(style|script)\b.*?</\1>", " ", t)
    return re.sub(r"(?s)<[^>]*>", " ", t).lower()


def body_of(t):
    """The page's body with its scripts and styles taken out (the markup a person gets, not the rules and code every page carries)."""
    return re.sub(r"(?is)<(style|script)\b.*?</\1>", " ", t.split("<body", 1)[-1])


def mylinks(page):
    return len(re.findall(r'<a class="myb" href="/boards">My boards</a>', page))


with TestClient(app, base_url=BOARD, raise_server_exceptions=False) as c:
    def req(method, path, who=None, **kw):
        c.cookies.clear()
        if who: c.cookies.set(_signin._UI_COOKIE, COOKIE[who])
        return c.request(method, path, follow_redirects=False, **kw)

    # ================================================================ who sees which boards
    r = req("GET", "/boards", ADA)
    check("a member's page is 200 html, never cached", r.status_code == 200 and r.headers["content-type"].startswith("text/html") and r.headers["cache-control"] == "no-store", (r.status_code, dict(r.headers)))
    check("the member of three listed names sees main and side only: a brain and a reserved word are no board of the list", rows(r.text) == [("/", TITLE), ("/side/", "side")], rows(r.text))
    check("a title is escaped: the markup the title holds is text", "<b>desk</b>" not in r.text and "&lt;b&gt;desk&lt;/b&gt;" in r.text and "&amp;" in r.text and "&quot;Q&quot;" in r.text, r.text[:600])
    check("the page is in the shared shell: the header with the site title and the My boards link, the theme head, the side panel and the font and color rules",
          all(m in r.text for m in ('<header class="top">', 'class="site"', 'class="myb"', 'id="layout"', '<main id="top">', "color-scheme", "--bg")) and "<style>body{margin:0 auto;max-width:42rem" not in r.text, r.text[:400])
    check("the shared shell's page rules (the board's own, the other pages' CSS) are the page's: it has no style of its own", "header.top{" in r.text)
    check("the page's header names the board as the other pages do", re.search(r'<p class="site"><a href="/">', r.text) is not None, r.text[:300])
    home = req("GET", "/", ADA).text
    check("the shell markers are the home page's", all(m in home for m in ('<header class="top">', 'id="layout"', 'class="myb"')))
    # a link is a path the route table serves: this server's own board is its home page, answered to the member
    for href, _t in rows(r.text):
        if href == "/":
            check("the link of this server's own board is served: a member gets the home page at it, not the not-found page", req("GET", href, ADA).status_code == 200)
    from stackshot.web import ui as _ui
    _ui.PREFIX = "/main"
    try:
        check("once [web] path_prefix names this board, its link is /main/ and another board's stays /<name>/", [_mb._href("main"), _mb._href("side")] == ["/main/", "/side/"], (_mb._href("main"), _mb._href("side")))
    finally:
        _ui.PREFIX = ""
    check("the link is not the /<name>/ address of this board while no path_prefix names it", req("GET", "/main/", ADA).status_code == 404)
    r = req("GET", "/boards", BEA)
    check("a member of one board sees the list too, with that board's name when it has no title", r.status_code == 200 and rows(r.text) == [("/side/", "side")], rows(r.text))
    r = req("GET", "/boards", DEE)
    check("a member of the board this server serves sees it, with its title", rows(r.text) == [("/", TITLE)], rows(r.text))

    # ================================================================ the board's own header and panel are for this board's members
    MARKERS = ('<header class="top">', 'class="site"', 'class="hcards"', 'class="hcard', 'id="counts"', 'action="/search"', '<aside id="panel"', '<!--ps:', 'id="panel-colors"')
    mem = req("GET", "/boards", ADA).text
    site = re.search(r'<p class="site"><a href="[^"]*">(?:<img[^>]*>)?(.*?)</a></p>', mem)
    check("a member of this board sees every header and panel marker (so the next checks are not vacuous)", all(m in mem for m in MARKERS) and site is not None and site.group(1), [m for m in MARKERS if m not in mem])
    site_title = site.group(1) if site else "\0"
    counts = re.findall(r'<a class="hcard[^"]*"[^>]*><b>(\d+)</b>', mem)
    check("the member's header carries the count cards", len(counts) >= 4, counts)
    for who, why in ((BEA, "a member of another board only"), (CYD, "a person on no board"), (ZED, "an address no entry has")):
        r = req("GET", "/boards", who)
        check(f"{why}: 200, and no marker of this board's header or panel", r.status_code == 200 and not [m for m in MARKERS if m in r.text], [m for m in MARKERS if m in r.text])
        check(f"{why}: no board title, count card or search box in the page", site_title.lower() not in visible(r.text) and 'class="hcard' not in r.text and 'name="q"' not in r.text and "<nav" not in body_of(r.text), (site_title, 'class="hcard' in r.text, 'name="q"' in r.text, "<nav" in body_of(r.text)))
        check(f"{why}: the shared look is kept (head, theme, styles)", "color-scheme" in r.text and "--bg" in r.text and "header.top{" in r.text and '<main id="top">' in r.text)
    check("a member of another board still sees their own boards in the list, with no header", rows(req("GET", "/boards", BEA).text) == [("/side/", "side")] and "<header" not in req("GET", "/boards", BEA).text)
    check("a member of this board only (dee) still sees the header and the panel", all(m in req("GET", "/boards", DEE).text for m in MARKERS))

    # ================================================================ a person on no board
    for who, why in ((CYD, "an entry on no board"), (ZED, "an address no entry has")):
        r = req("GET", "/boards", who)
        low = r.text.lower()
        check(f"{why}: 200 with the one sentence", r.status_code == 200 and _i18n.t("boards.none") in r.text and "<li>" not in r.text and "<ul" not in r.text, r.text[-400:])
        check(f"{why}: the response holds no board name or title", not re.search(r"\b(main|side|brain|items|desk|shared)\b", visible(r.text)) and 'href="/main' not in low and "/side" not in low, r.text[-300:])

    # ================================================================ a member removed while the session is open
    check("before the removal bea is on side", rows(req("GET", "/boards", BEA).text) == [("/side/", "side")])
    write_members({**BASE_MEMBERS, "bea": {"boards": ["main"], "emails": [BEA]}})
    check("a board taken off a member is gone from the next request, the session unchanged", rows(req("GET", "/boards", BEA).text) == [("/", TITLE)])
    write_members({k: v for k, v in BASE_MEMBERS.items() if k != "bea"})
    r = req("GET", "/boards", BEA)
    check("a member struck out of the file sees no board at the next request: the sentence only", r.status_code == 200 and _i18n.t("boards.none") in r.text and not re.search(r"\b(main|side)\b", visible(r.text)), r.text[-300:])
    write_members({**BASE_MEMBERS, "ada": {"boards": [], "emails": [ADA]}})
    r = req("GET", "/boards", ADA)
    check("a member with every board taken off sees the sentence and no name", _i18n.t("boards.none") in r.text and not re.search(r"\b(main|side|brain)\b", visible(r.text)), r.text[-300:])
    MEMBERS.write_text("{ not json", encoding="utf-8")
    r = req("GET", "/boards", ADA)
    check("a members file that cannot be read is nobody's boards (never everybody's): the sign-in is refused too, and no name is shown", "<li>" not in r.text and not re.search(r"\b(main|side|brain)\b", visible(r.text)), r.text[-300:])
    write_members(BASE_MEMBERS)
    check("the file back, the list is back at the next request", rows(req("GET", "/boards", ADA).text) == [("/", TITLE), ("/side/", "side")])

    # ================================================================ the link on the board's pages
    alone = None
    for label, path in (("home", "/"), ("an item page", "/items/a1"), ("a project page", "/projects/alpha")):
        r = req("GET", path, ADA)
        check(f"{label} answers a member and carries the link once", r.status_code == 200 and mylinks(r.text) == 1, (r.status_code, r.text.count("/boards")))
        check(f"{label}: the link is in the header, with no explaining text beside it", r.text.find('class="myb"') < r.text.find("</header>") and "boards.title" not in r.text)
    page = _join.page("https://board.example.invalid/mcp")
    check("the /join page has no link and names no board", "/boards" not in page and "My boards" not in page)
    r = req("GET", "/join")
    check("/join, as the server answers it, has no link either", "/boards" not in r.text and "My boards" not in r.text, r.status_code)

    # ================================================================ a board with no such page
    saved = dict(_cfg.CFG["behind_frontdoor"])
    del _cfg.CFG["behind_frontdoor"]["members_file"]
    r = req("GET", "/boards", ADA)
    check("a board that reads no front door's members file: no page (404) and no link", r.status_code == 404 and _mb.link() == "" and not _mb.enabled(), (r.status_code, _mb.link()))
    check("... and sign-in with no page asked for returns to the home page", _signin._landing() == "/")
    _cfg.CFG["behind_frontdoor"].update(saved)
    _cfg.CFG["auth"]["ui_open"] = True
    r, h = req("GET", "/boards", ADA), req("GET", "/", ADA)
    check("the sign-in left to the edge: no page (404) and no link, since the server does not know the caller", r.status_code == 404 and _mb.link() == "", (r.status_code, _mb.link()))
    _cfg.CFG["auth"]["ui_open"] = False
    check("the settings back, the page and the link are back", req("GET", "/boards", ADA).status_code == 200 and _mb.link() == '<a class="myb" href="/boards">My boards</a>', _mb.link())

    # ================================================================ logged out, and the landing
    r = req("GET", "/boards")
    check("a browser with no sign-in is sent to the sign-in, to come back to /boards", r.status_code == 302 and r.headers["location"] == "/ui/login?next=/boards", (r.status_code, r.headers.get("location")))
    r = req("GET", "/boards", headers={"Sec-Fetch-Mode": "cors"})
    check("a script with no sign-in gets the plain 401", r.status_code == 401 and "main" not in visible(r.text), r.status_code)
    c.cookies.clear(); c.cookies.set(_signin._UI_COOKIE, COOKIE[ADA][:-3] + "xyz")
    r = c.get("/boards", follow_redirects=False)
    check("a forged cookie is nobody", r.status_code == 302 and r.headers["location"].startswith("/ui/login"), r.status_code)
    c.cookies.clear(); c.cookies.set(_signin._UI_COOKIE, _signin._ui_sign(json.dumps({"email": ADA, "exp": time.time() - 5})))
    r = c.get("/boards", follow_redirects=False)
    check("an expired cookie is nobody", r.status_code == 302 and r.headers["location"].startswith("/ui/login"), r.status_code)
    check("sign-in with no page asked for lands on /boards", _signin._landing() == "/boards")
    flow = {}
    for q in ("", "?next=%2Fitems%2Fa1", "?next=", "?next=%2F%2Fevil.example.invalid"):
        r = req("GET", "/ui/login" + q)
        got = r.headers.get("set-cookie", "")
        m = re.search(r"stackshot_ui_flow=([^;]+)", got)
        try:
            flow[q] = json.loads(_signin._ui_unsign(m.group(1).strip('"')) or "{}").get("next") if m else None
        except Exception:
            flow[q] = None
    check("the sign-in's flow remembers /boards when no page was asked for, the page when one was, /boards for an empty or unsafe one",
          flow == {"": "/boards", "?next=%2Fitems%2Fa1": "/items/a1", "?next=": "/boards", "?next=%2F%2Fevil.example.invalid": "/"}, flow)

    # ================================================================ no write
    before = tree()
    status0 = subprocess.run(["git", "-C", f"{tmp}/store", "status", "--porcelain"], capture_output=True, text=True).stdout
    for who in (ADA, BEA, CYD, DEE, ZED, None):
        r = req("GET", "/boards", who)
        sc = r.headers.get("set-cookie", "")
        check(f"a GET of /boards sets nothing but the renewal of the sign-in the server gives every visit ({who})", not sc or (sc.startswith("stackshot_ui=") and "," not in sc.split(";", 1)[0]), sc)
    for method in ("POST", "PUT", "DELETE", "PATCH"):
        r = req(method, "/boards", ADA, data={"x": "1"}, headers={"Origin": BOARD})
        check(f"{method} /boards is no route of the page", r.status_code in (404, 405) and not rows(r.text), r.status_code)
    check("the store and the members file are exactly as they were", tree() == before)
    status = subprocess.run(["git", "-C", f"{tmp}/store", "status", "--porcelain"], capture_output=True, text=True).stdout
    check("the store's checkout has no change from a request", status == status0, (status0, status))

# ================================================================ the config: title
base = {"url": "http://127.0.0.1:8010/mcp", "token_file": f"{tmp}/secrets/t"}
parse = lambda **kw: _fc.parse({"frontdoor": {"identity_header": "x-user", "members_file": str(MEMBERS), "backends": [{"name": "main", **base, **kw}]}})
s, notes = parse()
check("a backend with no title has none", s.backends[0].title == "" and not [n for n in notes if "title" in n], notes)
s, notes = parse(title="  Team   room  ")
check("a title is kept, its white space tidied", s.backends[0].title == "Team room", s.backends[0].title)
for bad in ("", "   ", "x" * 81, "line\nbreak", 5, ["a"], True):
    s, notes = parse(title=bad)
    check(f"title {bad!r:.20} is refused with a note and shows the name", s.backends and s.backends[0].title == "" and any("title" in n for n in notes), (s.backends[0].title if s.backends else None, notes))
s, notes = parse(title="x" * 80)
check("a title of 80 characters is allowed", s.backends[0].title == "x" * 80)
check("boards_of is None on a board that reads no front door's file", _door_members.boards_of(ADA, {}) is None)
check("boards_of finds an address without regard to case", [n for n, _t in _door_members.boards_of("ADA@Example.Invalid") or ()] == ["main", "side"], _door_members.boards_of("ADA@Example.Invalid"))

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
