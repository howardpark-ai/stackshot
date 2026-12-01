"""Canvas links check (a browser; run by .github/workflows/canvas.yml, not in the suite loop). The markup and the served script are tests/canvas_page_scenario.py, tests/canvas_scenario.py and
tests/brief_scenario.py; this is what only a browser shows of a link clicked inside a canvas (docs/canvas.md): the frame is sandboxed without a session, so a link that loaded in the frame would show
"signed out: open the board in the browser to sign in again". In each of the three places a canvas is drawn (the home page's panel, the item's page, the canvas's own full-screen view):

  - a click on a link to a board item (written absolute and written relative) opens that item in the board itself (the panel shows it, or the page moves to it), and the frame is never navigated;
  - a click on any other link (a board page that is no item, another site) opens a new tab with no opener, and the frame is never navigated;
  - nothing on the board's page or in the frame says "signed out", and no script error is raised.

    tests/run-suite embedded_links_check     → exit 0 / 1
    (the browser, once per machine: uvx playwright@1.63.0 install chromium)
    CANVAS_SHOTS=<folder> also saves screenshots there."""
import base64, hashlib, json, logging, os, pathlib, re, socket, ssl, subprocess, sys, threading, time
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="canvaslinkschk-"); T = pathlib.Path(tmp)
SHOTS = os.environ.get("CANVAS_SHOTS", "")
EMAIL = "oliver@example.org"
SIGNED_OUT = "signed out"

subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1", "-subj", "/CN=localhost", "-addext", "subjectAltName=DNS:localhost,IP:127.0.0.1",
                "-keyout", str(T / "tls.key"), "-out", str(T / "tls.crt")], check=True, capture_output=True)
with socket.socket() as s:
    s.bind(("127.0.0.1", 0)); PORT = s.getsockname()[1]
BOARD = f"https://localhost:{PORT}"
OUTSIDE = "https://outside.example/page"

toml = _instance.apply(pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8"))
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml = _instance.set_person(toml)
for pat, rep in ((r'(?m)^board_url = "[^"]*"', f'board_url = "{BOARD}"'), (r'(?m)^base_url = "[^"]*"', f'base_url = "{BOARD}"'),
                 (r'(?m)^emails = \[[^\]]*\]', f'emails = ["{EMAIL}"]'), (r'(?m)^ui_open = true', 'ui_open = false'),
                 (r'(?m)^import = false', 'import = true')):
    toml, n = re.subn(pat, rep, toml); assert n == 1, pat
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/g", "fleet/a", "state/site", "brain/projects", "secrets"): (T / d).mkdir(parents=True)
OWNER = "00000000-0000-4000-8000-000000000001"
now = time.time()
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({OWNER: {"name": "home-here", "machine": "a", "seen": now}}))
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project",
                                                                                "session": "home-here", "status": "active", "board": [], "board_open": 0}}}))
for n, subject in ((1, "[home] hostword item"), (2, "[home] targetword item")):
    (T / f"store/g/{n}.json").write_text(json.dumps({"id": str(n), "subject": subject, "description": "Background words.", "status": "open", "updated": now - 3600 * n, "state_updated": now - 3600 * n,
                                                      "confirmed": now - 3600 * n, "metadata": {"owner": OWNER, "project": "projects/alpha", "next": "the next step"}}))
(T / "store/next-id").write_text("30"); (T / "store/anchors.json").write_text("{}")
(T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")


def git(*a): subprocess.run(["git", "-C", str(T / "store"), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)


git("init", "-q"); git("add", "-A"); git("commit", "-q", "-m", "fixture")

sys.path.insert(0, STACK); logging.disable(logging.INFO)
import uvicorn
from stackshot.web import server
from stackshot.web.auth import signin as _signin
from stackshot.service import canvas as _canvas
_signin._auth_mode = lambda: "oauth"

PAGE = ('<!doctype html><meta name="viewport" content="width=device-width,initial-scale=1"><title>links</title><body><p>Pick a way out.</p>'
        f'<p><a id="abs" href="{BOARD}/items/2">absolute item link</a></p><p><a id="rel" href="/items/2">relative item link</a></p>'
        f'<p><a id="board" href="{BOARD}/closed">a board page that is no item</a></p><p><a id="out" href="{OUTSIDE}" target="_blank">another site</a></p></body>')
data = PAGE.encode()
code, out = _canvas.post("testbox", {"number": 1, "version": None, "content": base64.b64encode(data).decode(), "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(), "modified": now, "title": "Links", "item": "g1"})
assert code == 200, (code, out)

fails, ran = [], []


def check(name, cond, got=None):
    ran.append(name); print(("ok   " if cond else "FAIL ") + name + ("" if cond or got is None else f": {str(got)[:900]}"), flush=True)
    if not cond: fails.append(name)


def shot(pg, name):
    if SHOTS:
        pathlib.Path(SHOTS).mkdir(parents=True, exist_ok=True); pg.wait_for_timeout(300); pg.screenshot(path=str(pathlib.Path(SHOTS, name + ".png")))


srv = uvicorn.Server(uvicorn.Config(server.mcp.http_app(), host="127.0.0.1", port=PORT, log_level="warning", lifespan="on", ssl_certfile=str(T / "tls.crt"), ssl_keyfile=str(T / "tls.key")))
th = threading.Thread(target=srv.run, daemon=True); th.start()


def cookie():
    return {"name": _signin._UI_COOKIE, "value": _signin._ui_sign(json.dumps({"email": EMAIL, "exp": time.time() + 3600})), "domain": "localhost", "path": "/",
            "secure": True, "httpOnly": True, "sameSite": "Lax"}


def opened(ctx):
    """A page for the board, signed in, with the frames it navigates to counted (every navigation of any frame after the first load)."""
    pg = ctx.new_page(); errors, moved = [], []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.on("framenavigated", lambda f: moved.append(f.url) if f != pg.main_frame else None)
    return pg, errors, moved


def frame_of(pg):
    return pg.wait_for_selector(".bcanvas iframe, iframe[src*='/raw']", timeout=20000).content_frame()


def clicks(ctx, where, pg, errors, moved, arrived):
    """Click each link in the frame of `pg`; `arrived(pg)` is true once the board itself shows item 2, and `back()` returns to the starting place."""
    frame = frame_of(pg)
    frame.wait_for_selector("#abs", timeout=20000)
    pg.wait_for_timeout(500)      # the frame's script is in place before a click
    for ident in ("abs", "rel"):
        frame = frame_of(pg); frame.wait_for_selector("#" + ident, timeout=20000)
        frame.click("#" + ident)
        for _ in range(80):
            if arrived(pg): break
            pg.wait_for_timeout(250)
        check(f"{where}: the {ident} link to an item opens that item in the board", arrived(pg), pg.url)
        check(f"{where}: after the {ident} link nothing says signed out", SIGNED_OUT not in pg.inner_text("body").lower(), pg.inner_text("body")[:300])
        check(f"{where}: the {ident} link never navigated a frame", not [u for u in moved if "/items/" in u], moved)
        shot(pg, f"{where}-{ident}")
        pg.goto(BOARD + START[where]); pg.wait_for_load_state("load")
        moved.clear()
    for ident, want in (("board", BOARD + "/closed"), ("out", OUTSIDE)):
        frame = frame_of(pg); frame.wait_for_selector("#" + ident, timeout=20000)
        before = pg.url
        with ctx.expect_page(timeout=20000) as new:
            frame.click("#" + ident)
        tab = new.value
        try: tab.wait_for_load_state("load", timeout=15000)
        except Exception: pass
        check(f"{where}: the {ident} link opens a new tab at its address", tab.url.rstrip("/") == want.rstrip("/"), tab.url)
        check(f"{where}: the new tab of the {ident} link has no opener", tab.evaluate("() => window.opener === null"), None)
        if ident == "board": check(f"{where}: the board page in the new tab is signed in", SIGNED_OUT not in tab.inner_text("body").lower() and "sign in" not in tab.url, tab.url)
        tab.close()
        check(f"{where}: the {ident} link left the board's page where it was and navigated no frame", pg.url == before and not [u for u in moved if "/items/" in u or u.rstrip("/") == want.rstrip("/")], (pg.url, moved))
        frame = frame_of(pg)
        check(f"{where}: after the {ident} link the frame still shows the canvas", "Pick a way out" in frame.inner_text("body") and SIGNED_OUT not in frame.inner_text("body").lower(), frame.inner_text("body")[:200])
    check(f"{where}: no script error", errors == [], errors)


START = {"item page": "/items/1", "panel": "/?item=1", "full screen": "/canvas/1"}


def run(br):
    ctx = br.new_context(viewport={"width": 1100, "height": 900}, ignore_https_errors=True)
    ctx.add_cookies([cookie()])
    ctx.route(re.compile(r"^https://outside\.example/"), lambda r: r.fulfill(status=200, content_type="text/html", body="<p>outside</p>"))
    for where, arrived in (("item page", lambda pg: pg.url.rstrip("/") == BOARD + "/items/2" and "targetword" in pg.inner_text("body")),
                           ("panel", lambda pg: "item=2" in pg.url and pg.evaluate("() => (document.getElementById('brief-main') || document.body).innerText.includes('targetword')")),
                           ("full screen", lambda pg: pg.url.rstrip("/") == BOARD + "/items/2" and "targetword" in pg.inner_text("body"))):
        pg, errors, moved = opened(ctx)
        pg.goto(BOARD + START[where]); pg.wait_for_load_state("load")
        clicks(ctx, where, pg, errors, moved, arrived)
        pg.close()
    ctx.close()


try:
    for _ in range(200):
        if srv.started: break
        time.sleep(0.05)
    if not srv.started: print("the test server did not start"); sys.exit(1)
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        try: br = p.chromium.launch()
        except Exception as e:
            print(f"no browser: {str(e).splitlines()[0][:200]}\n  install it once: uvx playwright@1.63.0 install chromium"); sys.exit(1)
        try: run(br)
        finally: br.close()
except Exception as e:
    import traceback; traceback.print_exc(); fails.append(f"stopped: {type(e).__name__}")
finally:
    srv.should_exit = True; th.join(timeout=10)

print(("ok" if not fails else "FAILED") + f": canvas links check, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)
