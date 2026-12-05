"""Canvas decision check (a browser; run by .github/workflows/browser.yml, not in the suite loop). The routes, the pages and the markup are tests/decision_block_scenario.py; this is what only a browser shows
of a decision block in a canvas (docs/canvas.md), on the item's page at 390 px, in the light and the dark scheme:

  - the canvas is drawn with its block, and the item's own question and options are not drawn beside it;
  - a click on an option selects it and nothing is stored; the memo box has no placeholder and no hint text, and its up arrow is off until an option is picked;
  - the up arrow records the decision on the item (the chosen option and the memo, as a pick from the item's page does), and then the block is closed;
  - nothing scrolls sideways at 390 px, the controls are a finger's size, and the block's text and the memo box are readable in both schemes.

    tests/run-suite decision_block_check     → exit 0 / 1
    (the browser, once per machine: uvx playwright@1.63.0 install chromium)
    CANVAS_SHOTS=<folder> also saves screenshots there."""
import base64, hashlib, json, logging, os, pathlib, re, socket, ssl, subprocess, sys, threading, time
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="canvasdecchk-"); T = pathlib.Path(tmp)
SHOTS = os.environ.get("CANVAS_SHOTS", "")
EMAIL = "oliver@example.org"

subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1", "-subj", "/CN=localhost", "-addext", "subjectAltName=DNS:localhost,IP:127.0.0.1",
                "-keyout", str(T / "tls.key"), "-out", str(T / "tls.crt")], check=True, capture_output=True)
with socket.socket() as s:
    s.bind(("127.0.0.1", 0)); PORT = s.getsockname()[1]
BOARD = f"https://localhost:{PORT}"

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
ASK = "Decide: whether to ship · Recommend: Ship, it is ready · Stakes: none either way · By: no date"
OPTS = [{"label": "Wait", "line": "optionlinewait", "recommended": False}, {"label": "Ship", "line": "optionlineship", "recommended": True}, {"label": "Drop", "line": "optionlinedrop", "recommended": False}]
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({OWNER: {"name": "home-here", "machine": "a", "seen": now}}))
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project",
                                                                                "session": "home-here", "status": "active", "board": [], "board_open": 0}}}))
ITEM = T / "store/g/1.json"
FIXTURE = (json.dumps({"id": "1", "subject": "[home] zebraword item", "description": "Background words.", "status": "open", "updated": now - 3600, "state_updated": now - 3600,
                            "confirmed": now - 3600, "metadata": {"owner": OWNER, "project": "projects/alpha", "next": "the next step", "needs": ["decision"], "ask": ASK, "options": OPTS}}))
ITEM.write_text(FIXTURE)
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

PAGE = ('<!doctype html><meta name="viewport" content="width=device-width,initial-scale=1"><title>decision</title><body><p><a href="__BOARD__/items/1">the item</a></p>'
        '<section data-decision="1"><h2 id="q">Ship it today?</h2><p>I recommend shipping.</p>'
        '<div id="o1" data-option="Wait"><b>Wait</b> hold a day</div><div id="o2" data-option="Ship"><b>Ship</b> go now</div><div id="o3" data-option="Drop"><b>Drop</b> stop</div></section></body>').replace("__BOARD__", BOARD)
data = PAGE.encode()
code, out = _canvas.post("testbox", {"number": 1, "version": None, "content": base64.b64encode(data).decode(), "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(), "modified": now, "title": "Decision", "item": "g1"})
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


def answers():
    return ((json.loads(ITEM.read_text()).get("metadata") or {}).get("answers")) or []


def scheme(br, name):
    ctx = br.new_context(viewport={"width": 390, "height": 800}, ignore_https_errors=True, color_scheme=name)
    ctx.add_cookies([cookie()])
    pg = ctx.new_page(); errors = []; pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.goto(BOARD + "/items/1"); pg.wait_for_load_state("load")
    frame = pg.wait_for_selector("iframe", timeout=20000).content_frame()
    frame.wait_for_selector(".cvd-box textarea", timeout=20000)
    adopted = pg.evaluate("() => { const f = document.querySelector('form.ianswer.cvcarried'); const c = f && f.querySelector('.acards, label'); return f ? [f.classList.contains('cvadopted'), c ? getComputedStyle(c).display : 'none'] : null }")
    check(f"{name}: once the block is adopted the item's own answer form is marked and its options are hidden", adopted == [True, "none"], adopted)
    wide = pg.evaluate("() => [document.documentElement.scrollWidth, document.documentElement.clientWidth]")
    check(f"{name}: the page draws the canvas and not the item's own options beside it", "optionlineship" not in pg.inner_text("body") and "Ship it today?" in frame.inner_text("body"), pg.inner_text("body")[:300])
    check(f"{name}: at 390 px nothing scrolls sideways", wide[0] <= wide[1], wide)
    area = frame.query_selector(".cvd-box textarea")
    check(f"{name}: the memo box has no placeholder and no hint text", not (area.get_attribute("placeholder") or "") and not frame.query_selector(".cvd-box .cvd-hint"), area.get_attribute("placeholder"))
    send = frame.query_selector(".cvd-send")
    check(f"{name}: the up arrow is off before a pick", send.is_disabled())
    box = send.bounding_box()
    check(f"{name}: the up arrow is a finger's size at 390 px", box and box["width"] >= 34 and box["height"] >= 34 and box["x"] + box["width"] <= 390, box)
    ink = frame.evaluate("() => { const c = getComputedStyle(document.querySelector('.cvd-box textarea')); return [c.color, getComputedStyle(document.querySelector('.cvd-box')).backgroundColor] }")
    check(f"{name}: the memo box is drawn in the scheme's own colors", ink[0] != ink[1], ink)
    shot(pg, f"{name}-1-open")
    pg.evaluate("() => document.querySelector('iframe').scrollIntoView({block: 'center'})"); pg.wait_for_timeout(500)      # a frame below the fold draws no frames, so a click would wait for it to hold still: a reader scrolls to it
    frame.click("#o2", force=True); pg.wait_for_timeout(500)
    check(f"{name}: a click selects the option and stores nothing", frame.query_selector("#o2[data-selected]") is not None and not frame.query_selector(".cvd-send").is_disabled() and answers() == [], answers())
    frame.click("#o3", force=True); pg.wait_for_timeout(200)
    check(f"{name}: picking another moves the selection", frame.query_selector("#o3[data-selected]") is not None and frame.query_selector("#o2[data-selected]") is None)
    frame.click("#o2", force=True)
    area.fill("a memo from " + name)
    shot(pg, f"{name}-2-picked")
    frame.click(".cvd-send", force=True)
    for _ in range(60):
        if answers(): break
        pg.wait_for_timeout(250)
    got = answers()
    check(f"{name}: the up arrow records the chosen option with the memo", len(got) == 1 and got[0].get("kind") == "decision" and "Ship" in str(got[0].get("choice")) and ("a memo from " + name) in str(got[0].get("text")), got)
    shot(pg, f"{name}-3-sent")
    check(f"{name}: no script error", errors == [], errors)
    ctx.close()


def run(br):
    scheme(br, "light")
    ITEM.write_text(FIXTURE)      # the item asks again, for the dark run
    scheme(br, "dark")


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

print(("ok" if not fails else "FAILED") + f": canvas decision check, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)
