"""Scenario test for the board's pages: the board at the root (ui/render.py, ui/search.py, ui/runners.py), the server routes that serve them and the write routes they post to.
Fixture data, the routes through Starlette's test client, no live store, no network.

Covers:
  * the pages are served at the root: the home, an item page, a project page, Projects, Closed, Search and Runners, behind the sign-in (a visitor not signed in is sent to /ui/login with next= the
    address, and the login keeps that address for the way back);
  * every address a page writes is an absolute path of the board: each href and form action, every script's fetch and every address a script builds, the search box, paging, the item links and
    the logo;
  * the writes: an answer, a watch change, Clear on Closed and Mark seen change the store and 303 back to the form's `back` when it names a page of the board, else the item's page; a `back` that
    is not a page of the board is not followed;
  * the header: every page starts with home's header (the title, the five count cards with home's counts, the search box); off home a list card links to `/#<list>` and Closed to /closed;
  * the home is drawn on request: a change made from a page is on it at the next read, a failed draw is not tried again on every request, /render-stamp never waits for a draw;
  * the answer box: a card per option with its whole text (lettered from three options), one Send greyed until a card or a note, no Options list in the Ask block, the lettered choice kept beside the label.

    tests/run-suite board_pages        -> exit 0 / 1"""
import html as _html, json, logging, os, pathlib, re, shutil, subprocess, sys, time
from urllib.parse import quote, urlsplit

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _page_files, _scratch, _env
tmp = _scratch.mkdtemp(prefix="boardtest-"); T = pathlib.Path(tmp)
BOARD = "https://board.example.org"
EMAIL = "user@example.org"
toml = pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8")
for pat, rep in ((r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]'), (r'(?m)^board_url = "[^"]*"', f'board_url = "{BOARD}"'),
                 (r'(?m)^base_url = "[^"]*"', f'base_url = "{BOARD}"'),
                 (r'(?m)^emails = \[[^\]]*\]', f'emails = ["{EMAIL}"]'), (r'(?m)^ui_open = true', 'ui_open = false'), (r'(?m)^panel = true', 'panel = false')):
    toml, n = re.subn(pat, rep, toml); assert n == 1, pat
_env.write(tmp, toml)
for d in ("store/a", "fleet/a", "state/anchor-hub", "state/site", "secrets", "touch", "repo", "brain/projects"): (T / d).mkdir(parents=True)
A, X, B, Y = ("22222222-2222-4222-8222-222222222222", "33333333-3333-4333-8333-333333333333", "44444444-4444-4444-8444-444444444444",
              "55555555-5555-4555-8555-555555555555")
(T / "state/site/favicon.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"/>')
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "box-a", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a", "url": "", "seen": "x"} for u, n in
                                                      ((A, "alpha-main"), (X, "alpha-x"), (B, "beta-main"), (Y, "beta-x"))}))
def page_entry(name, agents): return {"title": name.title(), "name": name.title(), "org": "work", "tags": [], "type": "project", "session": agents[0], "status": "active", "board": [], "board_row": False,
                                      "updated": 1, "mirror": "https://example.invalid/" + name, "agents": {a: "builds" for a in agents}}
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": page_entry("alpha", ["alpha-main", "alpha-x"]),
                                                              "projects/beta": page_entry("beta", ["beta-main", "beta-x"])}}))
for k, v in (("alpha", "ALPHA"), ("beta", "BETA")):
    (T / f"brain/projects/{k}.md").write_text(f"---\ntitle: {k.title()}\n---\n# {k.title()}\n\n## Current state\n\n{v}-STATE.\n\n<!-- timeline -->\n- 2026-10-01 | old\n")
now0 = time.time()
DESC = "- A thing\n- It lives here\n- Finished when it works"
OPTS = [{"label": "Wait", "line": "Wait for the next release", "recommended": False}, {"label": "Ship", "line": "Ship it now as it is", "recommended": True}]
def item(i, owner=A, status="open", project="projects/alpha", subject=None, **meta):
    su = now0 - 3600
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": subject or f"[work] item {i}", "description": DESC, "status": status,
                                                       "updated": su, "state_updated": su, "confirmed": su,
                                                       "metadata": {"owner": owner, "project": project, "next": "the next step", **meta}}))
item(1, needs=["decision"], ask="Ship it now?", options=OPTS)        # an answer box with two buttons
item(2, owner=B, project="projects/beta", subject="[home] needle item")   # a plain open item, found by search
item(3); item(4); item(5, owner=B, project="projects/beta")             # closed by an agent below: they land
(T / "store/next-id").write_text("100"); (T / "store/anchors.json").write_text("{}")
(T / "fakepush.py").write_text("import sys\nprint('delivered → ' + sys.argv[-2])\n")
git = lambda *a: subprocess.run(["git", "-C", f"{tmp}/store", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)
git("init", "-q"); git("add", "-A"); git("commit", "-q", "-m", "fixture")
sys.path.insert(0, STACK); logging.disable(logging.INFO)
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))
def rd(i): return json.loads((T / f"store/a/{i}.json").read_text())

from stackshot.core import config as _cfg; from stackshot.service import landed as ld; from stackshot.notify import landed as ld_rules
from stackshot.web import server; from stackshot.web import render; from stackshot.web import search; from stackshot.web import runners
from stackshot.web import answers as _web_answers
from stackshot.waits import watchers as _watch
from stackshot.web import publish as _web_publish
from stackshot.service import watching as watching_svc
from stackshot.web import app as _wapp
from stackshot.web.tools import complete as _wt_complete
from stackshot.web.routes import answers as _rt_answers
from stackshot.web.routes import board_pages as _rt_board
from stackshot.web.auth import signin as _signin
from stackshot.service import telling
from stackshot.web import board_home as _web_board_home
from stackshot.web import ui as ui_pkg
from stackshot.web.ui import render as r2, search as s2, runners as n2
from starlette.testclient import TestClient
pub = [0]; _web_publish.PUBLISHER = lambda: pub.__setitem__(0, pub[0] + 1)      # the routes (web/routes/) look the publish up on their own modules
telling.PUSH = [sys.executable, str(T / "fakepush.py")]
_env.no_owing_note()        # the page rule is not under test here
_cfg.CFG["router"] = {"command": [sys.executable, "-c", "pass"], "timeout_seconds": 20, "live": True}
NEWD = "- The thing works and is in use"
for i, who in ((3, "alpha-x"), (4, "alpha-x"), (5, "beta-x")):
    r = _wt_complete.stackshot_complete(f"a{i}", outcome="done", reason="the change is live", description=NEWD, sender=who)
    assert "a" in str(r), r
check("the fixture has closes on the Landed list", len(ld.records()) == 3, ld.records())

# ---- 0. what the pages share with the data modules
check("the search and runners pages use the index and the data of search.py and runners.py, and render.py's address helpers", s2.query is search.query and s2.rebuild is search.rebuild
      and n2.switch_boxes is runners.switch_boxes and n2.conf is runners.conf and r2.icon_href is render.icon_href and r2.font_href is render.font_href)
check("paths: the board's under() adds nothing to an address", ui_pkg.under("/landed") == "/landed" and ui_pkg.under("/") == "/" and ui_pkg.PREFIX == "")

from stackshot.web.ui import releasing as _rel2
_rel2._run = lambda argv: ""             # the release queue is the host's systemd units: none are read here (ui_kit_scenario drives the queue)

# ---- 1. the pages
COOKIE =_signin._ui_sign(json.dumps({"email": EMAIL, "exp": time.time() + 3600}))
SAME = {"Origin": BOARD}
tok = lambda g: _web_answers._answer_token(EMAIL, g)
PAGES = [("home", "/"), ("item", "/items/a1"), ("project", "/projects/alpha"), ("landed", "/closed"), ("search", "/search?q=needle"), ("runners", "/runners")]
search.sync(render.Board(str(T / "store")))                        # the search index is built from the fixture before the first query
STATIC = re.compile(r"/(favicon\.svg|fonts/[^?\s]*|manifest\.webmanifest|apple-touch-icon[^?\s]*\.png|icon-[^?\s]*\.png)(\?v=[0-9a-f]+)?")
SHARED = re.compile(r"/(answer-tokens|audit/status|audit/now|receivers\.json)")           # the JSON endpoints the pages call at their root address
def _kind(u):
    """None for an address that is not a path of the board (a fragment, another site, mailto); "bad" for a relative or protocol-relative address; else "static" / "shared" for those root files and endpoints, else "root"."""
    u = _html.unescape(u).strip()
    if not u or u.startswith(("#", "mailto:", "tel:", "javascript:", "data:")) or re.match(r"[A-Za-z][A-Za-z0-9+.-]*:", u): return None
    if u.startswith("//") or not u.startswith("/"): return "bad"   # a relative address would resolve against the page: none is allowed
    p = urlsplit(u).path
    if STATIC.fullmatch(u.split("#")[0]): return "static"
    if SHARED.fullmatch(p): return "shared"
    return "root"
def inside(u):
    """True when an address of a page is fit to follow: a shared static file or endpoint, a fragment, outside the board, or an absolute path of the board (not a relative address)."""
    return _kind(u) in (None, "static", "shared", "root")
def addresses(h):
    """Every address a page writes: href, action, src, form `formaction`, a meta refresh, and in its scripts each quoted string that starts with a slash or is fetched/assigned."""
    out = [m.group(2) for m in re.finditer(r"""\b(?:href|action|formaction|src)=(["'])(.*?)\1""", h, re.S)]
    out += [m.group(1) for m in re.finditer(r"""content=["']\d+;\s*url=([^"']+)""", h)]
    for s in re.findall(r"<script[^>]*>(.*?)</script>", h, re.S):
        out += [m.group(2) for m in re.finditer(r"""(["'`])(/[A-Za-z0-9_.][^"'`\s]*|/)\1""", s)]
        out += [m.group(2) for m in re.finditer(r"""(?:fetch|open|assign|replace)\(\s*(["'`])([^"'`]+)\1""", s) if m.group(2) not in ("GET", "POST")]      # xhr.open("POST", url): the method is no address (the attachment module's upload)
        out += [m.group(2) for m in re.finditer(r"""location(?:\.href)?\s*=\s*(["'`])([^"'`]+)\1""", s)]
    return out
with _page_files.whole(TestClient(server.mcp.http_app(), base_url=BOARD)) as c:
    def get(path, cookie=COOKIE, headers=None):
        c.cookies.clear()
        if cookie: c.cookies.set(_signin._UI_COOKIE, cookie)
        return c.get(path, headers=headers or {}, follow_redirects=False)
    def post(path, data, headers=SAME, cookie=COOKIE):
        c.cookies.clear()
        if cookie: c.cookies.set(_signin._UI_COOKIE, cookie)
        return c.post(path, data=data, headers=headers, follow_redirects=False)
    got = {}
    for name, path in PAGES:
        r = get(path); got[name] = r
        check(f"{name} page: 200 HTML", r.status_code == 200 and "text/html" in r.headers.get("content-type", ""), (path, r.status_code, r.text[:200]))
    if shutil.which("node"):                                       # an inline script must parse
        for name, r in got.items():
            for i, js in enumerate(re.findall(r"<script(?![^>]*\b(?:src|type)=)[^>]*>(.*?)</script>", r.text, re.S)):
                p_ = subprocess.run(["node", "-e", "new (require('vm').Script)(require('fs').readFileSync(0,'utf8'))"], input=js, capture_output=True, text=True, timeout=30)
                check(f"{name} page: inline script {i + 1} parses", p_.returncode == 0, p_.stderr[:300])
    for name, want in (("item", "Ship it now?"), ("project", "item 1"), ("landed", "item 3"), ("search", "href=\"/items/a2\""), ("runners", "unners"), ("home", "needle item")):
        check(f"{name} page shows its own content ({want!r})", want in got[name].text, got[name].text[:300])
    hs = re.findall(r'<section id="([^"]+)"', got["home"].text)
    check("home: the sections are Your move, On agent, Queued for release (open, empty here), Waiting; the cards say so",
          [x for x in hs if x in ("your-move", "agents-at-work", "queued-release", "waiting-list")] == ["your-move", "agents-at-work", "queued-release", "waiting-list"]
          and "<h2>On agent <span" in got["home"].text and "Agents at work" not in got["home"].text.split('<section id="by-project">')[0]
          and re.search(r'href="#queued-release"[^>]*><b>0</b><span>Queued<span class="more"> for release</span></span>', got["home"].text) is not None
          and '<details class="fold" data-fold="queued-release" open>' in got["home"].text, hs)
    check("no page says 'at work' (home, item, project, landed, search, runners)", all("at work" not in got[n].text.lower() for n in ("home", "item", "project", "landed", "search", "runners")),
          [n for n in ("home", "item", "project", "landed", "search", "runners") if "at work" in got[n].text.lower()])
    # every address stays at the root
    for name, r in got.items():
        bad = sorted({a for a in addresses(r.text) if not inside(a)})
        n_all = len(addresses(r.text))
        check(f"{name} page: every link, form action and script address is an absolute path of the board ({n_all} found)", n_all > 3 and not bad, bad[:12])
    check("home: the logo, the item links and the side panel point at the root", 'href="/"' in got["home"].text and 'href="/items/a1"' in got["home"].text and 'href="/projects#grp-work"' in got["home"].text,
          re.findall(r'href="[^"]*items/a1"', got["home"].text)[:3])
    check("search page: the box submits to /search and a project hit links at the root", 'action="/search"' in got["search"].text, re.findall(r'<form[^>]*>', got["search"].text)[:3])
    pg = get("/search?q=item").text
    check("search: the project and item hits stay in (a longer result list too)", all(inside(a) for a in addresses(pg)) and "/items/" in pg, [a for a in addresses(pg) if not inside(a)])
    check("item page: the answer form posts to /items/a1/answer, and no watch form is drawn", 'action="/items/a1/answer"' in got["item"].text and "/watch" not in got["item"].text,
          re.findall(r'action="[^"]*"', got["item"].text))
    check("landed page: the Clear forms and the script post to /landed/clear and /landed/unclear", 'action="/landed/clear"' in got["landed"].text and "'/landed/clear'" in got["landed"].text
          and "'/landed/unclear'" in got["landed"].text, re.findall(r"""[ '"]/[a-z0-9/]*landed/[a-z]+""", got["landed"].text)[:8])
    # the Projects page and the paged Completed section of Landed
    rp = get("/projects")
    check("/projects: 200 HTML, the project table with both projects, every address an absolute path of the board", rp.status_code == 200 and "text/html" in rp.headers.get("content-type", "") and "<h1>Projects</h1>" in rp.text and 'table class="pidx"' in rp.text
          and ">Alpha</a>" in rp.text and ">Beta</a>" in rp.text and not [a for a in addresses(rp.text) if not inside(a)], (rp.status_code, [a for a in addresses(rp.text) if not inside(a)][:6]))
    def pcards(t):    # the Projects section's cards: (href, scope, count text), in the order drawn
        sec = re.search(r'<section id="projects-panel">.*?</section>', t, re.S)
        return re.findall(r'<a class="pc rc" href="([^"]+)"[^>]*><b class="rn">([^<]*)</b><span class="rv">([^<]*)</span>', sec.group(0) if sec else "")
    WANT = [("/projects#grp-work", "work", "2 projects"), ("/projects#grp-home", "home", "0 projects"), ("/projects#grp-infra", "infra", "0 projects")]   # [scopes] order in the example config; alpha and beta are both work
    check("the side panel has no Pages nav and no loose Projects link, on every page", all('plinks' not in r.text and 'aria-label="Pages"' not in r.text and '<a href="/projects">Projects</a>' not in r.text
          for r in (rp, *got.values()) if 'id="panel"' in r.text) and 'id="panel"' in rp.text, [n for n, r in got.items() if 'plinks' in r.text])
    check("/projects: the side panel's Projects section has one card per scope, with its project count and a link to the scope's group, and every page's panel does",
          all([(h, s, v) for h, s, v in pcards(r.text)] == WANT for r in (rp, *got.values()) if 'id="panel"' in r.text), [(n, pcards(r.text)) for n, r in got.items() if pcards(r.text) != WANT])
    check("the Projects section is a fold with the title Projects, open, and a grip, keyed like Runners (section id = fold key = swap block id)", all(
        '<section id="projects-panel"><details class="fold" data-fold="projects-panel" open><summary><h2 class="hdr">Projects</h2></summary>' in r.text and 'id="pgrip-projects-panel"' in r.text for r in (rp, *got.values()) if 'id="panel"' in r.text))
    check("/projects: each scope that has projects has its group on the page under the id its card links to (work has one; home and infra have none and no id)",
          re.findall(r'<tr class="scope" id="(grp-[a-z0-9-]+)"><th colspan="2"><span class="sc">([^<]*)</span>', rp.text) == [("grp-work", "work")] and rp.text.count('id="grp-') == 1, re.findall(r'<tr class="scope"[^>]*>', rp.text))
    # the header: every page of the board at the root starts with home's header, the title, the five count cards (home's counts) and the search box
    hdr_cards = lambda t: re.findall(r'<a class="hcard[^"]*" href="([^"]*)"[^>]*><b>(\d+)</b>', (re.search(r'<header class="top">.*?</header>', t, re.S) or [""])[0])
    root_pages = {**got, "Projects": rp}
    home_n = [n for _h, n in hdr_cards(got["home"].text)]
    check("header: home's cards are the four lists' #anchors and /closed, five of them", [h for h, _n in hdr_cards(got["home"].text)] == ["#your-move", "#agents-at-work", "#queued-release", "#waiting-list", "/closed"] and len(home_n) == 5, hdr_cards(got["home"].text))
    for name, r in root_pages.items():
        t = r.text; hd = (re.search(r'<header class="top">.*?</header>', t, re.S) or [""])[0]
        check(f"header: {name} page (the route) starts with the header: title, five count cards, one search box; the counts are home's",
              hd.count('class="site"') == 1 and hd.count('<form class="sbox"') == 1 and t.count('<form class="sbox"') == 1 and [n for _h, n in hdr_cards(t)] == home_n and t.find("<header") < t.find("<h1"), (name, hdr_cards(t)))
        if name != "home":
            check(f"header: {name} page (the route): the cards go to home's lists ('/#your-move' and so on) and /closed, all at the root",
                  [h for h, _n in hdr_cards(t)] == ["/#your-move", "/#agents-at-work", "/#queued-release", "/#waiting-list", "/closed"] and all(inside(h) for h, _n in hdr_cards(t)), hdr_cards(t))
    # the search box: a search from any page opens its results in a new tab (the page it started from stays as it was); the Search page's own box searches in place so tabs do not pile up
    sbox_tag = lambda t: (re.search(r'<header class="top">.*?</header>', t, re.S) and re.search(r'<form class="sbox"[^>]*>', re.search(r'<header class="top">.*?</header>', t, re.S).group(0)) or [""])[0]
    for name, r in root_pages.items():
        tag = sbox_tag(r.text)
        if name == "search":
            check("header search box: the Search page's own box searches in place (no target, no rel)", tag.startswith("<form") and "target=" not in tag and "rel=" not in tag, tag)
        else:
            check(f"header search box: on the {name} page it opens the results in a new tab (target=_blank, rel=noopener, a plain GET to /search)",
                  tag.startswith("<form") and 'target="_blank"' in tag and 'rel="noopener"' in tag and 'method="get"' in tag and 'action="/search"' in tag, tag)
    check("header search box: the pages checked include home, an item, a project page, Closed and Projects, and the Search page", {"home", "item", "project", "landed", "Projects", "search"} <= set(root_pages), list(root_pages))
    check("header search box: an app window (no tabs) sends the form's results to the window itself, as it does a link's: one submit listener in head, same-origin GET forms with target=_blank only",
          all(r.text.count("document.addEventListener('submit',function(ev){var f=ev.target;if(ev.defaultPrevented||!app()") == 1 and "u.search=new URLSearchParams(new FormData(f)).toString()" in r.text for r in root_pages.values()))
    check("header: a card's target on home is a section of that id (the hash opens it)", all(f'<section id="{x}">' in got["home"].text for x in ("your-move", "agents-at-work", "queued-release", "waiting-list")))
    check("home: no Completed or Task board section", all(x not in got["home"].text for x in ('id="completed"', 'id="by-project"', 'table class="pidx"')))
    check("/projects: not a project's details page (the route comes before /<page key>)", get("/projects/alpha").status_code == 200 and "<h1>Projects</h1>" not in get("/projects/alpha").text)
    for q_ in ("", "?page=1", "?page=2", "?page=99", "?page=abc", "?page=-1"):
        rl_ = get("/closed" + q_)
        check(f"/closed{q_}: 200 with the Last 14 days section of one page, every address an absolute path of the board", rl_.status_code == 200 and 'id="completed"' in rl_.text and "<h1>Closed</h1>" in rl_.text and not [a for a in addresses(rl_.text) if not inside(a)], (rl_.status_code, [a for a in addresses(rl_.text) if not inside(a)][:6]))
        mv_ = get("/landed" + q_)
        check(f"/landed{q_}: the old address is a permanent redirect to /closed{q_}, kept out of every cache", mv_.status_code == 301 and mv_.headers.get("location") == "/closed" + q_ and mv_.headers.get("cache-control") == "no-store", (mv_.status_code, mv_.headers.get("location"), mv_.headers.get("cache-control")))
    check("the pages carry the scripts' addresses and no unfilled placeholder", "@RUNNERS_JSON@" not in got["runners"].text and "{under(" not in "".join(r.text for r in got.values()))
    check("runners page: its refresh reads /runners.json", "'/runners.json'" in got["runners"].text, re.findall(r"runners\.json", got["runners"].text))

    # sign-in: not signed in is sent to the login with the address; the login keeps it
    os.environ["STACKSHOT_AUTH"] = "oauth"
    try:
        for name, path in PAGES:
            r = get(path, cookie=None)
            check(f"{name} page, not signed in: 302 to /ui/login with next= the address", r.status_code == 302 and r.headers.get("location") == "/ui/login?next=" + quote(path, safe=""), (r.status_code, r.headers.get("location")))
        _env.client_id()                 # the board's own sign-in service is not reached from a test
        for nxt in ("/items/a1", "/", "/items/a1"):
            rl = get("/ui/login?next=" + quote(nxt, safe=""), cookie=None)
            flow = json.loads(_signin._ui_unsign(rl.cookies.get(_signin._UI_FLOW) or "") or "{}")
            check(f"the login started from {nxt} comes back to {nxt} (its flow cookie keeps the address)", rl.status_code == 302 and flow.get("next") == nxt, (rl.status_code, flow))
        for p in ("/projects", "/receivers.json", "/render-stamp", "/answer-tokens?ids=a1", "/runners.json", "/no-such-page"):
            r = get(p, cookie=None)
            check(f"{p}, not signed in: 302 to the login (or 401), never the data", r.status_code in (302, 401, 403), (r.status_code, r.text[:80]))
    finally:
        os.environ["STACKSHOT_AUTH"] = "off"

    # compression: the home and the JSON polls are gzipped for a client that accepts it, whole for one that does not, and Vary says so
    import gzip as _gzip
    rz = c.get("/", headers={"Accept-Encoding": "gzip"}, cookies={_signin._UI_COOKIE: COOKIE}, follow_redirects=False)
    ri = c.get("/", headers={"Accept-Encoding": "identity"}, cookies={_signin._UI_COOKIE: COOKIE}, follow_redirects=False)
    check("home with Accept-Encoding gzip: Content-Encoding gzip, Vary has Accept-Encoding, the body is the same page", rz.headers.get("content-encoding") == "gzip" and "accept-encoding" in rz.headers.get("vary", "").lower() and rz.status_code == 200 and "<title" in rz.text, dict(rz.headers))
    check("home with identity: no Content-Encoding, the plain page, Vary still says Accept-Encoding", ri.status_code == 200 and "content-encoding" not in ri.headers and "accept-encoding" in ri.headers.get("vary", "").lower() and "<title" in ri.text, dict(ri.headers))
    rf = c.get("/", headers={"Accept-Encoding": "gzip", "X-Sala-Shell": "1"}, cookies={_signin._UI_COOKIE: COOKIE}, follow_redirects=False)
    vary = rf.headers.get("vary", "").lower()
    check("the shell's fragment is gzipped too and Vary names both headers", rf.status_code == 200 and "x-sala-shell" in vary and "accept-encoding" in vary, dict(rf.headers))
    site_title = re.compile(r'<(?:h1|p) class="site[" ]')
    check("the shell's home fragment opens on its counts, with no site title; the full home keeps it", bool(site_title.search(ri.text)) and not site_title.search(rf.text) and '<header class="top bare">' in rf.text, site_title.findall(rf.text))
    from stackshot.web import compress as _cmp
    check("compress.accepts: gzip, x-gzip and a q above 0 yes; q=0, identity and nothing no", _cmp.accepts("gzip, br") and _cmp.accepts("x-gzip") and _cmp.accepts("deflate, gzip;q=0.5") and not _cmp.accepts("gzip;q=0") and not _cmp.accepts("identity") and not _cmp.accepts(None))

    # the small routes at the root
    r = get("/render-stamp"); check("/render-stamp: the render time of the home", r.status_code == 200 and isinstance(r.json().get("ts"), int) and r.json()["ts"] > 1.7e9, r.text)
    _st = T / "state/anchor-hub/status.json"
    r = get("/receivers.json"); check("/receivers.json: a board with no anchor hub status file answers 200 with {} (no data), no-store", not _st.exists() and r.status_code == 200 and r.json() == {} and r.headers.get("cache-control") == "no-store", (r.status_code, r.text[:80]))
    _st.write_text("{not json")
    r = get("/receivers.json"); check("/receivers.json: a garbled status file still answers 503", r.status_code == 503, (r.status_code, r.text[:80]))
    _st.unlink(); _st.mkdir()
    r = get("/receivers.json"); check("/receivers.json: a status file that cannot be read (a directory) still answers 503", r.status_code == 503, (r.status_code, r.text[:80]))
    _st.rmdir()
    import datetime as _dt, zoneinfo as _zi
    _zn = _dt.datetime.now(_zi.ZoneInfo("Asia/Dubai")); _fmt = lambda secs: (_zn - _dt.timedelta(seconds=secs)).strftime("%Y-%m-%d %H:%M:%S")
    (T / "state/anchor-hub/status.json").write_text(json.dumps({"started": "x", "anchors": {}, "receivers": {
        "github": {"ok": True, "checked": _fmt(300)}, "slack": {"ok": True, "checked": _fmt(30)}, "google": {"ok": False, "error": "gmail: Broken pipe", "checked": _fmt(9000)}}}))
    r = get("/receivers.json"); rj = r.json() if r.status_code == 200 else {}
    check("/receivers.json: `stale` is the seconds since a healthy receiver's last check when that is over twice its beat (GitHub, 5 min old), else 0 (Slack fresh; Google is down, not stale)",
          r.status_code == 200 and 295 <= rj["github"]["stale"] <= 330 and rj["slack"]["stale"] == 0 and rj["google"]["stale"] == 0 and rj["github"]["ok"] is True
          and rj["github"]["stale_note"].startswith("no check for 5m (it reports every 1m)") and rj["slack"]["stale_note"] == "", r.text[:300])
    (T / "state/anchor-hub/status.json").unlink()
    r = get("/answer-tokens?ids=a1"); check("/answer-tokens answers", r.status_code == 200 and r.json().get("a1") == tok("a1"), r.text[:120])
    r = get("/no-such-page"); check("/<unknown>: 404, not the static site (a path never serves a file of the root)", r.status_code == 404, (r.status_code, r.text[:80]))
    r = get("/items/a1.html"); check("/items/<id>.html redirects 301 to /items/<id>", r.status_code == 301 and r.headers["location"] == "/items/a1", (r.status_code, r.headers.get("location")))
    check("/index.html is the home", get("/index.html").status_code == 200 and get("/index.html").text == get("/").text and "<h2>On agent <span" in get("/").text)
    r = get("/items/zz9"); check("/items/<unknown>: 404", r.status_code == 404, r.status_code)
    r = get("/projects/alpha/"); check("/<key>/ redirects 301 to /<key>", r.status_code == 301 and r.headers["location"] == "/projects/alpha", (r.status_code, r.headers.get("location")))

    # ---- 2. the writes: back to the page the form was on
    r = post("/items/a1/answer", {"token": tok("a1"), "choice": "Ship", "back": "/#a1"})
    check("answer from with a back: 303 to that address", r.status_code == 303 and re.fullmatch(r"/\?sent=decision&item=a1#a1", r.headers["location"]), (r.status_code, r.headers.get("location"), r.text[:120]))
    a1 = rd(1)
    check("…and it changed the same store: the decision left needs and the answer is recorded", "decision" not in (a1["metadata"].get("needs") or []) and a1["metadata"].get("answers"), a1["metadata"])
    item(6, needs=["decision"], ask="Go?", options=OPTS); item(7, needs=["decision"], ask="Go?", options=OPTS); item(8, needs=["decision"], ask="Go?", options=OPTS)
    r = post("/items/a6/answer", {"token": tok("a6"), "choice": "Ship"})
    check("answer from with no back: 303 to the item's page with sent=", r.status_code == 303 and r.headers["location"].startswith("/items/a6?sent="), (r.status_code, r.headers.get("location")))
    r = post("/items/a7/answer", {"token": tok("a7"), "choice": "Ship", "back": "//evil.example.net/items/a7"})
    check("answer with a back that is not a page of the board: not followed; to the item's page", r.status_code == 303 and r.headers["location"].startswith("/items/a7?sent="), (r.status_code, r.headers.get("location")))
    r = post("/items/a2/answer", {"token": tok("a2"), "text": "noted", "back": "/items/a2"}, headers={"Origin": "https://evil.example.net"})
    check("an answer from a foreign origin is refused", r.status_code == 403, r.status_code)
    r = post("/items/a2/answer", {"token": tok("a2"), "text": "noted", "back": "/items/a2"}, cookie=None)
    check("an answer without sign-in is refused", r.status_code == 403, r.status_code)
    check("an answer with a back of //evil or a lookalike of a page is not followed", all(
        _rt_answers._answer_back(b) is None for b in ("//evil.example.net/x", "/items/a1?x=1", "https://evil.example.net/", "/items/%2e%2e/x", "/../items/a1", "/items//x"))
        and _rt_answers._answer_back("/") == ("/", "") and _rt_answers._answer_back("/#a1") == ("/", "#a1") and _rt_answers._answer_back("/projects/alpha#x") == ("/projects/alpha", "#x")
        and _rt_answers._answer_back("/items/a1") == ("/items/a1", ""))

    r = post("/items/a2/watch", {"mode": "watch"})
    check("the retired watch route is gone", r.status_code in (404, 405), r.status_code)
    r = post("/for-you/seen", {"id": "all"})
    check("Mark seen from the root: 303 to the home", r.status_code == 303 and r.headers["location"] == "/#for-you", (r.status_code, r.headers.get("location")))
    keys = [ld_rules.key(x["gid"], x["ts"]) for x in ld.records()]
    check("Landed holds the three closes before the Clear", len(keys) == 3, keys)
    r = post("/landed/clear", {"keys": keys[0]})
    check("Clear on Closed: 303 to /closed, and the same list lost the line", r.status_code == 303 and r.headers["location"] == "/closed" and len(ld.records()) == 2, (r.status_code, r.headers.get("location"), len(ld.records())))
    r = post("/landed/clear", {"keys": ",".join(keys[1:])}, headers={**SAME, "Accept": "application/json"})
    check("Clear all from the page's script (Accept: application/json): {ok, changed}, the list is empty", r.status_code == 200 and r.json() == {"ok": True, "changed": 2} and ld.records() == [], (r.status_code, r.text))
    r = post("/landed/unclear", {"keys": keys[0]})
    check("Undo on Closed: 303 to /closed and the line is back", r.status_code == 303 and r.headers["location"] == "/closed" and len(ld.records()) == 1, (r.status_code, r.headers.get("location"), len(ld.records())))
    r = post("/landed/clear", {"keys": keys[0]}, headers={"Origin": "https://evil.example.net"})
    check("Clear from a foreign origin is refused under too", r.status_code == 403, r.status_code)
    r = post("/runners/switch", {"machine": "box-a", "action": "off"}, cookie=None)
    check("the runners switch refuses a visitor who is not signed in", r.status_code in (400, 403, 404, 503), (r.status_code, r.text[:80]))
    check("a POST to a page that takes none is refused (405), not served the page", post("/landed", {}).status_code in (404, 405))

    # ---- 2b. the answer box: one card per option with its whole text, letters from three options, one Send 
    LONG = {"Alpha": "Alpha's whole text, long enough that a one-line cut would lose its tail: the rows keep 'then X' and the item page keeps 'Then' until the next release ships.",
            "Beta": "Beta's whole text, the recommended one, which is stored second and so lettered B.", "Gamma": "Gamma's whole text."}
    O3 = [{"label": "Alpha", "line": LONG["Alpha"], "recommended": False}, {"label": "Beta", "line": LONG["Beta"], "recommended": True}, {"label": "Gamma", "line": LONG["Gamma"], "recommended": False}]
    item(30, needs=["decision"], ask="Decide: which word · Recommend: B, Beta · Stakes: a label · By: no date", options=O3)
    item(31, needs=["decision"], ask="Decide: ship or wait · Recommend: Ship", options=OPTS)
    item(32, needs=["decision"], ask="Decide: go?")                                   # no stored options: Yes and No
    for i in (33, 34, 35, 36): item(i, needs=["decision"], ask="Decide: which word · Recommend: B, Beta", options=O3)
    pg3, pg2, pgyn = (get(f"/items/a{i}").text for i in (30, 31, 32))
    def box(h):
        m = re.search(r'<form class="ianswer"[^>]*>.*?</form>', h, re.S)
        return m.group(0) if m else ""
    b3, b2, byn = box(pg3), box(pg2), box(pgyn)
    vals = lambda b: re.findall(r'name="choice" value="([^"]*)"', b)
    check("item, three options: a card per option, each with its label and its whole text", b3.count('class="acard"') == 3 and all(_html.escape(LONG[k]) in b3 and f"{k}</span>" in b3 for k in LONG), b3[:600])
    check("item, three options: lettered A, B, C in the stored order (the recommended one, stored second, is B) and the letter rides in the value",
          re.findall(r'<span class="akey">(.)</span>([A-Za-z]+)</span>', b3) == [("A", "Alpha"), ("B", "Beta"), ("C", "Gamma")] and vals(b3) == ["A · Alpha", "B · Beta", "C · Gamma"], vals(b3))
    check("item: the recommended badge is on the recommended card only, and no card has a style of its own for it", b3.count('badge rec') == 1
          and '<span class="akey">B</span>Beta</span> <span class="badge rec">recommended</span>' in b3 and ".acard.rec" not in pg3 and 'class="acard rec"' not in pg3)
    check("item, two options: cards without letters, the value is the bare label", b2.count('class="acard"') == 2 and 'class="akey"' not in b2 and vals(b2) == ["Ship", "Wait"]
          and OPTS[1]["line"] in b2 and OPTS[0]["line"] in b2, b2[:500])
    check("item, no stored options: the Yes and No cards (two, no letters)", byn.count('class="acard"') == 2 and vals(byn) == ["Yes", "No"] and 'class="akey"' not in byn, byn[:400])
    check("item: the Ask block no longer lists the options (no Options list, no heading) while the box is drawn", all('<ol class="iopts">' not in h and '<b class="osub">Options</b>' not in h and "<b>Options</b>" not in h for h in (pg3, pg2, pgyn))
          and "<b>Ask</b>" in pg3)
    check("item: one Send, the only submit button; no per-option button and no \"Choose this\"", all(len(re.findall(r"<button[^>]*type=\"submit\"", b)) == 1 and 'class="b main sendbtn" name="act" value="answer" aria-label="Send">' in b and "Choose this" not in b
          and not re.search(r'<button[^>]*name="choice"', b) for b in (b3, b2, byn)), re.findall(r"<button[^>]*>", b3))
    check("item: the note box is named (a label not drawn) and no hint for the greyed Send is on the page", '<label class="anote avh" for="atext">Note (optional)</label>' in b3 and "ahint" not in b3 and "Pick an option or write a note" not in b3 and '<form class="ianswer" data-cards ' in pg3 and 'name="text"' in b3)
    check("item: the page carries the cards' script and style; the selected card gets a filled circle, a 2 px accent border and a tint", "window.ssCards" in pg3 and ".acards .acard:has(input:checked){border:2px solid var(--acc);background:var(--selbg)" in pg3
          and ".adot::after" in pg3)
    check("item, the comment-only box of an item he does not move is unchanged: no cards", '<form class="ianswer" data-cards' not in get("/items/a2").text)
    _wapp._board_home_drop(); hm3 = get("/").text
    hrow = re.search(r'<form class="hanswer" data-cards method="post" action="/items/a30/answer".*?</form>', hm3, re.S)
    check("home: the row's answer form has the same cards, note and one Confirm (drawn hidden until its token arrives)", bool(hrow) and hrow.group(0).count('class="acard"') == 3 and _html.escape(LONG["Alpha"]) in hrow.group(0) and 'value="B · Beta"' in hrow.group(0)
          and 'aria-label="Send" disabled><svg' in hrow.group(0) and '</svg></button></div></div><div class="aside"><button type="submit" class="b done" name="act" value="answer" disabled>Confirm</button></div></div><p class="isent warn aerr"' in hrow.group(0) and "ahint" not in hrow.group(0) and "placeholder" not in hrow.group(0) and not re.search(r'<button[^>]*name="choice"', hrow.group(0)), (hrow.group(0) if hrow else hm3[:200])[:500])
    hrow2 = re.search(r'<form class="hanswer" data-cards method="post" action="/items/a31/answer".*?</form>', hm3, re.S)
    check("home: a two-option row has no letters", bool(hrow2) and 'class="akey"' not in hrow2.group(0) and hrow2.group(0).count('class="acard"') == 2)
    check("home: the page script re-reads the Send state once the tokens arrive, and the busy check counts a picked card", "ssCards.sync(f)" in hm3 and "form.hanswer input[name=choice]:checked" in hm3)
    # without a box (signed out, no token) the options are still the page's: the Ask block lists them
    nobox = r2.Board(str(T / "store")).item_html("a30")
    check("item without an answer box: the Ask block lists the options (nothing is lost for a viewer with no box)", '<b class="osub">Options</b>' in nobox and _html.escape(LONG["Alpha"]) in nobox and "<form class=\"ianswer\"" not in nobox)
    # the answer: the label is the choice, the letter is kept beside it
    r = post("/items/a33/answer", {"token": tok("a33"), "choice": "B · Beta", "text": "go with it", "back": "/items/a33"})
    a33 = rd(33)["metadata"]; ans33 = (a33.get("answers") or [{}])[-1]
    check("answer with a lettered choice: recorded as the label with its letter, the note and the option's line kept", r.status_code == 303 and r.headers["location"].startswith("/items/a33?sent=decision")
          and ans33.get("choice") == "Beta" and ans33.get("letter") == "B" and ans33.get("text") == "go with it" and ans33.get("choice_line") == LONG["Beta"] and "options" not in a33, ans33)
    check("…and the History line, the saved note and the notice words show \"B · Beta\"", "B · Beta" in get("/items/a33").text and "**B · Beta**" in _web_answers._answer_note(ans33) and _web_answers._answer_words(ans33).startswith("B · Beta — go with it"), _web_answers._answer_words(ans33))
    r = post("/items/a34/answer", {"token": tok("a34"), "choice": "C · Beta"})
    check("a letter that is not the option's place is refused as stale, nothing recorded", r.status_code == 303 and "sent=stale" in r.headers["location"] and not rd(34)["metadata"].get("answers"), (r.headers.get("location"), rd(34)["metadata"].get("answers")))
    r = post("/items/a35/answer", {"token": tok("a35"), "choice": "B · Nowhere"})
    check("a lettered choice that names no option is refused as stale", "sent=stale" in r.headers["location"] and not rd(35)["metadata"].get("answers"), r.headers.get("location"))
    r = post("/items/a36/answer", {"token": tok("a36"), "choice": "Beta"})
    check("a bare label is still taken (a form without the letter), with no letter recorded", "sent=decision" in r.headers["location"] and rd(36)["metadata"]["answers"][-1].get("choice") == "Beta" and "letter" not in rd(36)["metadata"]["answers"][-1], rd(36)["metadata"].get("answers"))
    item(37, needs=["decision"], ask="Decide: ship or wait", options=OPTS)
    r = post("/items/a37/answer", {"token": tok("a37"), "choice": "A · Ship"})
    check("two options carry no letters: \"A · Ship\" is no option", "sent=stale" in r.headers["location"] and not rd(37)["metadata"].get("answers"), r.headers.get("location"))
    item(38, needs=["decision"], ask="Decide: which word", options=O3)
    r = post("/items/a38/answer", {"token": tok("a38"), "text": "none of them, call it Delta", "act": "answer"})
    a38 = rd(38)["metadata"]
    check("a note with no card picked is his answer as a note (no choice, no letter)", "sent=decision" in r.headers["location"] and a38["answers"][-1].get("text") == "none of them, call it Delta"
          and "choice" not in a38["answers"][-1] and "letter" not in a38["answers"][-1], a38.get("answers"))
    # the letters agree with the ask text: a session writes "Recommend: B, Beta" in the STORED order, and the recommended option is stored second
    ask_letter = re.search(r"Recommend: ([A-Z]), (\w+)", rd(30)["metadata"]["ask"])
    card = re.search(r'<span class="akey">([A-Z])</span>(\w+)</span> <span class="badge rec">recommended</span>', b3)
    check("the recommended option is stored second: its card is B, and the ask's \"Recommend: B, Beta\" and the card agree", bool(ask_letter) and bool(card) and ask_letter.groups() == card.groups() == ("B", "Beta"), (ask_letter and ask_letter.groups(), card and card.groups()))
    check("…and the stored order is the drawn order (a recommended option in the middle does not move to A)", re.findall(r'<span class="akey">(.)</span>(\w+)</span>', b3)[0] == ("A", "Alpha"))
    check("two options keep the recommended one first (Ship is stored second)", vals(b2) == ["Ship", "Wait"])
    # a mockup on the item: the board draws the options by name and in the stored order, never lettered (the mockup names its designs by name, and the server cannot read it), so no letter can cross the mockup's
    MOCK = "[mockup](https://claude.ai/artifact/mock1)"
    ASKM = f"Decide: which layout {MOCK} · Recommend: Full panel · Stakes: a layout · By: no date"
    ASKP = "Decide: which layout · Recommend: Full panel · Stakes: a layout · By: no date"
    MO3 = [{"label": "Wide strip", "line": "One line above the cards.", "recommended": False}, {"label": "Full panel", "line": "A panel under the title.", "recommended": True}, {"label": "Corner badge", "line": "A badge in the corner.", "recommended": False}]
    item(70, needs=["decision"], ask=ASKM, options=MO3)
    item(71, needs=["decision"], ask=ASKP, options=MO3)
    item(72, needs=["decision"], ask=ASKM, options=MO3[:2])
    item(73, needs=["decision"], ask=ASKP, options=MO3[:2])
    item(74, needs=["decision"], ask=ASKP, options=MO3)
    d74 = json.loads((T / "store/a/74.json").read_text()); d74["description"] = "- Goal: pick a layout\n- Mockup: https://claude.ai/artifact/mock1"; (T / "store/a/74.json").write_text(json.dumps(d74))
    pm3, pp3, pm2, pp2, pmd = (box(get(f"/items/a{i}").text) for i in (70, 71, 72, 73, 74))
    names = lambda b: re.findall(r'<span class="alab">(?:<span class="akey">.</span>)?([^<]*)</span>', b)
    check("mockup, three options: drawn by name in the stored order (the recommended one second), no letter badge; the value still carries the place, so the server reads the card, never the label's look",
          names(pm3) == ["Wide strip", "Full panel", "Corner badge"] and 'class="akey"' not in pm3 and vals(pm3) == ["A · Wide strip", "B · Full panel", "C · Corner badge"] and pm3.count("badge rec") == 1, (names(pm3), vals(pm3)))
    check("…the same options with no mockup stay lettered A, B, C (the rule is the mockup's alone)", re.findall(r'<span class="akey">(.)</span>([^<]*)</span>', pp3) == [("A", "Wide strip"), ("B", "Full panel"), ("C", "Corner badge")]
          and vals(pp3) == ["A · Wide strip", "B · Full panel", "C · Corner badge"], vals(pp3))
    check("mockup, two options: the stored order is kept (the recommended one second); without a mockup the recommended one is first", vals(pm2) == ["Wide strip", "Full panel"] and vals(pp2) == ["Full panel", "Wide strip"], (vals(pm2), vals(pp2)))
    _wapp._board_home_drop(); hm72 = re.search(r'<form class="hanswer" data-cards method="post" action="/items/a72/answer".*?</form>', get("/").text, re.S)
    check("home: a mockup row of two options keeps the stored order too (the recommended one second)", bool(hm72) and re.findall(r'name="choice" value="([^"]+)"', hm72.group(0)) == ["Wide strip", "Full panel"], hm72 and hm72.group(0)[:300])
    check("a mockup linked only in the description counts too: no letters", 'class="akey"' not in pmd and names(pmd) == ["Wide strip", "Full panel", "Corner badge"], (names(pmd), vals(pmd)))
    _wapp._board_home_drop(); hmm = get("/").text
    hm70 = re.search(r'<form class="hanswer" data-cards method="post" action="/items/a70/answer".*?</form>', hmm, re.S)
    hm71 = re.search(r'<form class="hanswer" data-cards method="post" action="/items/a71/answer".*?</form>', hmm, re.S)
    check("home: a mockup row draws the same names, in the stored order, no letters; a row without a mockup keeps its letters", bool(hm70) and bool(hm71) and 'class="akey"' not in hm70.group(0)
          and re.findall(r'<span class="alab">([^<]*)</span>', hm70.group(0)) == ["Wide strip", "Full panel", "Corner badge"] and 'value="B · Full panel"' in hm71.group(0), (hm70 and hm70.group(0)[:300]))
    r = post("/items/a70/answer", {"token": tok("a70"), "choice": "Full panel", "text": "this one"})
    a70 = (rd(70)["metadata"].get("answers") or [{}])[-1]
    check("a pick by name on a mockup item is recorded as the label with no letter", "sent=decision" in r.headers["location"] and a70.get("choice") == "Full panel" and "letter" not in a70, (r.headers.get("location"), a70))
    item(75, needs=["decision"], ask=ASKM, options=MO3)
    r = post("/items/a75/answer", {"token": tok("a75"), "choice": "B · Full panel"})
    a75 = (rd(75)["metadata"].get("answers") or [{}])[-1]
    check("a page loaded before the change still posts \"B · Full panel\": it is taken as that option", "sent=decision" in r.headers["location"] and a75.get("choice") == "Full panel", (r.headers.get("location"), a75))
    # a re-ask: the options listed in the mockup's order are the order the cards follow
    item(76, needs=["decision"], ask=ASKM, options=MO3)
    item(76, needs=["decision"], ask=ASKM, options=[MO3[2], MO3[0], MO3[1]])
    check("a re-ask in another order: the cards follow the order given now, still by name", names(box(get("/items/a76").text)) == ["Corner badge", "Wide strip", "Full panel"], names(box(get("/items/a76").text)))
    # a mockup item draws names but its cards post their place: whatever a label looks like ("B · C", "A · Beta", "A Report"), the card's own value records the card's own option
    def mo(n, labels, ask=ASKM): item(n, needs=["decision"], ask=ask, options=[{"label": lb, "line": f"Line {k}", "recommended": k == 1} for k, lb in enumerate(labels)])
    SHAPE, STORED = ["A B · C", "B C", "C D"], ["Beta", "A · Beta", "Gamma"]
    mo(77, SHAPE); mo(78, STORED); mo(79, STORED, ASKP); mo(80, SHAPE, ASKP); mo(81, ["Wide strip", "Full panel", "Corner badge"])
    sl = lambda n, *cs: [_web_answers._split_letter(rd(n), c) for c in cs]
    def pick_each(labels, ask=ASKM, n0=400):
        """Post the value of every card of the item page, one fresh item each → (the names the options are stored under, the names recorded, the letters recorded)."""
        mo(n0, labels, ask); vs = vals(box(get(f"/items/a{n0}").text)); nm = [f[0] for f in _web_answers._option_forms(rd(n0))]; got = []
        for k, v in enumerate(vs):
            mo(n0 + 1 + k, labels, ask); post(f"/items/a{n0 + 1 + k}/answer", {"token": tok(f"a{n0 + 1 + k}"), "choice": v}); got.append((rd(n0 + 1 + k)["metadata"].get("answers") or [{}])[-1])
        return vs, nm, [a.get("choice") for a in got], [a.get("letter") for a in got]
    REPORT = ["A Report", "B A Report", "C Fix"]      # every label opens with its own letter (the legacy strip draws Report, A Report, Fix): the second card reads like the first one's stored label
    for k, (lbl, shown) in enumerate(((SHAPE, ["B · C", "C", "D"]), (STORED, STORED), (REPORT, ["Report", "A Report", "Fix"]))):
        vs, nm, rec, lets = pick_each(lbl, n0=400 + 10 * k)
        check(f"mockup, labels {' / '.join(lbl)}: the cards are drawn {' / '.join(shown)} with no letter, and each card's own value records its own option (the second is not the first)",
              names(box(get(f"/items/a{400 + 10 * k}").text)) == shown and 'class="akey"' not in box(get(f"/items/a{400 + 10 * k}").text) and rec == nm and lets == [None] * 3 and len(set(rec)) == 3, (vs, nm, rec, lets))
    check("mockup, labels A B · C, B C, C D: a bare post of the label as shown or stored is still that option", sl(77, "A B · C") == [("B · C", "")] and sl(77, "D", "C") == [("D", ""), ("C", "")], sl(77, "A B · C", "D", "C"))
    check("mockup, stored labels Beta, A · Beta, Gamma: a page loaded before the change drew the letters and posts A · Beta for its first card (Beta at place A): that is the first option, the others by their places",
          sl(78, "A · Beta", "B · A · Beta", "C · Gamma") == [("Beta", ""), ("A · Beta", ""), ("Gamma", "")], sl(78, "A · Beta", "B · A · Beta", "C · Gamma"))
    check("…a page loaded before the change posts B · Full panel on a mockup item: the same option, and no letter is kept beside a name the mockup may letter otherwise", sl(81, "B · Full panel") == [("Full panel", "")], sl(81, "B · Full panel"))
    check("the same labels with no mockup are read as before: A · Beta is Beta at place A, and A · B · C is the first of the other list",
          sl(79, "A · Beta") == [("Beta", "A")] and sl(80, "A · B · C") == [("B · C", "A")], (sl(79, "A · Beta"), sl(80, "A · B · C")))
    # a label that itself looks like a lettered choice cannot capture the card for another option
    OT = [{"label": "Q", "line": "Q's text", "recommended": False}, {"label": "X", "line": "X's text", "recommended": True}, {"label": "B · X", "line": "the odd one", "recommended": False}]
    item(39, needs=["decision"], ask="Decide: which · Recommend: B, X", options=OT); item(40, needs=["decision"], ask="Decide: which · Recommend: B, X", options=OT)
    r = post("/items/a39/answer", {"token": tok("a39"), "choice": "B · X"})
    a39 = (rd(39)["metadata"].get("answers") or [{}])[-1]
    check("a posted \"B · X\" is the card for X at place B, not the option whose label is \"B · X\" (place C)", "sent=decision" in r.headers["location"] and a39.get("choice") == "X" and a39.get("letter") == "B", a39)
    r = post("/items/a40/answer", {"token": tok("a40"), "choice": "C · B · X"})
    a40 = (rd(40)["metadata"].get("answers") or [{}])[-1]
    check("…and \"C · B · X\" is the option labelled \"B · X\" at place C", "sent=decision" in r.headers["location"] and a40.get("choice") == "B · X" and a40.get("letter") == "C", a40)
    check("_split_letter in the stored order: a letter past the options, or at another option's place, is left for the stale check", _web_answers._split_letter(rd(30), "D · Gamma") == ("D · Gamma", "")
          and _web_answers._split_letter(rd(30), "A · Beta") == ("A · Beta", "") and _web_answers._split_letter(rd(30), "B · Beta") == ("Beta", "B") and _web_answers._split_letter(rd(30), "Beta") == ("Beta", ""))

    # ---- 2c. a label that repeats its own badge letter ("A Report" under the badge A) is read without it, everywhere, and a pick that names it still lands
    from stackshot.model import option_labels as ol
    def opts_of(*labels, rec=1): return [{"label": lb, "line": f"Line {i}", "recommended": i == rec} for i, lb in enumerate(labels)]
    FORMS = ["{L} {w}", "{L}. {w}", "{L}: {w}", "{L}) {w}", "({L}) {w}", "{L} - {w}", "{L} · {w}", "Option {L}: {w}", "{L}:{w}", "{L} – {w}"]
    WORDS = ["Report", "Plan", "Fix"]
    for form in FORMS:
        check(f"option_labels: {form.replace('{L}', 'A').replace('{w}', 'Report')!r} loses its letter at each place", ol.strip_letters([form.format(L=chr(65 + i), w=w) for i, w in enumerate(WORDS)]) == WORDS, form)
        check(f"option_labels: …with the letters in lower case ({form!r})", ol.strip_letters([form.format(L=chr(97 + i), w=w) for i, w in enumerate(WORDS)]) == WORDS, form)
    check("option_labels: four to six options strip too, and an extra space around the rest is dropped", ol.strip_letters(["A  Report", "B Plan", "C Fix", "D Test"]) == ["Report", "Plan", "Fix", "Test"]
          and len(ol.strip_letters([f"{chr(65 + i)} word{i}" for i in range(6)])) == 6 and ol.strip_letters([f"{chr(65 + i)} word{i}" for i in range(6)])[5] == "word5")
    WAKE = ["A wake alone", "A dropped step", "A third thing"]
    check("option_labels: labels that only start with the word \"A\" are kept whole (the order test: option 2 must open with B)", ol.strip_letters(WAKE) == WAKE, ol.strip_letters(WAKE))
    check("option_labels: letters out of order (A, C, B) are kept whole", ol.strip_letters(["A Report", "C Plan", "B Fix"]) == ["A Report", "C Plan", "B Fix"])
    check("option_labels: a mix where only some labels carry their letter is kept whole", ol.strip_letters(["A Report", "Plan", "C Fix"]) == ["A Report", "Plan", "C Fix"]
          and ol.strip_letters(["A Report", "B Plan", "Fix"]) == ["A Report", "B Plan", "Fix"] and ol.strip_letters(["Report", "B Plan", "C Fix"]) == ["Report", "B Plan", "C Fix"])
    check("option_labels: two options are kept as they are (no badge is drawn there)", ol.strip_letters(["A Report", "B Plan"]) == ["A Report", "B Plan"] and ol.strip_letters(["A"]) == ["A"])
    check("option_labels: a letter inside a word is no letter (Apple, Banana, Cherry stay whole)", ol.strip_letters(["Apple", "Banana", "Cherry"]) == ["Apple", "Banana", "Cherry"]
          and ol.strip_letters(["A.pdf", "B.pdf", "C.pdf"]) == ["A.pdf", "B.pdf", "C.pdf"])
    check("option_labels: a label that is only its letter strips to nothing; the plain list names it by the letter", ol.strip_letters(["A", "B Plan", "C Fix"]) == ["", "Plan", "Fix"]
          and ol.strip_letters(["A", "B", "C"]) == ["", "", ""] and ol.strip_letters(["Option A", "(B)", "C."]) == ["", "", ""] and ol.listed("", 2) == "C" and ol.listed("Plan", 2) == "Plan")
    check("option_labels: pick_words reads \"B · Plan\", the letter alone for a letter-only option, the bare label with no letter", ol.pick_words("Plan", "B") == "B · Plan" and ol.pick_words("A", "A") == "A"
          and ol.pick_words("Plan", "") == "Plan" and ol.pick_words("", "B") == "")
    LAB = ["A Report", "B Plan", "C Fix"]
    check("options_of in both renderers: the labels as the card shows them, and as stored with raw=True; the line and the recommended flag do not move",
          all([o["label"] for o in m.options_of({"metadata": {"options": opts_of(*LAB)}})] == WORDS and [o["label"] for o in m.options_of({"metadata": {"options": opts_of(*LAB)}}, raw=True)] == LAB
              and [o["recommended"] for o in m.options_of({"metadata": {"options": opts_of(*LAB)}})] == [False, True, False]
              and m.options_of({"metadata": {"options": opts_of(*LAB)}})[0]["line"] == "Line 0" for m in (render, r2)))
    check("options_of: a list that was misshaped still draws nothing (two recommended), and a card of whole labels is unchanged", all(m.options_of({"metadata": {"options": [dict(o, recommended=True) for o in opts_of(*LAB)]}}) == []
          and [o["label"] for o in m.options_of({"metadata": {"options": opts_of(*WAKE)}})] == WAKE for m in (render, r2)))
    check("the plain option lines (tool replies, board.md, the brief) read the same", render.option_lines({"metadata": {"options": opts_of(*LAB)}})[1] == "Plan (recommended): Line 1"
          and r2.option_lines({"metadata": {"options": opts_of(*LAB)}})[0] == "Report: Line 0" and r2.option_lines({"metadata": {"options": opts_of("A", "B Plan", "C Fix")}})[0] == "A: Line 0")
    from stackshot.github import ghsync; from stackshot.model import ask_read
    check("the History line of an options edit (ghsync._options_text) lists the shown labels", ghsync._options_text(opts_of(*LAB)).splitlines()[0] == "- Report: Line 0"
          and ghsync._options_text(opts_of(*WAKE)).splitlines()[0] == "- A wake alone: Line 0" and ghsync._options_text(None) == "")
    check("the audit reads the recommended option by its shown label: a Recommend part that names \"Plan\" names it", ask_read.recommend_missing({"ask": "Decide: which · Recommend: Plan · Stakes: a day · By: no date", "options": opts_of(*LAB)}) == ""
          and ask_read.recommend_missing({"ask": "Decide: which · Recommend: Report · Stakes: a day · By: no date", "options": opts_of(*LAB)}) == "Plan"
          and ask_read.recommend_missing({"ask": "Decide: which · Recommend: B Plan · Stakes: a day · By: no date", "options": opts_of(*LAB)}) == "")
    ASKL = "Decide: which · Recommend: B, Plan · Stakes: a day · By: no date"
    item(60, needs=["decision"], ask=ASKL, options=opts_of(*LAB)); item(61, needs=["decision"], ask=ASKL, options=opts_of(*WAKE)); item(62, needs=["decision"], ask=ASKL, options=opts_of("A", "B Plan", "C Fix"))
    b60, b61, b62 = (box(get(f"/items/a{i}").text) for i in (60, 61, 62))
    check("a card whose labels repeat their letters reads \"[A] Report\", never \"[A] A Report\"", re.findall(r'<span class="akey">(.)</span>([^<]*)</span>', b60) == [("A", "Report"), ("B", "Plan"), ("C", "Fix")]
          and vals(b60) == ["A · Report", "B · Plan", "C · Fix"] and "A Report" not in b60, b60[:500])
    check("…a card of words that start with \"A\" keeps them whole under the badge", re.findall(r'<span class="akey">(.)</span>([^<]*)</span>', b61) == [("A", "A wake alone"), ("B", "A dropped step"), ("C", "A third thing")]
          and vals(b61) == ["A · A wake alone", "B · A dropped step", "C · A third thing"], b61[:500])
    check("…a label that was only its letter draws the badge alone and posts the letter", re.findall(r'<span class="akey">(.)</span>([^<]*)</span>', b62) == [("A", ""), ("B", "Plan"), ("C", "Fix")] and vals(b62) == ["A", "B · Plan", "C · Fix"], b62[:500])
    _wapp._board_home_drop(); hm60 = get("/").text
    hrow60 = re.search(r'<form class="hanswer" data-cards method="post" action="/items/a60/answer".*?</form>', hm60, re.S)
    check("the home row draws the same stripped cards", bool(hrow60) and re.findall(r'name="choice" value="([^"]*)"', hrow60.group(0)) == ["A · Report", "B · Plan", "C · Fix"] and "A Report" not in hrow60.group(0), hm60[:200])
    # a pick lands on a stripped card whichever form the answer comes in: the card's own "A · Report", the bare shown label, the label as stored, a page loaded before the change ("A · A Report")
    for pick in ("A · Report", "Report", "A Report", "A · A Report"):
        check(f"_split_letter on a stripped card: {pick!r} is the first option", _web_answers._split_letter(rd(60), pick) == ("Report", "A" if "·" in pick else ""), _web_answers._split_letter(rd(60), pick))
    check("_split_letter on a stripped card: a letter at another place, or past the options, is still left for the stale check", _web_answers._split_letter(rd(60), "B · Report") == ("B · Report", "")
          and _web_answers._split_letter(rd(60), "D · Fix") == ("D · Fix", "") and _web_answers._split_letter(rd(60), "Nowhere") == ("Nowhere", "") and _web_answers._split_letter(rd(60), "A") == ("A", ""))
    check("_split_letter on a card of whole labels: unchanged (\"A · A wake alone\" is its first option, the bare label has no letter)", _web_answers._split_letter(rd(61), "A · A wake alone") == ("A wake alone", "A")
          and _web_answers._split_letter(rd(61), "A wake alone") == ("A wake alone", "") and _web_answers._split_letter(rd(61), "B · A dropped step") == ("A dropped step", "B") and _web_answers._split_letter(rd(61), "A") == ("A", ""))
    check("_split_letter on a card with a letter-only option: the letter alone, \"A · A\" or the stored label", all(_web_answers._split_letter(rd(62), p) == ("A", "A") for p in ("A", "a", "A · A"))
          and _web_answers._split_letter(rd(62), "A · Plan") == ("A · Plan", "") and _web_answers._split_letter(rd(62), "B · Plan") == ("Plan", "B") and _web_answers._split_letter(rd(62), "B") == ("B", ""))
    check("…and the same cards with only two options (no badge) keep their labels: \"A · Report\" is no option", _web_answers._split_letter({"metadata": {"options": opts_of("A Report", "B Plan")}}, "A · Report") == ("A · Report", "")
          and _web_answers._split_letter({"metadata": {"options": opts_of("A Report", "B Plan")}}, "A Report") == ("A Report", ""))
    for n, (src, pick, want_choice, want_letter) in enumerate((("A · Report", "A · Report", "Report", "A"), ("the shown label", "Plan", "Plan", ""), ("the stored label", "C Fix", "Fix", ""), ("an old page", "C · C Fix", "Fix", "C"))):
        g = 63 + n; item(g, needs=["decision"], ask=ASKL, options=opts_of(*LAB))
        r = post(f"/items/a{g}/answer", {"token": tok(f"a{g}"), "choice": pick})
        am = rd(g)["metadata"]; a_ = (am.get("answers") or [{}])[-1]
        check(f"a pick of {src} ({pick!r}) lands: stored under the shown label, the option's line kept, the letter beside it only when the box drew it",
              "sent=decision" in r.headers["location"] and a_.get("choice") == want_choice and a_.get("letter", "") == want_letter and a_.get("choice_line") == f"Line {WORDS.index(want_choice)}" and "options" not in am, (r.headers["location"], a_))
        check(f"…the answer keeps the options as stored (read again, they strip again: no letter lost twice) ({pick!r})", [o["label"] for o in a_.get("options") or []] == LAB
              and [o["label"] for o in r2.options_of({"metadata": {"options": a_["options"]}})] == WORDS, a_.get("options"))
    a63 = rd(63)["metadata"]["answers"][-1]
    check("…its words read \"A · Report\" in the notice and the saved note (never \"A · A Report\")", _web_answers._answer_words(a63).startswith("A · Report") and "**A · Report**" in _web_answers._answer_note(a63) and "A · A Report" not in get("/items/a63").text
          and "A · Report" in get("/items/a63").text, _web_answers._answer_words(a63))
    item(67, needs=["decision"], ask=ASKL, options=opts_of("A", "B Plan", "C Fix"))
    r = post("/items/a67/answer", {"token": tok("a67"), "choice": "A"}); a67 = rd(67)["metadata"].get("answers", [{}])[-1]
    check("a pick of the letter-only card (\"A\") lands on the first option, stored under its label as stored", "sent=decision" in r.headers["location"] and a67.get("choice") == "A" and a67.get("letter") == "A" and a67.get("choice_line") == "Line 0", (r.headers["location"], a67))
    check("…and it reads as the letter alone in the notice, the note and the History", _web_answers._answer_words(a67).startswith("A") and not _web_answers._answer_words(a67).startswith("A ·") and "**A**" in _web_answers._answer_note(a67) and "A · A" not in get("/items/a67").text)
    item(68, needs=["decision"], ask=ASKL, options=opts_of(*WAKE)); r = post("/items/a68/answer", {"token": tok("a68"), "choice": "B · A dropped step"}); a68 = rd(68)["metadata"].get("answers", [{}])[-1]
    check("a pick on a card of whole labels lands as before (the label whole, the letter beside it)", "sent=decision" in r.headers["location"] and a68.get("choice") == "A dropped step" and a68.get("letter") == "B" and [o["label"] for o in a68.get("options", [])] == WAKE, a68)
    item(69, needs=["decision"], ask=ASKL, options=opts_of(*LAB)); r = post("/items/a69/answer", {"token": tok("a69"), "choice": "B · Report"})
    check("a letter at another option's place is stale on a stripped card too, nothing recorded", "sent=stale" in r.headers["location"] and not rd(69)["metadata"].get("answers"), r.headers["location"])

    # a one-character pick that is a letter but not an ASCII one ("ß" upper-cases to "SS", "ﬁ" to "FI") is no option: stale like any unknown choice, never an error
    item(72, needs=["decision"], ask=ASKL, options=opts_of("A", "B Plan", "C Fix"))
    check("_split_letter with a one-character non-ASCII letter on a card with a letter-only option: left whole for the stale check, no exception",
          all(_web_answers._split_letter(rd(72), p) == (p, "") for p in ("ß", "ﬁ", "ŉ")) and _web_answers._split_letter(rd(72), "a") == ("A", "A"))
    for n, pick in enumerate(("ß", "ﬁ")):
        g = 73 + n; item(g, needs=["decision"], ask=ASKL, options=opts_of("A", "B Plan", "C Fix"))
        r = post(f"/items/a{g}/answer", {"token": tok(f"a{g}"), "choice": pick})
        check(f"a posted pick of {pick!r} is refused as stale, nothing recorded (no server error)", r.status_code == 303 and "sent=stale" in r.headers["location"] and not rd(g)["metadata"].get("answers"), (r.status_code, r.headers.get("location")))

    # two labels that would read the same once their letters are dropped ("A Report", "B Report") stay whole, so a pick by letter lands on the option it names
    COLL = ["A Report", "B Report", "C Fix"]
    check("option_labels: labels that would collide once stripped (case aside) are kept whole; a label that is only its letter does not count as a collision",
          ol.strip_letters(COLL) == COLL and ol.strip_letters(["A Plan", "B plan", "C Fix"]) == ["A Plan", "B plan", "C Fix"] and ol.strip_letters(["A", "B", "C Fix"]) == ["", "", "Fix"])
    LCOLL = ["A", "B A", "C X"]      # option A strips to "" and is stored under "A"; option B would strip to "A" too
    check("option_labels: a letter-only label collides with another label's stripped rest by the name it is stored under, so the list is kept whole", ol.strip_letters(LCOLL) == LCOLL and ol.strip_letters(["a", "B A", "C X"]) == ["a", "B A", "C X"])
    item(71, needs=["decision"], ask=ASKL, options=opts_of(*LCOLL))
    r = post("/items/a71/answer", {"token": tok("a71"), "choice": "B · B A"}); a71 = rd(71)["metadata"].get("answers", [{}])[-1]
    check("a pick of option B on [A, B A, C X] lands on option B, not on option A", "sent=decision" in r.headers["location"] and a71.get("choice") == "B A" and a71.get("letter") == "B" and a71.get("choice_line") == "Line 1", (r.headers["location"], a71))
    check("options_of in both renderers: colliding labels draw whole", all([o["label"] for o in m.options_of({"metadata": {"options": opts_of(*COLL)}})] == COLL for m in (render, r2)))
    item(70, needs=["decision"], ask=ASKL, options=opts_of(*COLL))
    check("_split_letter on colliding labels: the letter picks its own place", _web_answers._split_letter(rd(70), "B · B Report") == ("B Report", "B") and _web_answers._split_letter(rd(70), "A · A Report") == ("A Report", "A"))
    r = post("/items/a70/answer", {"token": tok("a70"), "choice": "B · B Report"}); a70 = rd(70)["metadata"].get("answers", [{}])[-1]
    check("a pick of the second of two colliding labels lands on the second option, not the first", "sent=decision" in r.headers["location"] and a70.get("choice") == "B Report" and a70.get("letter") == "B"
          and a70.get("choice_line") == "Line 1", (r.headers["location"], a70))

    # a wait that ends hands the item's own options to the owner as stored: the post-wake question reads them raw, so a letter the card draws is not stripped out of the store
    for stored in (["A Report", "B Plan", "C Fix"], ["A", "B", "C"]):
        wm = {"needs": ["wait"], "ask": ASKL, "options": opts_of(*stored)}
        wask, wopts = watching_svc.watch_ask("a72", wm, "its wait ended")
        _watch.turn_to_owner(wm, "", wask, wopts, "its wait ended", time.time())
        check(f"a wait that ends keeps the stored options {stored}: the post-wake question carries them, the item stores them unchanged",
              wask == ASKL and [o["label"] for o in wopts] == stored and wm["options"] == opts_of(*stored), (wask, wm.get("options")))

    # ---- 3. the home is drawn on request; a write from shows at the next read
    h0 = get("/").text
    item(10, subject="[work] fresh item ten")
    h1 = get("/").text
    check("the home keeps its draw for a moment (a file written under it is not on it yet)", "fresh item ten" not in h0 and "fresh item ten" not in h1)
    post("/for-you/seen", {"id": "all"})
    check("…and a write from a page drops it: the next read draws again", "fresh item ten" in get("/").text)
    item(11, subject="[work] fresh item eleven")
    _wapp._board_home_drop()
    check("a drop (what a publish does) makes the next read draw again", "fresh item eleven" in get("/").text)

    # a failed draw is not tried again on every request: the last good copy is served, then the back-off ends
    class _Boom:
        calls = 0
        def __init__(self, *a, **k): type(self).calls += 1; raise RuntimeError("draw failed (test)")
    real_board, real_backoff = r2.Board, _rt_board._BOARD_FAIL_BACKOFF_S
    try:
        good = get("/").text; _wapp._board_home_drop(); r2.Board = _Boom
        rs = [get("/") for _ in range(5)]
        check("a failed draw: one attempt for five requests, each served the last good copy (200), marked as not current", _Boom.calls == 1 and all(x.status_code == 200 and x.text == _rt_board._behind(good) for x in rs), (_Boom.calls, [x.status_code for x in rs]))
        _wapp._board_home_drop(); get("/")
        check("a drop (a write) during the back-off does not draw again", _Boom.calls == 1, _Boom.calls)
        _web_board_home._BOARD_HOME["failed"] -= _rt_board._BOARD_FAIL_BACKOFF_S + 1; get("/")
        check("...after the back-off one more attempt is made (and a failure starts it again)", _Boom.calls == 2 and get("/").status_code == 200 and _Boom.calls == 2, _Boom.calls)
        _web_board_home._BOARD_HOME.update(html=None, at=0.0, failed=0.0); _Boom.calls = 0
        rs = [get("/") for _ in range(4)]
        check("a failed draw with no good copy: one attempt, then the plain 503 for each request", _Boom.calls == 1 and all(x.status_code == 503 for x in rs), (_Boom.calls, [x.status_code for x in rs]))
        r2.Board = real_board; _web_board_home._BOARD_HOME["failed"] = 0.0
        check("...and once the draw works again the page is served", get("/").status_code == 200)
    finally:
        r2.Board = real_board; _rt_board._BOARD_FAIL_BACKOFF_S = real_backoff; _web_board_home._BOARD_HOME["failed"] = 0.0

    # a slow draw that then fails backs off from the moment it failed, not from the moment it started
    class _SlowBoom:
        raised = 0.0
        def __init__(self, *a, **k): time.sleep(0.2); _SlowBoom.raised = time.time(); raise RuntimeError("slow draw failed (test)")
    try:
        r2.Board = _SlowBoom; _web_board_home._BOARD_HOME.update(html=None, at=0.0, failed=0.0); get("/"); t_after = time.time()
        check("a slow failing draw records the time it failed (between the raise and the return), not the time it started", _SlowBoom.raised > 0 and _SlowBoom.raised <= _web_board_home._BOARD_HOME["failed"] <= t_after, (_SlowBoom.raised, _web_board_home._BOARD_HOME["failed"], t_after))
    finally:
        r2.Board = real_board; _web_board_home._BOARD_HOME.update(html=None, at=0.0, failed=0.0)

    # /render-stamp never waits for a draw and never answers 0; an expired or absent copy is drawn once in the background, so an open page sees the new stamp at its next poll
    import threading
    def settle(limit=10.0):
        dl = time.time() + limit
        while _rt_board._BOARD_HOME_LOCK.locked() and time.time() < dl: time.sleep(0.02)
        return not _rt_board._BOARD_HOME_LOCK.locked()
    class _Count:
        calls = 0
        def __init__(self, *a, **k): _Count.calls += 1; self.b = real_board(*a, **k)
        def html(self): return self.b.html()
    gate = threading.Event()
    class _Slow(_Count):
        def html(self): gate.wait(10); return self.b.html()
    try:
        # after a restart (nothing held): 503 at once, one background draw, then the stamp
        _web_board_home._BOARD_HOME.update(html=None, at=0.0, drawn=0, failed=0.0); r2.Board = _Count; _Count.calls = 0
        t0 = time.time(); r = get("/render-stamp")
        check("render-stamp with nothing held: 503 JSON without a ts, uncached, answered at once", r.status_code == 503 and "ts" not in r.json() and r.headers.get("cache-control") == "no-store" and time.time() - t0 < 5, (r.status_code, r.text))
        check("...and it started one background draw, so the next poll has a stamp (no 'unreachable' until someone loads the home)", settle() and _Count.calls == 1, _Count.calls)
        r = get("/render-stamp"); ts0 = r.json().get("ts")
        check("render-stamp after that draw: the page's own stamp, a positive number, and no new draw", r.status_code == 200 and isinstance(ts0, int) and ts0 > 1.7e9 and _Count.calls == 1
              and f'<meta name="stackshot-rendered" content="{ts0}">' in _web_board_home._BOARD_HOME["html"], (r.text, _Count.calls))
        # a write: the poll answers with the held stamp at once, the next sees the new one
        old = ts0 - 100
        _web_board_home._BOARD_HOME["html"] = _web_board_home._BOARD_HOME["html"].replace(f'content="{ts0}"', f'content="{old}"', 1)
        _wapp._board_home_drop(); n1 = _Count.calls
        r = get("/render-stamp")
        check("render-stamp after a write (a drop): the held stamp at once, never 0", r.status_code == 200 and r.json().get("ts") == old, r.text)
        check("...one background draw ran, and the next poll sees the newer stamp (an open page then fetches the new copy)", settle() and _Count.calls == n1 + 1 and get("/render-stamp").json().get("ts", 0) > old, (_Count.calls, n1))
        # the stamp's version: the page frame and block fingerprints of the held copy. A draw with the same content has a newer stamp and the same version (an open page then fetches nothing); a changed block changes it
        held = _web_board_home._BOARD_HOME["html"]
        vm = re.search(r'<meta name="stackshot-shell" content="([^"]*)">', held), re.search(r'<meta name="stackshot-blocks" content="([^"]*)">', held)
        r = get("/render-stamp"); v0 = r.json().get("v")
        check("render-stamp carries v: the held copy's shell and blocks fingerprints joined by |", bool(vm[0] and vm[1]) and v0 == f"{vm[0].group(1)}|{vm[1].group(1)}", (r.text, v0))
        _wapp._board_home_drop(); n5 = _Count.calls
        get("/render-stamp"); settle()
        r = get("/render-stamp")
        check("a redraw of an unchanged board: a newer or equal stamp and the same v", settle() and _Count.calls == n5 + 1 and r.json().get("v") == v0 and r.json().get("ts", 0) >= old, (r.text, v0))
        _web_board_home._BOARD_HOME["html"] = _web_board_home._BOARD_HOME["html"].replace(f'name="stackshot-blocks" content="', 'name="stackshot-blocks" content="zz=0 ', 1)
        check("a changed block fingerprint: another v", get("/render-stamp").json().get("v") != v0)
        r = get("/render-stamp", headers={"X-Sala-Shell": "1"})
        check("render-stamp asked by the shell: the same JSON answer", r.status_code == 200 and "ts" in r.json(), r.text)
        # a burst of polls with a slow draw: at most one draw, no waiting
        _wapp._board_home_drop(); n2 = _Count.calls; r2.Board = _Slow; gate.clear()
        t0 = time.time(); rs = [get("/render-stamp") for _ in range(6)]
        check("a burst of polls while a draw runs: all answered at once with the held stamp, and only one draw started", all(x.status_code == 200 and x.json().get("ts", 0) > 0 for x in rs) and time.time() - t0 < 5 and _Count.calls == n2 + 1, (_Count.calls, n2, [x.status_code for x in rs]))
        gate.set()
        check("...the draw ends and the lock is free again", settle())
        # a drop while a draw runs: the copy it finishes is held but not marked fresh, so the next read draws again
        _wapp._board_home_drop(); n4 = _Count.calls; r2.Board = _Slow; gate.clear()
        get("/render-stamp")
        dl = time.time() + 10
        while _Count.calls == n4 and time.time() < dl: time.sleep(0.02)
        _wapp._board_home_drop(); gate.set()
        check("a drop while a draw runs: the draw ends, its copy is held, and it is not marked fresh (at stays 0)", settle() and _Count.calls == n4 + 1 and _web_board_home._BOARD_HOME["html"] is not None and _web_board_home._BOARD_HOME["at"] == 0.0, (_Count.calls, n4, _web_board_home._BOARD_HOME["at"]))
        r2.Board = _Count
        # the lock held elsewhere (a draw by a page request): the poll does not wait for it and starts nothing
        _wapp._board_home_drop(); n3 = _Count.calls; r2.Board = _Count
        _rt_board._BOARD_HOME_LOCK.acquire()
        try:
            t0 = time.time(); r = get("/render-stamp")
            check("render-stamp while a draw holds the lock: answered at once, no second draw", r.status_code == 200 and time.time() - t0 < 5 and _Count.calls == n3, (r.status_code, _Count.calls, n3))
        finally:
            _rt_board._BOARD_HOME_LOCK.release()
        def joined():
            for t in threading.enumerate():
                if t.name == "home-draw":
                    t.join(10)
        joined()
        # a write by someone else: the held copy at once, marked, one draw behind it, then the new one unmarked; a person's own write and an old copy are drawn first
        r2.Board = _Count; _web_board_home._BOARD_HOME.update(failed=0.0); _wapp._board_home_drop(); get("/"); joined()
        n6 = _Count.calls; _wapp._board_home_drop(serve_behind=True); r2.Board = _Slow; gate.clear()
        t0 = time.time(); rs = [get("/") for _ in range(3)]
        check("after another's write the held copy is answered at once, marked as not current, and one draw starts", all(x.status_code == 200 and " data-behind class=\"old\" " in x.text for x in rs) and time.time() - t0 < 5 and _Count.calls == n6 + 1, (_Count.calls, n6))
        gate.set(); joined(); r2.Board = _Count
        r = get("/")
        check("...and the next read takes the new draw, unmarked, with no other draw", " data-behind class=" not in r.text and _Count.calls == n6 + 1, _Count.calls)
        _wapp._board_home_drop(serve_behind=True, writer=""); r = get("/")
        check("after the reader's own write no copy from before it: drawn first", " data-behind class=" not in r.text and _Count.calls == n6 + 2, _Count.calls)
        _web_board_home._BOARD_HOME.update(at=0.0, drawn=int(time.time() - _rt_board._BOARD_BEHIND_MAX_S - 5)); r = get("/")
        check("a copy older than the limit is drawn first", " data-behind class=" not in r.text and _Count.calls == n6 + 3, _Count.calls)
        # a server that keeps the homes ready: a copy is current while nothing changed, however old; a change marks it and draws it behind
        from stackshot.web import home_inputs as _inputs_mod
        try:
            _rt_board._KEEPING.update(on=True, inputs=None); _rel2.keep_units()
            _web_board_home._BOARD_HOME.update(failed=0.0); _wapp._board_home_drop(); get("/"); joined(); n7 = _Count.calls
            check("two readings with nothing changed are the same value", _inputs_mod.signature() == _inputs_mod.signature())
            _web_board_home._BOARD_HOME.update(at=time.time() - 250, drawn=int(time.time()) - 250, made=time.time() - 250)
            r = get("/")
            check("a quiet spell, nothing changed: the copy, unmarked, with no draw", " data-behind class=" not in r.text and _Count.calls == n7, (_Count.calls, n7))
            item = next((T / "store/a").glob("*.json"))
            os.utime(item, ns=(time.time_ns(), time.time_ns() + 1))
            gate.clear(); r2.Board = _Slow
            _rt_board._board_home_look()
            r = get("/")
            check("a file of the store written by another process: the held copy at once, marked, one draw queued", " data-behind class=\"old\" " in r.text and _Count.calls <= n7 + 1, (_Count.calls, n7))
            gate.set(); joined(); r2.Board = _Count
            r = get("/")
            check("...and after that draw it is current again", " data-behind class=" not in r.text and _Count.calls == n7 + 1, (_Count.calls, n7))
            # not every input is watched: a copy drawn longer ago than the limit is drawn again with no change seen
            _web_board_home._BOARD_HOME["made"] = time.time() - _rt_board._REDRAW_S - 1
            r = get("/"); joined()
            check("a copy drawn longer ago than the limit: handed over marked, and drawn again behind", " data-behind class=" in r.text and " data-behind class=" not in get("/").text and _Count.calls == n7 + 2, (_Count.calls, n7))
            # what one look costs: the CPU time of the reading on a store of 2,500 items and a page registry of the live size, printed for the CI log
            from stackshot.core import store as _st
            big = T / "look-cost"; (big / "a").mkdir(parents=True)
            for i in range(2500):
                (big / "a" / f"{i + 1}.json").write_text(json.dumps({"id": str(i + 1), "subject": "a made-up goal", "status": "open", "metadata": {"project": "projects/alpha"}}))
            (big / "projects.json").write_text(json.dumps({"pages": {f"projects/made-up-{i}": {"name": f"made-up-{i}", "description": "x" * 450} for i in range(1000)}}))
            was_store, _st.STORE = _st.STORE, big
            try:
                _inputs_mod.signature()
                t0 = time.thread_time()
                for _ in range(5):
                    _inputs_mod.signature()
                tick_ms = (time.thread_time() - t0) * 1000 / 5
            finally:
                _st.STORE = was_store
            print(f"home look: {tick_ms:.1f} ms CPU a tick at 2500 items, {tick_ms / (_rt_board._LOOK_S * 10):.2f}% of a core at one tick each {_rt_board._LOOK_S:.0f} s", flush=True)
        finally:
            gate.set(); r2.Board = _Count
            _rt_board._KEEPING.update(on=False, inputs=None); _rel2._KEEP.update(on=False, at=0.0, got=None)
        check("a marked copy shows no answer form on its rows, its place kept", "body:has(#rendered[data-behind]) li.irow form.hanswer{visibility:hidden}" in get("/").text)
        # the release units: a server that keeps them does not ask systemctl again inside a draw
        asked, was = [], _rel2._run
        _rel2._run = lambda argv: (asked.append(argv), "")[1]
        try:
            _rel2.keep_units(); _rel2._KEEP.update(at=0.0, got=None)
            _rel2.release_starts(); _rel2.release_starts()
            check("kept release units are asked for once, not by each draw", len(asked) == 1, asked)
        finally:
            _rel2._run = was; _rel2._KEEP.update(on=False, at=0.0, got=None)
        _web_board_home._BOARD_HOME["at"] = time.time()
        # a failing draw: polls within the back-off start no more than the one attempt
        _wapp._board_home_drop(); _web_board_home._BOARD_HOME["failed"] = 0.0; r2.Board = _Boom; _Boom.calls = 0
        for _ in range(5): get("/render-stamp"); settle()
        check("polls after a failed draw: one attempt in all (the back-off holds), the held stamp still answered", _Boom.calls == 1 and get("/render-stamp").status_code == 200, _Boom.calls)
        r2.Board = _Count; _web_board_home._BOARD_HOME["failed"] = 0.0; _web_board_home._BOARD_HOME["at"] = time.time()
        # a page with no stamp of its own, and one with no usable time (held and not expired, so nothing redraws it)
        _web_board_home._BOARD_HOME.update(html="<!doctype html><title>no stamp</title>", drawn=1790000000, at=time.time())
        r = get("/render-stamp")
        check("render-stamp for a page with no stamp of its own: the time it was drawn", r.status_code == 200 and r.json() == {"ts": 1790000000}, r.text)
        _web_board_home._BOARD_HOME.update(html="<!doctype html><title>no stamp</title>", drawn=0, at=time.time())
        r = get("/render-stamp")
        check("render-stamp with no usable time at all: 503, never ts 0", r.status_code == 503 and "ts" not in r.json(), r.text)

        # the long poll: /render-stamp?after=<stamp> holds while the stamp is still that one, and answers when a draw ends after a write
        class _Fresh(_Count):
            """Every draw carries a later stamp, as a draw in a later second does."""
            n = 0
            def html(self):
                _Fresh.n += 1
                return re.sub(r'(<meta name="stackshot-rendered" content=")\d+(">)', lambda m: f'{m.group(1)}{base + 100 * _Fresh.n}{m.group(2)}', self.b.html(), count=1)
        r2.Board = _Count; _web_board_home._BOARD_HOME.update(html=None, at=0.0, drawn=0, failed=0.0)
        get("/render-stamp"); settle(); base = get("/render-stamp").json()["ts"]
        r2.Board = _Fresh; _Fresh.n = 0
        _wapp._board_home_drop(); get("/render-stamp"); settle()                      # a held copy with a stamp the writes below move on from
        cur = get("/render-stamp").json()["ts"]
        results = {}
        def hold(key, path):
            t = time.time(); results[key] = (get(path), time.time() - t)
        def waiters_held(n, limit=10.0):
            dl = time.time() + limit
            while len(_web_board_home._HOLDS) < n and time.time() < dl: time.sleep(0.01)
            return len(_web_board_home._HOLDS) == n
        stale = threading.Thread(target=hold, args=("stale", f"/render-stamp?after={cur - 1}")); stale.start(); stale.join(10)
        check("a stale after: answered at once with the stamp held", results["stale"][0].json().get("ts") == cur and results["stale"][1] < 2, results["stale"][0].text)
        th = threading.Thread(target=hold, args=("w", f"/render-stamp?after={cur}")); th.start()
        held_ok = waiters_held(1); time.sleep(0.3)
        check("an after that is the stamp held: the request is held, not answered", held_ok and "w" not in results and th.is_alive())
        t_write = time.time(); _wapp._board_home_drop(); th.join(10)
        lag = time.time() - t_write
        check("a held request returns at once when a write is followed by a draw: the new stamp, never the old one", "w" in results and results["w"][0].status_code == 200 and results["w"][0].json()["ts"] > cur and lag < 2, (results.get("w") and results["w"][0].text, lag))
        print(f"  write to answer: {lag * 1000:.0f} ms")
        check("...one background draw answered it and the held request is gone", settle() and not _web_board_home._HOLDS, len(_web_board_home._HOLDS))
        cur = get("/render-stamp").json()["ts"]
        real_hold = _rt_board._STAMP_HOLD_S; _rt_board._STAMP_HOLD_S = 0.6
        try:
            th = threading.Thread(target=hold, args=("t", f"/render-stamp?after={cur}")); th.start(); th.join(10)
        finally:
            _rt_board._STAMP_HOLD_S = real_hold
        check("with no write the hold ends at its limit with the unchanged stamp", results["t"][0].status_code == 200 and results["t"][0].json().get("ts") == cur and 0.5 < results["t"][1] < 5 and not _web_board_home._HOLDS, (results["t"][0].text, results["t"][1]))
        real_max = _web_board_home.HOLD_MAX; _web_board_home.HOLD_MAX = 2; real_hold = _rt_board._STAMP_HOLD_S; _rt_board._STAMP_HOLD_S = 3.0
        try:
            ths = [threading.Thread(target=hold, args=(f"c{i}", f"/render-stamp?after={cur}")) for i in range(2)]
            for x in ths: x.start()
            full = waiters_held(2)
            th = threading.Thread(target=hold, args=("over", f"/render-stamp?after={cur}")); th.start(); th.join(10)
            check("over the cap of held requests: the plain stamp answer at once, no hold", full and results["over"][0].json().get("ts") == cur and results["over"][1] < 2 and len(_web_board_home._HOLDS) == 2, (results["over"][0].text, results["over"][1]))
            _wapp._board_home_drop()
            for x in ths: x.join(10)
            check("...the held ones still answer on a write, and the slots are free again", all(results[f"c{i}"][0].json()["ts"] > cur for i in range(2)) and settle() and not _web_board_home._HOLDS, [results[f"c{i}"][0].text for i in range(2)])
        finally:
            _web_board_home.HOLD_MAX = real_max; _rt_board._STAMP_HOLD_S = real_hold
        # a draw in the same second as the copy it replaces: the stamp counts whole seconds and an open page takes only a later one, so that draw carries the held stamp plus one
        class _Same(_Count):
            """Every draw carries the one stamp `same`, as two draws within one second do."""
            def html(self):
                return re.sub(r'(<meta name="stackshot-rendered" content=")\d+(">)', lambda m: f"{m.group(1)}{same}{m.group(2)}", self.b.html(), count=1)
        same = get("/render-stamp").json()["ts"] + 1000; r2.Board = _Same
        _wapp._board_home_drop(); get("/render-stamp"); settle()
        first = get("/render-stamp").json()["ts"]
        real_hold = _rt_board._STAMP_HOLD_S; _rt_board._STAMP_HOLD_S = 4.0
        try:
            th = threading.Thread(target=hold, args=("same", f"/render-stamp?after={first}")); th.start(); waiters_held(1)
            t_write = time.time(); _wapp._board_home_drop(); th.join(10); lag = time.time() - t_write
        finally:
            _rt_board._STAMP_HOLD_S = real_hold
        got = results["same"][0].json().get("ts") if "same" in results else None
        check("a draw in the same second as the copy it replaces carries a later stamp all the same: the held request answers at once with it, and the home served carries it",
              first == same and got == same + 1 and lag < 2 and settle() and f'<meta name="stackshot-rendered" content="{same + 1}">' in get("/").text, (first, same, got, lag))
        r2.Board = _Fresh
        cur = get("/render-stamp").json()["ts"]
        # the stop signal releases a held request at once
        from stackshot.web import stopping as _stopping
        th = threading.Thread(target=hold, args=("stop", f"/render-stamp?after={cur}")); th.start(); waiters_held(1)
        _stopping.begin(); t_stop = time.time(); th.join(10)
        check("a held request is released when the server is told to stop", "stop" in results and results["stop"][0].json().get("ts") == cur and time.time() - t_stop < 2, results.get("stop"))
        _stopping._STOP = False
        if _stopping._EVENT is not None: _stopping._EVENT.clear()
        # a client that goes away mid-hold frees its slot at once, not at the next wake or the limit
        import asyncio
        from starlette.requests import Request
        async def _left_mid_hold():
            gone = asyncio.Event()
            async def receive():
                if not gone.is_set():
                    await gone.wait()
                return {"type": "http.disconnect"}
            scope = {"type": "http", "method": "GET", "path": "/render-stamp", "query_string": f"after={cur}".encode(), "headers": [(b"cookie", f"{_signin._UI_COOKIE}={COOKIE}".encode())]}
            task = asyncio.ensure_future(_rt_board.board_render_stamp(Request(scope, receive)))
            dl = time.time() + 5
            while not _web_board_home._HOLDS and time.time() < dl: await asyncio.sleep(0.01)
            held = len(_web_board_home._HOLDS) == 1
            gone.set()
            done, _ = await asyncio.wait({task}, timeout=2)
            if not done: task.cancel()
            return held, bool(done)
        # the stop event above was armed on the test client's loop; drop it so this loop arms its own
        real_event = _stopping._EVENT; _stopping._EVENT = None
        try:
            held, freed = asyncio.run(_left_mid_hold())
        finally:
            _stopping._EVENT = real_event
        check("a client that disconnects mid-hold: the request ends and its slot is free before any write or the limit", held and freed and not _web_board_home._HOLDS, (held, freed, len(_web_board_home._HOLDS)))
        r = get("/render-stamp?after=abc"); check("an after that is no number: the plain answer", r.status_code == 200 and r.json().get("ts") == cur, r.text)
        # the event stream of the same address (web/live.py): its first look alone
        from stackshot.web import live as _live
        kept = (_stopping.stopping, _live.EVERY_S); looks = []
        _stopping.stopping, _live.EVERY_S = (lambda: bool(looks) or looks.append(1)), 0.0
        try:
            r = get("/render-stamp?live=1")
            check("the stream of /render-stamp answers the signed-in viewer with the held copy's stamp as its first event, never stored",
                  r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream") and r.headers["cache-control"] == "no-store" and r.text.startswith("data: {") and '"ts":' in r.text, (r.status_code, r.text[:200]))
            looks.clear(); os.environ["STACKSHOT_AUTH"] = "oauth"          # this part runs with sign-in off: asked for here
            try:
                r = get("/render-stamp?live=1", cookie="x", headers={"sec-fetch-mode": "cors"})
            finally:
                os.environ["STACKSHOT_AUTH"] = "off"
            check("... and no event to a request that is not signed in", r.status_code == 401 and not r.headers["content-type"].startswith("text/event-stream"), (r.status_code, r.text[:200]))
        finally:
            _stopping.stopping, _live.EVERY_S = kept
    finally:
        gate.set(); settle(); r2.Board = real_board; _wapp._board_home_drop(); _web_board_home._BOARD_HOME.update(html=None, drawn=0, failed=0.0)

print(f"\n{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
