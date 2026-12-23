#!/usr/bin/env python3
"""Header search check (a browser; run by .github/workflows/browser.yml): who gets a search box in the header, followed by a tap or a click, at 390 and 1280 px. The server is the real app over TLS on
localhost with one made-up board and two people: ada, who runs it and has the app's search ([sessions_proxy]), and bob, a member who does not.

  - bob: every page's header has the search box; typing in it and pressing its button opens the results in a new tab, and they list the item searched for;
  - ada: no page's header has a search box, and every page's header is made of the same parts; the Search page's own box still finds the item;
  - the same pages served with the box left in (the server's one step that takes it out replaced by nothing) show ada a box, so the check on ada can fail.

    tests/run-suite header_search_check     -> exit 0 / 1
    (the browser, once per machine: uvx playwright@1.63.0 install chromium)"""
import json, logging, os, pathlib, re, socket, subprocess, sys, threading, time
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
sys.path.insert(0, STACK)
tmp = _scratch.mkdtemp(prefix="header-search-check-"); T = pathlib.Path(tmp)
NAME = "northwind"
ADA = "ada@example.invalid"
BOB = "bob@example.invalid"
MEMBERS = T / "members.json"
MEMBERS.write_text(json.dumps({"ada": {"boards": [NAME], "emails": [ADA]}, "bob": {"boards": [NAME], "emails": [BOB]}}), encoding="utf-8")
(T / "secrets").mkdir()
(T / "secrets/identity").write_text("x" * 40)
(T / "secrets/board-token").write_text("token-board-" + "t" * 40)
for f in (T / "secrets").iterdir():
    f.chmod(0o600)
subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1", "-subj", "/CN=localhost", "-addext", "subjectAltName=DNS:localhost,IP:127.0.0.1",
                "-keyout", str(T / "tls.key"), "-out", str(T / "tls.crt")], check=True, capture_output=True)
with socket.socket() as s:
    s.bind(("127.0.0.1", 0)); PORT = s.getsockname()[1]
BOARD = f"https://localhost:{PORT}"

toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml = _instance.set_person(toml, "ada")
for pat, rep in ((r'(?m)^prefixes = .*$', 'prefixes = ["[work] "]'), (r'(?m)^board_url = "[^"]*"', f'board_url = "{BOARD}"'), (r'(?m)^base_url = "[^"]*"', f'base_url = "{BOARD}"'),
                 (r'(?m)^emails = \[[^\]]*\]', f'emails = ["{ADA}"]'), (r'(?m)^ui_open = true', 'ui_open = false'), (r'(?m)^panel = true', 'panel = true')):
    toml, n = re.subn(pat, rep, toml); assert n == 1, pat
toml += f'''
[sessions_proxy]
url = "https://127.0.0.1:9"
host = "sessions.example.test"
key_file = "{tmp}/none.key"

[behind_frontdoor]
members_file = "{MEMBERS}"
board_name = "{NAME}"
identity_secret_file = "{tmp}/secrets/identity"

[frontdoor]
identity_header = "x-forwarded-user"
identity_secret_file = "{tmp}/secrets/identity"
members_file = "{MEMBERS}"

[[frontdoor.backends]]
name = "{NAME}"
url = "http://127.0.0.1:8010/mcp"
token_file = "{tmp}/secrets/board-token"
'''
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state/anchors", "brain/projects", "touch"):
    (T / d).mkdir(parents=True)
now = time.time()
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "box-a", "claude": "1.0.0"}))
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "work", "tags": [], "type": "project", "status": "active", "board": [], "board_open": 0}}}))
(T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")
(T / "store/a/1.json").write_text(json.dumps({"id": "1", "subject": "[work] the agent job", "description": "- A fixture item.", "status": "open", "updated": now - 3600, "state_updated": now - 3600,
                                              "confirmed": now - 3600, "metadata": {"project": "projects/alpha", "mover": "alpha-build", "next": "alpha-build: build it"}}))
(T / "store/next-id").write_text("40"); (T / "store/anchors.json").write_text("{}")
git = lambda *a: subprocess.run(["git", "-C", f"{tmp}/store", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)
git("init", "-q"); git("add", "-A"); git("commit", "-q", "-m", "fixture")

logging.disable(logging.INFO)
import uvicorn
from stackshot.web import app as _webapp, server, ui as _ui
from stackshot.service import store as _svcstore, writes as _writes
from stackshot.web import publish as _web_publish
from stackshot.web.auth import signin as _signin
from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route

_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
_signin._ui_client_id = lambda: "test-client"
_signin._auth_mode = lambda: "google"
_ui.PREFIX = "/" + NAME
with _writes.ITEM_LOCK:
    _writes.save("a1", _svcstore._load("a1"))

fails, ran = [], []


def check(name, cond, got=None):
    ran.append(name); print(("ok   " if cond else "FAIL ") + name + ("" if cond or got is None else f": {str(got)[:900]}"), flush=True)
    if not cond:
        fails.append(name)


srv = uvicorn.Server(uvicorn.Config(_webapp.BoardAddress(server.mcp.http_app(), "/" + NAME), host="127.0.0.1", port=PORT, log_level="warning", lifespan="on",
                                    ssl_certfile=str(T / "tls.crt"), ssl_keyfile=str(T / "tls.key")))
th = threading.Thread(target=srv.run, daemon=True); th.start()
for _ in range(200):
    if srv.started:
        break
    time.sleep(0.05)

PAGES = (f"/?board={NAME}", f"/{NAME}/items/a1", f"/projects?board={NAME}", f"/projects/alpha?board={NAME}", f"/closed?board={NAME}")
BOX = "header.top form.sbox"
PARTS = "() => [['panel', '#panel-open'], ['title', '.hbar'], ['counts', 'nav.hcards'], ['search', 'form.sbox']].filter(p => document.querySelector('header.top ' + p[1])).map(p => p[0])"
HIT = "ul.se-hits li"


def cookie(who):
    return {"name": _signin._UI_COOKIE, "value": _signin._ui_sign(json.dumps({"email": who, "exp": time.time() + 3600})), "domain": "localhost", "path": "/",
            "secure": True, "httpOnly": True, "sameSite": "Lax"}


from playwright.sync_api import sync_playwright
try:
    with sync_playwright() as p:
        try:
            br = p.chromium.launch()
        except Exception as e:
            print(f"no browser: {str(e).splitlines()[0][:200]}\n  install it once: uvx playwright@1.63.0 install chromium"); sys.exit(1)
        for width, phone in ((390, True), (1280, False)):
            press = (lambda loc: loc.tap()) if phone else (lambda loc: loc.click())
            pages, errs = {}, []
            for who in (BOB, ADA):
                ctx = br.new_context(viewport={"width": width, "height": 800}, ignore_https_errors=True, **({"has_touch": True, "is_mobile": True} if phone else {}))
                ctx.add_cookies([cookie(who)])
                ctx.on("page", lambda pg: pg.on("pageerror", lambda e: errs.append(str(e))))
                pages[who] = (ctx, ctx.new_page())

            ctx, pg = pages[BOB]
            for path in PAGES:
                pg.goto(BOARD + path)
                got = pg.evaluate(PARTS)
                check(f"{width} px, member, {path}: the header has the search box", got == ["panel", "title", "counts", "search"] and pg.locator(BOX).is_visible(), got)
                pg.locator(BOX + " input").fill("agent")
                with ctx.expect_page() as opened:
                    press(pg.locator(BOX + " button[type=submit]"))
                tab = opened.value
                tab.wait_for_load_state()
                hits = tab.locator(HIT).filter(has_text="the agent job")
                check(f"{width} px, member, {path}: the box's button opens the results in a new tab, with the item in them", f"/{NAME}/search?q=agent" in tab.url and hits.count() >= 1, (tab.url, tab.locator(HIT).count()))
                tab.close()

            ctx, pg = pages[ADA]
            for path in PAGES:
                pg.goto(BOARD + path)
                got = pg.evaluate(PARTS)
                check(f"{width} px, owner, {path}: no search box, the same header as on every other page", got == ["panel", "title", "counts"] and pg.locator("form.sbox").count() == 0, got)
            pg.goto(BOARD + f"/{NAME}/search")
            check(f"{width} px, owner, the Search page: no header search box", pg.locator("form.sbox").count() == 0)
            pg.locator("#se-query").fill("agent")
            with pg.expect_navigation():
                pg.locator("#se-query").press("Enter")
            check(f"{width} px, owner, the Search page: its own box still finds the item", "q=agent" in pg.url and pg.locator(HIT).filter(has_text="the agent job").count() >= 1, (pg.url, pg.locator(HIT).count()))

            real = _webapp.__dict__.get("_search_box")
            _webapp._search_box = lambda request, resp: resp
            try:
                pg.goto(BOARD + PAGES[1])
                check(f"{width} px, control: with the box left in, the owner's check sees it", pg.locator(BOX).count() == 1, pg.evaluate(PARTS))
            finally:
                if real is not None:
                    _webapp._search_box = real
            check(f"{width} px: no script error", not errs, errs)
            for ctx, _pg in pages.values():
                ctx.close()
        br.close()
finally:
    srv.should_exit = True; th.join(timeout=10)
    _ui.PREFIX = ""
print(("ok" if not fails else "FAILED") + f": header search check, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)
