"""Item address check (a browser; run by .github/workflows/browser.yml, not in the suite loop). The routes and the redirects are pinned in tests/root_shell_scenario.py; this is what only a browser
shows. It runs the real server with the `/` shell (a members file, the sign-in on, a temp folder, made-up items, loopback https) and follows links as a person does, at 390 px (touch) and 1280 px:

  - a tap on an item id inside a home row's text goes to `/<board>/items/<id>` and shows the item's full-screen view, and its Back to list lands on `/` with the chip the person had (all, this
    board, another board);
  - an item's address opened directly, in a tab of its own, or in one of the older forms (`/?item=<board>/<id>`, `/<board>/items/<id>/brief`, `/items/<id>`) ends on the one address, the fragment kept;
  - a click on a row's own title still opens the side panel on the page, and a reload then shows the full view.

    tests/run-suite item_address_check     -> exit 0 / 1
    (the browser, once per machine: uvx playwright@1.63.0 install chromium)
    ITEM_ADDRESS_SHOTS=<folder> also saves a screenshot of each full view there."""
import json, logging, os, pathlib, re, socket, subprocess, sys, threading, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
sys.path.insert(0, STACK)
tmp = _scratch.mkdtemp(prefix="itemaddrchk-"); T = pathlib.Path(tmp)
SHOTS = os.environ.get("ITEM_ADDRESS_SHOTS", "")
ADA = "ada@example.invalid"
MEMBERS = T / "members.json"
MEMBERS.write_text(json.dumps({"ada": {"boards": ["main", "barn"], "emails": [ADA]}}), encoding="utf-8")
(T / "secrets").mkdir()
(T / "secrets/identity").write_text("x" * 40)
(T / "secrets/main-token").write_text("token-main-" + "t" * 40)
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
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state/anchors", "brain/projects", "touch"):
    (T / d).mkdir(parents=True)
OWNER = "00000000-0000-4000-8000-000000000001"
now = time.time()
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({OWNER: {"name": "home-here", "machine": "a", "seen": now}}))
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "work", "tags": [], "type": "project", "session": "home-here",
                                                                               "status": "active", "board": [], "board_open": 0}}}))
BASE = {"status": "open", "updated": now - 3600, "state_updated": now - 3600, "confirmed": now - 3600, "description": "- A fixture item."}
(T / "store/a/1.json").write_text(json.dumps({**BASE, "id": "1", "subject": "[work] the first job", "metadata": {"owner": OWNER, "project": "projects/alpha", "mover": "home-here", "next": "home-here: build it"}}))
(T / "store/a/2.json").write_text(json.dumps({**BASE, "id": "2", "subject": "[work] the second job", "metadata": {"owner": OWNER, "project": "projects/alpha", "after": ["a1"], "next": "home-here: continue once a1 is done"}}))
(T / "store/next-id").write_text("40"); (T / "store/anchors.json").write_text("{}")
git = lambda *a: subprocess.run(["git", "-C", f"{tmp}/store", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)
git("init", "-q"); git("add", "-A"); git("commit", "-q", "-m", "fixture")

logging.disable(logging.INFO)
import uvicorn
from stackshot.web import app as _webapp, server, ui as _ui, all_boards as _ab
from stackshot.service import store as _svcstore, writes as _writes
from stackshot.web import publish as _web_publish
from stackshot.web.auth import signin as _signin
from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route

_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
_ab.TIMEOUT_SECONDS = 60.0
_signin._ui_client_id = lambda: "test-client"
_signin._auth_mode = lambda: "google"      # the sign-in is asked for, as on a live host: it is what makes the server offer the shell
_ui.PREFIX = "/main"
with _writes.ITEM_LOCK:
    for i in ("a1", "a2"):
        _writes.save(i, _svcstore._load(i))

fails, ran = [], []


def check(name, cond, got=None):
    ran.append(name); print(("ok   " if cond else "FAIL ") + name + ("" if cond or got is None else f": {str(got)[:900]}"), flush=True)
    if not cond: fails.append(name)


srv = uvicorn.Server(uvicorn.Config(_webapp.BoardAddress(server.mcp.http_app(), "/main"), host="127.0.0.1", port=PORT, log_level="warning", lifespan="on",
                                    ssl_certfile=str(T / "tls.crt"), ssl_keyfile=str(T / "tls.key")))
th = threading.Thread(target=srv.run, daemon=True); th.start()
for _ in range(200):
    if srv.started: break
    time.sleep(0.05)

COOKIE = {"name": _signin._UI_COOKIE, "value": _signin._ui_sign(json.dumps({"email": ADA, "exp": time.time() + 3600})), "domain": "localhost", "path": "/",
          "secure": True, "httpOnly": True, "sameSite": "Lax"}
ONE = "/main/items/a1"
WHERE = "() => location.pathname + location.search + location.hash"
FULL = "() => ({full: !!document.querySelector('main.briefpage article.bitem[data-key=\"a1\"]'), panel: !!document.querySelector('#brief:not([hidden])')})"
MARKED = "() => [...document.querySelectorAll('nav.bchips a.bchip[aria-current]')].map(a => a.getAttribute('href'))"

TOP = """() => { const h = document.querySelector('header.top'), b = h.querySelector('#panel-open'), r = b && b.getBoundingClientRect();
  const hit = c => { const q = c.getBoundingClientRect(); return q.left < r.right && r.left < q.right && q.top < r.bottom && r.top < q.bottom };
  const cards = [...h.querySelectorAll('nav.hcards .hcard')];
  return {titles: h.querySelectorAll('.site').length, row: h.querySelector('.hbar').getClientRects().length, button: b ? b.getClientRects().length : 0, counts: cards.length, over: b ? cards.filter(hit).length : -1}; }"""

from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    try: br = p.chromium.launch()
    except Exception as e:
        print(f"no browser: {str(e).splitlines()[0][:200]}\n  install it once: uvx playwright@1.63.0 install chromium"); srv.should_exit = True; sys.exit(1)
    for width, phone in ((390, True), (1280, False)):
        ctx = br.new_context(viewport={"width": width, "height": 800}, ignore_https_errors=True, **({"has_touch": True, "is_mobile": True} if phone else {}))
        ctx.add_cookies([COOKIE]); pg = ctx.new_page(); errs = []
        pg.on("pageerror", lambda e, errs=errs: errs.append(str(e)))
        press = (lambda loc: loc.tap()) if phone else (lambda loc: loc.click())

        def home(chip):
            pg.goto(BOARD + chip); pg.wait_for_timeout(300)
            pg.evaluate("() => document.querySelectorAll('details.fold').forEach(d => d.open = true)")

        def full_view(what, at=ONE):
            got = {**pg.evaluate(FULL), "at": pg.evaluate(WHERE)}
            check(f"{width} px: {what} shows the item's full view at {at}", got["full"] and not got["panel"] and got["at"] == at, got)

        def back(chip, what):
            with pg.expect_navigation(): press(pg.locator(".bback a").first)
            pg.wait_for_timeout(300)
            got = (pg.evaluate(WHERE), pg.evaluate(MARKED))
            check(f"{width} px: after {what}, Back to list lands on {chip} with that chip marked", got == (chip, [chip]), got)

        for chip in ("/", "/?board=main"):
            home(chip)
            ref = pg.locator(f'li.irow a[href="{ONE}"]:not(.ir-link)').filter(visible=True)
            check(f"{width} px: {chip} has an item id inside a row's text that names the one address", ref.count() >= 1,
                  pg.evaluate("() => [...document.querySelectorAll('li.irow a[href]')].map(a => a.className + ' ' + a.getAttribute('href'))"))
            if ref.count():      # such a link opens a tab of its own; the full view and its Back to list are that tab's
                with ctx.expect_page() as opened: press(ref.first)
                first, pg = pg, opened.value
                pg.on("pageerror", lambda e, errs=errs: errs.append(str(e)))
                pg.wait_for_load_state(); pg.wait_for_timeout(300)
                full_view(f"a tap on the id in a row's text on {chip}")
                back(chip, "that tap")
                pg.close(); pg = first

        # another board's chip: its rows come from that board's own server (none here), and the item opened meanwhile is this board's
        for chip in ("/", "/?board=main", "/?board=barn"):
            home(chip)
            pg.goto(BOARD + ONE); pg.wait_for_timeout(300)
            full_view(f"the address opened with the chip of {chip}")
            got = pg.evaluate(MARKED)
            check(f"{width} px: the item's own page marks the chip of {chip}, not the item's board", got == [chip], got)
            back(chip, f"the address opened with the chip of {chip}")

        for old, at in (("/?item=main/a1", ONE), (f"{ONE}/brief", ONE), ("/items/a1", ONE), ("/?item=main/a1#said-1", ONE + "#said-1"), (f"{ONE}/brief#said-1", ONE + "#said-1")):
            pg.goto("about:blank"); pg.goto(BOARD + old); pg.wait_for_timeout(300)
            full_view(f"the older address {old}", at)

        home("/")
        pg.evaluate("() => sessionStorage.clear()")
        press(pg.locator(f'li.irow a.ir-link[href="{ONE}"]').first); pg.wait_for_timeout(600)
        got = {**pg.evaluate(FULL), "at": pg.evaluate(WHERE), "tabs": len(ctx.pages)}
        check(f"{width} px: a tap on a row's title still opens the side panel on the page", got["panel"] and not got["full"] and got["at"].startswith("/?item=main") and got["tabs"] == 1, got)
        pg.reload(); pg.wait_for_timeout(500)
        full_view("a reload with the panel open")
        if SHOTS:
            pathlib.Path(SHOTS).mkdir(parents=True, exist_ok=True); pg.screenshot(path=str(pathlib.Path(SHOTS, f"item-{width}.png")), full_page=True)
        # the full view inside a shell's frame (an iframe of the same origin): no title row; opened as its own page it keeps the title
        pg.route(BOARD + "/host-frame", lambda r: r.fulfill(status=200, content_type="text/html", body=f'<!doctype html><meta name="viewport" content="width=device-width"><body style="margin:0"><iframe src="{ONE}/brief" style="width:100vw;height:100vh;border:0"></iframe>'))
        pg.goto(BOARD + "/host-frame")
        pg.frame_locator("iframe").locator("article.bitem").wait_for()
        fr = pg.frames[1]
        got = fr.evaluate(TOP)
        check(f"{width} px: framed, the full view draws no site title or check icon, a row only on a phone (for the panel button), and the button stays clear of the counts",
              got["titles"] == 0 and got["row"] == phone and got["button"] == 1 and got["over"] == 0 and got["counts"] == 5, got)
        stale = fr.evaluate("() => { document.querySelector('#rendered').classList.add('old'); return document.querySelector('#rendered').getClientRects().length }")
        check(f"{width} px: framed, a stale updated time is drawn", stale > 0, stale)
        pg.goto(BOARD + ONE)
        got = pg.evaluate(TOP)
        check(f"{width} px: opened as its own page, the full view keeps the title row", got["titles"] == 1 and got["row"] == 1, got)
        if SHOTS:
            pg.goto(BOARD + "/host-frame"); pg.frame_locator("iframe").locator("article.bitem").wait_for()
            pg.screenshot(path=str(pathlib.Path(SHOTS, f"framed-{width}.png")))
        check(f"{width} px: no script error", not errs, errs)
        ctx.close()
    br.close()
srv.should_exit = True; th.join(timeout=10)
print(("ok" if not fails else "FAILED") + f": item address check, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)
