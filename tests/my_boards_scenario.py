"""Scenario test for the list of boards at `/` and the switcher to it (stackshot/web/routes/my_boards.py, core/behind_door_members.py boards_of, core/frontdoor_config.py,
web/auth/signin.py _ui_signed_address and _landing, web/ui/render.py page_header) — made-up members and boards, a temp folder, the routes through Starlette's test client, no network.

Covers:
  * signed in at `/`: a member of several boards sees exactly the boards the members file lists for the signing-in address: each a link labelled with the board's one name, in the file's order, a
    brain and a name that cannot be an address left out; a member of exactly one board gets the list too, with that one row (its link is `/?board=<name>`; `/` itself is not redirected);
  * a member taken off a board, or off all of them, in the file while a session is open sees that from the next request, with no restart;
  * a signed-in address on no board of the list (a brain only) gets the one sentence and the response holds no board name; an address the file does not list on any board (struck out, or taken off the last board) is signed out: the sign-in redirect, or the 401 for a script;
  * a member of B never gets a text that names A: the `/` body of a member of B is diffed against A's name and address;
  * `/<name>/` (the mark of this board's own address) is a 302 to `/?board=<name>`, `/` the list; `/boards` redirects to `/`;
  * a `title` key is ignored with a note: a board has no second label;
  * the board switcher (a ▾ beside the name, its rows only, no heading line, this board marked current, the helper sentence a tooltip) is on the home, an item page and a project page, once each, and not on /join; a board without the members file, or with the sign-in left to the edge (`[auth] ui_open`), has no
    list and no link, and its `/` is the home as before;
  * logged out: a browser is sent to the sign-in with `/` as the page to come back to, a script gets the 401, a forged cookie is nobody; sign-in with no page asked for returns to `/`, and a page that was asked for is kept;
  * the answers make no write: the store, the members file and the cookies are as they were, and a POST is no route of them.

    tests/run-suite my_boards        → exit 0 / 1"""
import json, logging, os, pathlib, re, subprocess, sys, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
sys.path.insert(0, STACK)
tmp = _scratch.mkdtemp(prefix="my-boards-"); T = pathlib.Path(tmp)
BOARD = "https://board.example.invalid"
IAN = "ian@example.invalid"
ADA, BEA, CYD, DEE, ZED, FAY, GUS, HAL = ("ada@example.invalid", "bea@example.invalid", "cyd@example.invalid", "dee@example.invalid", "zed@example.invalid",
                                     "fay@example.invalid", "gus@example.invalid", "hal@example.invalid")
TITLE = "main"      # the label of a board is its one name (its id here: no address is set); a `title` key in the config is ignored with a note''
MEMBERS = T / "members.json"


def write_members(d):
    MEMBERS.write_text(json.dumps(d), encoding="utf-8")


BASE_MEMBERS = {"ada": {"boards": ["main", "side", "brain", "items"], "emails": [ADA]}, "bea": {"boards": ["side"], "emails": [BEA]},
                "cyd": {"boards": [], "emails": [CYD]}, "dee": {"boards": ["main"], "emails": [DEE]},
                "fay": {"boards": ["side", "extra"], "emails": [FAY]}, "gus": {"boards": ["brain"], "emails": [GUS]}, "hal": {"boards": ["brain"], "emails": [HAL]},
                "ian": {"boards": ["main", "aux"], "emails": [IAN]}}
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
title = "Main <b>desk</b> & Q"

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

[[frontdoor.backends]]
name = "aux"
url = "http://127.0.0.1:8014/mcp"
token_file = "{tmp}/secrets/aux-token"
address = "north-aux"

[[frontdoor.backends]]
name = "extra"
url = "http://127.0.0.1:8013/mcp"
token_file = "{tmp}/secrets/extra-token"
title = "Extra room"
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
from stackshot.core import behind_door_members as _door_members, config as _cfg, frontdoor_config as _fc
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

COOKIE = {e: _signin._ui_sign(json.dumps({"email": e, "exp": time.time() + 3600})) for e in (ADA, BEA, CYD, DEE, ZED, FAY, GUS, HAL, IAN)}
app = server.mcp.http_app()


def tree():
    """Every file of the store and the members file, with its bytes: what a read-only page leaves alone."""
    out = {str(p.relative_to(T)): p.read_bytes() for p in sorted(T.glob("store/**/*")) if p.is_file() and ".git/" not in str(p)}
    out["members"] = MEMBERS.read_bytes()
    return out


def rows(html_text):
    """[(href, shown text)] of the board links on the page (the chips row under the header, bar its `all` chip), in order."""
    import html as _h
    return [(h, _h.unescape(t)) for h, t in re.findall(r'<a class="bchip" href="([^"]*)">(.*?)</a>', html_text)]


def visible(t):
    """The words of a page: its styles, scripts and tags taken out."""
    t = re.sub(r"(?is)<(style|script)\b.*?</\1>", " ", t)
    return re.sub(r"(?s)<[^>]*>", " ", t).lower()


def body_of(t):
    """The page's body with its scripts and styles taken out (the markup a person gets, not the rules and code every page carries)."""
    return re.sub(r"(?is)<(style|script)\b.*?</\1>", " ", t.split("<body", 1)[-1])


def mylinks(page):
    """How many switchers the page has: the ▾ menus (a menu is its board rows only; the old small link of the header is gone)."""
    return len(re.findall(r'<details class="bsw"><summary class="bsw-b"', page))


with TestClient(app, base_url=BOARD, raise_server_exceptions=False) as c:
    def req(method, path, who=None, **kw):
        c.cookies.clear()
        if who: c.cookies.set(_signin._UI_COOKIE, COOKIE[who])
        return c.request(method, path, follow_redirects=False, **kw)

    # ================================================================ who sees which boards
    r = req("GET", "/", ADA)
    check("a member's page is 200 html, never cached", r.status_code == 200 and r.headers["content-type"].startswith("text/html") and r.headers["cache-control"] == "no-store", (r.status_code, dict(r.headers)))
    check("the member of three listed names sees main and side only: a brain and a reserved word are no board of the list", rows(r.text) == [("/?board=main", TITLE), ("/?board=side", "side")], rows(r.text))
    check("a `title` key does not make a second label: no text of it is in the page", "desk" not in visible(r.text) and "shared brain" not in visible(r.text) and "extra room" not in visible(r.text), r.text[:300])
    check("the page is in the shared shell: the header with the site title and the board switcher, the theme head, the side panel and the font and color rules",
          all(m in r.text for m in ('<header class="top">', 'class="site acct-n"', 'id="logout-open"', '<main id="top">', "color-scheme", "--bg")) and "<style>body{margin:0 auto;max-width:42rem" not in r.text, r.text[:400])
    check("the shared shell's page rules (the board's own, the other pages' CSS) are the page's: it has no style of its own", "header.top{" in r.text)
    check("the page's header has the logo and the title `stackshot: <name>` in one link to /", re.search(r'<p class="site acct-n"><a href="/"><img class="logo"[^>]*>stackshot: <span class="acct-e">ada</span></a></p>', r.text) is not None, r.text[:300])
    home = req("GET", "/index.html", ADA).text
    check("the shell markers are the home page's", all(m in home for m in ('<header class="top">', 'id="layout"', 'class="bsw"')))
    # the item brief's panel (ui/brief_assets.py) is on the page a member lands on, as the page's rows are: its markup, its width script, and its script that takes a row's title link
    from stackshot.web.ui import brief_assets as _ba
    for label, path in (("all boards", "/"), ("one board", "/?board=main")):
        pg = req("GET", path, ADA).text
        check(f"{label}: the brief panel's markup is in the page, once", pg.count('<aside id="brief"') == 1 and pg.count('id="brief-main"') == 1 and pg.count('id="brief-scrim"') == 1, pg.count('<aside id="brief"'))
        check(f"{label}: the panel's width script is in the head and its script (the title-link interceptor) ends the page, once", pg.count("window.ssBW=") == 1 and pg.count("window.ssBrief=") == 1
              and pg.index("window.ssBW=") < pg.index("</head>") and pg.index("window.ssBrief=") > pg.index("</main>"))
        links = re.findall(r'<li class="irow hrow[^"]*"[^>]*>.*?<a class="ir-link" href="([^"]*)"([^>]*)>', pg, re.S)
        check(f"{label}: a row's title link is the one the panel takes: a class ir-link in an li.irow.hrow, its href this board's item address", links and all(re.fullmatch(r"/items/[a-z0-9]+|/\?board=main&amp;item=[a-z0-9]+", h) for h, _a in links), links)
    from starlette.requests import Request as _Rq
    iq = lambda qs: _mb._item_query(_Rq({"type": "http", "method": "GET", "path": "/main", "query_string": qs.encode(), "headers": []}))
    check("the bare board address keeps a key the panel takes on its way to `/?board=`, and nothing else", (iq("item=a1"), iq("item=2467"), iq("item=a1&sent=1"), iq("item=../x"), iq("item="), iq("x=1")) == ("&item=a1", "&item=2467", "", "", "", ""),
          (iq("item=a1"), iq("item=2467"), iq("item=a1&sent=1"), iq("item=../x"), iq("item="), iq("x=1")))
    check("the panel's script reads the key from a link of this board's own address only: a foreign board's `/<name>/items/<key>` stays a link", "h===page(m[1])" in _ba.JS)
    # a link is a path the route table serves: this server's own board is its home page, answered to the member
    for href, _t in rows(r.text):
        if href == "/?board=main":
            check("the link of this server's own board is served: a member gets the home filtered to it, not the not-found page", req("GET", href, ADA).status_code == 200)
    from stackshot.web import ui as _ui
    _ui.PREFIX = "/main"
    try:
        check("once [web] path_prefix names this board, its link is still /?board=main: one address for every board", [_mb._scope_href("main"), _mb._scope_href("side")] == ["/?board=main", "/?board=side"], (_mb._scope_href("main"), _mb._scope_href("side")))
    finally:
        _ui.PREFIX = ""
    check("the link is not the /<name>/ address of this board while no path_prefix names it", req("GET", "/main/", ADA).status_code == 404)
    r = req("GET", "/", BEA)
    check("a member of one board (another one) gets the list with that one row: no redirect, no-store", r.status_code == 200 and "location" not in r.headers and rows(r.text) == [("/?board=side", "side")] and r.headers["cache-control"] == "no-store", (r.status_code, dict(r.headers)))
    check("the list of one board is a page, not a shortcut: no meta refresh", "http-equiv" not in r.text.lower())
    r = req("GET", "/", DEE)
    check("a member of the one board this server serves at the root address gets the list too, with this board's row and no redirect", r.status_code == 200 and rows(r.text) == [("/?board=main", TITLE)] and r.headers["cache-control"] == "no-store", (r.status_code, dict(r.headers)))
    r = req("GET", "/", GUS)
    check("a member of a brain only is on no board: the sentence", r.status_code == 200 and _i18n.t("boards.none") in r.text and "<li>" not in r.text and not re.search(r"\b(main|side|brain|shared)\b", visible(r.text)), r.text[-300:])

    # ================================================================ signing out
    out_link = f'<a href="/ui/logout">{_i18n.t("boards.signout")}</a>'
    menu_form = '<form class="lgd-f" method="get" action="/ui/logout">'
    for label, who in (("a member of two boards", ADA), ("a member of one board", DEE)):
        r = req("GET", "/", who)
        check(f"the list page of {label} has one Sign out control, the confirm dialog's, and no bare link under the list", r.text.count(menu_form) == 1 and out_link not in r.text, r.text[-300:])
    r = req("GET", "/", GUS)
    check("the list page of a person on no board has no header menu, so it keeps the Sign out link, once, under the list", r.text.count(out_link) == 1 and r.text.find(out_link) > r.text.find("<main") and menu_form not in r.text, r.text[-300:])
    nm = _mb.page((("main", "x"),), member=False)
    check("the page without a header or menu (a person who is no member of this board) has the Sign out link and no menu", nm.count(out_link) == 1 and 'class="bsw"' not in nm and "<header" not in body_of(nm), body_of(nm)[:300])
    mem = _mb.page((("main", "x"),), member=True)
    check("the member's page with no chips (no list of reads) keeps the board switcher's Sign out and no bare link", mem.count('<form class="bso" method="get" action="/ui/logout">') == 1 and out_link not in mem)
    for path in ("/index.html", "/items/a1"):
        for who, nrows in ((ADA, 3), (DEE, 2)):
            menu = re.search(r'<div class="bmenu" role="menu"[^>]*>(.*?)</div></details>', req("GET", path, who).text, flags=re.S)
            items = re.findall(r'<a class="([^"]*)" role="menuitem"[^>]*href="([^"]*)"><span class="bmn">(.*?)</span>', menu.group(1) if menu else "")
            out = re.findall(r'<form class="bso" method="get" action="/ui/logout"><button type="submit" class="bmi out" role="menuitem"><span class="bmn">(.*?)</span></button></form>', menu.group(1) if menu else "")
            check(f"{path}: the menu's last row is Sign out, a real button in a form that opens /ui/logout, after every board ({nrows} rows)",
                  len(items) == nrows - 1 and out == [_i18n.t("boards.signout")] and menu.group(1).endswith("</button></form>") and all("out" not in c_ for c_, _h, _n in items), (items, out))
    PAGE = {"Sec-Fetch-Mode": "navigate", "Sec-Fetch-Dest": "document", "Sec-Fetch-Site": "same-origin"}
    for label, h in (("an in-page link click", PAGE), ("a typed address", {**PAGE, "Sec-Fetch-Site": "none"})):
        r = req("GET", "/ui/logout", ADA, headers=h)
        gone = [x for x in r.headers.get_list("set-cookie") if x.startswith(_signin._UI_COOKIE + "=")]
        check(f"/ui/logout from {label}: 200 page, no-store, the session cookie deleted", r.status_code == 200 and r.headers["content-type"].startswith("text/html") and r.headers["cache-control"] == "no-store" and gone and "Max-Age=0" in gone[0], (r.status_code, gone))
    r = req("GET", "/ui/logout", ADA, headers=PAGE)
    check("the signed-out page is the shared shell with one link, Sign in again, to /ui/login, and names no board",
          r.text.count('<a href="/ui/login">') == 1 and _i18n.t("signout.again") in r.text and _i18n.t("signout.text") in r.text and "color-scheme" in r.text and "--bg" in r.text and 'name="viewport"' in r.text
          and "<li>" not in r.text and "side" not in visible(r.text) and "<header" not in body_of(r.text), body_of(r.text)[:400])
    r = req("GET", "/ui/logout", ADA, headers={**PAGE, "Sec-Fetch-Site": "cross-site"})
    check("/ui/logout from another site is still refused, and keeps the session", r.status_code == 403 and not r.headers.get_list("set-cookie"), r.status_code)

    # ================================================================ the board's own header and panel are for this board's members
    MARKERS = ('<header class="top">', 'class="site', 'class="hcards"', 'class="hcard', 'id="counts"', 'action="/search"', '<aside id="panel"', '<!--ps:', 'id="panel-colors"')
    mem = req("GET", "/", ADA).text
    site = re.search(r'<(?:p|h1) class="site"><a href="[^"]*">(?:<img[^>]*>)?(.*?)</a></(?:p|h1)>', req("GET", "/index.html", ADA).text)      # the board's own page names the instance; the landing page names its scope (`all`, which the chips say too)
    check("a member of this board sees every header and panel marker (so the next checks are not vacuous)", all(m in mem for m in MARKERS) and site is not None and site.group(1), [m for m in MARKERS if m not in mem])
    site_title = site.group(1) if site else "\0"
    counts = re.findall(r'<a class="hcard[^"]*"[^>]*><b>(\d+)</b>', mem)
    check("the member's header carries the count cards", len(counts) >= 4, counts)
    for who, why in ((FAY, "a member of two other boards"), (GUS, "a member of a brain only")):
        r = req("GET", "/", who)
        own = [m for m in MARKERS if m not in ('class="hcards"', 'class="hcard', 'id="counts"')]      # the count cards and the chips are the person's own boards', not this board's header
        check(f"{why}: 200, and no marker of this board's header or panel", r.status_code == 200 and not [m for m in own if m in r.text], [m for m in own if m in r.text])
        check(f"{why}: no board title or search box in the page, and no switcher", site_title.lower() not in visible(r.text) and 'name="q"' not in r.text and 'class="bsw"' not in r.text, (site_title, 'name="q"' in r.text))
        check(f"{why}: the shared look is kept (head, theme, styles)", "color-scheme" in r.text and "--bg" in r.text and "header.top{" in r.text and '<main id="top">' in r.text)
    fay = req("GET", "/", FAY).text
    check("a member of other boards sees their own boards in the list, with no header", rows(fay) == [("/?board=side", "side"), ("/?board=extra", "extra")] and "<header" not in fay, rows(fay))
    check("a member of this board only (dee) sees the header and the panel", all(m in req("GET", "/", DEE).text for m in MARKERS))

    # ================================================================ an address the file does not list on any board is signed out
    nav = {"sec-fetch-mode": "navigate"}
    for who, why in ((ZED, "an address no entry has"), (CYD, "an entry that lists no board")):
        r = req("GET", "/", who, headers=nav)
        check(f"{why}: signed out, the sign-in redirect, never a 200 page, no board name", r.status_code == 302 and r.headers["location"].startswith("/ui/login") and not r.text and not re.search(r"\b(main|side|brain|extra)\b", str(dict(r.headers))), (r.status_code, dict(r.headers)))
        r = req("GET", "/", who, headers={"sec-fetch-mode": "cors"})
        check(f"{why}: the same for a script's fetch, the plain 401 and no page", r.status_code == 401 and "<li>" not in r.text and _i18n.t("boards.none") not in r.text, (r.status_code, r.text[-200:]))

    # ================================================================ a person on no board
    for who, why in ((GUS, "a member of a brain only"),):
        r = req("GET", "/", who)
        low = r.text.lower()
        check(f"{why}: 200 with the one sentence", r.status_code == 200 and _i18n.t("boards.none") in r.text and "<li>" not in r.text and "<ul" not in r.text, r.text[-400:])
        check(f"{why}: the response holds no board name or title", not re.search(r"\b(main|side|brain|items|desk|shared|extra)\b", visible(r.text)) and 'href="/main' not in low and "/side" not in low, r.text[-300:])

    # ================================================================ a member removed while the session is open
    check("before the removal bea's list is side", rows(req("GET", "/", BEA).text) == [("/?board=side", "side")])
    write_members({**BASE_MEMBERS, "bea": {"boards": ["main"], "emails": [BEA]}})
    r = req("GET", "/", BEA)
    check("a board taken off a member is gone from the next request, the session unchanged: the list is the one left", r.status_code == 200 and "location" not in r.headers and rows(r.text) == [("/?board=main", TITLE)], (r.status_code, dict(r.headers)))
    write_members({**BASE_MEMBERS, "bea": {"boards": ["side", "extra"], "emails": [BEA]}})
    check("a board added to a member is in the list at the next request", rows(req("GET", "/", BEA).text) == [("/?board=side", "side"), ("/?board=extra", "extra")])
    write_members({**BASE_MEMBERS, "bea": {"boards": ["extra"], "emails": [BEA]}})
    check("two boards taken down to one: the list of the one left at the next request", rows(req("GET", "/", BEA).text) == [("/?board=extra", "extra")])
    write_members({k: v for k, v in BASE_MEMBERS.items() if k != "bea"})
    r = req("GET", "/", BEA)
    r = req("GET", "/", BEA, headers={"sec-fetch-mode": "navigate"})
    check("a member struck out of the file is signed out at the next request: the sign-in redirect, not a 200 page, and no board name", r.status_code == 302 and r.headers["location"].startswith("/ui/login") and not r.text and not re.search(r"\b(main|side)\b", str(dict(r.headers))), (r.status_code, dict(r.headers)))
    write_members({**BASE_MEMBERS, "ada": {"boards": [], "emails": [ADA]}})
    r = req("GET", "/", ADA, headers={"sec-fetch-mode": "navigate"})
    check("a member with every board taken off is signed out: the sign-in redirect, not a 200 page, and no board name", r.status_code == 302 and r.headers["location"].startswith("/ui/login") and not r.text and not re.search(r"\b(main|side|brain)\b", str(dict(r.headers))), (r.status_code, dict(r.headers)))
    MEMBERS.write_text("{ not json", encoding="utf-8")
    r = req("GET", "/", ADA)
    check("a members file that cannot be read is nobody's boards (never everybody's): the sign-in is refused too, and no name is shown", "<li>" not in r.text and not re.search(r"\b(main|side|brain)\b", visible(r.text)), r.text[-300:])
    write_members(BASE_MEMBERS)
    check("the file back, the list is back at the next request", rows(req("GET", "/", ADA).text) == [("/?board=main", TITLE), ("/?board=side", "side")])

    # ================================================================ the link on the board's pages
    alone = None
    for label, path in (("home", "/index.html"), ("an item page", "/items/a1"), ("a project page", "/projects/alpha")):
        r = req("GET", path, ADA)
        check(f"{label} answers a member and carries the link once", r.status_code == 200 and mylinks(r.text) == 1, (r.status_code, r.text.count("My boards")))
        check(f"{label}: the link is in the header, with no explaining text beside it", r.text.find('class="bsw"') < r.text.find("</header>") and 'class="myb"' not in r.text and "boards.menu" not in r.text)
    for who, why, nrows in ((ADA, "two boards", 2), (DEE, "one board", 1)):
        r = req("GET", "/index.html", who)
        menu = re.search(r'<details class="bsw"><summary class="bsw-b" aria-label="[^"]*">&#9662;</summary><div class="bmenu" role="menu" title="([^"]*)">(.*?)</div></details>', r.text, flags=re.S)
        check(f"{why}: the board name has the ▾ menu, with one board as with several", menu is not None, r.text[:300])
        body = menu.group(2) if menu else ""
        check(f"{why}: the menu has no heading row and no link to /; it starts with this board's row marked as the current one",
              'class="bmh"' not in body and 'href="/"' not in body and "My boards list" not in r.text and re.match(r'<a class="bmi cur" role="menuitem" aria-current="true" aria-label="[^"]*, current board" href="/\?board=main"><span class="bmn">', body) is not None and "&#9662;" not in body, body[:400])
        check(f"{why}: the current row shows a check after its name and no word, and the check is hidden from screen readers while the row's label says the board is current",
              body.count('class="bmc"') == 1 and '<span class="bmc" aria-hidden="true">&#10003;</span></a>' in body and "current" not in re.sub(r"<[^>]*>", "", body) and re.search(r'aria-label="([^"]*), current board" href="/\?board=main"><span class="bmn">\1</span>', body) is not None, body[:500])
        check(f"{why}: every row (the boards as links, then Sign out as a button) is a menuitem in a role=menu, and only the current row carries the check", body.count('role="menuitem"') == nrows + 1 and body.count("<a ") == nrows and body.count("<button") == 1 and body.endswith(_i18n.t("boards.signout") + "</span></button></form>") and body.count('class="bmi out"') == 1 and body.count("&#10003;") == 1 and menu is not None, body[:500])
        check(f"{why}: the helper sentence is the menu's tooltip, not a visible row", menu is not None and _i18n.t("boards.tip") == menu.group(1) and _i18n.t("boards.tip") not in visible(r.text), menu.group(1) if menu else None)
    # the menu lists every board of the person, this board's row marked as the current one (the header is drawn once for everyone, the menu is filled per request)
    for path in ("/index.html", "/items/a1"):
        r = req("GET", path, ADA)
        menu = re.search(r'<div class="bmenu" role="menu"[^>]*>(.*?)</div></details>', r.text, flags=re.S)
        mrows = re.findall(r'<a class="(bmi(?: cur)?)" role="menuitem"[^>]*href="([^"]*)"><span class="bmn">(.*?)</span>', menu.group(1) if menu else "")
        check(f"{path}: the menu lists main (current, with its title) and side, in the file's order", [(c, h) for c, h, _n in mrows] == [("bmi cur", "/?board=main"), ("bmi", "/?board=side")], mrows)      # each board at the scoped page's canonical address, never `/<name>/`; this board, with no prefix, is still its /index.html
    # one control: the page that draws the chips (the landing page, at any scope) has the chips as its only board selector; its title is `stackshot: <display name>`, plain text in one link to `/`: no menu, no button,
    # no accent colour, never an address; the way out is the Log out icon in the icon group and its confirm dialog
    TITLE_RE = re.compile(r'<p class="site acct-n"><a href="/"><img class="logo"[^>]*>stackshot: <span class="acct-e">([^<]*)</span></a></p>')
    ADDR = re.compile(r"[\w.+-]+@[\w.-]+")
    KO = {"boards.signout": "\ub85c\uadf8\uc544\uc6c3", "boards.logout.ask": "\ub85c\uadf8\uc544\uc6c3\ud560\uae4c\uc694?", "boards.logout.cancel": "\ucde8\uc18c", "boards.account": "\uacc4\uc815"}

    def header_of(text):
        return re.search(r"<header class=\"top\">.*?</header>", text, flags=re.S).group(0)

    def tab_of(text):
        return re.search(r"<title>(.*?)</title>", text).group(1)

    def logout_checks(label, text, words):
        head = header_of(text)
        btn = re.search(r'<button type="button" class="b ico lbtn" id="logout-open" aria-label="([^"]*)" title="([^"]*)" aria-haspopup="dialog"><svg[^>]*>.*?</svg></button>', head, flags=re.S)
        icons = re.findall(r'<button type="button" class="b ico[^"]*" id="([^"]*)"', head)
        dlg = re.search(r'<dialog id="logout-dialog" class="lgd" aria-labelledby="logout-q">(.*?)</dialog>', head, flags=re.S)
        d = dlg.group(1) if dlg else ""
        forms = [f for f in re.findall(r'<form[^>]*>.*?</form>', head, flags=re.S) if "/ui/logout" in f]
        js = re.search(r"__lgd.*?</script>", text, flags=re.S)
        check(f"{label}: the Log out icon is in the icon group after the theme and panel buttons, the same `b ico` button, its label the tooltip and the aria-label, with an svg",
              btn is not None and btn.group(1) == words["boards.signout"] == btn.group(2) and icons == ["theme", "panel-open", "logout-open"], (icons, btn.groups() if btn else None))
        check(f"{label}: the dialog asks the question and has Cancel (a plain button) and the confirm button; one form binds the sign-out, a GET of /ui/logout, and holds the confirm button alone",
              dlg is not None and f'<p id="logout-q" class="lgd-q">{words["boards.logout.ask"]}</p>' in d and f'<button type="button" class="b" id="logout-cancel">{words["boards.logout.cancel"]}</button>' in d
              and forms == [f'<form class="lgd-f" method="get" action="/ui/logout"><button type="submit" class="b main" id="logout-confirm">{words["boards.signout"]}</button></form>']
              and head.count("/ui/logout") == 1 and d.count("<button") == 2, (forms, d[:300]))
        check(f"{label}: the script opens the dialog from the icon, closes it on Cancel and on a click on the backdrop, and never submits or navigates itself (Escape is the dialog's own)",
              js is not None and "showModal" in js.group(0) and "#logout-cancel" in js.group(0) and "t===d" in js.group(0) and "location" not in js.group(0) and "submit" not in js.group(0), js.group(0)[:200] if js else None)

    EN_WORDS = {k: _i18n.t(k) for k in KO}
    for who, name, path in ((ADA, "ada", "/"), (ADA, "ada", "/?board=main,side"), (ADA, "ada", "/?board=side,main"), (DEE, "dee", "/")):
        r = req("GET", path, who)
        head = header_of(r.text)
        m = TITLE_RE.search(head)
        logout_checks(f"{path} ({name})", r.text, EN_WORDS)
        check(f"{path} ({name}): the title is `stackshot: <the name>` as plain text in a link to /: no details, summary, menu or button wraps it, no accent class, no board row, no check mark",
              m is not None and m.group(1) == name and "<summary" not in head and "<details" not in head and 'role="menu"' not in head and 'class="bsw' not in head and "&#10003;" not in head
              and 'class="bmi cur"' not in r.text and 'class="bmenu"' not in head, (m.groups() if m else None, head[:500]))
        check(f"{path} ({name}): the tab title is the same, no board name or tag is drawn, no address is in the header or the tab title, and the slot is gone",
              tab_of(r.text) == "stackshot: " + name and 'class="btag"' not in r.text and "\x00" not in r.text and not ADDR.findall(head) and not ADDR.findall(tab_of(r.text)), (tab_of(r.text), head[:300]))
        check(f"{path} ({name}): the board-list tooltip is gone", _i18n.t("boards.tip") not in r.text and _i18n.t("boards.switch") not in r.text, path)
        check(f"{path} ({name}): the chips are the page's one board selector", 'class="bchips"' in r.text and r.text.count("<nav class=\"bchips\"") == 1, path)
    # the name is the entry's `display_name`, else the member's key when that is a name, else the page's neutral word: never an address, whichever address signed in
    write_members({**BASE_MEMBERS, "bea": {"boards": ["main", "side"], "emails": ["bea.first@example.invalid", BEA], "display_name": "  Bea <B>  Q "},
                   "cyd": {"boards": ["main"], "emails": [CYD], "display_name": CYD}, ZED: {"boards": ["main"]}})
    r = req("GET", "/", BEA)
    head = header_of(r.text)
    check("a member with a display_name (white space collapsed, escaped) is shown by it in the title and the tab, whichever of their two addresses signed in, and no address is in either",
          r.status_code == 200 and TITLE_RE.search(head) is not None and TITLE_RE.search(head).group(1) == "Bea &lt;B&gt; Q" and tab_of(r.text) == "stackshot: Bea &lt;B&gt; Q"
          and not ADDR.findall(head) and not ADDR.findall(tab_of(r.text)), (r.status_code, tab_of(r.text), head[:300]))
    for who, why in ((CYD, "a display_name that is an address is not read, and the key `cyd` is the name then"), (ZED, "a key that is an address is no name, so the neutral word")):
        r = req("GET", "/", who)
        head = header_of(r.text)
        want = "cyd" if who == CYD else _i18n.t("boards.account")
        check(f"{why}: the title and the tab show it, never the address", r.status_code == 200 and TITLE_RE.search(head) is not None and TITLE_RE.search(head).group(1) == want
              and tab_of(r.text) == "stackshot: " + want and not ADDR.findall(head) and not ADDR.findall(tab_of(r.text)), (tab_of(r.text), head[:300]))
    # the same in Korean: the words come from the locale file, the name is the same, and no address is anywhere in the title or the tab
    (T / "locales").mkdir(exist_ok=True); (T / "locales" / "ko.json").write_text(json.dumps(KO), encoding="utf-8")
    _cfg.CFG.setdefault("ui", {})["locale_dir"] = str(T / "locales"); _i18n._WARNED.clear(); _i18n._LOADED.clear()
    try:
        for who, want in ((BEA, "Bea &lt;B&gt; Q"), (ZED, KO["boards.account"]), (ADA, "ada")):
            r = req("GET", "/", who)
            head = header_of(r.text)
            logout_checks(f"Korean, {want}", r.text, KO)
            check(f"Korean, {want}: the title and the tab carry the name (or the Korean neutral word), no address", r.status_code == 200 and TITLE_RE.search(head) is not None and TITLE_RE.search(head).group(1) == want
                  and tab_of(r.text) == "stackshot: " + want and not ADDR.findall(head) and not ADDR.findall(tab_of(r.text)), (tab_of(r.text), head[:300]))
    finally:
        _cfg.CFG["ui"].pop("locale_dir", None); _i18n._WARNED.clear(); _i18n._LOADED.clear()
    write_members(BASE_MEMBERS)
    # the title is a link to `/` on the home, a board's view and an item's page, drawn in the title's own colour (the theme's text variable): no rule gives the account title the link or accent colour
    for path in ("/", "/?board=main", "/?board=main,side", "/index.html", "/items/a1"):
        r = req("GET", path, ADA)
        head = header_of(r.text)
        check(f"{path}: the title is a link to / (the all-boards home), a plain anchor", re.search(r'<(?:p|h1) class="site[^"]*"><a href="/">', head) is not None and (path.startswith("/index") or path.startswith("/items") or "<summary" not in head), head[:300])
    page_css = req("GET", "/", ADA).text
    acct_rules = re.findall(r"[^{}]*\.acct-n[^{}]*\{[^}]*\}", page_css)
    check("the account title's rules colour the title and its link with the text variable and use no accent colour, link colour or white", acct_rules != [] and all("var(--acc)" not in x and "#fff" not in x.lower() and "white" not in x for x in acct_rules)
          and any("header.top .acct-n,header.top .acct-n a{color:var(--fg)}" in x for x in acct_rules), acct_rules)
    import html as _h
    for path in ("/index.html", "/items/a1"):
        r = req("GET", path, ADA)
        cur = re.search(r'<a class="bmi cur"[^>]*aria-label="([^"]*)"[^>]*><span class="bmn">(.*?)</span>', r.text)
        check(f"{path}: the current row reads the board's name (its title), never the page title ({_h.unescape(cur.group(2)) if cur else None!r})",
              cur is not None and _h.unescape(cur.group(2)) == TITLE and _h.unescape(cur.group(1)) == TITLE + ", current board", cur.groups() if cur else r.text[:300])
    others = re.findall(r'<a class="bmi" role="menuitem"[^>]*><span class="bmn">(.*?)</span>', req("GET", "/index.html", ADA).text)
    check("the other rows read their board's name, no page title in any row", others == ["side"], others)
    r = req("GET", "/index.html", IAN)
    check("a board with an address and no title is a menu row and a list row under its address, never its id",
          rows(req("GET", "/", IAN).text)[1:] == [("/?board=north-aux", "north-aux")] and 'href="/?board=north-aux"><span class="bmn">north-aux</span>' in r.text and ">aux<" not in r.text, rows(req("GET", "/", IAN).text))
    # the menu's rules, as the page carries them (the real-browser measure is tests/board_menu_check.py)
    r = req("GET", "/index.html", ADA)
    rules = {}
    for sel, decl in re.findall(r"(header\.top \.bmenu[^{}@]*)\{([^{}]*)\}", r.text): rules.setdefault(sel.strip(), decl)       # the first rule of a selector (the phone's override is checked by its own text)
    menu_css = "\n".join(f"{k}{{{v}}}" for k, v in rules.items())
    row = next((v for k, v in rules.items() if k == "header.top .bmenu a"), "")
    box = next((v for k, v in rules.items() if k == "header.top .bmenu"), "")
    hov = next((v for k, v in rules.items() if "a:hover" in k and "a:focus-visible" in k), "")
    check("menu: a row never wraps (nowrap) and a long name is cut with an ellipsis", "white-space:nowrap" in row and "text-overflow:ellipsis" in rules.get("header.top .bmenu .bmn", "") and "overflow:hidden" in rules.get("header.top .bmenu .bmn", ""), row)
    check("menu: no state of a row is underlined (the menu's rules name no underline at all; hover, focus and active set none)", "underline" not in menu_css and "text-decoration:none" in row and "text-decoration:none" in hov and "a:active" in "".join(rules), menu_css)
    check("menu: hover and focus are a background color, not a line", "background:var(--line)" in hov, hov)
    check("menu: every row is the board's own weight and size, the current one included (no bold rule)", "font-weight:400" in row and "font-size:15px" in row and "font-weight:600" not in menu_css and "bold" not in menu_css and ".cur" not in menu_css, menu_css)
    check("menu: a row is at least 44 px tall", "min-height:44px" in row, row)
    check("menu: it shrinks to its longest name and never passes a 390 px screen (max-width min(320px, 100vw - 32px)); on a phone it is anchored to the header's left edge, not the arrow box",
          "width:max-content" in box and "max-width:min(320px,calc(100vw - 32px))" in box and "min-width:230px" not in box
          and re.search(r"@media\(max-width:600px\)\{header\.top \.hbar\{position:relative\}header\.top \.theme,header\.top \.pbtn\{z-index:1\}header\.top \.bsw\{position:static\}header\.top \.bmenu\{left:0;", r.text) is not None, box)
    check("menu: its text and ground are set in both themes (the theme variables, not color-scheme alone)", "background:var(--bg)" in box and "color:var(--fg)" in box and "color:var(--fg)" in row, (box, row))
    page = _join.page("https://board.example.invalid/mcp")
    check("the /join page has no switcher and names no board", 'class="bsw"' not in page and "My boards" not in page)
    r = req("GET", "/join")
    check("/join, as the server answers it, has no switcher either", 'class="bsw"' not in r.text and "My boards" not in r.text, r.status_code)

    # ================================================================ a board with no such page
    saved = dict(_cfg.CFG["behind_frontdoor"])
    del _cfg.CFG["behind_frontdoor"]["members_file"]
    r = req("GET", "/boards", ADA)
    check("a board that reads no front door's members file: no alias (404) and no link", r.status_code == 404 and _mb.switcher("x") == "" and not _mb.enabled(), (r.status_code, _mb.switcher("x")))
    r = req("GET", "/", ADA)
    check("... and its `/` is the home page, as before", r.status_code == 200 and 'class="hcard' in r.text and "<li>" not in r.text and r.headers["cache-control"] == "no-store", r.status_code)
    check("... and sign-in with no page asked for returns to `/`", _signin._landing() == "/")
    rc = req("GET", "/closed?board=main", ADA)
    check("... and its Closed card and Closed page keep the old address: the card is /closed, and /closed?board=main is the board's own page, no redirect", 'href="/closed"' in r.text and rc.status_code == 200 and "location" not in rc.headers and "closed?board=" not in r.text, (rc.status_code, dict(rc.headers)))
    _cfg.CFG["behind_frontdoor"].update(saved)
    _cfg.CFG["auth"]["ui_open"] = True
    r, h = req("GET", "/boards", ADA), req("GET", "/")
    check("the sign-in left to the edge: no alias (404 at /boards) and no link, since the server does not know the caller", r.status_code == 404 and _mb.switcher("x") == "", (r.status_code, _mb.switcher("x")))
    check("... and `/` is the old home, for a person the server does not know", h.status_code == 200 and 'class="hcard' in h.text and "<li>" not in h.text and h.headers["cache-control"] == "no-store", h.status_code)
    _cfg.CFG["auth"]["ui_open"] = False
    check("the settings back, the list and the link are back", rows(req("GET", "/", ADA).text) == [("/?board=main", TITLE), ("/?board=side", "side")] and mylinks(_mb.switcher("x")) == 1, _mb.switcher("x"))

    # ================================================================ logged out, and the landing
    r = req("GET", "/")
    check("a browser with no sign-in is sent to the sign-in, to come back to /", r.status_code == 302 and r.headers["location"] == "/ui/login?next=/" and r.headers["cache-control"] == "no-store", (r.status_code, dict(r.headers)))
    r = req("GET", "/boards")
    check("/boards is the alias: it sends a browser to /, signed out or in", r.status_code == 302 and r.headers["location"] == "/" and r.headers["cache-control"] == "no-store" and req("GET", "/boards", ADA).headers["location"] == "/", (r.status_code, dict(r.headers)))
    r = req("GET", "/", headers={"Sec-Fetch-Mode": "cors"})
    check("a script with no sign-in gets the plain 401", r.status_code == 401 and "main" not in visible(r.text), r.status_code)
    c.cookies.clear(); c.cookies.set(_signin._UI_COOKIE, COOKIE[ADA][:-3] + "xyz")
    r = c.get("/", follow_redirects=False)
    check("a forged cookie is nobody", r.status_code == 302 and r.headers["location"].startswith("/ui/login"), r.status_code)
    c.cookies.clear(); c.cookies.set(_signin._UI_COOKIE, _signin._ui_sign(json.dumps({"email": ADA, "exp": time.time() - 5})))
    r = c.get("/", follow_redirects=False)
    check("an expired cookie is nobody", r.status_code == 302 and r.headers["location"].startswith("/ui/login"), r.status_code)
    check("sign-in with no page asked for lands on /", _signin._landing() == "/")
    flow = {}
    for q in ("", "?next=%2Fitems%2Fa1", "?next=", "?next=%2F%2Fevil.example.invalid"):
        r = req("GET", "/ui/login" + q)
        got = r.headers.get("set-cookie", "")
        m = re.search(r"stackshot_ui_flow=([^;]+)", got)
        try:
            flow[q] = json.loads(_signin._ui_unsign(m.group(1).strip('"')) or "{}").get("next") if m else None
        except Exception:
            flow[q] = None
    check("the sign-in's flow remembers / when no page was asked for, the page when one was, / for an empty or unsafe one",
          flow == {"": "/", "?next=%2Fitems%2Fa1": "/items/a1", "?next=": "/", "?next=%2F%2Fevil.example.invalid": "/"}, flow)

    # ================================================================ a member of B never gets a text that names A
    import html as _html
    A_ADDRESS = "main"
    bodies = {who: re.sub(r"(?is)<(style|script)\b.*?</\1>", " ", req("GET", "/", who).text) for who in (ADA, FAY, GUS, HAL)}
    check("the member of A sees A's name and address (so the diff below is not vacuous)", _html.escape(TITLE) in bodies[ADA] and 'href="/?board=main"' in bodies[ADA])
    for who, why in ((FAY, "a member of B and C"), (HAL, "another member of a brain only"), (GUS, "a member of a brain only")):
        check(f"{why}: A's address is no word of the text, no link and no form of the `/` body", not re.search(rf"\b{A_ADDRESS}\b", visible(bodies[who])) and not re.search(rf'(?i)(href|action|src)="[^"]*{A_ADDRESS}', bodies[who]), visible(bodies[who])[:300])
    write_members({**BASE_MEMBERS, "bea": {"boards": ["extra"], "emails": [BEA]}})
    r = req("GET", "/", BEA)
    check("the list of a member of B says nothing of A: its one row is B's, and no word or header of it is A's", rows(r.text) == [("/?board=extra", "extra")] and not re.search(rf"\b{A_ADDRESS}\b", visible(r.text)) and not any(A_ADDRESS in str(v).lower() for v in r.headers.values()), dict(r.headers))
    write_members(BASE_MEMBERS)
    check("a signed-in person on no board gets the same words whoever they are: not told which boards exist", visible(bodies[HAL]) == visible(bodies[GUS]) and "<li>" not in bodies[HAL] and "extra" not in visible(bodies[HAL]), visible(bodies[HAL])[:200])

    # ================================================================ `/<name>/` is a 302 to `/?board=<name>`, `/` the list (the mark BoardAddress puts on the request)
    from stackshot.web import app as _webapp
    _ui.PREFIX = "/main"
    try:
        with TestClient(_webapp.BoardAddress(app, "/main"), base_url=BOARD, raise_server_exceptions=False) as pc:
            def preq(path, who):
                pc.cookies.clear(); pc.cookies.set(_signin._UI_COOKIE, COOKIE[who])
                return pc.get(path, follow_redirects=False)
            r = preq("/main/", ADA)
            check("with the board's own address, /main/ is a redirect to /?board=main, never a page of its own", r.status_code == 302 and r.headers["location"] == "/?board=main", (r.status_code, dict(r.headers)))
            r = preq("/main", ADA)
            check("... and so is the bare /main", r.status_code == 302 and r.headers["location"] == "/?board=main", (r.status_code, dict(r.headers)))
            r = preq("/?board=main", ADA)
            check("... and /?board=main is the landing page scoped to the board, in place at /: its header title (the account's) and no tag, this board's states alone, rows flat", r.status_code == 200 and 'class="btag"' not in r.text and '>stackshot: <span class="acct-e">' in r.text and re.findall(r'<section id="(your-move|agents-at-work|queued-release|waiting-list)"', r.text)[:4] == ["your-move", "agents-at-work", "queued-release", "waiting-list"] and "sfold hscope" not in r.text.split('<div id="boards">')[-1] and 'class="bsec' not in r.text, r.status_code)
            r = preq("/", ADA)
            check("... and / is still the list, with this board's row at /?board=main", r.status_code == 200 and rows(r.text) == [("/?board=main", TITLE), ("/?board=side", "side")], rows(r.text))
            r = preq("/", DEE)
            check("... a member of this board only gets the list with the one row, /?board=main", r.status_code == 200 and rows(r.text) == [("/?board=main", TITLE)], (r.status_code, dict(r.headers)))
            r = preq("/", BEA)
            check("... a member of side gets the list with the one row, /?board=side", r.status_code == 200 and rows(r.text) == [("/?board=side", "side")], (r.status_code, dict(r.headers)))
            r = preq("/main/", BEA)
            check("... a member of side gets the one 404 at /main/", r.status_code == 404 and r.text == "not found", r.status_code)

            # the landing page keeps itself current, as the board's old home did (web/landing_live.py)
            def fp(t):
                m = re.search(r'<meta name="stackshot-landing" content="(\w+)">', t)
                return m.group(1) if m else None
            def live(t):
                return fp(t) is not None and t.count('id="conn"') == 1 and "@BUSY@" not in t and "@SWAPPED@" not in t and "fetch(location.pathname+location.search" in t and "function busy(" in t
            r1, r2 = preq("/?board=main", ADA), preq("/?board=main", ADA)
            check("the page at /?board=main carries the fingerprint, the connection notice and the polling script, with the home's busy guard in it", live(r1.text), r1.text[-400:])
            check("... a notice of three messages with the home's texts: can't reach, newer board with Reload, signed out", all(k in r1.text for k in ('class="c-down"', 'class="c-new"', 'id="conn-reload"', 'class="c-out"', 'id="conn-signin"')))
            check("... it polls every 60 s, again on focus, visibility, online and a restored page, and a 401 ends it as the home's does", all(k in r1.text for k in ("setTimeout(poll,60000)", "addEventListener('focus',poll)", "addEventListener('online',poll)", "visibilitychange", "e.persisted", "r.status===401")))
            check("... the same boards in the same state draw the same fingerprint", fp(r1.text) == fp(r2.text), (fp(r1.text), fp(r2.text)))
            write_members({**BASE_MEMBERS, "ada": {"boards": ["main", "side", "brain", "items", "extra"], "emails": [ADA]}})
            r3 = preq("/?board=main", ADA)
            write_members(BASE_MEMBERS)
            check("... a changed page (a board added to the person, so its chip) has another fingerprint, which the script swaps in", fp(r3.text) not in (None, fp(r1.text)), (fp(r1.text), fp(r3.text)))
            check("... the fingerprint tells nothing of the page: 16 hex digits", re.fullmatch(r"[0-9a-f]{16}", fp(r1.text) or "") is not None, fp(r1.text))
            r4 = preq("/?board=main", BEA)
            check("... a board that is not the person's has no page and no script: the one 404", r4.status_code == 404 and r4.text == "not found" and fp(r4.text) is None)
            r5 = req("GET", "/", ADA)
            check("... `/` and `?board=a,b` carry it as well", live(r5.text) and live(req("GET", "/?board=main,side", ADA).text))
            # a focus within 2 s of the last poll's start must leave the next 60 s poll armed (the throttle returns before the timer is cleared); run in node against a stub
            import shutil
            if not shutil.which("node"):
                print("SKIP the landing script keeps its timer armed through a throttled focus (node is not installed)", flush=True)
            else:
                js = re.search(r"<script>(\(function\(\)\{var B=document\.getElementById\('conn'\).*?)</script>", r1.text, re.S)
                harness = r"""
var now=100000,seq=0,armed={},ls={},dls={};
global.setTimeout=function(f,ms){var id=++seq;armed[id]=f;return id};
global.clearTimeout=function(id){delete armed[id]};
Date.now=function(){return now};
var conn={className:'',hidden:true,querySelector:function(){return null}};
var meta={content:'abc'};
global.document={hidden:false,activeElement:null,getElementById:function(i){return i==='conn'?conn:{addEventListener:function(){}}},
  querySelector:function(q){return /stackshot-landing/.test(q)?meta:null},querySelectorAll:function(){return []},dispatchEvent:function(){},
  addEventListener:function(n,f){dls[n]=f}};
global.window={addEventListener:function(n,f){ls[n]=f},getSelection:function(){return null},scrollY:0};
global.location={pathname:'/main/',search:'',reload:function(){}};
global.sessionStorage={getItem:function(){return null},setItem:function(){},removeItem:function(){}};
global.Event=function(n){this.type=n};
global.fetch=function(){return Promise.reject(new Error('down'))};
eval(process.env.LANDING_JS);
var n=function(){return Object.keys(armed).length};
function settle(){return new Promise(function(r){setImmediate(r)})}
(async function(){
  if(n()!==1)throw new Error('start: '+n()+' timers');
  ls.focus();await settle();
  if(n()!==1)throw new Error('after poll A: '+n()+' timers');
  now+=500;ls.focus();await settle();
  if(n()!==1)throw new Error('after a throttled focus: '+n()+' timers');
  now+=3000;ls.focus();await settle();
  if(n()!==1)throw new Error('after a later focus: '+n()+' timers');
  console.log('ok');
})().catch(function(e){console.log('ERR '+e.message);process.exit(1)});
"""
                tdir = _scratch.mkdtemp(prefix="landing-live-")
                try:
                    hp = os.path.join(tdir, "h.js")
                    pathlib.Path(hp).write_text(harness)
                    pr = subprocess.run(["node", hp], capture_output=True, text=True, timeout=60, env={**os.environ, "LANDING_JS": js.group(1) if js else ""})
                    check("... a focus 500 ms after a poll leaves exactly one 60 s poll armed (the 2 s throttle returns before the timer is cleared)", js is not None and pr.returncode == 0 and pr.stdout.strip() == "ok", (pr.stdout + pr.stderr)[-500:])
                finally:
                    shutil.rmtree(tdir, ignore_errors=True)
            r6 = req("GET", "/", HAL)
            check("... a person on no board has a page with none of it (nothing to keep current)", r6.status_code == 200 and fp(r6.text) is None and 'id="conn"' not in r6.text, r6.status_code)
    finally:
        _ui.PREFIX = ""

    # ================================================================ a board whose id is not its address: the current row links the address
    write_members({"ada": {"boards": ["dev", "side"], "emails": [ADA]}})
    _own0, _ui.PREFIX = _door_members.own_address, "/dev"
    _door_members.own_address = lambda cfg=None: "dev"      # the id of this board is "main"; it is served under the address "dev"
    try:
        cur = re.search(r'<a class="bmi cur"[^>]*href="([^"]*)"', _mb.switcher("x"))
        chip = _mb._scope_href("dev")
        check("a board whose id is not its address: the current row links /?board=dev, the chip's link, never its id /?board=main", bool(cur) and cur.group(1) == "/?board=dev" == chip, (cur and cur.group(1), chip))
        got = re.findall(r'<a class="bmi(?: cur)?" role="menuitem"(?: aria-current="true")?[^>]*?href="(/[^"]*)"><span class="bmn">([^<]*)', _mb.with_boards(_mb.switcher("x"), ADA))
        got = [g for g in got if g[0] != _mb.LOGOUT]
        check("... and with_boards keeps that row first and adds the other board, each chip link one address", got == [("/?board=dev", "dev"), ("/?board=side", "side")], got)
    finally:
        _door_members.own_address, _ui.PREFIX = _own0, ""
        write_members(BASE_MEMBERS)

    # ================================================================ no write
    before = tree()
    status0 = subprocess.run(["git", "-C", f"{tmp}/store", "status", "--porcelain"], capture_output=True, text=True).stdout
    for who in (ADA, BEA, CYD, DEE, ZED, FAY, GUS, HAL, None):
        r = req("GET", "/", who)
        sc = r.headers.get("set-cookie", "")
        check(f"a GET of / sets nothing but the renewal of the sign-in the server gives every visit ({who})", not sc or (sc.startswith("stackshot_ui=") and "," not in sc.split(";", 1)[0]), sc)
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
check("a backend with no title raises no note about one", not [n for n in notes if "title" in n], notes)
for given in ("  Team   room  ", "", "x" * 81, 5, ["a"]):
    s, notes = parse(title=given)
    check(f"title {given!r:.20} is ignored with a note: a board is shown under its name only", s.backends and not hasattr(s.backends[0], "title") and any("title" in n and "ignored" in n for n in notes), notes)
check("boards_of is None on a board that reads no front door's file", _door_members.boards_of(ADA, {}) is None)
check("boards_of finds an address without regard to case", [n for n, _t in _door_members.boards_of("ADA@Example.Invalid") or ()] == ["main", "side"], _door_members.boards_of("ADA@Example.Invalid"))

# ================================================================ a board with no [[frontdoor.backends]]: one definition of a board
# A board's own server (made by board-create) has no backend list, so the members file's brain names are told apart by `[behind_frontdoor] brains`, the front door's brain backends.
PB = T / "per-board-members.json"
PB.write_text(json.dumps({"ada": {"boards": ["main", "dev", "dev-brain"], "emails": [ADA]}}), encoding="utf-8")
per_board = lambda **kw: {"behind_frontdoor": {"members_file": str(PB), "board_name": "dev", **kw}}
check("a board with no backend list and no `brains` cannot tell a brain name from a board", [n for n, _t in _door_members.boards_of(ADA, per_board()) or ()] == ["main", "dev", "dev-brain"])
got = [n for n, _t in _door_members.boards_of(ADA, per_board(brains=["dev-brain"])) or ()]
check("a board with no backend list lists no brain named in its `brains`, in the menu", got == ["main", "dev"], got)
got = [i for i, _n in _door_members.board_ids_of(ADA, per_board(brains=["dev-brain"])) or ()]
check("the all-boards view reads the same ids", got == ["main", "dev"], got)
check("a malformed `brains` is read as none, not as a crash", [n for n, _t in _door_members.boards_of(ADA, per_board(brains="dev-brain")) or ()] == ["main", "dev", "dev-brain"])
check("the front door's own brain stays out of its list as before", "brain" not in [n for n, _t in _door_members.boards_of(ADA) or ()])

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
