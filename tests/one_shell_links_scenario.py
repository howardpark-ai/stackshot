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

    tests/run-suite one_shell_links        → exit 0 / 1"""
import asyncio, json, logging, os, pathlib, re, subprocess, sys, time
from urllib.parse import urlsplit

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
sys.path.insert(0, STACK)
tmp = _scratch.mkdtemp(prefix="one-shell-links-"); T = pathlib.Path(tmp)
BOARD = "https://board.example.invalid"
ADA, BEA = "ada@example.invalid", "bea@example.invalid"
MEMBERS = T / "members.json"
SECRET = "[masked secret]" + "s" * 32
MEMBERS.write_text(json.dumps({"ada": {"boards": ["main"], "emails": [ADA]}, "bea": {"boards": ["side"], "emails": [BEA]}}), encoding="utf-8")      # bea is on the front door's list, on another board only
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
    "item": (re.compile(r"^/main/items/[^/?#]+/"), "an item's answer, watch, brief and file addresses, which the panel and the forms use and which are never redirected (an item's page itself is the shell's `/?board=<board>&item=<key>`, so it is not here)"),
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
    with TestClient(_webapp.BoardAddress(app, "/main"), base_url=BOARD, raise_server_exceptions=False) as c:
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
        check("a member still gets the page at all three (200)", all(req(f"{v}").status_code == 200 for v in ("/audits", "/runners")) and req("/projects?board=main").status_code == 200)

        # the pages the sidebar opens draw their own links to each other in the shell too: the count cards, the sidebar, the back link
        for v in ("/projects",):
            pg = req(f"{v}?board=main").text
            own = [a for a in addresses(pg) if re.match(r"/main/(?:audits|runners|projects)(?:[?#]|$)", a)]
            check(f"{v}?board=main links no /main/audits, /main/runners or /main/projects", not own, own[:6])
            cards = re.findall(r'<a class="hcard[^"]*" href="([^"]*)"', pg)
            check(f"{v}?board=main: its count cards go to the shell's home and Closed page, never /main/", cards and all(a.startswith(("/?board=main", "/closed?board=main")) for a in cards), cards)

        # every page of the shell that keeps the chips carries the CSS that draws them (a chip row with no rule is one run of unstyled text)
        for path in ("/?board=main", "/closed?board=main", "/projects?board=main", "/projects/alpha?board=main", "/?board=main&item=a1"):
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
        # an item's page: the shell's address, one hop in, never a second
        IT = "/?item=main/a1"
        check("the checker flags an item's page link on a page of the shell", strays('<a href="/main/items/a1">x</a><a href="/main/items/a1?sent=sent">y</a>')[0] == ["/main/items/a1", "/main/items/a1?sent=sent"], strays('<a href="/main/items/a1">x</a>'))
        r = req("/main/items/a1")
        check(f"/main/items/a1 is one 302 to {IT}", r.status_code == 302 and r.headers.get("location") == IT, (r.status_code, r.headers.get("location")))
        hop = req(r.headers.get("location", ""))
        check("... which answers 200, an html page of the shell, and moves no further (no loop, no second hop)", hop.status_code == 200 and "location" not in hop.headers and hop.headers["content-type"].startswith("text/html"), (hop.status_code, hop.headers.get("location")))
        for old in ("/main/items/a1?board=main", BOARD + "/main/items/a1"):
            r = req(old)
            check(f"{old} is the same one hop", r.status_code == 302 and r.headers.get("location") == IT, (r.status_code, r.headers.get("location")))
        r = req("/main/items/a1?sent=sent")
        check("an answer notice's address (?sent=) is kept in the one hop: the item and the code, no board as the chip", r.status_code == 302 and r.headers.get("location") == "/?sent=sent&item=main/a1", (r.status_code, r.headers.get("location")))
        check("... and that address answers 200 with no further hop", (lambda h: h.status_code == 200 and "location" not in h.headers)(req(r.headers.get("location", ""))))
        # the chip: an item's address (the canonical one and both old forms) draws the chip row of `/`; only a `?board=` the person writes changes it
        def chips_of(path):
            m = re.search(r'<nav class="bchips".*?</nav>', req(path).text, re.S)
            return m.group(0) if m else None
        plain = chips_of("/")
        check("the chip row of `/` is there to compare (the check below is not vacuous)", bool(plain) and plain != chips_of("/?board=main"), (plain, chips_of("/?board=main")))
        r = req("/items/a1")
        trail = [r.headers.get("location")]
        while r.status_code in (301, 302) and len(trail) < 4:
            r = req(trail[-1]); trail.append(r.headers.get("location"))
        check("the root's /items/a1 opens the item (it was a drop to `/`): it ends at the canonical address in at most the legacy hop and one more", trail[-2] == IT and trail[-1] is None and len(trail) <= 3, trail)
        check("no hop of any old item address carries a `board=`", not any("board=" in str(h) for h in trail) and "board=" not in str(req("/main/items/a1").headers.get("location")), trail)
        for label, path in (("canonical", IT), ("/main/items/a1", "/main/items/a1"), ("the root's /items/a1", "/items/a1")):
            end = path
            for _ in range(3):
                got = req(end)
                if got.status_code not in (301, 302): break
                end = got.headers["location"]
            check(f"{label}: chips after opening the item are the chips before (all boards, none picked)", got.status_code == 200 and chips_of(end) == plain, (end, got.status_code))
        check("an explicit ?board=main in the address still sets the chip", chips_of("/?board=main&item=a1") != plain and chips_of("/?board=main&item=a1") == chips_of("/?board=main"), chips_of("/?board=main&item=a1"))
        for tail in ("/brief", "/answer-frame", "/watch"):
            r = req("/main/items/a1" + tail)
            check(f"/main/items/a1{tail} is never redirected", "location" not in r.headers and r.status_code != 302, (r.status_code, r.headers.get("location")))
        c.cookies.clear(); c.cookies.set(_signin._UI_COOKIE, COOKIE)
        for tail in ("", "/answer", "/watch"):
            r = c.post("/main/items/a1" + tail, follow_redirects=False)
            check(f"a POST at /main/items/a1{tail} is not redirected to the shell (it is answered where it is)", not str(r.headers.get("location", "")).startswith("/?"), (r.status_code, r.headers.get("location")))
        # an answer sent from the item's old page, or from the shell's board view, comes back into the shell with the board kept as the chip
        from stackshot.web import answers as _web_answers
        def answer(back=None):
            c.cookies.clear(); c.cookies.set(_signin._UI_COOKIE, COOKIE)
            return c.post("/main/items/a2/answer", data={"token": _web_answers._answer_token(ADA, "a2"), "text": " ", "act": "comment", **({"back": back} if back else {})}, headers={"Origin": BOARD}, follow_redirects=False)
        r = answer()
        check("an answer with no back address returns to the shell in one hop, the item named and the board as the chip", r.status_code == 303 and r.headers.get("location") == "/?sent=empty&item=a2&scope=main", (r.status_code, r.headers.get("location")))
        check("... and that address answers 200 with no further hop", (lambda h: h.status_code == 200 and "location" not in h.headers)(req(r.headers.get("location", ""))))
        r = answer("/?board=main")
        to = r.headers.get("location", "")
        back_at = urlsplit(to)
        landed = req(to)
        check("an answer sent from /?board=main lands on `/` of the shell in one hop (the 303), the board kept as the chip (scope=main) and the notice's item", r.status_code == 303 and back_at.path == "/" and "scope=main" in back_at.query and "item=a2" in back_at.query and "sent=empty" in back_at.query and landed.status_code == 200 and "location" not in landed.headers, (r.status_code, to, landed.status_code, landed.headers.get("location")))
        r = req("/main/items/nonesuch")
        check("an item that is none is not turned into a shell address", not str(r.headers.get("location", "")).startswith("/?"), (r.status_code, r.headers.get("location")))
        # the links the pages of the shell draw to an item are the shell's address, not the board's page
        item_links = {a.replace("&amp;", "&") for page in seen.values() for a in addresses(page) if re.search(r"items/a?\d+(?:[?#]|$)|[?&;]item=", a)}
        check("every link to an item a page of the shell draws is `/?item=<key>` (no `board=`), never /main/items/<key>", all(a.startswith("/?item=") for a in item_links), sorted(item_links)[:8])
        check("opening any of those links leaves the chip row as `/` draws it: following an item link never sets a board chip", all(chips_of(a) == plain for a in sorted(item_links)), [a for a in sorted(item_links) if chips_of(a) != plain][:4])
        check("a request with `item=` alone leaves the chips as they are, and `board=` alone still sets one", chips_of("/?item=a1") == plain and chips_of("/?board=main") != plain, (chips_of("/?item=a1") == plain, chips_of("/?board=main") != plain))
        check("... and the pages do draw some (a link rewritten to nothing would pass the check above)", len(item_links) >= 1, sorted({a for page in seen.values() for a in addresses(page) if "item" in a})[:12])
        # the links a page writes to an item are the canonical address (`/?item=<board>/<key>`) where the shell is offered: the audits page's findings, and the answer frame's link to the board
        (T / "state/audit").mkdir(parents=True, exist_ok=True)
        (T / "state/audit/findings-log.jsonl").write_text(json.dumps({"at": time.time() - 60, "source": "run", "id": "board" + "#" + "1", "kind": "stale", "agent": "x", "project": "projects/alpha", "detail": "a finding"}) + "\n", encoding="utf-8")
        found = re.findall(r'<div class="af"><a href="([^"]*)"', req("/audits").text)
        check("the audits page links a finding's item at `/?item=main/<n>`, not at /items/<n>", found == ["/?item=main/1"], found)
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
        for label, path, titled in (("home", "/", True), ("one board", "/?board=main", True), ("item", "/?board=main&item=a1", True), ("item's brief page", "/main/items/a1/brief", False), ("project", "/projects/alpha?board=main", False),
                                    ("projects", "/projects?board=main", False), ("search", "/search?q=item", False), ("Closed", "/closed?board=main", True), ("Audits", "/audits", False), ("Runners", "/runners", False)):
            r = drawn(path)
            pg = r.text
            check(f"{label} ({path}): a 200 page", r.status_code == 200 and "<header" in pg, (r.status_code, r.headers.get("location")))
            left = [k for k in DROP if re.search(rf'(?<![\w-]){k}(?![\w-])', pg)]
            check(f"{label}: no board dropdown (no bsw, bmenu, bmi, bmc, bmn, bso or __bsw anywhere in the page, its markup, rules or script)", not left, left)
            check(f"{label}: no ▾ menu and no 'Switch board' text", "&#9662;" not in pg and "<details class=\"bsw" not in pg and "Switch board" not in pg and "Other boards appear here" not in pg)
            check(f"{label}: a way to sign out stays (the Log out icon button and its confirm dialog, once)", pg.count('id="logout-open"') == 1 and pg.count('id="logout-dialog"') == 1 and 'action="/ui/logout"' in pg, pg.count('id="logout-open"'))
            check(f"{label}: no sign-out row of a menu (no button.out, no form.bso)", 'class="bmi out"' not in pg and '<form class="bso"' not in pg)
            if titled:
                check(f"{label}: the account title and the board chips are still there", 'class="site acct-n"' in pg and 'class="bchips"' in pg, re.findall(r'<(?:p class="site[^>]*|nav class="bchips")', pg))

        # the pages that drew the board's own title (an item's brief, a project, the projects list, the search) draw the shell's header: the account title and the chips, no board-named title, the Log out button where it was
        for label, path in (("item's brief page", "/main/items/a1/brief"), ("project", "/projects/alpha?board=main"), ("projects", "/projects?board=main"), ("search", "/main/search?q=item")):
            pg = drawn(path).text
            check(f"{label} ({path}): the shell's header, the account title and the board chips, with `main` marked, and no board's own title or tag",
                  'class="site acct-n"' in pg and 'class="bchips"' in pg and 'aria-current="page">main</a>' in pg and '<p class="site">' not in pg and 'class="btag"' not in pg and "<h1 class=\"site\"" not in pg,
                  re.findall(r'<(?:p|h1) class="site[^>]*|<nav class="bchips"', pg))
            check(f"{label} ({path}): the chips come with the rule that draws them", "nav.bchips a.bchip{" in pg and "header.top .acct-n" in pg, "nav.bchips a.bchip{" in pg)
            check(f"{label}: the Log out button stays once in the icon group, before the title", pg.count('id="logout-open"') == 1 and pg.find('id="logout-open"') < pg.find('class="site acct-n"'), pg.count('id="logout-open"'))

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
        with TestClient(app, base_url=BOARD, raise_server_exceptions=False) as c3:
            c3.cookies.set(_signin._UI_COOKIE, COOKIE)
            pg = c3.get("/items/a1", follow_redirects=False)
            check("an item's page at the root (a board with no path prefix) opens the item at the canonical address (no `board=`, so no chip): a 302 to /?item=main/a1, never to the board's own page and never dropping the item",
                  pg.status_code == 302 and pg.headers.get("location") == "/?item=main/a1", (pg.status_code, pg.headers.get("location")))
        from stackshot.core import config as _config
        _real_origins = _config.answer_frame_origins
        _config.answer_frame_origins = lambda cfg=None: ["https://frame.example.invalid"]
        try:
            with TestClient(app, base_url=BOARD, raise_server_exceptions=False) as c4:      # no cookie: a caller with no board session, in a frame (as a browser loads it)
                fr = c4.get("/items/a1/answer-frame", headers={"Sec-Fetch-Dest": "iframe"}, follow_redirects=False)
        finally:
            _config.answer_frame_origins = _real_origins
        check("a signed-out answer frame links the board's item at `/?item=main/<key>`, not at /items/<key>", fr.status_code == 200 and 'href="/?item=main/a1"' in fr.text and 'href="/items/a1"' not in fr.text, (fr.status_code, fr.headers.get("location"), re.findall(r'href="[^"]*"', fr.text)[:6]))
    finally:
        _ui.PREFIX = "/main"

    # a server that offers no shell keeps its own addresses
    from stackshot.web.routes import my_boards as _mb, my_boards_links as _mbl
    real = _mb.enabled
    _mb.enabled = _mbl.enabled = lambda: False      # both: the link helpers and the redirects read `enabled` of their own module
    try:
        with TestClient(_webapp.BoardAddress(app, "/main"), base_url=BOARD, raise_server_exceptions=False) as c2:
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
finally:
    _ui.PREFIX = ""

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
