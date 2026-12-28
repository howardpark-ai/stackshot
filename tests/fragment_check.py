"""Fragment check (a browser; run by .github/workflows/browser.yml). A request with the header `X-Sala-Shell: 1` gets a board page as a content-only fragment (docs/board-ui.md), a request without it the full
page as before. The board root and an item page are drawn by the real app (a made-up board and its one member, in a temporary folder, no network). Checked:

  - with the header, each page has no document wrapper (no html, head, body, #layout), no summary panel, no panel button and no Sessions icon, and carries `Vary: X-Sala-Shell`, no validators;
  - the home's and an item page's fragments have no site title and open on their count cards, the updated time drawn only once stale; the full page keeps the title, and on a one-board server (no shell, no
    board chips) so does every other page's fragment;
  - on a several-board server (the header opens under the account title) no page's fragment has a site title, and the full page keeps it; the brief asked for by a script's fetch (every fragment request here
    carries the headers a browser's fetch adds) answers its own fragment, never its bare article or a redirect to the item;
  - without the header the page is the full page (html, body, the panel, the panel button, and no Sessions icon, for the owner either) and carries the same Vary;
  - a signed-out request with the header gets a bare 401: no body, no redirect;
  - a fragment dropped into a host element of a scratch page renders (the page's own header and main) and its scripts run, raising no script error;
  - a host's own elements that share an id with the fragment's (decoys before the mount point) are neither read nor written, and each kind's own action acts on the fragment's elements;
  - every page, for the owner and for a member, on one board and on several, at 1280 and 390 px and under a shell's styles, leaves room above its first words;
  - the pages proved here are the pages of the registry the route list is drawn from (ui/fragment.py PAGES; tests/fragment_routes_scenario.py proves the list itself);
  - the Open items page (`/open`, four tabs, one per state) is swapped in like the others; opened as a page at 1280, 800 and 390 px its four tabs render inside the screen, the tab asked is marked, and a tap on another tab changes the address and the rows;
  - the item's page and its brief page show the title once, keep it in view under the header while the page scrolls and clear of the answer box, at 1280 and 390 px, light and dark, and in a shell;
  - on a phone, the home mounted inside a shell's own elements: a row's tap opens the item's sheet, a tap inside it acts, a tap closes it and a row takes a tap again; a click tip opens
    inside the wrapper; a shell that drops the fragment with the sheet open leaves nothing inert;
  - `window.SSI_init(root)` called two and three times leaves the same listeners on document and window, and one click runs one handler (one registered by a part of the fragment itself).

    tests/run-suite fragment_check     -> exit 0 / 1
    FRAGMENT_SHOTS=<folder> also saves screenshots there.
    (the browser, once per machine: uvx playwright@1.63.0 install chromium)"""
import html, http.server, json, logging, os, pathlib, re, subprocess, sys, threading, time
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _page_files, _scratch, _instance, _look_assets, _live_stub, _env
sys.path.insert(0, STACK)
tmp = _scratch.mkdtemp(prefix="fragment-check-"); T = pathlib.Path(tmp)
BOARD = "https://board.example.invalid"
NAME = "northwind"
ADA = "ada@example.invalid"
SECRET = "[masked secret]" + "s" * 32
(T / "secrets").mkdir()
(T / "secrets/identity").write_text(SECRET)
(T / "secrets/board-token").write_text("token-board-" + "t" * 40)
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
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state/anchors", "brain/projects", "touch"): (T / d).mkdir(parents=True)
now = time.time(); H = 3600
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "box-a", "claude": "1.0.0"}))
(T / "store/a/1.json").write_text(json.dumps({"id": "1", "subject": "[work] the agent job", "description": "- A fixture item.", "status": "open", "updated": now - 3 * H, "state_updated": now - 3 * H,
    "confirmed": now - 3 * H, "metadata": {"project": "projects/alpha", "mover": "alpha-build", "next": "alpha-build: build it"}}))
(T / "store/a/2.json").write_text(json.dumps({"id": "2", "subject": "[work] the question for ada", "description": "- A fixture item.", "status": "open", "updated": now - 3 * H, "state_updated": now - 3 * H,
    "confirmed": now - 3 * H, "metadata": {"project": "projects/alpha", "needs": ["decision"], "ask": "Decide: ship it? · Recommend: yes · Stakes: low · By: Fri", "next": "ada: decide"}}))
(T / "store/a/3.json").write_text(json.dumps({"id": "3", "subject": "[work] the closed job", "description": "- A fixture item.", "status": "completed", "updated": now - H, "state_updated": now - H,
    "confirmed": now - H, "metadata": {"project": "projects/alpha", "outcome": "done"}}))      # an outcome, else the Closed page's New section draws no row
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "status": "active"}}}))
(T / "store/next-id").write_text("40"); (T / "store/anchors.json").write_text("{}")
git = lambda *a: subprocess.run(["git", "-C", f"{tmp}/store", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)
git("init", "-q"); git("add", "-A"); git("commit", "-q", "-m", "fixture")

logging.disable(logging.INFO)
fails, ran = [], []


def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""), flush=True)


from starlette.testclient import TestClient
from stackshot.web import server, publish as _web_publish, ui as _ui
from stackshot.web.auth import signin as _signin
from stackshot.core import config as _cfg
from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route
from stackshot.audit import audit as _audit, audit_overview as _ov
from stackshot.web import runners as _runners
from stackshot.github import ghsync as _gh

_env.no_publish()
_cfg.CFG["sessions_proxy"] = {"url": "https://127.0.0.1:9", "host": "sessions.example.test"}      # a named manager listener: a manager listener is named, and the header still draws no Sessions icon (nothing is sent to it)
_signin._ui_client_id = lambda: "test-client"
_env.sign_in("google")
_audit.status = lambda *a, **k: {"enabled": True, "running": False, "last": None}
_ov.card = lambda *a, **k: {"groups": [], "note": ""}
_runners.enabled = lambda: False
_cfg.CFG.setdefault("audit", {})["enabled"] = True      # the Audits page draws its Audit now button only with the audit on
from stackshot.service import landed as _landed
check("the fixture has one closed item on the Closed page", _landed.record("a3", now - H, "done"))

HDR = {"X-Sala-Shell": "1", "Sec-Fetch-Dest": "empty", "Sec-Fetch-Mode": "cors", "Sec-Fetch-Site": "same-origin"}      # a shell's fetch, with the headers a browser adds to every script fetch
BOARD_VIEW = ("home", "item")      # the views a shell draws as its board view
ITEM = _gh.item_path("a1")
PATHS = {"home": "/", "item": ITEM, "project": "/projects/alpha", "brief": ITEM + "/brief", "runners": "/runners",
         "closed": "/closed", "projects": "/projects", "canvases": "/canvas", "audits": "/audits", "search": "/search?q=job", "open": "/open"}
OPEN_URLS = ["/open", "/open?state=mine", "/open?state=active", "/open?state=release", "/open?state=waiting"]
OPEN_FULL = {}      # the Open items page as a full page, per address (the stand-in board below serves them, so a tap on a tab is a real navigation)
FULL, FRAG = {}, {}
# the pages of the item that asks (a2), for the sends left in flight below: its item page as a fragment, its brief page, and the brief page read back after a send
ITEM2 = _gh.item_path("a2")
LEFT = {}
from stackshot.web.ui import fragment as _fragmod
check("every page of the fragment registry (ui/fragment.py PAGES, which the route list is drawn from) is proved here, and nothing else is", set(PATHS) == {p.key for p in _fragmod.PAGES}, (sorted(PATHS), [p.key for p in _fragmod.PAGES]))
# what moves or rewrites the page the script runs in; the fragment must hold none of it (the shell owns its own page), the page's own address is read through SSI_loc()
NAV = re.compile(r"location\.(?:reload|assign|replace)\(|location\.href\s*=[^=]|(?<![\w.$])location\.(?:pathname|search|hash|href)\b|history\.(?:pushState|replaceState|back|forward|go)\b|window\.open\(")
DRIVE = "top.location.href=a.pathname+a.search+a.hash;return"      # the one move a fragment makes itself: the Drive opener refuses to be framed (web/canvas_bar.py)
FRAME_MARKS = ("<html", "<head>", "<body", "</body", 'id="layout"', 'id="panel"', 'id="panel-open"', 'id="panel-edge"', 'id="panel-scrim"', 'sbtn', 'id="reload"', 'id="totop"')
app = server.mcp.http_app()
COOKIE = _signin._ui_sign(json.dumps({"email": ADA, "exp": time.time() + 3600}))
with _page_files.whole(TestClient(app, base_url=BOARD, raise_server_exceptions=False)) as c:
    for key, path in PATHS.items():
        c.cookies.clear(); c.cookies.set(_signin._UI_COOKIE, COOKIE)
        full = c.get(path, follow_redirects=False)
        frag = c.get(path, headers=HDR, follow_redirects=False)
        FULL[key], FRAG[key] = full, frag
        check(f"{key}: the full page answers 200 ({full.status_code}, {full.headers.get('location')})", full.status_code == 200)
        check(f"{key}: the fragment answers 200 ({frag.status_code})", frag.status_code == 200)
        check(f"{key}: the full page carries Vary: X-Sala-Shell", "x-sala-shell" in full.headers.get("vary", "").lower(), full.headers.get("vary"))
        check(f"{key}: the fragment carries Vary: X-Sala-Shell", "x-sala-shell" in frag.headers.get("vary", "").lower(), frag.headers.get("vary"))
        check(f"{key}: the fragment carries no validator", "etag" not in frag.headers and "last-modified" not in frag.headers, dict(frag.headers))
        for mark in FRAME_MARKS:
            check(f"{key}: the fragment has no {mark}", mark not in frag.text, frag.text[:300])
        for mark in ("<!doctype", "<html", "<body", 'id="layout"', 'id="panel"', 'id="panel-open"'):
            check(f"{key}: the full page keeps {mark}", mark in full.text.lower() or mark in full.text, full.text[:200])
        check(f"{key}: the full page has no Sessions icon, though a manager listener is named", 'sbtn' not in full.text and 'href="/sessions/"' not in full.text, full.text[:200])
        check(f"{key}: the fragment holds the page's main, its marker, its styles and its init entry", all(x in frag.text for x in ('<main', 'data-ss-fragment="1"', "<style data-ss-style>", "window.SSI_init", 'data-ss-part')), frag.text[:300])
        check(f"{key}: the fragment is no longer than the full page", len(frag.text) < len(full.text), (len(frag.text), len(full.text)))
        boot = (re.search(r"<script data-ss-boot>(.*?)</script>", frag.text, flags=re.S) or [0, ""])[1]
        check(f"{key}: the served boot is version 3 and its guard replaces an older one (compares with >=, never === 1)", "init.v=3;" in boot and bool(re.search(r"\.v>=3\)return", boot)) and "===1" not in boot, boot[:200])
        body = re.sub(r"<script data-ss-boot>.*?</script>", "", frag.text, flags=re.S)       # the init entry's own helpers read the document's address; every other script must not
        check(f"{key}: the fragment names the address it was drawn for (data-url)", f'data-url="{html.escape(path, quote=True)}"' in frag.text, frag.text[:300])
        loose = re.findall(r"""(?<![\w.$])document\.(?:getElementById\(|querySelector(?:All)?\(['"][^'"]*#)[^)]{0,30}""", body)
        check(f"{key}: no script of the fragment looks an id up in the whole document ({loose[:3]})", not loose, loose)
        left = NAV.findall(body.replace(DRIVE, ""))
        check(f"{key}: no reload, navigation, history call or window.open is left in the fragment ({left[:3]})", not left, left)
        check(f"{key}: the full page keeps its own scripts as they were (no SSI_ helper in it)", "SSI_" not in full.text, key)
        titled = [bool(re.search(r'<(?:h1|p) class="site[" ]', t)) for t in (full.text, frag.text)]
        check(f"{key}: the full page has the site title, the fragment too except on the home and an item page ({titled})", titled == [True, key not in BOARD_VIEW], titled)
        c.cookies.clear()
        out = c.get(path, headers=HDR, follow_redirects=False)
        check(f"{key}: signed out with the header, a bare 401 (not a redirect, no body) ({out.status_code}, {len(out.content)})", out.status_code == 401 and out.content == b"", out.headers)
        check(f"{key}: the signed-out 401 carries the Vary too", "x-sala-shell" in out.headers.get("vary", "").lower(), out.headers)
        out = c.get(path, follow_redirects=False)
        check(f"{key}: signed out without the header, the sign-in as before ({out.status_code})", out.status_code in (302, 401), out.status_code)
        check(f"{key}: that sign-in answer carries the Vary too", "x-sala-shell" in out.headers.get("vary", "").lower(), out.headers)
    c.cookies.clear(); c.cookies.set(_signin._UI_COOKIE, COOKIE)
    for name, path, hdr in (("item2", ITEM2, HDR), (ITEM2 + "/brief", ITEM2 + "/brief", {}), (ITEM2 + "/brief?sent=comment", ITEM2 + "/brief?sent=comment", {})):
        LEFT[name] = c.get(path, headers=hdr, follow_redirects=False)
        check(f"{path}: answers 200 ({LEFT[name].status_code})", LEFT[name].status_code == 200)
    LEFT["brief2"] = c.get(ITEM2 + "/brief", headers=HDR, follow_redirects=False)      # its full brief page as a fragment, for a shell to show next
    check(f"{ITEM2}/brief as a fragment: answers 200 ({LEFT['brief2'].status_code})", LEFT["brief2"].status_code == 200)
    for u in OPEN_URLS:
        OPEN_FULL[u] = c.get(u, follow_redirects=False)
        check(f"{u}: the full page answers 200 ({OPEN_FULL[u].status_code})", OPEN_FULL[u].status_code == 200)
check("the closed fragment's New section holds the closed item with its Clear", 'class="lclear"' in FRAG["closed"].text)
check("the project page names the project", "alpha" in FRAG["project"].text.lower(), FRAG["project"].text[:300])
check("the brief fragment is the item's brief", "agent job" in FRAG["brief"].text, FRAG["brief"].text[:300])
check("the item fragment names the item", "agent job" in FRAG["item"].text, FRAG["item"].text[:300])
print(f"drew {len(FRAG)} fragments: {[len(v.text) for v in FRAG.values()]}", flush=True)

# The same pages on a several-board server: a members file names two boards for the person, so the server offers the shell and every header opens under the account title. The pages are asked at the
# board's own address, as a shell asks them (a page the server moves to `/?board=` is followed there, as a browser's fetch follows it).
from stackshot.web.app import BoardAddress
SITE = re.compile(r'<(?:h1|p) class="site[" ]')
(T / "members.json").write_text(json.dumps({"ada": {"boards": [NAME, "eastwind"], "emails": [ADA]}}), encoding="utf-8")
_cfg.CFG["behind_frontdoor"] = {"members_file": str(T / "members.json"), "board_name": NAME, "identity_secret_file": str(T / "secrets/identity")}
SEVERAL, MEMBER = {}, {}
try:
    with _page_files.whole(TestClient(BoardAddress(app, "/" + NAME), base_url=BOARD, raise_server_exceptions=False)) as c:
        c.cookies.set(_signin._UI_COOKIE, COOKIE)
        for key, path in PATHS.items():
            SEVERAL[f"several-{key}"] = frag = c.get(f"/{NAME}{path}", headers=HDR)
            check(f"{key} on a several-board server: the fragment answers 200, its own page's ({frag.status_code}, {frag.url})", frag.status_code == 200 and 'data-ss-fragment="1"' in frag.text and (key != "brief" or "/brief" in str(frag.url)), frag.text[:300])
            check(f"{key} on a several-board server: the fragment has no site title", not SITE.search(frag.text), SITE.search(frag.text))
            full = c.get(f"/{NAME}{path}")
            check(f"{key} on a several-board server: the full page keeps the site title ({full.status_code})", full.status_code == 200 and bool(SITE.search(full.text)), full.text[:300])
    BOB, members = "bob@example.invalid", _cfg.CFG["members"]
    (T / "members.json").write_text(json.dumps({"ada": {"boards": [NAME, "eastwind"], "emails": [ADA]}, "bob": {"boards": [NAME, "eastwind"], "emails": [BOB]}}), encoding="utf-8")
    _cfg.CFG["members"] = [*members, {**members[0], "name": "bob", "emails": [BOB]}]
    try:
        with _page_files.whole(TestClient(BoardAddress(app, "/" + NAME), base_url=BOARD, raise_server_exceptions=False)) as c:
            c.cookies.set(_signin._UI_COOKIE, _signin._ui_sign(json.dumps({"email": BOB, "exp": time.time() + 3600})))
            for key, path in PATHS.items():
                page = c.get(f"/{NAME}{path}", headers=HDR)
                if page.status_code == 200 and 'data-ss-fragment="1"' in page.text:      # a page a member may not open is no page to measure
                    MEMBER[f"member-{key}"] = page
    finally:
        _cfg.CFG["members"] = members
finally:
    del _cfg.CFG["behind_frontdoor"]
check(f"a member opens pages of the several-board server ({sorted(MEMBER)})", {"member-item", "member-projects", "member-search", "member-open"} <= set(MEMBER))

# the same fragments for a person reading in a second language (made-up words): the panel button is labelled in that language and still belongs to the shell
from stackshot.web import uiprefs as _uiprefs
(T / "locale").mkdir()
(T / "locale/ko.json").write_text(json.dumps({"panel.button": "Panel (ko)", "panel.hide": "Hide (ko)", "panel.show": "Show (ko)"}))
_cfg.CFG.setdefault("ui", {})["locale_dir"] = str(T / "locale")
KO = {}
_uiprefs.set_lang(ADA, "ko")
with _page_files.whole(TestClient(app, base_url=BOARD, raise_server_exceptions=False)) as c:
    c.cookies.set(_signin._UI_COOKIE, COOKIE)
    for key, path in PATHS.items():
        KO[f"ko-{key}"] = frag = c.get(path, headers=HDR, follow_redirects=False)
        check(f"{key} in a second language: the fragment is in it and has no panel button", 'data-lang="ko"' in frag.text and 'id="panel-open"' not in frag.text, (frag.status_code, re.findall(r'data-lang="[^"]*"|<button[^>]*id="panel-open"[^>]*>', frag.text)))
_uiprefs.set_lang(ADA, "en")

HOST ="""<!doctype html><html><head><meta charset="utf-8"><title>host</title></head><body><a id="v3-board" href="/board/" data-at="/board/">Board</a><span id="shell-stamp" data-ts="yesterday">shell</span><div id="host"></div><script>
window.__live = {}; window.__n = 0;
(function(){var P=EventTarget.prototype,a=P.addEventListener,r=P.removeEventListener;
function k(t,ty,f){return (t===document?'D':t===window?'W':'E')+'|'+ty+'|'+String(f)}
P.addEventListener=function(ty,f,o){if(this===document||this===window){var key=k(this,ty,f);window.__live[key]=(window.__live[key]||0)+1}return a.call(this,ty,f,o)};
P.removeEventListener=function(ty,f,o){if(this===document||this===window){var key=k(this,ty,f);if(window.__live[key])window.__live[key]--}return r.call(this,ty,f,o)}})();
</script></body></html>"""


# The home's live update, against a stand-in board: what the page's own update asks for (the stamp, then the page again) and what it is answered with.
HOME = FRAG["home"].text
RENDERED = int(re.search(r'<meta name="stackshot-rendered" content="(\d+)"', HOME).group(1))
BLOCKS = re.search(r'<meta name="stackshot-blocks" content="([^"]*)"', HOME).group(1)
BLOCK = BLOCKS.split(" ")[0].split("=")[0]
MODE = {"v": "none"}; HITS = {"host": 0, "page": [], "stamp": 0}


def newer_home() -> str:
    """The home as a later render would draw it: a newer stamp, and under MODE 'shell' a page frame that differs (what a deploy does), under 'block' one block changed."""
    t = HOME.replace(f'name="stackshot-rendered" content="{RENDERED}"', f'name="stackshot-rendered" content="{RENDERED + 10}"', 1)
    if MODE["v"] == "shell":
        t = re.sub(r'(<meta name="stackshot-shell" content=")([^"]*)', r"\1\2x", t, count=1)
    if MODE["v"] == "block":
        t = t.replace(f'{BLOCK}=', f'{BLOCK}=z', 1)
        t = re.sub(r'(<[a-z0-9]+\b[^>]*\bid="' + re.escape(BLOCK) + r'"[^>]*>)', r'\1<span id="swap-mark">swapped</span>', t, count=1)
    return t


# The host's own elements, ahead of the mount point, under ids the board's pages use too: a page script must leave every one of them alone
DECOYS = ('<div id="decoys" hidden><span id="conn" class="host-pill" hidden>host</span><form id="se-form"><input type="checkbox" name="x"></form><section id="new"><h2 class="lsec"><span class="count">host</span></h2></section>'
          f'<div id="rn-body">host</div><p id="rn-note">host</p><p id="rn-result">host</p><div id="{BLOCK}">host</div></div>')
HOST = HOST.replace('<div id="host"></div>', DECOYS + '<div id="host"></div>', 1)
DECOY_STATE = "() => document.getElementById('decoys').outerHTML"
POSTS = []
SENDS, FRESH, GO, REPLY = [], [], threading.Event(), {"status": 200}


class H1(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        if self.path.endswith("/answer"):      # an answer: taken in, then held until the check lets the reply go
            SENDS.append(self.path); GO.wait(20)
            self.send_response(REPLY["status"]); self.send_header("Content-Type", "application/json"); self.send_header("X-Send-Logged", "1"); self.end_headers()
            self.wfile.write(json.dumps({"sent": "comment", "to": ITEM2 + "?sent=comment"}).encode() if REPLY["status"] == 200 else b"")
            return
        POSTS.append(self.path)
        if self.path == "/audit/now":
            self.send_response(202); self.send_header("Content-Type", "text/plain"); self.end_headers(); self.wfile.write(b"started")
            return
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers()
        self.wfile.write(json.dumps({"ok": True, "changed": 1, "text": "switched"}).encode())

    def do_GET(self):
        p = self.path.split("?", 1)[0]
        if self.path in LEFT or (p == "/" and self.headers.get("X-Stackshot-Fresh")):      # the brief reads, and the page read again for a row
            if p == "/":
                FRESH.append(self.path)
            self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.end_headers(); self.wfile.write((LEFT[self.path] if self.path in LEFT else FRAG["home"]).text.encode("utf-8")); return
        if p == "/render-stamp":
            HITS["stamp"] += 1
            body = json.dumps({"ts": RENDERED + (10 if MODE["v"] != "none" else 0)}).encode()
            try:
                self.send_response(200); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):      # the page gave up a held request (a hidden tab, a swapped fragment)
                pass
            return
        if p == "/" and MODE["v"] != "none":
            HITS["page"].append(self.headers.get("X-Sala-Shell"))
            self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.end_headers(); self.wfile.write(newer_home().encode("utf-8")); return
        if self.path in OPEN_FULL:
            self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.end_headers(); self.wfile.write(OPEN_FULL[self.path].text.encode("utf-8")); return
        icon = _look_assets.asset(p)
        if icon is not None:
            self.send_response(200); self.send_header("Content-Type", icon[0]); self.end_headers(); self.wfile.write(icon[1]); return
        if p.startswith("/full/") and p[6:] in ("item", "brief"):      # the item's page and its brief page, whole, as the app drew them (the item title check below)
            self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.end_headers(); self.wfile.write(FULL[p[6:]].text.encode("utf-8")); return
        if p == "/host-phone":      # the same host with a phone's layout width
            body, ct = HOST.replace("<head>", '<head><meta name="viewport" content="width=device-width, initial-scale=1">', 1), "text/html; charset=utf-8"
        elif p == "/host":
            HITS["host"] += 1
            body, ct = HOST, "text/html; charset=utf-8"
        elif p.startswith("/frag/") and p[6:] in {**FRAG, **KO, **LEFT, **SEVERAL, **MEMBER}:
            body, ct = {**FRAG, **KO, **LEFT, **SEVERAL, **MEMBER}[p[6:]].text, "text/plain; charset=utf-8"
        else:
            self.send_response(404); self.end_headers(); return
        self.send_response(200); self.send_header("Content-Type", ct); self.end_headers(); self.wfile.write(body.encode("utf-8"))

    def log_message(self, *a):
        pass


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H1)
threading.Thread(target=srv.serve_forever, daemon=True).start()
ORIGIN = f"http://127.0.0.1:{srv.server_address[1]}"
def act(pg, key, label):
    """The kind's own action in the host, on the fragment's own elements."""
    if key == "closed":
        count = "() => document.querySelector('#host #new h2.lsec .count').textContent"
        row = "() => document.querySelector('#host #new li.lrow').classList.contains('lcleared')"
        before, n = pg.evaluate(count), len(POSTS)
        pg.locator("#host #new form.lclear button").first.click(); pg.wait_for_timeout(300)
        cleared = [pg.evaluate(row), pg.evaluate(count)]
        check(f"{label}: Clear dims the fragment's line and drops its count ({before} to {cleared})", cleared == [True, str(int(before) - 1)], cleared)
        pg.locator("#host #new form.lundo button").first.click(); pg.wait_for_timeout(300)
        back = [pg.evaluate(row), pg.evaluate(count)]
        check(f"{label}: Undo puts the line and the count back ({back}, {POSTS[n:]})", back == [False, before] and POSTS[n:] == ["/landed/clear", "/landed/unclear"], (back, POSTS[n:]))
    elif key == "runners":
        pg.evaluate("""() => document.querySelector('#host #rn-body').insertAdjacentHTML('beforeend',
          '<form class="mact" method="post" action="/runners/switch"><input type="hidden" name="act" value="off"><button type="submit">off</button></form>')""")
        pg.locator("#host form.mact button").click(); pg.wait_for_timeout(600)
        said = pg.evaluate("() => [document.querySelector('#host #rn-result').textContent, document.querySelector('#host #rn-note').textContent]")
        check(f"{label}: the switch's answer and the failed re-read are written in the fragment ({said})", said[0] == "switched" and bool(said[1]), said)
    elif key == "audits":
        n = len(POSTS)
        pg.locator("#host #audit-now-page").click(); pg.wait_for_timeout(600)
        said = pg.evaluate("() => document.querySelector('#host #audit-page-msg').textContent")
        check(f"{label}: Audit now posts once and its answer is written in the fragment ({said!r}, {POSTS[n:]})", POSTS[n:] == ["/audit/now"] and said == "started", (said, POSTS[n:]))
    elif key == "search":
        pg.evaluate("() => { window.__sub = []; document.addEventListener('submit', e => { e.preventDefault(); window.__sub.push(e.target.closest('#host') ? 'fragment' : 'host') }) }")
        chips = pg.evaluate("""() => { const c = document.querySelector('#host #se-form input:not([type=search]):not([type=hidden]), #host #se-form select');
          if (c) c.dispatchEvent(new Event('change', {bubbles: true}));
          document.querySelector('#decoys input[name=x]').dispatchEvent(new Event('change', {bubbles: true}));
          return !!c }""")
        sent = pg.evaluate("() => window.__sub")
        check(f"{label}: a change on the fragment's filter submits the fragment's form, one on the host's does nothing ({chips}, {sent})", chips and sent == ["fragment"], sent)
    elif key == "open":
        pg.evaluate("() => { window.__tab = null; document.addEventListener('click', e => { const a = e.target.closest('a.otab'); if (a) { window.__tab = a.getAttribute('href'); e.preventDefault() } }) }")
        pg.locator('#host nav.otabs a.otab[data-state="active"]').click()
        href = pg.evaluate("() => window.__tab")
        check(f"{label}: a tab is a link to its own address ({href})", href == "/open?state=active", href)


# what the shell does after a swap: the fragment's scripts run as inserted (a contextual fragment), then SSI_init(host)
SHOTS = os.environ.get("FRAGMENT_SHOTS", "")


def shot(pg, name):
    if SHOTS:
        pathlib.Path(SHOTS).mkdir(parents=True, exist_ok=True); pg.screenshot(path=str(pathlib.Path(SHOTS, name + ".png")))


MOUNT = """async (key) => {
  const t = await (await fetch('/frag/' + key)).text(), h = document.getElementById('host');
  h.replaceChildren(document.createRange().createContextualFragment(t));
  return typeof window.SSI_init;
}"""
STATE = """() => { const q = s => Array.from(document.querySelectorAll(s));
  return {init: typeof window.SSI_init, main: q('#host main#top').length, header: q('#host header.top').length, h1: (document.querySelector('#host h1, #host .itemhead, #host main#top') || {textContent: ''}).textContent.trim().slice(0, 80),
          panel: q('#panel, #panel-open, .sbtn').length, live: Object.assign({}, window.__live), n: window.__n, title: (document.querySelector('#host [data-ss-fragment]') || {dataset: {}}).dataset.title}; }"""
BARE = """() => { const h = document.querySelector('#host header.top'), n = h.querySelector('nav.hcards');
  return {titles: h.querySelectorAll('.site').length, row: h.querySelector('.hbar').getClientRects().length, counts: n ? n.getClientRects().length : 0,
          gap: n ? Math.round(n.getBoundingClientRect().top - h.getBoundingClientRect().top - parseFloat(getComputedStyle(h).paddingTop)) : 999}; }"""
PROBE = """() => { const s = document.createElement('script'); s.type = 'text/plain'; s.setAttribute('data-ss-part', ''); s.textContent = "document.addEventListener('click', function(){ window.__n++ })";
  document.querySelector('#host [data-ss-fragment]').appendChild(s); }"""
# the shell's own elements carry data-at / data-ts for its own use (an address, not a time): a page script's age sweep leaves them alone, and still keeps the fragment's own stamps current
SHELL_OWN = """() => ['v3-board', 'shell-stamp'].map(i => document.getElementById(i).outerHTML)"""
OWN = """() => { const t = Math.floor(Date.now() / 1000) - 7200;
  document.querySelector('#host [data-ss-fragment]').insertAdjacentHTML('beforeend', '<span id="own-ts" data-ts="' + t + '">x</span><span id="own-at" data-at="' + t + '">x</span>'); }"""
try:
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        try:
            br = p.chromium.launch()
        except Exception as e:
            print(f"no browser: {str(e).splitlines()[0][:200]}\n  install it once: uvx playwright@1.63.0 install chromium"); sys.exit(1)
        for key in PATHS:
            for width, phone in ((1280, False), (390, True)):
                ctx = br.new_context(viewport={"width": width, "height": 800}, **({"has_touch": True, "is_mobile": True} if phone else {}))
                pg = ctx.new_page(); errs = []
                pg.on("pageerror", lambda e, errs=errs: errs.append(str(e)[:200]))
                pg.goto(ORIGIN + "/host", wait_until="load")
                decoys = pg.evaluate(DECOY_STATE)
                label = f"{key} at {width} px"
                pg.evaluate(MOUNT, key)
                st0 = pg.evaluate(STATE)
                check(f"{label}: the boot script defines window.SSI_init as inserted ({st0['init']})", st0["init"] == "function", st0)
                check(f"{label}: the fragment's main and header render in the host ({st0['main']}, {st0['header']})", st0["main"] == 1 and st0["header"] == 1 and bool(st0["h1"]), st0)
                check(f"{label}: no panel, panel button or Sessions icon in the host ({st0['panel']})", st0["panel"] == 0, st0)
                check(f"{label}: the tab title is carried ({st0['title']!r})", bool(st0["title"]), st0)
                if key in BOARD_VIEW:
                    bare = pg.evaluate(BARE)
                    check(f"{label}: the board view opens on its counts, with no site title and no row left for it ({bare})", bare["titles"] == 0 and bare["row"] == 0 and bare["counts"] > 0 and bare["gap"] <= 1, bare)
                    stale = pg.evaluate("() => { const r = document.querySelector('#host #rendered'); r.classList.add('old'); const n = r.getClientRects().length; r.classList.remove('old'); return n }")
                    check(f"{label}: a stale updated time is drawn ({stale})", stale > 0, stale)
                pg.evaluate(PROBE)
                shell0 = pg.evaluate(SHELL_OWN)
                if key == "home":
                    pg.evaluate(OWN)
                pg.evaluate("() => window.SSI_init(document.getElementById('host'))"); pg.wait_for_timeout(200)
                one = pg.evaluate(STATE)
                shell1 = pg.evaluate(SHELL_OWN)
                check(f"{label}: the fragment's scripts leave the shell's own data-at and data-ts elements as they were", shell1 == shell0, shell1)
                if key == "home":
                    own = pg.evaluate("() => ['own-ts', 'own-at'].map(i => document.getElementById(i).textContent)")
                    check(f"{label}: the fragment's own stamps are kept current ({own})", own == ["2h ago", "2h 0m"], own)
                pg.evaluate("() => { window.SSI_init(document.getElementById('host')); window.SSI_init(document.getElementById('host')); }"); pg.wait_for_timeout(200)
                three = pg.evaluate(STATE)
                grown = {k: (one["live"].get(k, 0), v) for k, v in three["live"].items() if v != one["live"].get(k, 0)}
                check(f"{label}: init called three times leaves the same listeners on document and window (changed: {list(grown)[:2]})", not grown, grown)
                check(f"{label}: some page listeners are bound on document or window ({sum(v for v in one['live'].values())})", sum(v for v in one["live"].values()) > 0, one["live"])
                pg.evaluate("() => { window.__n = 0 }")
                pg.mouse.click(5, 5); pg.wait_for_timeout(100)
                check(f"{label}: one click runs the fragment's click handler once, after three inits ({pg.evaluate('() => window.__n')})", pg.evaluate("() => window.__n") == 1)
                act(pg, key, label)
                check(f"{label}: the host's own elements under the same ids are untouched", pg.evaluate(DECOY_STATE) == decoys, pg.evaluate(DECOY_STATE))
                # a shell tab that loaded an older boot: it must be replaced by the served one, its bindings removed once, and the served one kept when it runs again
                bootjs = pg.evaluate("() => document.querySelector('#host script[data-ss-boot]').textContent")
                old = pg.evaluate("""(js) => { let calls = [];
                  const o = function(r){ calls.push(r && r.nodeType) }; o.v = 2; window.SSI_init = o; window.__oldcalls = calls;
                  const run = () => { const s = document.createElement('script'); s.text = js; document.head.appendChild(s); document.head.removeChild(s) };
                  run(); const first = window.SSI_init; run();
                  return {v: first.v, replaced: first !== o, again: window.SSI_init === first, teardown: calls.length, empty: calls[0] === 11, nav: typeof window.SSI_nav}; }""", bootjs)
                check(f"{label}: a boot of version 3 replaces an older one, tears it down once, and runs once more as a no-op ({old})", old["v"] == 3 and old["replaced"] and old["again"] and old["teardown"] == 1 and old["empty"] and old["nav"] == "function", old)
                check(f"{label}: no script error ({errs[:2]})", not errs, errs)
                ctx.close()
        for key in KO:
            ctx = br.new_context(); pg = ctx.new_page()
            pg.goto(ORIGIN + "/host", wait_until="load")
            pg.evaluate(MOUNT, key)
            n = pg.evaluate("() => [document.querySelectorAll('#host header.top').length, document.querySelectorAll('#panel-open').length]")
            check(f"{key}: swapped into the host, the header renders with no panel button ({n})", n == [1, 0], n)
            ctx.close()
        for key in SEVERAL:
            for width, phone in ((1280, False), (390, True)):
                ctx = br.new_context(viewport={"width": width, "height": 800}, **({"has_touch": True, "is_mobile": True} if phone else {})); pg = ctx.new_page()
                pg.goto(ORIGIN + "/host", wait_until="load")
                pg.evaluate(MOUNT, key)
                n = pg.evaluate("() => { const h = document.querySelector('#host header.top'); return h ? [h.querySelectorAll('.site').length, h.querySelector('.hbar').getClientRects().length] : null }")
                check(f"{key} at {width} px: in the host the header has no site title and no row left for it ({n})", n == [0, 0], n)
                ctx.close()
        # No page sits flush against the top of the pane: every fragment page (ui/fragment.py PAGES, so a new page is measured), as the person who runs the server and as a member, on one board and
        # on several, keeps room above its first words. The host draws the fragment as sala does: a box for the wrapper, and no row for a header that holds nothing.
        SALA = ("#host > [data-ss-fragment]{display:block !important;container:none !important;box-sizing:border-box}"
                "#host header.top.bare:has(> .hbar:only-child):not(:has(#rendered.old)){display:none}")
        TOP = """(sel) => { const root = document.querySelector(sel), from = sel === 'body' ? 0 : root.getBoundingClientRect().top; let top = Infinity, what = '';
          for (const e of root.querySelectorAll('*')) {
            if (!(Array.from(e.childNodes).some(n => n.nodeType === 3 && n.textContent.trim()) || ['IMG', 'INPUT', 'TEXTAREA', 'SELECT', 'BUTTON'].includes(e.tagName))) continue;
            if (['SCRIPT', 'STYLE', 'OPTION'].includes(e.tagName) || !e.checkVisibility({visibilityProperty: true})) continue;
            let fixed = false; for (let n = e; n && n !== root; n = n.parentElement) if (getComputedStyle(n).position === 'fixed') fixed = true;
            const r = e.getBoundingClientRect();
            if (!fixed && r.width > 1 && r.height > 1 && r.top - from < top) { top = r.top - from; what = e.outerHTML.slice(0, 100); } }
          return [Math.round(top), what]; }"""
        for key in [*FRAG, *SEVERAL, *MEMBER]:
            for width, phone in ((1280, False), (390, True)):
                ctx = br.new_context(viewport={"width": width, "height": 800}, **({"has_touch": True, "is_mobile": True} if phone else {})); pg = ctx.new_page()
                pg.goto(ORIGIN + ("/host-phone" if phone else "/host"), wait_until="load")
                pg.add_style_tag(content=SALA)
                pg.evaluate(MOUNT, key)
                gap, what = pg.evaluate(TOP, "#host")
                check(f"{key} at {width} px: room above the first words ({gap} px, {what})", 8 <= gap < 200, (gap, what))
                ctx.close()
        # The Open items page, opened as a page: four tabs, the one asked marked, a tap on another changes the address and the rows.
        TABS = """() => { const q = Array.from(document.querySelectorAll('nav.otabs a.otab')), w = document.documentElement.clientWidth;
          return {n: q.length, inside: q.every(a => { const r = a.getBoundingClientRect(); return r.width > 20 && r.height > 20 && r.left >= -1 && r.right <= w + 1 }), noscroll: document.documentElement.scrollWidth <= w + 1,
                  current: q.filter(a => a.getAttribute('aria-current') === 'page').map(a => a.dataset.state), counts: q.map(a => a.querySelector('b').textContent), hrefs: q.map(a => a.getAttribute('href')),
                  rows: Array.from(document.querySelectorAll('#open-list li')).map(l => l.textContent.trim().slice(0, 60)), list: (document.getElementById('open-list') || {dataset: {}}).dataset.state}; }"""
        for width, phone in ((1280, False), (800, False), (390, True)):
            ctx = br.new_context(viewport={"width": width, "height": 800}, **({"has_touch": True, "is_mobile": True} if phone else {}))
            pg = ctx.new_page(); errs = []
            pg.on("pageerror", lambda e, errs=errs: errs.append(str(e)[:200]))
            pg.goto(ORIGIN + "/open", wait_until="load")
            label = f"open items at {width} px"
            a = pg.evaluate(TABS)
            check(f"{label}: four tabs render inside the screen, with no sideways scroll ({a['n']}, {a['inside']}, {a['noscroll']})", a["n"] == 4 and a["inside"] and a["noscroll"], a)
            check(f"{label}: the default tab (Your move, it holds the question) is the one marked ({a['current']})", a["current"] == ["mine"] and a["list"] == "mine", a)
            check(f"{label}: the tabs are links to their own addresses ({a['hrefs']})", a["hrefs"] == [f"/open?state={k}" for k in ("mine", "active", "release", "waiting")], a)
            check(f"{label}: the counts on the tabs ({a['counts']})", a["counts"] == ["1", "1", "0", "0"], a)
            check(f"{label}: the one question is drawn as a row", len(a["rows"]) == 1 and "question for ada" in a["rows"][0], a)
            pg.locator('nav.otabs a.otab[data-state="active"]').tap() if phone else pg.locator('nav.otabs a.otab[data-state="active"]').click()
            pg.wait_for_url("**/open?state=active", timeout=5000)
            b = pg.evaluate(TABS)
            check(f"{label}: a tap on In progress changes the address ({pg.url})", pg.url.endswith("/open?state=active"), pg.url)
            check(f"{label}: the marked tab moved with it ({b['current']})", b["current"] == ["active"] and b["list"] == "active", b)
            check(f"{label}: the rows changed with the tab ({b['rows']})", len(b["rows"]) == 1 and "agent job" in b["rows"][0], b)
            check(f"{label}: no script error ({errs[:2]})", not errs, errs)
            ctx.close()
        # What the lookup costs: 20 SSI_init runs of the home fragment as served, against the same parts looking ids up in the whole document, sampled in turns.
        ctx = br.new_context(); pg = ctx.new_page(); pg.goto(ORIGIN + "/host", wait_until="load")
        pg.evaluate(MOUNT, "home")
        ms = pg.evaluate("""() => { const h = document.getElementById('host'), ps = Array.from(h.querySelectorAll('script[data-ss-part]')), now = ps.map(p => p.textContent),
            was = now.map(t => t.replaceAll('SSI_id(', 'document.getElementById(').replaceAll('SSI_in().', 'document.')), out = {now: [], was: []};
          const run = (name, texts) => { ps.forEach((p, i) => p.textContent = texts[i]); const t = performance.now(); window.SSI_init(h); out[name].push(performance.now() - t) };
          for (let i = 0; i < 20; i++) { if (i % 2) { run('now', now); run('was', was) } else { run('was', was); run('now', now) } }
          const med = a => { a.sort((x, y) => x - y); return (a[9] + a[10]) / 2 };
          return {now: med(out.now), was: med(out.was)}; }""")
        print(f"SSI_init of the home fragment, median of 20: {ms['now']:.2f} ms, whole-document lookups {ms['was']:.2f} ms", flush=True)
        check(f"the home fragment's init costs no more than 1.2 times the whole-document lookups ({ms})", ms["now"] <= 1.2 * ms["was"] + 0.5, ms)      # 0.5 ms: the browser's timer noise on a run of a few ms
        ctx.close()
        # The home's live update inside a host. Where it used to reload the page (a render whose frame differs) it must leave the host's page alone and ask the shell instead; where it swaps blocks it swaps them
        # in the fragment, fetching the address the fragment was drawn for, as a fragment. (The stand-in board answers the stamp and the page.)
        for width, phone in ((1280, False), (390, True)):
            for mode in ("shell", "block", "shell-handled"):
                MODE["v"] = "block" if mode == "block" else "shell"; HITS.update(host=0, page=[], stamp=0)
                ctx = br.new_context(viewport={"width": width, "height": 800}, **({"has_touch": True, "is_mobile": True} if phone else {}))
                ctx.add_init_script(_live_stub.ONE_SHOT)
                pg = ctx.new_page(); errs = []
                pg.on("pageerror", lambda e, errs=errs: errs.append(str(e)[:200]))
                pg.goto(ORIGIN + "/host", wait_until="load")
                pg.evaluate("() => { window.__marker = 'same page'; window.__nav = []; window.__swapped = 0; document.addEventListener('stackshot:swapped', () => window.__swapped++);"
                            + ("document.addEventListener('ssi:navigate', e => { window.__nav.push(e.detail); e.preventDefault() })" if mode == "shell-handled" else
                               "document.addEventListener('ssi:navigate', e => { window.__nav.push(e.detail) })") + " }")
                label = f"live update ({mode}) at {width} px"
                pg.evaluate(MOUNT, "home")
                addr = pg.evaluate("() => typeof SSI_url === 'function' ? SSI_url() : null")
                check(f"{label}: the fragment names the address it asks for again ({addr})", addr == "/", addr)
                pg.evaluate("() => window.SSI_init(document.getElementById('host'))")
                pg.wait_for_timeout(4500)
                st = pg.evaluate("() => ({marker: window.__marker, nav: window.__nav, swapped: window.__swapped, mark: !!document.getElementById('swap-mark'), conn: (document.querySelector('#host #conn') || {}).className, shown: document.querySelector('#host #conn') ? !document.querySelector('#host #conn').hidden : null, host: document.querySelector('#decoys #conn').outerHTML})")
                check(f"{label}: the host's page was not reloaded or navigated (marker {st['marker']!r}, {HITS['host']} visit)", st["marker"] == "same page" and HITS["host"] == 1, (st, HITS))
                check(f"{label}: the update asked for the page again as a fragment ({HITS['page'][:2]})", bool(HITS["page"]) and all(h == "1" for h in HITS["page"]), HITS)
                if mode == "block":
                    check(f"{label}: the changed block was swapped in place", st["mark"] and st["swapped"] >= 1, st)
                    check(f"{label}: nothing was asked of the shell", not st["nav"], st)
                else:
                    check(f"{label}: the shell was asked to fetch the fragment again ({st['nav']})", len(st["nav"] or []) == 1 and st["nav"][0].get("href") == "" and st["nav"][0].get("replace") is True, st)
                    if mode == "shell":
                        check(f"{label}: with no one to take that, the banner says a newer page is there ({st['conn']})", st["shown"] and "new" in (st["conn"] or "").split(), st)
                check(f"{label}: the host's own connection pill keeps its class and stays hidden ({st['host']})", st["host"] == '<span id="conn" class="host-pill" hidden="">host</span>', st["host"])
                check(f"{label}: no script error ({errs[:2]})", not errs, errs)
                ctx.close()
        # The item's title: once on the page (no pinned line under the header), in view under the header while the page scrolls, and clear of the answer box; 1280 and 390 px, light and dark.
        # "item" is the detail view here (its title row sticks), "brief" the brief page (its card head sticks).
        HEAD = """(sel) => { const h = document.querySelector(sel), top = document.querySelector('header.top'), foot = document.querySelector('.bbody>form.ianswer, .bbody .bfoot'), subject = 'the agent job';
          const t = h && (h.querySelector('h1') || h), r = h && h.getBoundingClientRect(), hr = top && top.getBoundingClientRect(), stuck = top && getComputedStyle(top).position === 'sticky';
          const walk = document.createTreeWalker(document.querySelector('main'), NodeFilter.SHOW_TEXT); let shown = 0, n;
          while ((n = walk.nextNode())) if (n.textContent.includes(subject) && n.parentElement.getClientRects().length && !n.parentElement.closest('script,style,template,[hidden],details:not([open]),textarea')) shown++;
          const at = r && document.elementFromPoint(r.left + 20, r.top + r.height / 2);
          return {head: !!h, shown: shown, pinned: document.querySelectorAll('.pinline').length, h1: t && t.textContent, top: r && r.top, bottom: r && r.bottom, floor: stuck ? hr.bottom : 0, vh: window.innerHeight,
                  over: !!at && !h.contains(at), footTop: foot && getComputedStyle(foot).position === 'sticky' ? foot.getBoundingClientRect().top : null, sw: document.documentElement.scrollWidth, cw: document.documentElement.clientWidth}; }"""
        TALL = "(sel) => { const d = document.createElement('div'); d.style.height = '4000px'; d.style.flex = 'none'; document.querySelector(sel).appendChild(d) }"      # inside the box the head sticks within, so the page scrolls under it
        for key, sel, box in (("item", ".ihead", "main"), ("brief", "#brief-page .bhead", "#brief-page .bbody")):
            for width, phone in ((1280, False), (390, True)):
                for scheme in ("light", "dark"):
                    ctx = br.new_context(viewport={"width": width, "height": 600}, color_scheme=scheme, **({"has_touch": True, "is_mobile": True} if phone else {}))
                    pg = ctx.new_page()
                    pg.goto(ORIGIN + "/full/" + key, wait_until="load")
                    label = f"item title, {key} at {width} px, {scheme}"
                    pg.evaluate(TALL, box)
                    a = pg.evaluate(HEAD, sel)
                    check(f"{label}: the title shows once, with no pinned line under the header ({a['shown']}, {a['pinned']})", a["head"] and a["shown"] == 1 and a["pinned"] == 0, a)
                    shot(pg, f"item-title-{key}-{width}-{scheme}-top")
                    for y in (700, 2500):
                        pg.evaluate("(y) => window.scrollTo(0, y)", y); pg.wait_for_timeout(150)
                        b = pg.evaluate(HEAD, sel)
                        check(f"{label}: scrolled {y} px the title is in view under the header with nothing over it ({b['top']}, {b['bottom']}, under {b['floor']})",
                              b["head"] and abs(b["top"] - b["floor"]) <= 2 and b["bottom"] <= b["vh"] and not b["over"], b)
                        if key == "brief":
                            check(f"{label}: scrolled {y} px the title does not reach the answer box ({b['bottom']}, {b['footTop']})", b["footTop"] is not None and b["bottom"] <= b["footTop"], b)
                    shot(pg, f"item-title-{key}-{width}-{scheme}-scrolled")
                    check(f"{label}: the page does not scroll sideways ({a['sw']}, {a['cw']})", a["sw"] <= a["cw"] + 1, a)
                    ctx.close()
        # Both pages mounted in a shell, which drops the script that measures the header: the title still sticks under a sticky header, not behind it.
        for key, sel, box in (("item", ".ihead", "#host main"), ("brief", "#brief-page .bhead", "#brief-page .bbody")):
            ctx = br.new_context(viewport={"width": 1280, "height": 600}); pg = ctx.new_page()
            pg.goto(ORIGIN + "/host", wait_until="load"); pg.evaluate(MOUNT, key); pg.evaluate("() => window.SSI_init(document.getElementById('host'))")
            pg.evaluate(TALL, box); pg.wait_for_timeout(150); pg.evaluate("() => window.scrollTo(0, 2500)"); pg.wait_for_timeout(150)
            b = pg.evaluate(HEAD, sel)
            check(f"item title, {key} in a shell: scrolled, the title is in view under the header ({b['top']}, under {b['floor']})", b["head"] and abs(b["top"] - b["floor"]) <= 2 and not b["over"], b)
            shot(pg, f"item-title-{key}-shell-scrolled")
            ctx.close()
        # A phone and a touch screen, the home mounted inside the shell's own elements: the sheet's modal state must not reach them (an ancestor made inert takes every touch, the sheet's own included).
        ctx = br.new_context(viewport={"width": 390, "height": 800}, has_touch=True, is_mobile=True)
        pg = ctx.new_page(); errs, asked = [], []
        pg.on("pageerror", lambda e: errs.append(str(e)[:200]))
        pg.route("**/brief", lambda r: (asked.append(r.request.url), r.fulfill(status=200, content_type="text/html; charset=utf-8", body=FULL["brief"].text)))
        pg.goto(ORIGIN + "/host-phone", wait_until="load")
        pg.evaluate("() => { const app = document.createElement('div'), m = document.createElement('main'), h = document.getElementById('host'); app.id = 'app'; h.before(app); app.appendChild(m); m.appendChild(h) }")
        SHEET = """() => { const s = document.getElementById('brief'), w = document.querySelector('#host [data-ss-fragment]');
          let up = []; for (let n = s; n; n = n.parentElement) if (n.inert) up.push(n.tagName + '#' + n.id);
          return {open: !!s && !s.hidden, article: !!document.querySelector('#brief article.bitem'), inertAncestors: up, inert: document.querySelectorAll('[inert]').length, wrapper: !!w}; }"""
        def mount():
            pg.evaluate(MOUNT, "home"); pg.evaluate("() => window.SSI_init(document.getElementById('host'))")
        def tap(what, sel):
            try:
                pg.locator(sel).first.tap(timeout=4000); pg.wait_for_timeout(300); ok, why = True, None
            except Exception as e:
                ok, why = False, str(e)[-600:]
            check(f"shell, phone touch: {what} takes a tap", ok, why)
        ROW_LINK = "#host li.irow a.ir-link"
        mount()
        tap("a row", ROW_LINK)
        st = pg.evaluate(SHEET)
        check(f"shell, phone touch: the tap opens the sheet and it draws the item ({st})", st["open"] and st["article"], st)
        check(f"shell, phone touch: nothing that holds the sheet is inert ({st['inertAncestors']})", not st["inertAncestors"], st)
        check(f"shell, phone touch: what stands beside the sheet in the fragment is inert ({st['inert']})", st["inert"] > 0, st)
        n = len(asked)
        tap("the sheet's next button", "#brief [data-bact=next]")
        check(f"shell, phone touch: that tap asks for the next item's brief ({n} then {len(asked)})", len(asked) > n, asked)
        tap("the sheet's close button", "#brief [data-bact=close]")
        st = pg.evaluate(SHEET)
        check(f"shell, phone touch: closed, the sheet leaves nothing inert ({st})", not st["open"] and st["inert"] == 0, st)
        tap("a row after the sheet closed", ROW_LINK)
        st = pg.evaluate(SHEET)
        check(f"shell, phone touch: that row opens the sheet again ({st})", st["open"], st)
        # the shell navigates away with the sheet open: it drops the fragment and runs the teardown
        pg.evaluate("() => { const h = document.getElementById('host'); h.replaceChildren(); window.SSI_init(h) }")
        left = pg.evaluate("() => document.querySelectorAll('[inert]').length")
        check(f"shell, phone touch: a fragment dropped with the sheet open leaves nothing inert ({left})", left == 0, left)
        mount()
        pg.evaluate("() => document.querySelector('#host main').insertAdjacentHTML('afterbegin', '<span id=\"own-tip\" style=\"display:block;margin-top:80px;padding:16px\" data-tip=\"tip words\">tip here</span>')")
        tap("an explained word", "#own-tip")      # set clear of the shell's link: a finger's tap snaps to a link near by
        tips = pg.evaluate("() => Array.from(document.querySelectorAll('.xt-pop')).map(n => !!n.closest('[data-ss-fragment]'))")
        check(f"shell, phone touch: its popup opens inside the wrapper, where the fragment's styles reach it ({tips})", tips == [True], tips)
        tap("a row after the remount", ROW_LINK)
        st = pg.evaluate(SHEET)
        check(f"shell, phone touch: after a remount a row opens the sheet with nothing above it inert ({st})", st["open"] and not st["inertAncestors"], st)
        check(f"shell, phone touch: no script error ({errs[:2]})", not errs, errs)
        ctx.close()
        MODE["v"] = "none"
        # A send still in flight when the shell moves on: it reaches the server, and nothing of its reply reaches the page shown next. Each case is run once staying (the page behaves as before) and once leaving.
        ROW2 = "#host li.irow:has(a.ir-link[href*='/items/a2'])"
        def mounted(key):
            pg.evaluate(MOUNT, key); pg.evaluate("() => window.SSI_init(document.getElementById('host'))"); pg.wait_for_timeout(200)
        def send_from(where):
            """Types into the item's box at `where` and presses its Send, the reply held."""
            pg.evaluate("""(sel) => { const f = document.querySelector(sel), t = f.querySelector('input[name=token]'); t.value = t.value || 'token';
              const n = f.querySelector('textarea'); n.value = 'words for later'; n.dispatchEvent(new Event('input', {bubbles: true}));
              const b = Array.from(f.querySelectorAll('button[name=act]')).find(x => !x.disabled); b.click() }""", where)
        def arrived(n):
            for _ in range(100):
                if len(SENDS) >= n:
                    break
                pg.wait_for_timeout(50)
            return len(SENDS)
        LEAVING = "() => { const e = new Event('beforeunload', {cancelable: true}); window.dispatchEvent(e); return e.defaultPrevented }"
        NEXT = """(sel) => { const l = document.querySelector(sel); return l ? {same: l.__mine === 1, html: l.innerHTML, sent: l.classList.contains('sent'), lines: l.querySelectorAll('.bsentline').length} : null }"""
        DRAFT = "() => { const d = JSON.parse(sessionStorage.getItem('ss-brief-drafts') || '{}').a2; return d ? d.t || '' : '' }"
        NAVS = "() => window.__nav"
        ROW4 = ROW2.replace("/items/a2", "/items/a4")
        STORED = "(k) => (JSON.parse(sessionStorage.getItem('ss-brief-drafts') || '{}')[k] || {}).t || ''"
        SHOWN = "(sel) => { const l = document.querySelector(sel), n = l.querySelector('.bnote'); return {note: n ? n.textContent : '', box: l.querySelector('textarea').value} }"
        def typed(row, words):
            pg.evaluate("([sel, w]) => { const n = document.querySelector(sel); n.value = w; n.dispatchEvent(new Event('input', {bubbles: true})) }", [row + " textarea", words])
        def sent_and_left(via):
            """Sends from the home page's `via` box, then shows the next page, which holds a row of the same item; the reply stays held."""
            mounted("home")
            if via == "sheet":
                pg.locator(ROW2 + " a.ir-link").first.click(); pg.wait_for_selector("#brief article.bitem form.ianswer")
                send_from("#brief article.bitem form.ianswer")
            else:
                send_from(ROW2 + " form.hanswer")
            check(f"{via}: the send to be left reaches the server ({SENDS})", arrived(1) == 1, SENDS)
            mounted("home")
            # the next page also gets a second row with a box, another item's: a copy of this one under the key a4
            pg.evaluate("""(sel) => { const l = document.querySelector(sel), c = l.cloneNode(true); c.id = 'task-a4';
              c.querySelectorAll('[href], [action]').forEach(e => ['href', 'action'].forEach(x => { if (e.hasAttribute(x)) e.setAttribute(x, e.getAttribute(x).replace('a2', 'a4')) }));
              l.after(c) }""", ROW2)

        def fresh_page(store=True, clock=False):
            ctx = br.new_context(viewport={"width": 1280, "height": 800}); pg_ = ctx.new_page(); errs_ = []
            if not store:
                ctx.add_init_script("Storage.prototype.setItem = function () { throw new Error('no storage') }")
            pg_.on("pageerror", lambda e: errs_.append(str(e)[:200]))
            if clock:
                pg_.clock.install()      # its timers can be run forward
            pg_.goto(ORIGIN + "/host", wait_until="load")
            pg_.evaluate("() => { window.__nav = []; document.addEventListener('ssi:navigate', e => { window.__nav.push(e.detail.href); e.preventDefault() }) }")
            SENDS.clear(); FRESH.clear(); GO.clear(); REPLY["status"] = 200
            return ctx, pg_, errs_

        for leave in (False, True):
            how = "left" if leave else "shown"
            # 1. the item page's own box: its reply opens the item through the shell
            ctx, pg, errs = fresh_page()
            mounted("item2"); send_from("#host form.ianswer")
            check(f"item page {how}: the send reaches the server ({SENDS})", arrived(1) == 1, SENDS)
            if leave:
                mounted("project")
            GO.set(); pg.wait_for_timeout(800)
            nav = pg.evaluate(NAVS)
            check(f"item page {how}: the reply " + ("asks the shell for nothing" if leave else "asks the shell for the item") + f" ({nav})", nav == ([] if leave else [ITEM2 + "?sent=comment"]), nav)
            check(f"item page {how}: no script error ({errs[:2]})", not errs, errs)
            ctx.close()
            # 2. the brief sheet's box and the home row's own box: the reply marks the row, which is read again from the page
            for via in ("sheet", "row"):
                for status in (200, 500):
                    if status == 500 and not leave:
                        continue
                    ctx, pg, errs = fresh_page(); REPLY["status"] = status
                    label = f"{via} send, page {how}, reply {status}"
                    mounted("home")
                    if via == "sheet":
                        pg.locator(ROW2 + " a.ir-link").first.click(); pg.wait_for_selector("#brief article.bitem form.ianswer")
                        send_from("#brief article.bitem form.ianswer")
                    else:
                        send_from(ROW2 + " form.hanswer")
                    check(f"{label}: the send reaches the server ({SENDS})", arrived(1) == 1, SENDS)
                    if leave:
                        check(f"{label}: while the page is shown, leaving the site asks first as before", pg.evaluate(LEAVING) is (via == "sheet"))
                        mounted("home")      # the next page holds a row of the same item
                        check(f"{label}: on the next page, leaving the site asks nothing", pg.evaluate(LEAVING) is False)
                    pg.evaluate("(sel) => { document.querySelector(sel).__mine = 1 }", ROW2)
                    before = pg.evaluate(NEXT, ROW2)
                    GO.set(); pg.wait_for_timeout(1500)
                    after = pg.evaluate(NEXT, ROW2)
                    if leave:
                        check(f"{label}: the next page's row is not marked sent nor drawn again", after["same"] and not after["sent"] and after["lines"] == 0, (before, after))
                        check(f"{label}: the page is not read again for it ({FRESH})", not FRESH, FRESH)
                        if status == 200:
                            check(f"{label}: the sent words are no longer kept as a draft ({pg.evaluate(DRAFT)!r})", pg.evaluate(DRAFT) == "")
                    else:
                        check(f"{label}: the row says Sent ({after})", bool(after) and after["lines"] == 1, after)
                    check(f"{label}: the shell is asked for nothing", pg.evaluate(NAVS) == [], pg.evaluate(NAVS))
                    check(f"{label}: no script error ({errs[:2]})", not errs, errs)
                    ctx.close()
            # 3. a browser that keeps no draft asks before it loses one: not once the page that held it is gone
            ctx, pg, errs = fresh_page(store=False)
            mounted("home")
            pg.evaluate("(sel) => { const n = document.querySelector(sel); n.value = 'unsent'; n.dispatchEvent(new Event('input', {bubbles: true})) }", ROW2 + " textarea")
            check(f"no storage, page {how}: a draft makes leaving the site ask", pg.evaluate(LEAVING) is True)
            if leave:
                mounted("project")
                check("no storage, page left: with the draft's page gone, leaving the site asks nothing", pg.evaluate(LEAVING) is False)
            check(f"no storage, page {how}: no script error ({errs[:2]})", not errs, errs)
            ctx.close()
        # 4. the reply to a send of a page since left changes that item's draft alone, on what is stored now
        for via in ("sheet", "row"):
            # nothing written since: the sent words and their note go, so they cannot be sent again
            ctx, pg, errs = fresh_page(); sent_and_left(via)
            GO.set(); pg.wait_for_timeout(1500)
            seen = pg.evaluate(SHOWN, ROW2)
            check(f"{via} send left, recorded: the next page's row holds neither the sent words nor a note about them ({seen})", seen == {"note": "", "box": ""}, seen)
            check(f"{via} send left, recorded: no draft of the sent words is stored", pg.evaluate(STORED, "a2") == "")
            check(f"{via} send left, recorded: no script error ({errs[:2]})", not errs, errs)
            ctx.close()
            # written on the next page before the reply, in the same item's box and in another's: kept
            ctx, pg, errs = fresh_page(); sent_and_left(via)
            typed(ROW2, "newer words"); typed(ROW4, "other words")
            GO.set(); pg.wait_for_timeout(1500)
            kept = [pg.evaluate(STORED, "a2"), pg.evaluate(STORED, "a4")]
            check(f"{via} send left, recorded: what was written since stays stored ({kept})", kept == ["newer words", "other words"], kept)
            seen = [pg.evaluate(SHOWN, ROW2), pg.evaluate(SHOWN, ROW4)]
            check(f"{via} send left, recorded: what was written since stays in its box ({seen})", [s["box"] for s in seen] == ["newer words", "other words"], seen)
            check(f"{via} send left, newer words: no script error ({errs[:2]})", not errs, errs)
            ctx.close()
        # 5. a send that failed after its page was left still says so on the next page's row of that item, with or without storage
        for store in (True, False):
            label = "sheet send left, reply 500, " + ("storage" if store else "no storage")
            ctx, pg, errs = fresh_page(store=store); REPLY["status"] = 500; sent_and_left("sheet")
            typed(ROW4, "other words")
            other = pg.evaluate(SHOWN, ROW4)
            GO.set(); pg.wait_for_timeout(1500)
            seen = pg.evaluate(SHOWN, ROW2)
            check(f"{label}: the item's row says it may not have been recorded ({seen['note'][:80]!r})", "may" in seen["note"], seen)
            check(f"{label}: the other item's row is as it was", pg.evaluate(SHOWN, ROW4) == other, (other, pg.evaluate(SHOWN, ROW4)))
            if store:
                check(f"{label}: the sent words are still there to send again", seen["box"] == "words for later" and pg.evaluate(STORED, "a2") == "words for later", seen)
            check(f"{label}: no script error ({errs[:2]})", not errs, errs)
            ctx.close()
        # 6. a row send with no reply: its 30 s timer, on a page since left, stores nothing over what was written since
        ctx, pg, errs = fresh_page(clock=True); sent_and_left("row")
        typed(ROW2, "newer words"); typed(ROW4, "other words")
        pg.clock.fast_forward(31000); pg.wait_for_timeout(500)
        kept = [pg.evaluate(STORED, "a2"), pg.evaluate(STORED, "a4")]
        check(f"row send left, no reply: after its time limit what was written since is still stored ({kept})", kept == ["newer words", "other words"], kept)
        check(f"row send left, no reply: no script error ({errs[:2]})", not errs, errs)
        GO.set(); ctx.close()
        # 7. the next page is the item's full brief page: a late reply clears the sent words and their note there, and no later save brings them back
        BRIEF = "#host #brief-page article.bitem"
        HELD = """(sel) => { const a = document.querySelector(sel); return {box: a.querySelector('form.ianswer textarea').value,
          note: Array.from(a.querySelectorAll('[data-dismiss]')).map(b => b.parentNode.textContent).join(' ')} }"""
        for via in ("sheet", "row"):
            ctx, pg, errs = fresh_page(); mounted("home")
            if via == "sheet":
                pg.locator(ROW2 + " a.ir-link").first.click(); pg.wait_for_selector("#brief article.bitem form.ianswer")
                send_from("#brief article.bitem form.ianswer")
            else:
                send_from(ROW2 + " form.hanswer")
            check(f"{via} send, brief page next: the send reaches the server ({SENDS})", arrived(1) == 1, SENDS)
            mounted("brief2")
            GO.set(); pg.wait_for_timeout(1500)
            seen = pg.evaluate(HELD, BRIEF)
            check(f"{via} send, brief page next: it holds neither the sent words nor a note about them ({seen})", seen == {"box": "", "note": ""}, seen)
            pg.evaluate("(sel) => { const b = document.querySelector(sel + ' [data-dismiss]'); if (b) b.click() }", BRIEF)      # what that page saves next
            kept = pg.evaluate(STORED, "a2")
            check(f"{via} send, brief page next: the sent words are not stored again ({kept!r})", kept == "", kept)
            check(f"{via} send, brief page next: no script error ({errs[:2]})", not errs, errs)
            ctx.close()
        br.close()
finally:
    srv.shutdown()
print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
