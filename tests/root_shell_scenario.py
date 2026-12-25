"""The `/` shell of the board: the list of boards, its links and the canvas inside it.

Each part below was a suite of its own; tests/_parts.py runs each in a child process of its own (a fresh interpreter, scratch folder and config), so no part sees another's state.

    tests/run-suite root_shell  -> exit 0 / 1"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _parts


def part_my_boards():
    """Scenario test for the list of boards at `/`  (stackshot/web/routes/my_boards.py, core/behind_door_members.py boards_of, core/frontdoor_config.py,
web/auth/signin.py _ui_signed_address and _landing, web/ui/render_panel.py page_header) — made-up members and boards, a temp folder, the routes through Starlette's test client, no network.

Covers:
  * signed in at `/`: a member of several boards sees exactly the boards the members file lists for the signing-in address: each a link labelled with the board's one name, in the file's order, a
    brain and a name that cannot be an address left out; a member of exactly one board gets the list too, with that one row (its link is `/?board=<name>`; `/` itself is not redirected);
  * a member taken off a board, or off all of them, in the file while a session is open sees that from the next request, with no restart;
  * a signed-in address on no board of the list (a brain only) gets the one sentence and the response holds no board name; an address the file does not list on any board (struck out, or taken off the last board) is signed out: the sign-in redirect, or the 401 for a script;
  * a member of B never gets a text that names A: the `/` body of a member of B is diffed against A's name and address;
  * `/<name>/` (the mark of this board's own address) is a 302 to `/?board=<name>`, `/` the list; `/boards` redirects to `/`;
  * a `title` key is ignored with a note: a board has no second label;
  * the board dropdown is gone (no \u25be menu, no board rows, no Sign out row) from the home, an item page and a project page and /join; the Log out button and its dialog are the way out; a board without the members file, or with the sign-in left to the edge (`[auth] ui_open`), has no
    list and no link, and its `/` is the home as before;
  * logged out: a browser is sent to the sign-in with `/` as the page to come back to, a script gets the 401, a forged cookie is nobody; sign-in with no page asked for returns to `/`, and a page that was asked for is kept;
  * the answers make no write: the store, the members file and the cookies are as they were, and a POST is no route of them.

    tests/run-suite root_shell        → exit 0 / 1"""
    import json, logging, os, pathlib, re, subprocess, sys, time

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _page_files, _scratch, _instance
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


    BASE_MEMBERS = {"ada": {"boards": ["main", "barn", "brain", "items"], "emails": [ADA]}, "bea": {"boards": ["barn"], "emails": [BEA]},
                    "cyd": {"boards": [], "emails": [CYD]}, "dee": {"boards": ["main"], "emails": [DEE]},
                    "fay": {"boards": ["barn", "extra"], "emails": [FAY]}, "gus": {"boards": ["brain"], "emails": [GUS]}, "hal": {"boards": ["brain"], "emails": [HAL]},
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
name = "barn"
url = "http://127.0.0.1:8011/mcp"
token_file = "{tmp}/secrets/barn-token"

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


    from stackshot.web import server, all_boards as _ab
    from stackshot.core import behind_door_members as _door_members, config as _cfg, frontdoor_config as _fc
    from stackshot.service import store as _svcstore, writes as _writes
    from stackshot.web import publish as _web_publish, i18n as _i18n
    from stackshot.web.auth import signin as _signin
    from stackshot.web.routes import join as _join, my_boards as _mb
    from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route

    _web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
    _ab.TIMEOUT_SECONDS = 60.0      # these checks are about what the pages draw: a slow machine must not turn a board's rows into "slow" (tests/all_boards_scenario.py covers that)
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
        """How many board dropdowns the page has (none: the \u25be menu is gone, the chips are the one board selector)."""
        return len(re.findall(r'<details class="bsw"', page))


    with _page_files.whole(TestClient(app, base_url=BOARD, raise_server_exceptions=False)) as c:
        def req(method, path, who=None, **kw):
            c.cookies.clear()
            if who: c.cookies.set(_signin._UI_COOKIE, COOKIE[who])
            return c.request(method, path, follow_redirects=False, **kw)

        def reqo(method, path, who=None, **kw):
            """`req` as the board's own address asks (`/<name>/index.html` and the like, which the shell moves to `/?board=<name>`): the page the board's renderer draws, where a bare address (no board named) is a redirect to `/` (tests/no_board_picked_scenario.py)."""
            from stackshot.web.routes import my_boards_links as _mbl_
            was = (_mb.needs_board, _mbl_.needs_board)
            _mb.needs_board = _mbl_.needs_board = lambda request: None
            try:
                return req(method, path, who, **kw)
            finally:
                _mb.needs_board, _mbl_.needs_board = was

        # ================================================================ who sees which boards
        r = req("GET", "/", ADA)
        check("a member's page is 200 html, never cached", r.status_code == 200 and r.headers["content-type"].startswith("text/html") and r.headers["cache-control"] == "no-store", (r.status_code, dict(r.headers)))
        check("the member of three listed names sees main and side only: a brain and a reserved word are no board of the list", rows(r.text) == [("/?board=main", TITLE), ("/?board=barn", "barn")], rows(r.text))
        check("a `title` key does not make a second label: no text of it is in the page", "desk" not in visible(r.text) and "shared brain" not in visible(r.text) and "extra room" not in visible(r.text), r.text[:300])
        check("the page is in the shared shell: the header with the account title and no Log out button (it is in the sala app's account popup), the theme head, the side panel and the font and color rules",
              all(m in r.text for m in ('<header class="top">', 'class="site acct-n"', '<main id="top">', "color-scheme", "--bg")) and 'id="logout-open"' not in r.text and "<style>body{margin:0 auto;max-width:42rem" not in r.text, r.text[:400])
        check("the shared shell's page rules (the board's own, the other pages' CSS) are the page's: it has no style of its own", "header.top{" in r.text)
        check("the page's header has the logo and the title `stackshot: <name>` in one link to /", re.search(r'<p class="site acct-n"><a href="/"><img class="logo"[^>]*>stackshot: <span class="acct-e">ada</span></a></p>', r.text) is not None, r.text[:300])
        home = reqo("GET", "/index.html", ADA).text
        check("the shell markers are the home page's", all(m in home for m in ('<header class="top">', 'id="layout"')))
        # the item brief's panel (ui/brief_assets.py) is on the page a member lands on, as the page's rows are: its markup, its width script, and its script that takes a row's title link
        from stackshot.web.ui import brief_assets as _ba
        for label, path in (("all boards", "/"), ("one board", "/?board=main")):
            pg = req("GET", path, ADA).text
            check(f"{label}: the brief panel's markup is in the page, once", pg.count('<aside id="brief"') == 1 and pg.count('id="brief-main"') == 1 and pg.count('id="brief-scrim"') == 1, pg.count('<aside id="brief"'))
            check(f"{label}: the panel's width script is in the head and its script (the title-link interceptor) ends the page, once", pg.count("window.ssBW=") == 1 and pg.count("window.ssBrief=") == 1
                  and pg.index("window.ssBW=") < pg.index("</head>") and pg.index("window.ssBrief=") > pg.index("</main>"))
            links = re.findall(r'<li class="irow hrow[^"]*"[^>]*>.*?<a class="ir-link" href="([^"]*)"([^>]*)>', pg, re.S)
            check(f"{label}: a row's title link is the one the panel takes: a class ir-link in an li.irow.hrow, its href this board's item address", links and all(re.fullmatch(r"/main/items/[a-z0-9]+", h) for h, _a in links), links)
        from starlette.requests import Request as _Rq
        bi = lambda qs: _mb.bare_item(_Rq({"type": "http", "method": "GET", "path": "/", "query_string": qs.encode(), "headers": []}))
        check("an item address with no board before the key is bare; one that names a board, an answer's notice and no item are not", (bi("item=a1"), bi("item=2467"), bi("item="), bi("item=/a1"), bi("item=main/a1"), bi("item=a1&sent=1"), bi("x=1")) == (True, True, True, True, False, False, False),
              (bi("item=a1"), bi("item=2467"), bi("item="), bi("item=/a1"), bi("item=main/a1"), bi("item=a1&sent=1"), bi("x=1")))
        check("the panel's script opens nothing for a bare `?item=<id>` where the page has a board name, and writes the board into the address it makes", "if(ownb()&&i<0)return ''" in _ba.JS and "ownb()+'/'+k" in _ba.JS)
        import pathlib as _pl
        _rj = (_pl.Path(_ba.__file__).parent / "render_js.py").read_text(encoding="utf-8")
        check("the brief's error-state link to an item's page names the board where the page has one (a bare `/items/<id>` is a 404 there)", "page(k.indexOf('/')<0&&ownb()?ownb()+'/'+k:k)" in _ba.JS)
        check("a sent notice's link to the item names the board (the item's, the page's own or the address's), and the notice reads an `item=<board>/<id>` address", "var lk=bd||ob;" in _rj and "ob=bp&&bp.getAttribute('data-own')" in _rj and "id.indexOf('/')" in _rj)
        check("the panel's script reads the key from a link of this board's own address only: a foreign board's `/<name>/items/<key>` stays a link", "h===page(m[1])" in _ba.JS)
        # a link is a path the route table serves: this server's own board is its home page, answered to the member
        for href, _t in rows(r.text):
            if href == "/?board=main":
                check("the link of this server's own board is served: a member gets the home filtered to it, not the not-found page", req("GET", href, ADA).status_code == 200)
        from stackshot.web import ui as _ui
        _ui.PREFIX = "/main"
        try:
            check("once [web] path_prefix names this board, its link is still /?board=main: one address for every board", [_mb._scope_href("main"), _mb._scope_href("barn")] == ["/?board=main", "/?board=barn"], (_mb._scope_href("main"), _mb._scope_href("barn")))
        finally:
            _ui.PREFIX = ""
        check("the link is not the /<name>/ address of this board while no path_prefix names it", req("GET", "/main/", ADA).status_code == 404)
        r = req("GET", "/", BEA)
        check("a member of one board (another one) gets the list with that one row: no redirect, no-store", r.status_code == 200 and "location" not in r.headers and rows(r.text) == [("/?board=barn", "barn")] and r.headers["cache-control"] == "no-store", (r.status_code, dict(r.headers)))
        check("the list of one board is a page, not a shortcut: no meta refresh", "http-equiv" not in r.text.lower())
        r = req("GET", "/", DEE)
        check("a member of the one board this server serves at the root address gets the list too, with this board's row and no redirect", r.status_code == 200 and rows(r.text) == [("/?board=main", TITLE)] and r.headers["cache-control"] == "no-store", (r.status_code, dict(r.headers)))
        r = req("GET", "/", GUS)
        check("a member of a brain only is on no board: the sentence", r.status_code == 200 and _i18n.t("boards.none") in r.text and "<li>" not in r.text and not re.search(r"\b(main|barn|brain|shared)\b", visible(r.text)), r.text[-300:])

        # ================================================================ signing out
        out_link = f'<a href="/ui/logout">{_i18n.t("boards.signout")}</a>'
        menu_form = '<form class="lgd-f" method="get" action="/ui/logout">'
        for label, who in (("a member of two boards", ADA), ("a member of one board", DEE)):
            r = req("GET", "/", who)
            check(f"the list page of {label} has no Sign out control of its own (the sala app's account popup holds it) and no bare link under the list", r.text.count(menu_form) == 0 and 'id="logout-dialog"' not in r.text and out_link not in r.text, r.text[-300:])
        r = req("GET", "/", GUS)
        check("the list page of a person on no board has no header menu, so it keeps the Sign out link, once, under the list", r.text.count(out_link) == 1 and r.text.find(out_link) > r.text.find("<main") and menu_form not in r.text, r.text[-300:])
        nm = _mb.page((("main", "x"),), member=False)
        check("the page of a person who is no member of this board has the header of every page, the Sign out link and no menu", nm.count(out_link) == 1 and 'class="bsw"' not in nm and '<header class="top">' in body_of(nm), body_of(nm)[:300])
        mem = _mb.page((("main", "x"),), member=True)
        check("the member's page with no chips (no list of reads) has no Log out dialog, no menu row and no bare link", mem.count(menu_form) == 0 and 'id="logout-dialog"' not in mem and 'class="bso"' not in mem and out_link not in mem)
        PAGE = {"Sec-Fetch-Mode": "navigate", "Sec-Fetch-Dest": "document", "Sec-Fetch-Site": "same-origin"}
        for label, h in (("an in-page link click", PAGE), ("a typed address", {**PAGE, "Sec-Fetch-Site": "none"})):
            r = req("GET", "/ui/logout", ADA, headers=h)
            gone = [x for x in r.headers.get_list("set-cookie") if x.startswith(_signin._UI_COOKIE + "=")]
            check(f"/ui/logout from {label}: 200 page, no-store, the session cookie deleted", r.status_code == 200 and r.headers["content-type"].startswith("text/html") and r.headers["cache-control"] == "no-store" and gone and "Max-Age=0" in gone[0], (r.status_code, gone))
        r = req("GET", "/ui/logout", ADA, headers=PAGE)
        check("the signed-out page is the shared shell with one link, Sign in again, to /ui/login, and names no board",
              r.text.count('<a href="/ui/login">') == 1 and _i18n.t("signout.again") in r.text and _i18n.t("signout.text") in r.text and "color-scheme" in r.text and "--bg" in r.text and 'name="viewport"' in r.text
              and "<li>" not in r.text and "barn" not in visible(r.text) and "<header" not in body_of(r.text), body_of(r.text)[:400])
        r = req("GET", "/ui/logout", ADA, headers={**PAGE, "Sec-Fetch-Site": "cross-site"})
        check("/ui/logout from another site is still refused, and keeps the session", r.status_code == 403 and not r.headers.get_list("set-cookie"), r.status_code)

        # ================================================================ every page has the one frame; what it holds of this board is for this board's members
        MARKERS = ('<header class="top">', 'class="site', 'class="hcards"', 'class="hcard', 'id="counts"', '<aside id="panel"', '<!--ps:', 'id="panel-colors"')
        mem = req("GET", "/", ADA).text
        site = re.search(r'<(?:p|h1) class="site"><a href="[^"]*">(?:<img[^>]*>)?(.*?)</a></(?:p|h1)>', reqo("GET", "/index.html", ADA).text)      # the board's own page names the instance; the landing page names its scope (`all`, which the chips say too)
        check("a member of this board sees every header and panel marker (so the next checks are not vacuous)", all(m in mem for m in MARKERS) and site is not None and site.group(1), [m for m in MARKERS if m not in mem])
        site_title = site.group(1) if site else "\0"
        counts = re.findall(r'<a class="hcard[^"]*"[^>]*><b>(\d+|' + chr(0x2013) + r')</b>', mem)      # the dash is all_boards_view.UNKNOWN: no board but this one answers here
        check("the member's header carries the count cards, and no sum that leaves a board out reads 0", len(counts) >= 4 and "0" not in counts, counts)
        for who, why in ((FAY, "a member of two other boards"), (GUS, "a member of a brain only")):
            r = req("GET", "/", who)
            frame = [m for m in ('<header class="top">', 'class="site', '<aside id="panel"', '<!--ps:', 'id="panel-colors"') if m not in r.text]
            filled = [k for k, v in re.findall(r"(?s)<!--ps:(\w+)-->(.*?)<!--/ps:\1-->", r.text) if v]
            check(f"{why}: 200, the header and the side panel of every page, with no section of this board's", r.status_code == 200 and not frame and not filled and "stackshotColors.api=''" in r.text, (frame, filled))
            check(f"{why}: no board title or search box in the page, and no switcher", site_title.lower() not in visible(r.text) and 'name="q"' not in r.text and 'class="bsw"' not in r.text, (site_title, 'name="q"' in r.text))
            check(f"{why}: the shared look is kept (head, theme, styles)", "color-scheme" in r.text and "--bg" in r.text and "header.top{" in r.text and '<main id="top">' in r.text)
        check("a person on no board is shown no count card", 'id="counts"' not in req("GET", "/", GUS).text)
        fay = req("GET", "/", FAY).text
        check("a member of other boards sees their own boards in the list", rows(fay) == [("/?board=barn", "barn"), ("/?board=extra", "extra")], rows(fay))
        check("a member of this board only (dee) sees the header and the panel", all(m in req("GET", "/", DEE).text for m in MARKERS))

        # ================================================================ an address the file does not list on any board is signed out
        nav = {"sec-fetch-mode": "navigate"}
        for who, why in ((ZED, "an address no entry has"), (CYD, "an entry that lists no board")):
            r = req("GET", "/", who, headers=nav)
            check(f"{why}: signed out, the sign-in redirect, never a 200 page, no board name", r.status_code == 302 and r.headers["location"].startswith("/ui/login") and not r.text and not re.search(r"\b(main|barn|brain|extra)\b", str(dict(r.headers))), (r.status_code, dict(r.headers)))
            r = req("GET", "/", who, headers={"sec-fetch-mode": "cors"})
            check(f"{why}: the same for a script's fetch, the plain 401 and no page", r.status_code == 401 and "<li>" not in r.text and _i18n.t("boards.none") not in r.text, (r.status_code, r.text[-200:]))

        # ================================================================ a person on no board
        for who, why in ((GUS, "a member of a brain only"),):
            r = req("GET", "/", who)
            low = r.text.lower()
            check(f"{why}: 200 with the one sentence", r.status_code == 200 and _i18n.t("boards.none") in r.text and "<li>" not in r.text and "<ul" not in r.text, r.text[-400:])
            check(f"{why}: the response holds no board name or title", not re.search(r"\b(main|barn|brain|items|desk|shared|extra)\b", visible(r.text)) and 'href="/main' not in low and "/barn" not in low, r.text[-300:])

        # ================================================================ a member removed while the session is open
        check("before the removal bea's list is side", rows(req("GET", "/", BEA).text) == [("/?board=barn", "barn")])
        write_members({**BASE_MEMBERS, "bea": {"boards": ["main"], "emails": [BEA]}})
        r = req("GET", "/", BEA)
        check("a board taken off a member is gone from the next request, the session unchanged: the list is the one left", r.status_code == 200 and "location" not in r.headers and rows(r.text) == [("/?board=main", TITLE)], (r.status_code, dict(r.headers)))
        write_members({**BASE_MEMBERS, "bea": {"boards": ["barn", "extra"], "emails": [BEA]}})
        check("a board added to a member is in the list at the next request", rows(req("GET", "/", BEA).text) == [("/?board=barn", "barn"), ("/?board=extra", "extra")])
        write_members({**BASE_MEMBERS, "bea": {"boards": ["extra"], "emails": [BEA]}})
        check("two boards taken down to one: the list of the one left at the next request", rows(req("GET", "/", BEA).text) == [("/?board=extra", "extra")])
        write_members({k: v for k, v in BASE_MEMBERS.items() if k != "bea"})
        r = req("GET", "/", BEA)
        r = req("GET", "/", BEA, headers={"sec-fetch-mode": "navigate"})
        check("a member struck out of the file is signed out at the next request: the sign-in redirect, not a 200 page, and no board name", r.status_code == 302 and r.headers["location"].startswith("/ui/login") and not r.text and not re.search(r"\b(main|barn)\b", str(dict(r.headers))), (r.status_code, dict(r.headers)))
        write_members({**BASE_MEMBERS, "ada": {"boards": [], "emails": [ADA]}})
        r = req("GET", "/", ADA, headers={"sec-fetch-mode": "navigate"})
        check("a member with every board taken off is signed out: the sign-in redirect, not a 200 page, and no board name", r.status_code == 302 and r.headers["location"].startswith("/ui/login") and not r.text and not re.search(r"\b(main|barn|brain)\b", str(dict(r.headers))), (r.status_code, dict(r.headers)))
        MEMBERS.write_text("{ not json", encoding="utf-8")
        r = req("GET", "/", ADA)
        check("a members file that cannot be read is nobody's boards (never everybody's): the sign-in is refused too, and no name is shown", "<li>" not in r.text and not re.search(r"\b(main|barn|brain)\b", visible(r.text)), r.text[-300:])
        write_members(BASE_MEMBERS)
        check("the file back, the list is back at the next request", rows(req("GET", "/", ADA).text) == [("/?board=main", TITLE), ("/?board=barn", "barn")])

        # ================================================================ the link on the board's pages
        alone = None
        for label, path in (("home", "/index.html"), ("an item page", "/main/items/a1"), ("a project page", "/projects/alpha")):
            r = reqo("GET", path, ADA)
            check(f"{label} answers a member and carries no board dropdown", r.status_code == 200 and mylinks(r.text) == 0 and 'class="bsw"' not in r.text and 'class="bmenu"' not in r.text, (r.status_code, r.text.count("bsw")))
            check(f"{label}: its header keeps the site title and holds no Log out button, with no explaining text beside it", 'id="logout-open"' not in r.text and 'class="myb"' not in r.text and "boards.menu" not in r.text
                  and re.search(r'<(?:p|h1) class="site(?: acct-n)?">' if label == "home" else r'<p class="site acct-n">', r.text) is not None)      # an item's and a project's page draw the shell's header, the account title with the chips (the board's own title is the home's alone)
        for who, why in ((ADA, "two boards"), (DEE, "one board")):
            for path in ("/index.html", "/main/items/a1"):
                r = reqo("GET", path, who)
                top = r.text.split("</header>")[0]
                got = {"status": r.status_code, "bsw": mylinks(r.text), "menu": 'role="menu"' in top, "menuitem": 'role="menuitem"' in top, "tri": "&#9662;" in top, "check": "&#10003;" in top, "tip": "Other boards appear here" in r.text, "dialogs": r.text.count(menu_form)}
                check(f"{why}, {path}: no board dropdown in the header (no menu, no board row, no check mark, no triangle, no helper sentence), and no Log out dialog",
                      got == {"status": 200, "bsw": 0, "menu": False, "menuitem": False, "tri": False, "check": False, "tip": False, "dialogs": 0}, got)
        # one control: the page that draws the chips (the landing page, at any scope) has the chips as its only board selector; its title is `stackshot: <display name>`, plain text in one link to `/`: no menu, no button,
        # no accent colour, never an address; the way out is the Log out icon in the icon group and its confirm dialog
        TITLE_RE = re.compile(r'<p class="site acct-n"><a href="/"><img class="logo"[^>]*>stackshot: <span class="acct-e">([^<]*)</span></a></p>')
        ADDR = re.compile(r"[\w.+-]+@[\w.-]+")
        KO = {"boards.signout": "\ub85c\uadf8\uc544\uc6c3", "boards.account": "\uacc4\uc815"}

        def header_of(text):
            return re.search(r"<header class=\"top\">.*?</header>", text, flags=re.S).group(0)

        def tab_of(text):
            return re.search(r"<title>(.*?)</title>", text).group(1)

        def logout_checks(label, text, words, owner):
            head = header_of(text)
            icons = re.findall(r'<button type="button" class="b ico[^"]*" id="([^"]*)"', head)
            check(f"{label}: the icon group holds the panel button (and, for a member who is not the owner, the left menu's) and no theme or Log out button, and the page carries no Log out dialog, form or script (the sala app's account popup signs out)",
                  icons == (["panel-open"] if owner else ["mm-show", "panel-open"]) and'id="logout-open"' not in text and 'id="logout-dialog"' not in text and "/ui/logout" not in text and "__lgd" not in text and 'id="theme"' not in text, (icons, head.count("/ui/logout")))
            check(f"{label}: the Log out word is not in the header", words["boards.signout"] not in head, head[:200])

        EN_WORDS = {k: _i18n.t(k) for k in KO}
        for who, name, path in ((ADA, "ada", "/"), (ADA, "ada", "/?board=main,barn"), (ADA, "ada", "/?board=barn,main"), (DEE, "dee", "/")):
            r = req("GET", path, who)
            head = header_of(r.text)
            m = TITLE_RE.search(head)
            logout_checks(f"{path} ({name})", r.text, EN_WORDS, owner=who == ADA)
            check(f"{path} ({name}): the title is `stackshot: <the name>` as plain text in a link to /: no details, summary, menu or button wraps it, no accent class, no board row, no check mark",
                  m is not None and m.group(1) == name and "<summary" not in head and "<details" not in head and 'role="menu"' not in head and 'class="bsw' not in head and "&#10003;" not in head
                  and 'class="bmi cur"' not in r.text and 'class="bmenu"' not in head, (m.groups() if m else None, head[:500]))
            check(f"{path} ({name}): the tab title is the same, no board name or tag is drawn, no address is in the header or the tab title, and the slot is gone",
                  tab_of(r.text) == "stackshot: " + name and 'class="btag"' not in r.text and "\x00" not in r.text and not ADDR.findall(head) and not ADDR.findall(tab_of(r.text)), (tab_of(r.text), head[:300]))
            check(f"{path} ({name}): the board-list tooltip is gone", _i18n.t("boards.tip") not in r.text and _i18n.t("boards.switch") not in r.text, path)
            check(f"{path} ({name}): the chips are the page's one board selector", 'class="bchips"' in r.text and r.text.count("<nav class=\"bchips\"") == 1, path)
        # the name is the entry's `display_name`, else the member's key when that is a name, else the page's neutral word: never an address, whichever address signed in
        write_members({**BASE_MEMBERS, "bea": {"boards": ["main", "barn"], "emails": ["bea.first@example.invalid", BEA], "display_name": "  Bea <B>  Q "},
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
                logout_checks(f"Korean, {want}", r.text, KO, owner=who == ADA)
                check(f"Korean, {want}: the title and the tab carry the name (or the Korean neutral word), no address", r.status_code == 200 and TITLE_RE.search(head) is not None and TITLE_RE.search(head).group(1) == want
                      and tab_of(r.text) == "stackshot: " + want and not ADDR.findall(head) and not ADDR.findall(tab_of(r.text)), (tab_of(r.text), head[:300]))
        finally:
            _cfg.CFG["ui"].pop("locale_dir", None); _i18n._WARNED.clear(); _i18n._LOADED.clear()
        write_members(BASE_MEMBERS)
        # the title is a link to `/` on the home, a board's view and an item's page, drawn in the title's own colour (the theme's text variable): no rule gives the account title the link or accent colour
        for path in ("/", "/?board=main", "/?board=main,barn", "/index.html", "/main/items/a1"):
            r = reqo("GET", path, ADA)
            head = header_of(r.text)
            check(f"{path}: the title is a link to / (the all-boards home), a plain anchor", re.search(r'<(?:p|h1) class="site[^"]*"><a href="/">', head) is not None and (path.startswith("/index") or path.startswith("/main/items") or "<summary" not in head), head[:300])
        page_css = req("GET", "/", ADA).text
        acct_rules = re.findall(r"[^{}]*\.acct-n[^{}]*\{[^}]*\}", page_css)
        check("the account title's rules colour the title and its link with the text variable and use no accent colour, link colour or white", acct_rules != [] and all("var(--acc)" not in x and "#fff" not in x.lower() and "white" not in x for x in acct_rules)
              and any("header.top .acct-n,header.top .acct-n a{color:var(--fg)}" in x for x in acct_rules), acct_rules)
        import html as _h
        r = reqo("GET", "/index.html", IAN)
        check("a board with an address and no title is a list row under its address, never its id, and has no dropdown row", rows(req("GET", "/", IAN).text)[1:] == [("/?board=north-aux", "north-aux")] and 'class="bmn"' not in r.text and ">aux<" not in r.text, rows(req("GET", "/", IAN).text))
        # the dropdown's rules and script are gone from the page
        r = reqo("GET", "/index.html", ADA)
        gone = [k for k in (".bsw", "bsw-b", ".bmenu", ".bmi", ".bmn", ".bmc", "form.bso", "button.out", "__bsw") if k in r.text]
        check("no rule, markup or script of the board dropdown is in the page", not gone, gone)
        page = _join.page("https://board.example.invalid/mcp")
        check("the /join page has no switcher and names no board", 'class="bsw"' not in page and "My boards" not in page)
        r = req("GET", "/join")
        check("/join, as the server answers it, has no switcher either", 'class="bsw"' not in r.text and "My boards" not in r.text, r.status_code)

        # ================================================================ a board with no such page
        saved = dict(_cfg.CFG["behind_frontdoor"])
        del _cfg.CFG["behind_frontdoor"]["members_file"]
        r = req("GET", "/open-counts.json", ADA)
        check("... and its count feed names no board", r.status_code == 200 and "board" not in r.json(), (r.status_code, r.text[:200]))
        r = req("GET", "/boards", ADA)
        check("a board that reads no front door's members file: no alias (404) and no link", r.status_code == 404 and not _mb.enabled(), r.status_code)
        r = req("GET", "/", ADA)
        check("... and its `/` is the home page, as before", r.status_code == 200 and 'class="hcard' in r.text and "<li>" not in r.text and r.headers["cache-control"] == "no-store", r.status_code)
        check("... and sign-in with no page asked for returns to `/`", _signin._landing() == "/")
        rc = req("GET", "/closed?board=main", ADA)
        check("... and its Closed card and Closed page keep the old address: the card is /closed, and /closed?board=main is the board's own page, no redirect", 'href="/closed"' in r.text and rc.status_code == 200 and "location" not in rc.headers and "closed?board=" not in r.text, (rc.status_code, dict(rc.headers)))
        _cfg.CFG["behind_frontdoor"].update(saved)
        _cfg.CFG["auth"]["ui_open"] = True
        r, h = req("GET", "/boards", ADA), req("GET", "/")
        check("the sign-in left to the edge: no alias (404 at /boards) and no link, since the server does not know the caller", r.status_code == 404 and not _mb.enabled(), (r.status_code, _mb.enabled()))
        check("... and `/` is the old home, for a person the server does not know", h.status_code == 200 and 'class="hcard' in h.text and "<li>" not in h.text and h.headers["cache-control"] == "no-store", h.status_code)
        _cfg.CFG["auth"]["ui_open"] = False
        check("the settings back, the list and the link are back", rows(req("GET", "/", ADA).text) == [("/?board=main", TITLE), ("/?board=barn", "barn")], rows(req("GET", "/", ADA).text))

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
        words = {who: visible(re.sub(r'(?s)<p class="site[^"]*">.*?</p>', " ", bodies[who])) for who in (HAL, GUS)}      # the title names the person, and nothing else differs
        check("a signed-in person on no board gets the same words whoever they are: not told which boards exist", words[HAL] == words[GUS] and "<li>" not in bodies[HAL] and "extra" not in visible(bodies[HAL]), (sorted(set(words[HAL].split()) ^ set(words[GUS].split())), "<li>" in bodies[HAL], "extra" in visible(bodies[HAL])))

        # ================================================================ `/<name>/` is a 302 to `/?board=<name>`, `/` the list (the mark BoardAddress puts on the request)
        from stackshot.web import app as _webapp
        _ui.PREFIX = "/main"
        try:
            with _page_files.whole(TestClient(_webapp.BoardAddress(app, "/main"), base_url=BOARD, raise_server_exceptions=False)) as pc:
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
                check("... and / is still the list, with this board's row at /?board=main", r.status_code == 200 and rows(r.text) == [("/?board=main", TITLE), ("/?board=barn", "barn")], rows(r.text))
                r = preq("/", DEE)
                check("... a member of this board only gets the list with the one row, /?board=main", r.status_code == 200 and rows(r.text) == [("/?board=main", TITLE)], (r.status_code, dict(r.headers)))
                r = preq("/", BEA)
                check("... a member of side gets the list with the one row, /?board=barn", r.status_code == 200 and rows(r.text) == [("/?board=barn", "barn")], (r.status_code, dict(r.headers)))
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
                check("... a notice of three messages with the home's texts: can't reach, newer board (its button is the floating Reload), signed out", "conn-reload" not in r1.text and 'id="reload"' in r1.text and all(k in r1.text for k in ('class="c-down"', 'class="c-new"', 'class="c-out"', 'id="conn-signin"')))
                check("... it opens one event stream on its own address, fetches the page only when that says so, closed while hidden, and a 401 ends it as the home's does", all(k in r1.text for k in ("ssWatch(location.pathname", "'live=1'", "visibilitychange", "e.persisted", "r.status===401")) and "setInterval(check" not in r1.text and "setTimeout(poll" not in r1.text)
                from stackshot.web import live as _LIVE, stopping as _STOP
                def once(path, who):                      # the stream with its first look alone
                    n, keep = [0], (_STOP.stopping, _LIVE.EVERY_S)
                    _STOP.stopping, _LIVE.EVERY_S = (lambda: n.__setitem__(0, n[0] + 1) or n[0] > 1), 0.0
                    try:
                        return preq(path, who)
                    finally:
                        _STOP.stopping, _LIVE.EVERY_S = keep
                st = once("/?board=main&live=1", ADA)
                check("... the stream answers the same sign-in, and its first event carries the fingerprint the page was drawn with", st.status_code == 200 and st.headers["content-type"].startswith("text/event-stream") and f'"v":"{fp(r1.text)}"' in st.text, (st.status_code, st.text[:300]))
                st = once("/?board=main&live=1", BEA)
                check("... a board that is not the person's has no stream: the same 404", st.status_code == 404 and st.text == "not found", (st.status_code, st.text[:100]))
                check("... the same boards in the same state draw the same fingerprint", fp(r1.text) == fp(r2.text), (fp(r1.text), fp(r2.text)))
                write_members({**BASE_MEMBERS, "ada": {"boards": ["main", "barn", "brain", "items", "extra"], "emails": [ADA]}})
                r3 = preq("/?board=main", ADA)
                write_members(BASE_MEMBERS)
                check("... a changed page (a board added to the person, so its chip) has another fingerprint, which the script swaps in", fp(r3.text) not in (None, fp(r1.text)), (fp(r1.text), fp(r3.text)))
                check("... the fingerprint tells nothing of the page: 16 hex digits", re.fullmatch(r"[0-9a-f]{16}", fp(r1.text) or "") is not None, fp(r1.text))
                r4 = preq("/?board=main", BEA)
                check("... a board that is not the person's has no page and no script: the one 404", r4.status_code == 404 and r4.text == "not found" and fp(r4.text) is None)
                r5 = req("GET", "/", ADA)
                check("... `/` and `?board=a,b` carry it as well", live(r5.text) and live(req("GET", "/?board=main,barn", ADA).text))
                # the script run in node against a stub page and stream
                import shutil
                if not shutil.which("node"):
                    print("SKIP the landing script's run (node is not installed)", flush=True)
                else:
                    js = re.search(r"<script>(window\.ssWatch=.*?)</script>", r1.text, re.S)
                    harness = r"""
var seq=0,ls={},dls={},es=[],fetched=0;
global.setTimeout=function(){return ++seq};
global.clearTimeout=function(){};
var conn={className:'',hidden:true,querySelector:function(){return null}};
var mode='down',rlog=[],rcls='fab';
var rl={hasAttribute:function(){return false},getAttribute:function(){return 'Reload'},setAttribute:function(){}};
Object.defineProperty(rl,'className',{get:function(){return rcls},set:function(v){rcls=v;rlog.push(v)}});       // the floating #reload: every class the script gives it is kept
var meta={content:'abc'};
global.document={hidden:false,activeElement:null,getElementById:function(i){return i==='conn'?conn:i==='reload'?rl:{addEventListener:function(){}}},
  querySelector:function(q){return /stackshot-landing/.test(q)?meta:null},querySelectorAll:function(){return []},dispatchEvent:function(){},
  addEventListener:function(n,f){dls[n]=f}};
global.EventSource=function(u){this.url=u;es.push(this);this.addEventListener=function(){};this.close=function(){}};
global.window={addEventListener:function(n,f){ls[n]=f},getSelection:function(){return null},scrollY:0,EventSource:global.EventSource};
Object.defineProperty(global,'ssWatch',{get:function(){return window.ssWatch}});
global.location={pathname:'/main/',search:'',reload:function(){}};
global.sessionStorage={getItem:function(){return mode==='new'?'abc':null},setItem:function(){},removeItem:function(){}};
global.Event=function(n){this.type=n};
global.fetch=function(){fetched++;return mode==='down'?Promise.reject(new Error('down')):Promise.resolve({ok:true,status:200,redirected:false,text:function(){return Promise.resolve('')}})};
global.DOMParser=function(){this.parseFromString=function(){if(mode==='new')throw new Error('page');return {querySelector:function(){return {content:'abc'}}}}};
eval(process.env.LANDING_JS);
function settle(){return new Promise(function(r){setImmediate(function(){setImmediate(r)})})}
function push(v){es[es.length-1].onmessage({data:JSON.stringify({v:v})})}
(async function(){
  if(es.length!==1||es[0].url!=='/main/?live=1')throw new Error('start: '+es.map(function(e){return e.url}));
  push('abc');await settle();
  if(fetched!==0||seq>3)throw new Error('an unchanged page asked: '+fetched);
  es[0].onerror();await settle();
  if(conn.className!=='conn down'||rcls!=='fab'||rlog.indexOf('fab new')>=0)throw new Error('unreachable: #reload is no pill: '+rcls+' / '+conn.className+' / '+rlog.join(','));
  mode='new';ls.online();push('def');await settle();await settle();
  if(rcls!=='fab new'||conn.className!=='conn new')throw new Error('newer board: '+rcls+' / '+conn.className);
  mode='idle';push('abc');await settle();
  if(rcls!=='fab'||conn.className!=='conn'||!conn.hidden)throw new Error('back to idle: '+rcls+' / '+conn.className+' / '+conn.hidden);
  var was=fetched;
  for(var i=0;i<6;i++){push('old');await settle();await settle()}
  if(fetched-was!==3)throw new Error('a value the fetched page did not show is asked three times, then left: '+(fetched-was));
  console.log('ok');
})().catch(function(e){console.log('ERR '+e.message);process.exit(1)});
"""
                    tdir = _scratch.mkdtemp(prefix="landing-live-")
                    try:
                        hp = os.path.join(tdir, "h.js")
                        pathlib.Path(hp).write_text(harness)
                        pr = subprocess.run(["node", hp], capture_output=True, text=True, timeout=60, env={**os.environ, "LANDING_JS": js.group(1) if js else ""})
                        check("... an unchanged page asks for nothing; a lost stream, a newer board and back to idle draw the notice and the Reload pill", js is not None and pr.returncode == 0 and pr.stdout.strip() == "ok", (pr.stdout + pr.stderr)[-500:])
                    finally:
                        shutil.rmtree(tdir, ignore_errors=True)
                r6 = req("GET", "/", HAL)
                check("... a person on no board has a page with none of it (nothing to keep current)", r6.status_code == 200 and fp(r6.text) is None and 'id="conn"' not in r6.text, r6.status_code)
        finally:
            _ui.PREFIX = ""

        # ================================================================ a board whose id is not its address: the chip links the address
        write_members({"ada": {"boards": ["dev", "barn"], "emails": [ADA]}})
        _own0, _ui.PREFIX = _door_members.own_address, "/dev"
        _door_members.own_address = lambda cfg=None: "dev"      # the id of this board is "main"; it is served under the address "dev"
        try:
            chip = _mb._scope_href("dev")
            pg = reqo("GET", "/index.html", ADA).text
            check("a board whose id is not its address: its chip's link is /?board=dev, never its id /?board=main, and its page has no dropdown row", chip == "/?board=dev" and 'class="bmi' not in pg, chip)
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
    check("boards_of finds an address without regard to case", [n for n, _t in _door_members.boards_of("ADA@Example.Invalid") or ()] == ["main", "barn"], _door_members.boards_of("ADA@Example.Invalid"))

    # ================================================================ a board with no [[frontdoor.backends]]: one definition of a board
    # A board's own server (made by board-create) has no backend list, so the members file's brain names are told apart by `[behind_frontdoor] brains`, the front door's brain backends.
    PB = T / "per-board-members.json"
    PB.write_text(json.dumps({"ada": {"boards": ["main", "dev", "dev-brain", "mind"], "emails": [ADA]}}), encoding="utf-8")
    per_board = lambda **kw: {"behind_frontdoor": {"members_file": str(PB), "board_name": "dev", **kw}}
    check("a board with no backend list and no `brains` still lists no name ending in `-brain`, and cannot tell another brain name from a board", [n for n, _t in _door_members.boards_of(ADA, per_board()) or ()] == ["main", "dev", "mind"])
    got = [n for n, _t in _door_members.boards_of(ADA, per_board(brains=["mind"])) or ()]
    check("a board with no backend list lists no brain named in its `brains`, in the menu", got == ["main", "dev"], got)
    got = [i for i, _n in _door_members.board_ids_of(ADA, per_board(brains=["mind"])) or ()]
    check("the all-boards view reads the same ids", got == ["main", "dev"], got)
    check("a malformed `brains` is read as none, not as a crash", [n for n, _t in _door_members.boards_of(ADA, per_board(brains="mind")) or ()] == ["main", "dev", "mind"])
    check("the front door's own brain stays out of its list as before", "brain" not in [n for n, _t in _door_members.boards_of(ADA) or ()])

    # ================================================================ the links module: every name moved out of my_boards is still read there
    from stackshot.web.routes import my_boards_links as _mbl
    _MOVED = ("PATH ROOT LOGOUT LOGIN _HEADERS enabled ACCT acct_slot account_title account_name _SLOT with_account _scope_href closed_of closed_href home_href "
              "closed_of_in own_name own_closed own_view page_at _SENT item_at item_page_at item_redirect canvas_at canvas_redirect").split()
    gone = [n for n in _MOVED if getattr(_mb, n, None) is not getattr(_mbl, n, object())]
    check("every name routes/my_boards_links.py holds is the same object under `my_boards`, for the renderers, the routes and the tests that read it there", not gone, gone)
    check("the page, root and asked handlers stay in my_boards, not in the links module", all(hasattr(_mb, n) and not hasattr(_mbl, n) for n in ("page", "root", "asked", "signed_out_page", "not_found", "register")))

    print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.exit(1 if fails else 0)



def part_one_shell_links():
    """Scenario test for the links of the `/` shell (stackshot/web/routes/my_boards.py, web/legacy_redirect.py, web/ui/render_chrome.py `_view`, web/ui/render_home.py `_home_at`, `_closed_at`) — one made-up board whose server names it in
its address (`[web] path_prefix`, the prefix is `/main`), its one member, a temp folder, the routes through Starlette's test client, no live store, no network.

The plan is one shell for every view (the board is the chip, `?board=`, never the path). This suite is the gate on it: it draws the pages of `/` (the list, one board, the Closed page, with and without
the board named) as the admin, and fails when any `href`, form `action` or `data-` address a page carries is a board's own path, `/<board>/...`, that is not in `LATER`.

`LATER` is the one list of what still points at `/<board>/...`, each kind with the stage that moves it. A stage that moves a kind deletes its line here; a link of a kind that is not listed fails the
suite. The sidebar's views (Audits and Runners are plain `/audits` and `/runners`; Projects is `/projects?board=<board>`), the count cards and the Closed pager are not in it: they are
`/?board=<board>` and `/closed?board=<board>&page=N`.

Covers:
  * no page of the shell carries a board path outside `LATER` (and the sidebar's links are the shell's addresses);
  * the shell's addresses answer: `/projects?board=<board>` is a 200 page with no redirect, a name that is not this board's is the one 404;
  * the old addresses move in: `/<board>/projects` is one 302 to the shell's address, which does not move again (no loop), and the root `/projects` with no board named still answers as ever;
  * Runners and Audits are account pages at plain `/runners` and `/audits`: no board is picked (no `?board=` is ever added), the tab and the header read `stackshot: <name>`, no board's counts; the old
    `/runners?board=<name>`, `/audits?board=<name>`, `/<board>/runners` and `/<board>/audits` are one 302 to the plain page;
  * a project's page is `/projects/<p>?board=<board>` (a project by key, `/<page key>?board=<board>`, the same): a 200 page of the shell with no redirect, a board that is not this one's the one 404, a
    person not on the board the one 404 `/<board>/projects/<p>` gives; every link to it on the shell's pages is that address, and the old `/<board>/projects/<p>` (and `/<board>/<page key>`, its `.html` and
    trailing-slash forms, `/<board>/routing/<key>.html`) is one hop to it, which opens the same page and moves no further; a POST is not moved;
  * an item's address is `/?item=<board>/<key>` (no `board=`, so opening it leaves the board chip as it was): `/<board>/items/<key>` and the root's `/items/<key>` are one 302 to it (`?sent=` kept as
    `/?sent=..&item=<board>/<key>`), which answers 200 and moves no further and draws the same chips as `/`; an explicit `?board=` still sets the chip; the brief, the answer frame and the watch address are
    not redirected, a POST at the old address is not, and every link to an item the pages of the shell draw is the shell's address;
  * the Runners and Audits pages are drawn in the shell with no board chips (they are account pages, nothing to pick; no ▾ menu), the Disable/Enable form, the runners JSON and the audit buttons at root addresses
    (the POSTs and JSON answer there, not moved), and a server with no shell draws them with the board's own header and `/<board>/...` addresses;
  * a server that offers no shell (no members file) keeps its own addresses, `/<board>/audits` and so on;
  * the board dropdown is gone: no page of the shell (home, one board, Closed, Audits, Runners, a project, projects, search, an item's brief) holds `bsw`, `bmenu` or a menu row anywhere (markup, rules, script),
    every one keeps a Log out button, the pages that had the account title and chips keep them, and a server with no shell still draws the board's site title.

    tests/run-suite root_shell        → exit 0 / 1"""
    import asyncio, json, logging, os, pathlib, re, subprocess, sys, time
    from urllib.parse import urlsplit

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _page_files, _scratch, _instance
    sys.path.insert(0, STACK)
    tmp = _scratch.mkdtemp(prefix="one-shell-links-"); T = pathlib.Path(tmp)
    BOARD = "https://board.example.invalid"
    ADA, BEA = "ada@example.invalid", "bea@example.invalid"
    MEMBERS = T / "members.json"
    SECRET = "[masked secret]" + "s" * 32
    MEMBERS.write_text(json.dumps({"ada": {"boards": ["main"], "emails": [ADA]}, "bea": {"boards": ["barn"], "emails": [BEA]}}), encoding="utf-8")      # bea is on the front door's list, on another board only
    (T / "secrets").mkdir()
    (T / "secrets/identity").write_text(SECRET)
    (T / "secrets/main-token").write_text("token-main-" + "t" * 40)
    for f in (T / "secrets").iterdir():
        f.chmod(0o600)

    toml = _instance.apply(_instance.base_toml())
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml = _instance.set_person(toml, "ada")
    for pat, rep in ((r'(?m)^prefixes = .*$', 'prefixes = ["[work] "]'), (r'(?m)^board_url = "[^"]*"', f'board_url = "{BOARD}"'), (r'(?m)^base_url = "[^"]*"', f'base_url = "{BOARD}"'),
                     (r'(?m)^emails = \[[^\]]*\]', f'emails = ["{ADA}"]'), (r'(?m)^ui_open = true', 'ui_open = false'), (r'(?m)^panel = true', 'panel = true')):
        toml, n = re.subn(pat, rep, toml); assert n == 1, pat
    SHELL_TOML = f'''
[behind_frontdoor]
members_file = "{MEMBERS}"
board_name = "main"
identity_secret_file = "{tmp}/secrets/identity"

[frontdoor]
identity_header = "x-forwarded-user"
identity_secret_file = "{tmp}/secrets/identity"
members_file = "{MEMBERS}"

[[frontdoor.backends]]
name = "main"
url = "http://127.0.0.1:8010/mcp"
token_file = "{tmp}/secrets/main-token"
'''
    (T / "stackshot.toml").write_text(toml + SHELL_TOML, encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/a", "fleet/a", "state/anchors", "brain/projects", "touch"): (T / d).mkdir(parents=True)
    BUILD_S = "00000000-0000-4000-8000-000000000001"
    now = time.time(); H = 3600; D = 86400
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "box-a", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({BUILD_S: {"name": "alpha-build", "machine": "a", "seen": now}}))
    (T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "work", "tags": [], "type": "project", "session": "alpha-build",
        "agents": {"alpha-build": "builds it"}, "back_agents": {"alpha-build": "builds it"}, "status": "active", "board": [], "board_open": 0}}}))
    (T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")


    def same_page(a, b):
        """Two renders of one page are the same page. A render says when it was made in two places: "just now" with the second (data-ts) and the minute (data-tip), and the title of the rendered line
    ("this page was drawn at ... 01:48"), so two renders either side of a second's or a minute's edge differ in those and nothing else: they are left out of the comparison."""
        def strip(t):
            t = re.sub(r'(<span class="tip") data-ts="\d+" data-tip="[^"]*"', r"\1", t)
            return re.sub(r'(<span id="rendered"[^>]*?) title="[^"]*"', r"\1", t)
        return strip(a) == strip(b)


    def item(i, subject, age, **meta):
        meta = {"owner": BUILD_S, "project": "projects/alpha", **meta}
        (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": subject, "description": "- A fixture item.", "status": "open", "updated": now - age, "state_updated": now - age,
                                                        "confirmed": now - age, "metadata": meta}))


    item(1, "[work] main agent job", 3 * H, mover="alpha-build", next="alpha-build: build it")
    item(2, "[work] main decision", 6 * D, needs=["decision"], ask="Decide: decide the main thing? · Recommend: yes · Stakes: low · By: Mon", next="ada: decide the main thing")
    item(4, "[work] main blocked", 2 * D, after=["a1"], next="alpha-build: continue once a1 is done")
    (T / "store/a/7.json").write_text(json.dumps({"id": "7", "subject": "[work] main shipped", "description": "- A fixture item.", "status": "completed", "updated": now - 2 * D, "state_updated": now - 2 * D,
                                                  "confirmed": now - 2 * D, "metadata": {"owner": BUILD_S, "project": "projects/alpha", "outcome": "done", "reason": "the thing shipped", "needs": []}}))
    (T / "store/next-id").write_text("40"); (T / "store/anchors.json").write_text("{}")
    git = lambda *a: subprocess.run(["git", "-C", f"{tmp}/store", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)
    git("init", "-q"); git("add", "-A"); git("commit", "-q", "-m", "fixture")
    logging.disable(logging.INFO)
    fails, ran = [], []


    def check(name, cond, got=None):
        ran.append(name)
        if not cond:
            fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:1500]}" if got is not None else ""), flush=True)


    from starlette.testclient import TestClient

    from stackshot.web import server, all_boards as _ab, home_rows as _rows, publish as _web_publish, app as _webapp, ui as _ui
    from stackshot.core import board_names as _bn
    from stackshot.service import store as _svcstore, writes as _writes, landed as _ldsvc
    from stackshot.web.auth import signin as _signin
    from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route
    from stackshot.audit import audit as _audit, audit_overview as _ov
    from stackshot.web import runners as _runners

    _web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
    _ab.TIMEOUT_SECONDS = 60.0      # these checks are about what the pages draw: a slow machine must not turn a board's rows into "slow" (tests/all_boards_scenario.py covers that)
    _signin._ui_client_id = lambda: "test-client"
    _signin._auth_mode = lambda: "google"
    with _writes.ITEM_LOCK:
        for k in ("1", "2", "4", "7"):
            _writes.save(f"a{k}", _svcstore._load(f"a{k}"))
    _ldsvc.record("a7", now - 2 * D, "done", by="alpha-build", project="projects/alpha")

    # The admin's sidebar draws its Audit and Runners cards only where the audit and the runners are on, which here they are by the fake that stands for their last reading.
    _audit.status = lambda *a, **k: {"enabled": True, "running": False, "last": None}
    _ov.card = lambda *a, **k: {"groups": [], "note": ""}
    _runners.enabled = lambda: True
    _runners.peek = lambda: {"ts": time.time(), "runners": [{"name": "r1"}], "failed": [], "errors": {}}
    _runners.counts = lambda snap: [{"box": "box-a", "online": 1, "active": 0, "state": "idle"}]
    _runners.card_total = lambda c: {"cls": "", "text": "0/1"}
    # The Runners page draws its Disable button for a machine whose switch it read: one idle runner on box-a, the switch on, a switch script "configured", a token maker the route gives.
    from stackshot.web.ui import runners as _uirun
    _runners.serve = lambda: {"ts": time.time(), "runners": [{"name": "r1", "box": "box-a", "repo": "o/r", "state": "idle", "disabled": False, "kind": "", "reason": "", "job": None}], "failed": [], "errors": {},
                              "switch": {"box-a": {"ok": True, "mode": "on"}}, "route": {}, "recent": {}}
    _runners.switch_enabled = lambda: True
    _uirun.enabled, _uirun.switch_enabled, _uirun.switch_boxes = (lambda: True), (lambda: True), (lambda: {"box-a"})

    LATER = {
        "item": (re.compile(r"^/main/items/[^/?#]+(?:[/?#]|$)"), "an item's one address, its full view, and its answer, watch, brief and file addresses, which the panel and the forms use"),
        "search": (re.compile(r"^/main/search(?:[?#]|$)"), "the search box and its results (stage: search)"),
        "clear": (re.compile(r"^/main/landed/"), "the Closed page's Clear, Clear all and Undo forms, which post to the board that owns the close (stage: Closed forms)"),
    }
    ATTR = re.compile(r'''\b(?:href|action|data-base|data-items|src)\s*=\s*(?:"([^"]*)"|'([^']*)')''')


    def board_path(addr):
        """True when `addr`, as a page writes it, is the path of a board: `/<name>/...` or `/<name>` (a first segment that is a board name and no route, page directory or file of the server, as BoardAddress tells them)."""
        a = urlsplit(addr.replace("&amp;", "&"))
        if a.scheme or a.netloc or not a.path.startswith("/"):
            return False
        first = a.path[1:].split("/", 1)[0]
        return bool(re.fullmatch(_bn.NAME, first)) and not _webapp.BoardAddress._root_segment(first) and first not in _MACHINE


    _MACHINE = _webapp._MACHINE_PATHS


    def addresses(page):
        return [a or b for a, b in ATTR.findall(page)]


    def strays(page):
        """The board paths a page carries that no `LATER` kind covers, and the ones it does cover by kind."""
        out, allowed = [], {}
        for addr in addresses(page):
            if not board_path(addr):
                continue
            kind = next((k for k, (rx, _why) in LATER.items() if rx.match(urlsplit(addr).path + ("?" + urlsplit(addr).query if urlsplit(addr).query else ""))), None)
            if kind is None:
                out.append(addr)
            else:
                allowed.setdefault(kind, []).append(addr)
        return out, allowed


    app = server.mcp.http_app()
    COOKIE = _signin._ui_sign(json.dumps({"email": ADA, "exp": time.time() + 3600}))
    COOKIE_BEA = _signin._ui_sign(json.dumps({"email": BEA, "exp": time.time() + 3600}))
    try:
        _ui.PREFIX = "/main"
        with _page_files.whole(TestClient(_webapp.BoardAddress(app, "/main"), base_url=BOARD, raise_server_exceptions=False)) as c:
            def req(path, **kw):
                c.cookies.clear(); c.cookies.set(_signin._UI_COOKIE, COOKIE)
                return c.get(path, follow_redirects=False, **kw)

            _ab.clear(); _rows.clear()
            PAGES = ("/", "/?board=main", "/closed?board=main", "/projects/alpha?board=main")
            seen = {}
            for path in PAGES:
                r = req(path)
                check(f"{path} is a page of the shell: 200 html", r.status_code == 200 and r.headers["content-type"].startswith("text/html"), (r.status_code, r.headers.get("location")))
                seen[path] = r.text
                bad, allowed = strays(r.text)
                check(f"{path}: no href, action or address of a board's own path outside LATER", not bad, sorted(set(bad))[:12])
            for path, page in seen.items():
                named = "board=main" in path      # a page of exactly one board draws its Projects; the all-boards view (and the account pages) name no board and link none
                check(f"{path} draws the sidebar: Audits and Runners links are there, and Projects links only on a page of one named board", all(f'href="{a}' in page for a in ('/audits"', '/runners"')) and (("/projects?board=main#" in page) == named), re.findall(r'href="[^"]*(?:audits|runners|projects)[^"]*"', page)[:8])
            check("the checker itself sees a board path (so a pass is not blindness)", strays('<a href="/main/audits">x</a><form action="/main/runners/switch"></form><a href="/main/anchors#x">y</a>')[0] == ["/main/audits", "/main/runners/switch", "/main/anchors#x"]
                  and strays('<a href="/audits?board=main">x</a><a href="/items/a1">y</a><a href="/static/x.css">z</a><a href="https://e.example/main/x">w</a>')[0] == [], strays('<a href="/main/audits">x</a>'))

            # the shell's own addresses answer (the board's own view: Projects; Runners and Audits are account pages, below)
            for v in ("/projects",):
                r = req(f"{v}?board=main")
                check(f"{v}?board=main is the page itself: 200 html, no redirect", r.status_code == 200 and r.headers["content-type"].startswith("text/html") and "location" not in r.headers, (r.status_code, r.headers.get("location")))
                r2 = req(f"{v}?board=nonesuch")
                check(f"{v}?board=<a name that is not this board's> is the one 404", (r2.status_code, r2.text) == (404, "not found"), (r2.status_code, r2.text[:80]))
                r3 = req(f"{v}?board=main,nonesuch")
                check(f"{v}?board=main,nonesuch is the one 404 as well", r3.status_code == 404, r3.status_code)
                # the old address: one hop in, never a second
                old = req(f"/main{v}")
                check(f"/main{v} is a 302 to {v}?board=main", old.status_code == 302 and old.headers["location"] == f"{v}?board=main", (old.status_code, old.headers.get("location")))
                hop = req(old.headers["location"]) if old.status_code == 302 else None
                check(f"... which answers 200 and moves no further (no loop)", hop is not None and hop.status_code == 200 and "location" not in hop.headers, hop and (hop.status_code, hop.headers.get("location")))
                old_q = req(f"/main{v}?board=main")
                check(f"/main{v}?board=main is the same hop", old_q.status_code == 302 and old_q.headers["location"] == f"{v}?board=main", (old_q.status_code, old_q.headers.get("location")))
                bare = req(v)
                check(f"{v} with no board named is the old root address: a 302 to / (every board), never to /main{v}", bare.status_code == 302 and bare.headers["location"] == "/", (bare.status_code, bare.headers.get("location")))
                r4 = req(f"{v}?board=")
                check(f"{v}?board= (a blank name) names no board: it is {v} with none", r4.status_code == 302 and r4.headers["location"] == "/", (r4.status_code, r4.headers.get("location")))

            # Runners and Audits are account pages: no board is picked, whatever address the person came by, and the page never adds `?board=` to the address
            for v in ("/runners", "/audits"):
                bare = req(v)
                check(f"{v} (nothing typed) is the page itself: 200 html, no redirect, so no board is ever added to its address", bare.status_code == 200 and bare.headers["content-type"].startswith("text/html") and "location" not in bare.headers, (bare.status_code, bare.headers.get("location")))
                for old_addr in (f"{v}?board=main", f"{v}?board=nonesuch", f"{v}?board=main,nonesuch", f"/main{v}", f"/main{v}?board=main"):
                    r = req(old_addr)
                    check(f"the old link {old_addr} is one 302 to plain {v}, which moves no further", r.status_code == 302 and r.headers.get("location") == v and (req(v).status_code == 200), (r.status_code, r.headers.get("location")))
                r4 = req(f"{v}?board=")
                check(f"{v}?board= (a blank name) names no board: the page itself", r4.status_code == 200 and "location" not in r4.headers, (r4.status_code, r4.headers.get("location")))
                pg = bare.text
                title = re.search(r"<title>([^<]*)</title>", pg)
                check(f"{v}: the tab reads under the account title (`stackshot: <name>`), not a board's name", title and "main" not in title.group(1).lower() and "Alpha" not in title.group(1) and title.group(1).startswith(("CI runners", "Audits")) and "·" in title.group(1), title and title.group(1))
                check(f"{v}: the header is the account title (the same `stackshot: <name>` link to / the all-boards page has), not a board's own title", 'class="site acct-n"' in pg and '<p class="site">' not in pg and 'class="btag"' not in pg, re.findall(r'<(?:p|h1) class="site[^>]*', pg))
                check(f"{v}: no board's count cards (your move, agents working, waiting, done), no board chips", 'class="hcard' not in pg.split("</header>")[0] and 'class="bchips"' not in pg, re.findall(r'<a class="hcard[^"]*" href="[^"]*"', pg)[:5])
                check(f"{v}: no address of the page names a board (no `?board=` on any link to Runners or Audits)", not re.findall(r'(?:href|action)="/(?:runners|audits)\?board=[^"]*"', pg), re.findall(r'(?:href|action)="/(?:runners|audits)\?[^"]*"', pg)[:5])
                hop = req(f"/main{v}")
                check(f"/main{v} for a person who is on the board: the account page", hop.status_code == 302 and hop.headers["location"] == v, (hop.status_code, hop.headers.get("location")))

            # a person signed in who is not on this board: what `/main/<view>` gives them (BoardAddress), the shell's address gives too
            def as_bea(path):
                c.cookies.clear(); c.cookies.set(_signin._UI_COOKIE, COOKIE_BEA)
                return c.get(path, follow_redirects=False)
            for v in ("/projects",):
                old, new = as_bea(f"/main{v}"), as_bea(f"{v}?board=main")
                check(f"a signed-in person who is not on this board gets the one 404 at {v}?board=main, byte for byte what /main{v} gives them", (old.status_code, old.text) == (404, "not found") and (new.status_code, new.text, new.headers.get("content-type")) == (old.status_code, old.text, old.headers.get("content-type")), (old.status_code, new.status_code, new.text[:120]))
                nav = c.get(f"{v}?board=main", follow_redirects=False, headers={"accept": "text/html", "sec-fetch-mode": "navigate", "sec-fetch-dest": "document"})
                nav_old = c.get(f"/main{v}", follow_redirects=False, headers={"accept": "text/html", "sec-fetch-mode": "navigate", "sec-fetch-dest": "document"})
                check(f"... in a browser the same page as /main{v}'s, which says the board was not found and holds nothing of this board", nav.status_code == 404 == nav_old.status_code and nav.text == nav_old.text and "Alpha" not in nav.text, (nav.status_code, nav_old.status_code))
            from stackshot.github import ghsync as _gh
            # an older form of an item's address is moved only for someone who may see the board: a redirect's Location would name it
            issue = f"/items/{_gh.letter()}3003"      # an issue-numbered item's id form, whose page address is its number
            for old in (issue, issue + "/brief", "/items/a1/", "/items/a1.html"):
                r = as_bea(old)
                check(f"a signed-in person who is not on this board is refused at {old} with no redirect", r.status_code == 404 and "location" not in r.headers, (r.status_code, r.headers.get("location")))
                c.cookies.clear()
                r = c.get(old, follow_redirects=False)
                check(f"signed out, {old} goes to the sign-in, which comes back to the address as asked", r.status_code == 302 and r.headers.get("location", "").startswith("/ui/login?next=") and "main" not in r.headers.get("location", ""), (r.status_code, r.headers.get("location")))
            # an item's answer frame and attachments keep their move under the board's address for a member; nobody else is told it
            from urllib.parse import quote
            for old in (issue + "/answer-frame", issue + "/files/f1/x.txt?dl=1", "/canvas/9/raw"):
                r = as_bea(old)
                check(f"a signed-in person who is not on this board is told no board name at {old}", r.status_code in (401, 403, 404) and "main" not in r.headers.get("location", ""), (r.status_code, r.headers.get("location")))
                c.cookies.clear()
                r = c.get(old, follow_redirects=False)
                check(f"signed out, {old} goes to the sign-in, which comes back to the address as asked", r.status_code == 302 and r.headers.get("location") == "/ui/login?next=" + quote(old, safe=""), (r.status_code, r.headers.get("location")))
                check(f"... and the sign-in keeps {old} as it is, so its flow cookie holds no board name", _signin._safe_next(old) == old, _signin._safe_next(old))
                r = req(old)
                check(f"a member's {old} still moves under the board's address", r.status_code == 302 and r.headers.get("location") == "/main" + old, (r.status_code, r.headers.get("location")))
            # a `?board=` moves an old address under the board's name for someone let in; a visitor not signed in is told the name only when the query already names this board, and only it
            OLD = ("/items/a1", "/items/3003", "/items/a1/brief", "/items/a1.html", "/items/a1/answer-frame", "/items/a1/files/f1/x.txt", "/canvas/9", "/canvas/9/raw", "/search", "/drive", "/index.html", "/landed",
                   "/routing/projects/alpha.html", "/projects/alpha.html")
            for q in ("board=x", "board=barn", "board=x&board=main", "board=x,main", "board=", "board=ma%69n&board=x"):
                told = {}
                for old in OLD:
                    asked = f"{old}?{q}"
                    for method in ("GET", "HEAD"):
                        c.cookies.clear()
                        r = c.request(method, asked, follow_redirects=False, headers={"Sec-Fetch-Dest": "document", "Sec-Fetch-Mode": "navigate"})
                        if "main" in r.headers.get("location", "").split("next=")[-1].replace(quote(q, safe=""), ""):
                            told[f"{method} {asked}"] = r.headers.get("location")
                    c.cookies.clear()
                    r = c.get(asked, follow_redirects=False, headers={"Sec-Fetch-Dest": "iframe", "Sec-Fetch-Mode": "navigate"})
                    if "main" in r.headers.get("location", "").replace(quote(q, safe=""), "").replace(q, ""):      # the query as written is the asker's own
                        told[f"iframe {asked}"] = r.headers.get("location")
                    if "main" in _signin._safe_next(asked).replace(q, ""):
                        told[f"sign-in cookie {asked}"] = _signin._safe_next(asked)
                    loc = as_bea(asked).headers.get("location", "")
                    if "main" in loc.replace(quote(q, safe=""), "").replace(q, ""):
                        told[f"non-member {asked}"] = loc
                check(f"?{q} puts the board's name in no redirect or sign-in cookie for someone not let in", not told, list(told.items())[:4])
                lost = {o: (r.status_code, r.headers.get("location")) for o in OLD for r in [req(f"{o}?{q}")]
                        if o not in ("/index.html", "/landed") and not (r.status_code == 302 and r.headers.get("location", "").startswith("/main/"))}
                if q != "board=":
                    check(f"a member's old links with ?{q} still move under the board's address", not lost, list(lost.items())[:4])
            for q in ("board=main", "board=ma%69n"):
                c.cookies.clear()
                r = c.get(f"/items/a1/files/f1/x.txt?{q}", follow_redirects=False)
                check(f"signed out, ?{q} names this board already: the sign-in asks for the new address", r.headers.get("location") == "/ui/login?next=" + quote(f"/main/items/a1/files/f1/x.txt?{q}", safe=""), r.headers.get("location"))
                check(f"... and the sign-in keeps it", _signin._safe_next(f"/items/a1?{q}") == f"/main/items/a1?{q}", _signin._safe_next(f"/items/a1?{q}"))
            r = req(issue)
            check("a member's older item address still moves to the item's address", r.status_code == 301 and r.headers.get("location") == "/main/items/3003", (r.status_code, r.headers.get("location")))
            feed = req("/open-counts.json")
            check("a member's count feed names this server's board, and /projects?board=<that name> is its Projects page", feed.status_code == 200 and feed.json().get("board") == "main" and req(f"/projects?board={feed.json().get('board')}").status_code == 200, (feed.status_code, feed.text[:200]))
            out = as_bea("/open-counts.json")
            check("a signed-in person who is not on this board is told no board name", out.status_code in (401, 404) and "main" not in out.text, (out.status_code, out.text[:120]))
            check("a member still gets the page at all three (200)", all(req(f"{v}").status_code == 200 for v in ("/audits", "/runners")) and req("/projects?board=main").status_code == 200)

            # the pages the sidebar opens draw their own links to each other in the shell too: the count cards, the sidebar, the back link
            for v in ("/projects",):
                pg = req(f"{v}?board=main").text
                own = [a for a in addresses(pg) if re.match(r"/main/(?:audits|runners|projects)(?:[?#]|$)", a)]
                check(f"{v}?board=main links no /main/audits, /main/runners or /main/projects", not own, own[:6])
                cards = re.findall(r'<a class="hcard[^"]*" href="([^"]*)"', pg)
                check(f"{v}?board=main: its count cards go to the shell's home and Closed page, never /main/", cards and all(a.startswith(("/?board=main", "/closed?board=main")) for a in cards), cards)

            # every page of the shell that keeps the chips carries the CSS that draws them (a chip row with no rule is one run of unstyled text)
            for path in ("/?board=main", "/closed?board=main", "/projects?board=main", "/projects/alpha?board=main"):
                pg = req(path).text
                check(f"{path} keeps the board chips, and carries the rule that draws them (nav.bchips a.bchip) and the account title's", 'class="bchips"' in pg and "nav.bchips a.bchip{" in pg and "header.top .acct-n" in pg, (req(path).status_code, 'class="bchips"' in pg, "nav.bchips a.bchip{" in pg))
            # the two admin pages are drawn in the shell under the account title, with no board chips and no board's counts (nothing there to pick), and every address they write is a root one
            for v in ("/runners", "/audits"):
                pg = req(v).text
                bad, _allowed = strays(pg)
                check(f"{v} carries no href, action or address of a board's own path outside LATER", not bad, sorted(set(bad))[:12])
                check(f"{v} is an admin page: no board chips (no nav, no chip link), no board's own title menu or ▾", '<nav class="bchips"' not in pg and '<a class="bchip"' not in pg and 'class="bsw"' not in pg and 'class="bmenu"' not in pg, re.findall(r'<[^>]*bchip[^>]*>', pg)[:3])
                check(f"{v} still links Audits and Runners in the shell (the panel) with no board named, and no Projects (an account page belongs to no board)", all(f'href="{a}' in pg for a in ('/audits"', '/runners"')) and "/projects?board=" not in pg, re.findall(r'href="[^"]*(?:audits|runners|projects)[^"]*"', pg)[:8])
                check(f"{v} writes no /main/... address in its scripts either (the panel audit card, the runners refresh)", not re.findall(r"/main/(?:audit|runners)", pg), re.findall(r"/main/(?:audit|runners)[^'\"]*", pg)[:6])
            rn = req("/runners").text
            check("the Runners page's Disable button posts to /runners/switch at the root, and its refresh fetches /runners.json at the root", 'action="/runners/switch"' in rn and "/runners.json" in rn and "/main/runners" not in rn, re.findall(r'action="[^"]*"', rn))
            au = req("/audits").text
            check("the Audits page's scripts post /audit/now and read /audit/status at the root", "fetch('/audit/now'" in au and "fetch('/audit/status'" in au, re.findall(r"fetch\('[^']*audit[^']*'", au))
            for path in ("/runners.json", "/audit/status"):
                r = req(path)
                check(f"{path} at the root answers JSON, not a redirect", r.status_code == 200 and "location" not in r.headers and r.headers["content-type"].startswith("application/json"), (r.status_code, r.headers.get("location")))
            c.cookies.clear(); c.cookies.set(_signin._UI_COOKIE, COOKIE)
            r = c.post("/runners/switch", data={"box": "box-a", "act": "off", "token": "wrong"}, headers={"Origin": BOARD}, follow_redirects=False)
            check("a POST at the root /runners/switch is answered where it is (the token check refuses a wrong token), never moved", r.status_code in (400, 403) and "location" not in r.headers, (r.status_code, r.headers.get("location"), r.text[:80]))

            # a project's page: the shell's address, the old addresses one hop in
            PG = "/projects/alpha?board=main"
            pp = req(PG)
            back = re.findall(r'<p class="pjback"><a href="([^"]*)"', pp.text)
            check("a project page's back link is /projects?board=main", pp.status_code == 200 and back == ["/projects?board=main"], (pp.status_code, back))
            check(f"{PG} is the page itself: 200 html, no redirect, the project's name", pp.status_code == 200 and "location" not in pp.headers and pp.headers["content-type"].startswith("text/html") and re.search(r"<h1>[^<]*lpha[^<]*</h1>", pp.text) is not None, (pp.status_code, pp.headers.get("location")))
            home_links = {a for a in addresses(seen["/closed?board=main"]) if "projects/alpha" in a}
            check("a row's project link on the Closed page of the shell is the project page in the shell", home_links == {PG} or home_links == {PG.replace("&", "&amp;")}, home_links)
            # same_page on a real render, read again as the clock moved on: the stamps a minute later are the only difference it forgives
            late = re.sub(r'(<span class="tip") data-ts="(\d+)" data-tip="[^"]*"', lambda m: f'{m.group(1)} data-ts="{int(m.group(2)) + 61}" data-tip="a minute later"', pp.text)
            late = re.sub(r'(<span id="rendered"[^>]*? title=")[^"]*"', r'\1drawn a minute later"', late)
            check("same_page: a render with its second, minute and drawn-at title a minute later is the same page", late != pp.text and same_page(pp.text, late) and '<span id="rendered"' in pp.text, (late == pp.text, '<span id="rendered"' in pp.text))
            check("same_page: ... and a render with another word on the page is not", not same_page(pp.text, late.replace("</main>", "<p>other</p></main>", 1)) and not same_page(pp.text, pp.text.replace("Alpha", "Alphb", 1)))
            for old in ("/main/projects/alpha", "/main/projects/alpha?board=main"):
                r = req(old)
                check(f"{old} is a 302 to {PG}", r.status_code == 302 and r.headers.get("location") == PG, (r.status_code, r.headers.get("location")))
            hop = req(req("/main/projects/alpha").headers.get("location", ""))      # the old address followed, not PG asked a second time
            check("... which opens the same page as the old address (the old link followed ends on the same bytes) and moves no further", hop.status_code == 200 and "location" not in hop.headers and same_page(hop.text, pp.text))
            check("an old link written whole, as a gbrain page holds it (the board's address and the project's page key), opens that page", (lambda r: r.status_code == 302 and same_page(req(r.headers["location"]).text, pp.text))(req(BOARD + "/main/projects/alpha")))
            for old in ("/main/projects/alpha.html", "/main/projects/alpha/", "/main/routing/projects/alpha.html"):
                r = req(old)
                check(f"{old} is one hop to {PG}", r.status_code == 301 and r.headers.get("location") == PG, (r.status_code, r.headers.get("location")))
            r = req("/projects/alpha")
            check("/projects/alpha with no board named is the old root address: a 302 to / (every board), never to /main/projects/alpha", r.status_code == 302 and r.headers.get("location") == "/", (r.status_code, r.headers.get("location")))
            r = req("/projects/nope?board=main")
            check("a project there is none of is the 404 at the shell's address, and the old address is a hop to it", (r.status_code, r.text) == (404, "no such project") and req("/main/projects/nope").headers.get("location") == "/projects/nope?board=main", (r.status_code, r.text[:60]))
            for q in ("nonesuch", "main,nonesuch"):
                r = req(f"/projects/alpha?board={q}")
                check(f"/projects/alpha?board={q} is the one 404", (r.status_code, r.text) == (404, "not found"), (r.status_code, r.text[:60]))
            old, new = as_bea("/main/projects/alpha"), as_bea(PG)
            check("a signed-in person who is not on this board gets the one 404 at the project page's shell address, byte for byte what /main/projects/alpha gives them", (old.status_code, old.text) == (404, "not found") and (new.status_code, new.text, new.headers.get("content-type")) == (old.status_code, old.text, old.headers.get("content-type")) and "Alpha" not in new.text, (old.status_code, new.status_code, new.text[:100]))
            c.cookies.clear(); c.cookies.set(_signin._UI_COOKIE, COOKIE)
            r = c.post("/main/projects/alpha", follow_redirects=False)
            check("a POST at the old project address is not moved", r.status_code != 302 and "location" not in r.headers, (r.status_code, r.headers.get("location")))
            # an item has one address, `/<board>/items/<key>`, its full view; the older forms are one relative 302 to it
            IT = "/main/items/a1"
            full = req(IT)
            check(f"{IT} answers 200 with the item's full view, no hop", full.status_code == 200 and "location" not in full.headers and 'id="brief-page"' in full.text, (full.status_code, full.headers.get("location")))
            for old in ("/?item=main/a1", "/?board=main&item=main/a1", "/main?item=main/a1", "/main/items/a1/brief", "/main/items/a1/brief?board=main", BOARD + "/main/items/a1/brief",
                        "/items/a1", "/items/a1/brief", "/items/a1/", "/main/items/a1/"):
                r = req(old)
                loc = r.headers.get("location")
                check(f"{old} is one hop to {IT}, its Location a path with no scheme or host (an app that rewrites item links for its own host stays on it)", r.status_code in (301, 302) and loc == IT, (r.status_code, loc))
            r = req("/items/a1?board=main")      # the old root address moves under the prefix with its query as written
            check(f"/items/a1?board=main is one relative hop to {IT}", r.status_code == 302 and r.headers.get("location") == IT + "?board=main", (r.status_code, r.headers.get("location")))
            r = req("/main/items/a1/brief?sent=sent")
            check("an answer notice's code is kept in the hop", r.headers.get("location") == IT + "?sent=sent", r.headers.get("location"))
            r = req("/?item=main/a1", headers={"sec-fetch-dest": "empty"})
            check("a script's fetch of the address the side panel wrote still gets the home (its live update), never the full view", r.status_code == 200 and "location" not in r.headers and 'data-own="main"' in r.text, (r.status_code, r.headers.get("location")))
            r = req("/main/items/a1/brief", headers={"sec-fetch-dest": "empty"})
            check("the side panel's fetch of /brief still gets the article alone", r.status_code == 200 and r.text.startswith("<article"), (r.status_code, r.text[:60]))
            c.cookies.clear()
            r = c.get("/?item=main/a1", follow_redirects=False, headers={"sec-fetch-dest": "document", "accept": "text/html"})
            check("signed out, the older address keeps the item through sign-in", r.status_code == 302 and r.headers.get("location", "").startswith("/ui/login?next=/%3Fitem%3Dmain"), r.headers.get("location"))
            # the chip: an item's page marks no board, keeps none, and the older forms lead there without a `board=`
            def marked(path):
                r = req(path)
                for _hop in range(3):
                    if r.status_code not in (301, 302):
                        break
                    r = req(r.headers["location"])
                nav = re.search(r'<nav class="bchips".*?</nav>', r.text, re.S)
                return re.findall(r'href="([^"]*)" aria-current', nav.group(0)) if nav else None
            check("the home with one board's chip marks it (the checks below are not vacuous)", marked("/?board=main") == ["/?board=main"] and marked("/") == ["/"], (marked("/?board=main"), marked("/")))
            for path in (IT, "/?item=main/a1", "/main/items/a1/brief", "/items/a1"):
                check(f"{path}: the item's page marks no board's chip", marked(path) == ["/"], marked(path))
            check("its links home carry no board: the count cards and Closed go to `/` and `/closed`, the button to `/`, and the script that puts the kept chip on them is there",
                  'href="/?board=main#' not in full.text and 'href="/closed?board=main"' not in full.text and 'href="/#your-move"' in full.text and '<div class="bback"><a class="b" href="/">' in full.text and "getItem('ssScope')" in full.text and "setItem('ssScope'" not in full.text)
            for path, kept in (("/", '""'), ("/?board=main", '"main"'), ("/closed?board=main", '"main"')):
                check(f"{path} keeps its chip for the item's page", f"localStorage.setItem('ssScope',s)}}catch(e){{}}}})({kept})</script>" in req(path).text)
            for bare in ("/?item=a1", "/?item=2467", "/?item=", "/?board=main&item=a1", "/?item=a1&board=main", "/main?item=a1", "/main/?item=a1"):
                r = req(bare)
                check(f"a bare address {bare} is malformed: the one 404 `not found`, no hop, no default board", (r.status_code == 404 and r.text == "not found" and "location" not in r.headers), (bare, r.status_code, r.headers.get("location")))
            for tail in ("/answer-frame", "/watch"):
                r = req("/main/items/a1" + tail)
                check(f"/main/items/a1{tail} is never redirected", "location" not in r.headers and r.status_code != 302, (r.status_code, r.headers.get("location")))
            c.cookies.clear(); c.cookies.set(_signin._UI_COOKIE, COOKIE)
            for tail in ("", "/answer", "/watch"):
                r = c.post("/main/items/a1" + tail, follow_redirects=False)
                check(f"a POST at /main/items/a1{tail} is not redirected to the shell (it is answered where it is)", not str(r.headers.get("location", "")).startswith("/?"), (r.status_code, r.headers.get("location")))
            # an answer sent from no page of the shell returns to the item's page; from the shell's board view, to that view with the board kept
            from stackshot.web import answers as _web_answers
            def answer(back=None):
                c.cookies.clear(); c.cookies.set(_signin._UI_COOKIE, COOKIE)
                return c.post("/main/items/a2/answer", data={"token": _web_answers._answer_token(ADA, "a2"), "text": " ", "act": "comment", **({"back": back} if back else {})}, headers={"Origin": BOARD}, follow_redirects=False)
            r = answer()
            check("an answer with no back address returns to the item's page with its notice", r.status_code == 303 and r.headers.get("location") == "/main/items/a2?sent=empty", (r.status_code, r.headers.get("location")))
            check("... and that address answers 200 with no further hop", (lambda h: h.status_code == 200 and "location" not in h.headers)(req(r.headers.get("location", ""))))
            r = answer("/?board=main")
            to = r.headers.get("location", "")
            back_at = urlsplit(to)
            landed = req(to)
            check("an answer sent from /?board=main lands on `/` of the shell in one hop (the 303), the board kept as the chip (scope=main) and the notice's item", r.status_code == 303 and back_at.path == "/" and "scope=main" in back_at.query and "item=a2" in back_at.query and "sent=empty" in back_at.query and landed.status_code == 200 and "location" not in landed.headers, (r.status_code, to, landed.status_code, landed.headers.get("location")))
            r = req("/main/items/nonesuch")
            check("an item that is none is not turned into a shell address", r.status_code == 404 and "location" not in r.headers, (r.status_code, r.headers.get("location")))
            # the links the pages of the shell draw to an item are its one address
            item_links = {a.replace("&amp;", "&") for page in seen.values() for a in addresses(page) if re.search(r"items/a?\d+(?:[?#]|$)|[?&;]item=", a)}
            check("every link to an item a page of the shell draws is `/<board>/items/<key>`", bool(item_links) and all(re.fullmatch(r"/main/items/a?\d+(#[\w-]+)?", a) for a in item_links), sorted(item_links)[:8])
            # the audits page's findings link the same address
            (T / "state/audit").mkdir(parents=True, exist_ok=True)
            (T / "state/audit/findings-log.jsonl").write_text(json.dumps({"at": time.time() - 60, "source": "run", "id": "board" + "#" + "1", "kind": "stale", "agent": "x", "project": "projects/alpha", "detail": "a finding"}) + "\n", encoding="utf-8")
            found = re.findall(r'<div class="af"><a href="([^"]*)"', req("/audits").text)
            check("the audits page links a finding's item at `/main/items/<n>`", found == ["/main/items/1"], found)
            r = req("/main/projects")
            check("/main/projects is still the one hop to /projects?board=main", r.status_code == 302 and r.headers.get("location") == "/projects?board=main", (r.status_code, r.headers.get("location")))
            kinds = set()
            for page in seen.values():
                kinds |= set(strays(page)[1])
            check("every kind in LATER is drawn by some page of the shell (a line left after its stage moved it fails here)", kinds == set(LATER), sorted(set(LATER) - kinds))

            # the board dropdown is gone from every page: no ▾ menu, no board rows, no menu rules; the account title and chips stay where a page had them, and every page keeps a way to sign out
            def drawn(path):
                r = req(path)
                for _hop in range(3):
                    if r.status_code not in (301, 302):
                        break
                    r = req(r.headers["location"])
                return r
            DROP = ("bsw", "bmenu", "bmi", "bmc", "bmn", "bso", "__bsw")
            for label, path, titled in (("home", "/", True), ("one board", "/?board=main", True), ("item", "/?board=main&item=main/a1", True), ("item's brief page", "/main/items/a1/brief", False), ("project", "/projects/alpha?board=main", False),
                                        ("projects", "/projects?board=main", False), ("search", "/search?q=item", False), ("Closed", "/closed?board=main", True), ("Audits", "/audits", False), ("Runners", "/runners", False)):
                r = drawn(path)
                pg = r.text
                check(f"{label} ({path}): a 200 page", r.status_code == 200 and "<header" in pg, (r.status_code, r.headers.get("location")))
                left = [k for k in DROP if re.search(rf'(?<![\w-]){k}(?![\w-])', pg)]
                check(f"{label}: no board dropdown (no bsw, bmenu, bmi, bmc, bmn, bso or __bsw anywhere in the page, its markup, rules or script)", not left, left)
                check(f"{label}: no ▾ menu and no 'Switch board' text", "&#9662;" not in pg and "<details class=\"bsw" not in pg and "Switch board" not in pg and "Other boards appear here" not in pg)
                check(f"{label}: the page draws no sign-out of its own (no Log out icon button, no confirm dialog; the sala app's account popup signs out)", pg.count('id="logout-open"') == 0 and pg.count('id="logout-dialog"') == 0 and 'action="/ui/logout"' not in pg, pg.count('id="logout-open"'))
                check(f"{label}: no sign-out row of a menu (no button.out, no form.bso)", 'class="bmi out"' not in pg and '<form class="bso"' not in pg)
                if titled:
                    check(f"{label}: the account title and the board chips are still there", 'class="site acct-n"' in pg and 'class="bchips"' in pg, re.findall(r'<(?:p class="site[^>]*|nav class="bchips")', pg))

            # the pages that drew the board's own title (an item's brief, a project, the projects list, the search) draw the shell's header: the account title and the chips, no board-named title, no Log out button
            for label, path in (("item's brief page", "/main/items/a1/brief"), ("project", "/projects/alpha?board=main"), ("projects", "/projects?board=main"), ("search", "/main/search?q=item")):
                pg = drawn(path).text
                check(f"{label} ({path}): the shell's header, the account title and the board chips, with `main` marked (an item's page marks no board), and no board's own title or tag",
                      'class="site acct-n"' in pg and 'class="bchips"' in pg and ('aria-current="page">main</a>' in pg) == (label != "item's brief page") and '<p class="site">' not in pg and 'class="btag"' not in pg and "<h1 class=\"site\"" not in pg,
                      re.findall(r'<(?:p|h1) class="site[^>]*|<nav class="bchips"', pg))
                check(f"{label} ({path}): the chips come with the rule that draws them", "nav.bchips a.bchip{" in pg and "header.top .acct-n" in pg, "nav.bchips a.bchip{" in pg)
                check(f"{label}: no Log out button in the icon group", pg.count('id="logout-open"') == 0 and 'id="theme"' not in pg, pg.count('id="logout-open"'))

            # with the old addresses' redirects off ([web] legacy_redirects), the shell's addresses still answer, the old ones are the one 404
            from stackshot.core import config as _cfgmod
            real_lr = _cfgmod.web_legacy_redirects
            _cfgmod.web_legacy_redirects = lambda: False
            try:
                for v in ("/projects", "/closed", "/projects/alpha"):
                    check(f"with legacy_redirects off, {v}?board=main answers 200", req(f"{v}?board=main").status_code == 200, req(f"{v}?board=main").status_code)
                check("... and the account pages /audits and /runners answer 200 as ever (they are no old address)", all(req(v).status_code == 200 for v in ("/audits", "/runners")), [req(v).status_code for v in ("/audits", "/runners")])
                check("... and an old root address such as /projects is the 404", req("/projects").status_code == 404, req("/projects").status_code)
            finally:
                _cfgmod.web_legacy_redirects = real_lr

        # a board served at the root (no path prefix) has the item's own page at /items/<key> (nothing moves it to the shell's home): it draws the same header
        _ui.PREFIX = ""
        try:
            with _page_files.whole(TestClient(app, base_url=BOARD, raise_server_exceptions=False)) as c3:
                c3.cookies.set(_signin._UI_COOKIE, COOKIE)
                pg = c3.get("/items/a1", follow_redirects=False)
                check("on a server with no path prefix /items/<key> goes to the item's one address too", pg.status_code == 302 and pg.headers.get("location") == "/main/items/a1", (pg.status_code, pg.headers.get("location")))
                pg = c3.get("/main/items/a1", follow_redirects=False)
                check("... which that server answers itself with the full view", pg.status_code == 200 and 'id="brief-page"' in pg.text and "location" not in pg.headers, (pg.status_code, pg.headers.get("location"), pg.text[:60]))
        finally:
            _ui.PREFIX = "/main"

        # a server that offers no shell keeps its own addresses
        from stackshot.web.routes import my_boards as _mb, my_boards_links as _mbl
        real = _mb.enabled
        _mb.enabled = _mbl.enabled = lambda: False      # both: the link helpers and the redirects read `enabled` of their own module
        from stackshot.web.ui import render_chrome as _rc      # the audit script is filled with the prefix at import: as a server under /main has it
        filled, _rc.PREFIX, _rc._AUDIT_JS = (_rc.PREFIX, _rc._AUDIT_JS), "/main", _rc._AUDIT_JS.replace(_rc.PREFIX + "/audit/", "/main/audit/")
        try:
            with _page_files.whole(TestClient(_webapp.BoardAddress(app, "/main"), base_url=BOARD, raise_server_exceptions=False)) as c2:
                c2.cookies.set(_signin._UI_COOKIE, COOKIE)
                r = c2.get("/main/audits", follow_redirects=False)
                check("with no shell, /main/audits is the page itself and the sidebar's link is /main/audits", r.status_code == 200 and "location" not in r.headers, (r.status_code, r.headers.get("location")))
                home = c2.get("/main/", follow_redirects=False)
                check("... and the board's own home links /main/audits", home.status_code == 200 and 'href="/main/audits"' in home.text and "/audits?board=" not in home.text, (home.status_code, re.findall(r'href="[^"]*audits[^"]*"', home.text)[:4]))
                check("... and a project page is /main/projects/alpha, its link on the home too, with no board in the address", c2.get("/main/projects/alpha", follow_redirects=False).status_code == 200 and 'href="/main/projects/alpha"' in home.text and "projects/alpha?board=" not in home.text, re.findall(r'href="[^"]*projects/alpha[^"]*"', home.text)[:4])
                for v in ("runners", "audits"):
                    pg = c2.get(f"/main/{v}", follow_redirects=False)
                    check(f"with no shell, /main/{v} keeps the board's own header (its title and ▾-less site link) and no chips", pg.status_code == 200 and "location" not in pg.headers and 'class="bchips"' not in pg.text and 'class="site acct-n"' not in pg.text and '<p class="site">' in pg.text, (pg.status_code, re.findall(r'<p class="site[^>]*', pg.text)))
                for path in ("/main/", "/main/projects/alpha", "/main/items/a1"):
                    pg = c2.get(path, follow_redirects=False)
                    check(f"with no shell, {path} still draws the board's site title and no dropdown or sign-out button", pg.status_code == 200 and '<header class="top">' in pg.text and re.search(r'<(?:p|h1) class="site', pg.text) is not None
                          and 'class="bsw"' not in pg.text and 'class="bmenu"' not in pg.text and 'id="logout-open"' not in pg.text, (path, pg.status_code, re.findall(r'<(?:p|h1) class="site[^>]*', pg.text)))
                for label, path in (("item's brief page", "/main/items/a1/brief"), ("project", "/main/projects/alpha"), ("projects", "/main/projects"), ("search", "/main/search?q=item"), ("item", "/main/items/a1")):
                    pg = c2.get(path, follow_redirects=False)
                    check(f"with no shell, the {label} ({path}) keeps the board's own title and no chips, no account title", pg.status_code == 200 and re.search(r'<(?:p|h1) class="site"><a href="[^"]*"><img', pg.text) is not None
                          and 'class="bchips"' not in pg.text and 'class="site acct-n"' not in pg.text and 'id="logout-open"' not in pg.text, (path, pg.status_code, re.findall(r'<(?:p|h1) class="site[^>]*', pg.text)))
                check("... and its Disable form posts to /main/runners/switch", 'action="/main/runners/switch"' in c2.get("/main/runners", follow_redirects=False).text)
                check("... and its audit script posts to /main/audit/now", "fetch('/main/audit/now'" in c2.get("/main/audits", follow_redirects=False).text)
                ri = c2.get("/main/items/a1", follow_redirects=False)
                check("with no shell, an item's page is the page itself at /main/items/a1 (no redirect), and the home links it there", ri.status_code == 200 and "location" not in ri.headers and 'href="/main/items/a1"' in home.text.replace("&amp;", "&") + c2.get("/main/", follow_redirects=False).text, (ri.status_code, ri.headers.get("location")))
        finally:
            _mb.enabled = _mbl.enabled = real
            _rc.PREFIX, _rc._AUDIT_JS = filled
    finally:
        _ui.PREFIX = ""

    print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.exit(1 if fails else 0)



def part_one_shell_frame():
    """Scenario test for the canvas in the `/` shell (stackshot/web/routes/my_boards.py `canvas_redirect`, `root`; web/routes/canvas.py; web/ui/canvas.py `shell`) — one made-up board whose server names it in its
address (`[web] path_prefix`, the prefix is `/main`), its one member, a temp folder, the routes through Starlette's test client, no live store, no network.

The canvas page opens inside the `/` shell: `/?board=<board>&canvas=<n>` (`&v=<version id>` for a version) draws the canvas bar and ONE frame whose address is the existing raw path, `/<board>/canvas/<n>/raw`, sandboxed with
`allow-scripts` and nothing else. The old shell address `/<board>/canvas/<n>` (and `/versions/<id>`) is one 302 to it. The isolation is the one tests/shared_pages_scenario.py holds: this suite adds the shell view and the hop.

Covers:
  * the old address is one 302 to `/?board=<board>&canvas=<n>`, which answers 200 and moves no further (no loop); a version's address goes to `&v=<id>`; the board name is url-encoded in the target;
  * the shell view is a 200 page with exactly one frame, `sandbox="allow-scripts"`, its address the raw path; it carries no canvas page policy, no `allow-same-origin` anywhere, none of the stored page's text, and
    every link of its bar is the shell's address (the frame's raw address and the revision address are the board's, as they were);
  * the raw page, its revision, the JSON route and a POST are never redirected; the raw answer still carries the exact page policy, SAMEORIGIN, nosniff, no referrer, no cache, and no cookie;
  * a canvas there is none of, a version there is none of, a malformed number, a board the person is not on and a board there is none of are the one 404 the old address gives, byte for byte;
  * the link under an item's canvas in its brief is the shell's address; a server that offers no shell keeps the canvas page at the old address and links it there.

    tests/run-suite root_shell        → exit 0 / 1"""
    import asyncio, json, logging, os, pathlib, re, subprocess, sys, time
    from urllib.parse import urlsplit

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _page_files, _scratch, _instance
    sys.path.insert(0, STACK)
    tmp = _scratch.mkdtemp(prefix="one-shell-canvas-"); T = pathlib.Path(tmp)
    BOARD = "https://board.example.invalid"
    ADA, BEA = "ada@example.invalid", "bea@example.invalid"
    MEMBERS = T / "members.json"
    SECRET = "[masked secret]" + "s" * 32
    MEMBERS.write_text(json.dumps({"ada": {"boards": ["main"], "emails": [ADA]}, "bea": {"boards": ["barn"], "emails": [BEA]}}), encoding="utf-8")      # bea is on the front door's list, on another board only
    (T / "secrets").mkdir()
    (T / "secrets/identity").write_text(SECRET)
    (T / "secrets/main-token").write_text("token-main-" + "t" * 40)
    for f in (T / "secrets").iterdir():
        f.chmod(0o600)

    toml = _instance.apply(_instance.base_toml())
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml = _instance.set_person(toml, "ada")
    for pat, rep in ((r'(?m)^prefixes = .*$', 'prefixes = ["[work] "]'), (r'(?m)^board_url = "[^"]*"', f'board_url = "{BOARD}"'), (r'(?m)^base_url = "[^"]*"', f'base_url = "{BOARD}"'),
                     (r'(?m)^emails = \[[^\]]*\]', f'emails = ["{ADA}"]'), (r'(?m)^ui_open = true', 'ui_open = false'), (r'(?m)^panel = true', 'panel = true')):
        toml, n = re.subn(pat, rep, toml); assert n == 1, pat
    SHELL_TOML = f'''
[behind_frontdoor]
members_file = "{MEMBERS}"
board_name = "main"
identity_secret_file = "{tmp}/secrets/identity"

[frontdoor]
identity_header = "x-forwarded-user"
identity_secret_file = "{tmp}/secrets/identity"
members_file = "{MEMBERS}"

[[frontdoor.backends]]
name = "main"
url = "http://127.0.0.1:8010/mcp"
token_file = "{tmp}/secrets/main-token"
'''
    (T / "stackshot.toml").write_text(toml + SHELL_TOML, encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/a", "fleet/a", "state/anchors", "brain/projects", "touch"): (T / d).mkdir(parents=True)
    BUILD_S = "00000000-0000-4000-8000-000000000001"
    now = time.time(); H = 3600; D = 86400
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "box-a", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({BUILD_S: {"name": "alpha-build", "machine": "a", "seen": now}}))
    (T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "work", "tags": [], "type": "project", "session": "alpha-build",
        "agents": {"alpha-build": "builds it"}, "back_agents": {"alpha-build": "builds it"}, "status": "active", "board": [], "board_open": 0}}}))
    (T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")


    def item(i, subject, age, **meta):
        meta = {"owner": BUILD_S, "project": "projects/alpha", **meta}
        (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": subject, "description": "- A fixture item.", "status": "open", "updated": now - age, "state_updated": now - age,
                                                        "confirmed": now - age, "metadata": meta}))


    item(1, "[work] main agent job", 3 * H, mover="alpha-build", next="alpha-build: build it")
    item(2, "[work] main decision", 6 * D, needs=["decision"], ask="Decide: decide the main thing? · Recommend: yes · Stakes: low · By: Mon", next="ada: decide the main thing")
    item(4, "[work] main blocked", 2 * D, after=["a1"], next="alpha-build: continue once a1 is done")
    (T / "store/a/7.json").write_text(json.dumps({"id": "7", "subject": "[work] main shipped", "description": "- A fixture item.", "status": "completed", "updated": now - 2 * D, "state_updated": now - 2 * D,
                                                  "confirmed": now - 2 * D, "metadata": {"owner": BUILD_S, "project": "projects/alpha", "outcome": "done", "reason": "the thing shipped", "needs": []}}))
    (T / "store/next-id").write_text("40"); (T / "store/anchors.json").write_text("{}")
    git = lambda *a: subprocess.run(["git", "-C", f"{tmp}/store", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)
    git("init", "-q"); git("add", "-A"); git("commit", "-q", "-m", "fixture")
    logging.disable(logging.INFO)
    fails, ran = [], []


    def check(name, cond, got=None):
        ran.append(name)
        if not cond:
            fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:1500]}" if got is not None else ""), flush=True)


    from starlette.testclient import TestClient

    from stackshot.web import server, all_boards as _ab, home_rows as _rows, publish as _web_publish, app as _webapp, ui as _ui
    from stackshot.core import board_names as _bn
    from stackshot.service import store as _svcstore, writes as _writes, landed as _ldsvc
    from stackshot.web.auth import signin as _signin
    from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route
    from stackshot.audit import audit as _audit, audit_overview as _ov
    from stackshot.web import runners as _runners

    _web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
    _signin._ui_client_id = lambda: "test-client"
    _signin._auth_mode = lambda: "google"
    with _writes.ITEM_LOCK:
        for k in ("1", "2", "4", "7"):
            _writes.save(f"a{k}", _svcstore._load(f"a{k}"))
    _ldsvc.record("a7", now - 2 * D, "done", by="alpha-build", project="projects/alpha")

    # The admin's sidebar draws its Audit and Runners cards only where the audit and the runners are on, which here they are by the fake that stands for their last reading.
    _audit.status = lambda *a, **k: {"enabled": True, "running": False, "last": None}
    _ov.card = lambda *a, **k: {"groups": [], "note": ""}
    _runners.enabled = lambda: True
    _runners.peek = lambda: {"ts": time.time(), "runners": [{"name": "r1"}], "failed": [], "errors": {}}
    _runners.counts = lambda snap: [{"box": "box-a", "online": 1, "active": 0, "state": "idle"}]
    _runners.card_total = lambda c: {"cls": "", "text": "0/1"}


    # ---- the canvases: imported through the service's own import (the store is the state folder's, outside the item store)
    import base64, hashlib
    from stackshot.core import config as _cfg
    from stackshot.service import canvas as _canvas
    from stackshot.web import canvas_guard as _guard
    from stackshot.web.routes import my_boards as _mb, my_boards_links as _mbl

    _cfg.CFG.setdefault("canvas", {})["import"] = True
    WORD = "storedcanvasword"
    PAGE = f'<!doctype html><title>Plan</title><body>{WORD}<script>1</script></body>'.encode()
    OLD1 = b'<!doctype html><title>Plan</title><body>firstversionword</body>'
    V1 = "20261101T080000.000001Z"
    T0 = 1790000000.25


    def put(content, number, version=None, modified=T0, **more):
        st, out = _canvas.post("testbox", {"number": number, "version": version, "content": base64.b64encode(content).decode(), "bytes": len(content),
                                           "sha256": hashlib.sha256(content).hexdigest(), "modified": modified, **more})
        assert st == 200, (st, out)


    put(OLD1, 7, V1, modified=T0 - 200)
    put(PAGE, 7, title="Release plan", item="a1")
    app = server.mcp.http_app()
    COOKIE = _signin._ui_sign(json.dumps({"email": ADA, "exp": time.time() + 3600}))
    COOKIE_BEA = _signin._ui_sign(json.dumps({"email": BEA, "exp": time.time() + 3600}))
    SHELL = "/?board=main&canvas=7"
    FRAME = {"sec-fetch-mode": "cors"}      # a script or a frame (not a page opened by a person): the plain 401
    NAV = {"accept": "text/html", "sec-fetch-mode": "navigate", "sec-fetch-dest": "document"}
    unesc = lambda s: s.replace("&amp;", "&")
    try:
        _ui.PREFIX = "/main"
        with _page_files.whole(TestClient(_webapp.BoardAddress(app, "/main"), base_url=BOARD, raise_server_exceptions=False)) as c:
            def req(path, who=COOKIE, method="GET", **kw):
                c.cookies.clear()
                if who:
                    c.cookies.set(_signin._UI_COOKIE, who)
                return c.request(method, path, follow_redirects=False, **kw)

            _ab.clear(); _rows.clear()
            # (a) the old address: one hop in, never a second
            r = req("/main/canvas/7")
            check(f"/main/canvas/7 is one 302 to {SHELL}", r.status_code == 302 and r.headers.get("location") == SHELL, (r.status_code, r.headers.get("location")))
            hop = req(r.headers.get("location", "/"))
            check("... which answers 200, an html page, and moves no further (no loop)", hop.status_code == 200 and "location" not in hop.headers and hop.headers["content-type"].startswith("text/html"), (hop.status_code, hop.headers.get("location")))
            for old in ("/main/canvas/7?x=1", BOARD + "/main/canvas/7"):
                r2 = req(old)
                check(f"{old} is the same one hop", r2.status_code == 302 and r2.headers.get("location") == SHELL, (r2.status_code, r2.headers.get("location")))
            r = req(f"/main/canvas/7/versions/{V1}")
            check("(e) a version's address is one 302 with &v=<id>", r.status_code == 302 and r.headers.get("location") == f"{SHELL}&v={V1}", (r.status_code, r.headers.get("location")))
            check("... which answers 200 and moves no further", (lambda h: h.status_code == 200 and "location" not in h.headers)(req(r.headers.get("location", "/"))))
            real_name = _mb.own_name
            _mb.own_name = _mbl.own_name = lambda: "x y&z"      # the link helpers read `own_name` of their own module, so both are set
            try:
                check("the board value of the target is url-encoded", _mb.canvas_at(7) == "/?board=x%20y%26z&canvas=7" and _mb.canvas_at(7, V1) == f"/?board=x%20y%26z&canvas=7&v={V1}", _mb.canvas_at(7))
            finally:
                _mb.own_name = _mbl.own_name = real_name
            r = req("/main/canvas/7", method="HEAD")
            check("a HEAD of the old address is the same hop", r.status_code == 302 and r.headers.get("location") == SHELL, (r.status_code, r.headers.get("location")))

            # (b) the shell view: one sandboxed frame at the raw path, no page policy, nothing of the stored page
            v = req(SHELL)
            frames = re.findall(r"<iframe\b[^>]*>", v.text)
            attrs = dict(re.findall(r'([a-z-]+)="([^"]*)"', frames[0])) if len(frames) == 1 else {}
            check("the shell view answers 200 html with exactly one frame", v.status_code == 200 and v.headers["content-type"].startswith("text/html") and len(frames) == 1, (v.status_code, frames))
            check("... whose sandbox is exactly allow-scripts and whose address is the raw path", attrs.get("sandbox") == "allow-scripts" and attrs.get("src") == "/main/canvas/7/raw", attrs)
            csp = v.headers.get("content-security-policy", "")
            check("... which carries neither the canvas page policy nor the canvas shell policy, and no sandbox directive", csp not in (_guard.PAGE_CSP, _guard.SHELL_CSP) and "sandbox" not in csp and "default-src 'none'" not in csp, csp)
            check("... and no allow-same-origin anywhere in the page or its headers", "allow-same-origin" not in v.text and "allow-same-origin" not in str(dict(v.headers)))
            check("... nothing of the stored page is written into it", WORD not in v.text and "<script>1</script>" not in v.text)
            check("... it is never cached (as a page of the board it renews the sign-in like every other; only the raw page sets none)", v.headers.get("cache-control") == "no-store", dict(v.headers))
            check("... the bar names the canvas by number and title", "Release plan" in v.text and "7" in v.text)
            links = [unesc(a) for a in re.findall(r'<a\b[^>]*\bhref="([^"]*)"', v.text)]
            check("every link of the bar is the shell's address: the board, the item, each version", "/?board=main" in links and "/main/items/a1" in links and f"{SHELL}&v={V1}" in links, links)
            check("... and none is a /main/canvas address", not [a for a in links if "/canvas/" in a], links)
            check("the revision poll still asks the board's own revision address", 'data-url="/main/canvas/7/revision"' in v.text, re.findall(r'data-url="[^"]*"', v.text))
            vv = req(f"{SHELL}&v={V1}")
            fv = re.findall(r"<iframe\b[^>]*>", vv.text)
            check("a version in the shell: one sandboxed frame at the version's raw path, no newer-revision bar, a link back to the current page",
                  vv.status_code == 200 and len(fv) == 1 and 'sandbox="allow-scripts"' in fv[0] and f'src="/main/canvas/7/versions/{V1}/raw"' in fv[0] and 'id="cv-new"' not in vv.text and f'href="{SHELL}"' in unesc(vv.text), (vv.status_code, fv))
            check("the view carries the frame guard's header and nothing wider", "frame-ancestors 'self'" in csp and v.headers.get("x-frame-options") == "SAMEORIGIN", (csp, v.headers.get("x-frame-options")))

            # (c) the page, its revision and the JSON are the board's own and never move; neither does a POST
            for path in ("/main/canvas/7/raw", f"/main/canvas/7/versions/{V1}/raw", "/main/canvas/7/revision", "/main/canvas/7/raw?theme=dark&fit=1&decide=1"):
                r = req(path)
                check(f"{path} is never redirected", r.status_code == 200 and "location" not in r.headers, (r.status_code, r.headers.get("location")))
            for who in (COOKIE, None):
                r = req("/client/canvases/7", who)
                check("the JSON route is never redirected", "location" not in r.headers and r.status_code != 302, (r.status_code, r.headers.get("location")))
            r = req("/main/canvas/7", method="POST")
            check("a POST at the old address is not redirected (405 as ever)", r.status_code == 405 and "location" not in r.headers, (r.status_code, r.headers.get("location")))
            r = req("/main/canvas/7/raw", method="POST")
            check("a POST at the raw address is not redirected", r.status_code == 405 and "location" not in r.headers, (r.status_code, r.headers.get("location")))
            r = req("/main/canvas/7/raw", None, headers=FRAME)
            check("the raw address signed out is the plain 401 it was, no sign-in hop", r.status_code == 401 and "location" not in r.headers, (r.status_code, r.headers.get("location")))
            r = req("/main/canvas/7", None, headers=NAV)
            check("the old address signed out in a browser is the sign-in", r.status_code == 302 and r.headers.get("location", "").startswith("/ui/login"), (r.status_code, r.headers.get("location")))

            # (d) the raw page keeps the isolation of tests/shared_pages_scenario.py
            raw = req("/main/canvas/7/raw")
            got = {k: raw.headers.get_list(k) for k in ("content-security-policy", "x-frame-options", "x-content-type-options", "referrer-policy", "cache-control")}
            want = {"content-security-policy": [_guard.PAGE_CSP], "x-frame-options": ["SAMEORIGIN"], "x-content-type-options": ["nosniff"], "referrer-policy": ["no-referrer"], "cache-control": ["no-store"]}
            check("the raw answer carries the exact page policy, SAMEORIGIN, nosniff, no referrer, no cache, once each", got == want, got)
            check("... sets no cookie and holds the stored page", "set-cookie" not in raw.headers and WORD in raw.text)
            check("the page policy is the sandboxed one (scripts only, framed by the board only)", _guard.PAGE_CSP.startswith("sandbox allow-scripts;") and "frame-ancestors 'self'" in _guard.PAGE_CSP and "allow-same-origin" not in _guard.PAGE_CSP)
            red = req("/main/canvas/7")
            check("the redirect itself leaves with the canvas guard's headers like any answer under /canvas", red.headers.get("x-frame-options") == "SAMEORIGIN" and red.headers.get("x-content-type-options") == "nosniff" and "set-cookie" not in red.headers, dict(red.headers))

            # (f) nothing new is told: a canvas, a version, a number or a board that is none, and a person not on the board
            for old, new in (("/main/canvas/99", "/?board=main&canvas=99"), ("/main/canvas/7/versions/20261101T080000.000009Z", f"{SHELL}&v=20261101T080000.000009Z"),
                             ("/main/canvas/007", "/?board=main&canvas=007"), ("/main/canvas/abc", "/?board=main&canvas=abc"), ("/main/canvas/7/versions/x", f"{SHELL}&v=x")):
                a, b = req(old), req(new)
                check(f"{new} gives the one 404 {old} gives, byte for byte", a.status_code == 404 == b.status_code and a.text == b.text == "not found" and "location" not in a.headers, (a.status_code, a.text[:60], b.status_code, b.text[:60]))
            for q in ("/?board=nonesuch&canvas=7", "/?board=main,nonesuch&canvas=7", "/?canvas=7"):
                r = req(q)
                check(f"{q} is the one 404", (r.status_code, r.text) == (404, "not found"), (r.status_code, r.text[:60]))
            old, new = req("/main/canvas/7", COOKIE_BEA), req(SHELL, COOKIE_BEA)
            check("a signed-in person who is not on the board gets the one 404 at both addresses", (old.status_code, old.text) == (404, "not found") and (new.status_code, new.text) == (404, "not found") and WORD not in new.text and "Release plan" not in new.text, (old.status_code, new.status_code, new.text[:80]))
            # a board of the person's that another server holds (bea is on `side` only): the shell sends her to that board's own address, which draws the page there and never sends her back
            for q, want in (("/?board=barn&canvas=7", "/barn/canvas/7?at=board"), (f"/?board=barn&canvas=7&v={V1}", f"/barn/canvas/7/versions/{V1}?at=board"), ("/?board=barn&canvas=99", "/barn/canvas/99?at=board")):
                r = req(q, COOKIE_BEA)
                check(f"{q} for a member of that board is one 302 to {want}", r.status_code == 302 and r.headers.get("location") == want, (r.status_code, r.headers.get("location")))
            for q in ("/?board=barn&canvas=abc", "/?board=barn&canvas=007", f"/?board=barn&canvas=7&v=x", "/?board=barn&canvas="):
                r = req(q, COOKIE_BEA)
                check(f"{q} for a member of that board is the one 404", (r.status_code, r.text) == (404, "not found"), (r.status_code, r.text[:60], r.headers.get("location")))
            r = req("/?board=barn&canvas=7")
            check("another board's canvas is the one 404 for a person who is not on that board", (r.status_code, r.text) == (404, "not found"), (r.status_code, r.headers.get("location")))
            r = req("/main/canvas/7?at=board")
            check("the mark `at=board` at this board's own address draws the shell there: 200, one frame, no redirect", r.status_code == 200 and "location" not in r.headers and r.text.count("<iframe") == 1, (r.status_code, r.headers.get("location")))
            r = req("/main/canvas/99?at=board")
            check("... and a canvas the store lacks is the one 404 there", (r.status_code, r.text) == (404, "not found"), (r.status_code, r.text[:60]))
            r = req(SHELL, None, headers=NAV)
            check("signed out in a browser, the shell view is the sign-in", r.status_code == 302 and r.headers.get("location", "").startswith("/ui/login"), (r.status_code, r.headers.get("location")))
            r = req(SHELL, None, headers={"sec-fetch-mode": "cors"})
            check("signed out and not a browser, the shell view is a 401 that holds nothing of the canvas", r.status_code == 401 and "Release plan" not in r.text, (r.status_code, r.text[:80]))

            # the link under an item's canvas in its brief, drawn by the shell's server, opens the shell view
            b = req("/main/items/a1")
            opens = [unesc(a) for a in re.findall(r'class="bcanvas-open" href="([^"]*)"', b.text)]
            check("the link under the item's canvas in its brief is the shell's address", b.status_code == 200 and opens == [SHELL], (b.status_code, opens))
            check("... and the brief's frame is still the sandboxed raw address", re.search(r'<iframe sandbox="allow-scripts" src="/main/canvas/7/raw\?v=', b.text) is not None, b.text[:300])

        # a server that offers no shell keeps the canvas page at its old address
        real = _mb.enabled
        _mb.enabled = _mbl.enabled = lambda: False      # both: the link helpers and the redirects read `enabled` of their own module
        from stackshot.web.ui import render_chrome as _rc      # the audit script is filled with the prefix at import: as a server under /main has it
        filled, _rc.PREFIX, _rc._AUDIT_JS = (_rc.PREFIX, _rc._AUDIT_JS), "/main", _rc._AUDIT_JS.replace(_rc.PREFIX + "/audit/", "/main/audit/")
        try:
            with _page_files.whole(TestClient(_webapp.BoardAddress(app, "/main"), base_url=BOARD, raise_server_exceptions=False)) as c2:
                c2.cookies.set(_signin._UI_COOKIE, COOKIE)
                r = c2.get("/main/canvas/7", follow_redirects=False)
                fr = re.findall(r"<iframe\b[^>]*>", r.text)
                check("with no shell, /main/canvas/7 is the canvas page itself (200, no redirect) with its one sandboxed frame", r.status_code == 200 and "location" not in r.headers and len(fr) == 1 and 'sandbox="allow-scripts"' in fr[0], (r.status_code, r.headers.get("location"), fr))
                check("... and its bar links the old addresses", 'href="/main/canvas/7/versions/' in r.text and "/?board=" not in r.text, re.findall(r'href="[^"]*"', r.text)[:6])
                b = c2.get("/main/items/a1/brief", follow_redirects=False)
                check("... and the brief's link is /main/canvas/7", 'class="bcanvas-open" href="/main/canvas/7"' in b.text, re.findall(r'class="bcanvas-open" href="[^"]*"', b.text))
        finally:
            _mb.enabled = _mbl.enabled = real
            _rc.PREFIX, _rc._AUDIT_JS = filled
    finally:
        _ui.PREFIX = ""

    print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.exit(1 if fails else 0)


_parts.main(__file__, "root_shell", [("my_boards", part_my_boards, []), ("one_shell_links", part_one_shell_links, []), ("one_shell_frame", part_one_shell_frame, [])])
