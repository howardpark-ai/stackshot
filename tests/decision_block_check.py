"""Canvas decision check (a browser; run by .github/workflows/browser.yml, not in the suite loop). The routes, the pages and the markup are tests/decision_blocks_scenario.py; this is what only a browser shows
of a decision block in a canvas (docs/canvas.md), at 390 px, on the item's page (light) and in the item panel (light and dark):

  - the canvas is drawn with its block, and the item's own question and option cards are not shown beside it; the note box and Send under it are the answer form's own;
  - a click on an option selects it in the board's selection color, turns Send on and stores nothing;
  - Send records the decision on the item (the chosen option and the note);
  - nothing scrolls sideways at 390 px.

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


FORM = "form.ianswer.cvcarried"
SEND = FORM + " button[name=act][value=answer]"


def scheme(br, name, path, where):
    name = f"{where}, {name}"
    ctx = br.new_context(viewport={"width": 390, "height": 800}, ignore_https_errors=True, color_scheme=name.rsplit(" ", 1)[1])
    ctx.add_cookies([cookie()])
    pg = ctx.new_page(); errors = []; pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.goto(BOARD + path); pg.wait_for_load_state("load")
    frame = pg.wait_for_selector(".bcanvas>iframe", timeout=20000).content_frame()
    pg.wait_for_selector(FORM + ".cvadopted", state="attached", timeout=20000)
    frame.wait_for_selector("#o2[role=radio]", timeout=20000)
    adopted = pg.evaluate("() => { const f = document.querySelector('form.ianswer.cvcarried'); return [getComputedStyle(f.querySelector('.acards')).display, f.querySelector('textarea').getClientRects().length > 0, f.querySelector('button[name=act]').getClientRects().length > 0] }")
    check(f"{name}: the form's own cards are hidden, its note box and Send are shown", adopted == ["none", True, True], adopted)
    check(f"{name}: the canvas has no note box or send of its own", frame.query_selector("textarea") is None and frame.query_selector("button") is None)
    wide = pg.evaluate("() => [document.documentElement.scrollWidth, document.documentElement.clientWidth]")
    frame.wait_for_selector("#q", timeout=20000)
    own = pg.inner_text("#brief" if where == "panel" else "body")      # the panel alone: the home row behind it lists the options, as every row does
    check(f"{name}: the canvas is drawn and the item's own options are not shown beside it", "optionlineship" not in own and "Ship it today?" in frame.inner_text("body"), own[:600])
    check(f"{name}: at 390 px nothing scrolls sideways", wide[0] <= wide[1], wide)
    check(f"{name}: Send is off before a pick", pg.is_disabled(SEND))
    shot(pg, f"{where}-{name[-4:].strip()}-1-open")
    pg.evaluate("() => document.querySelector('.bcanvas>iframe').scrollIntoView({block: 'center'})"); pg.wait_for_timeout(500)      # a frame below the fold draws no frames, so a click would wait for it to hold still: a reader scrolls to it
    frame.click("#o2", force=True); pg.wait_for_timeout(500)
    check(f"{name}: a click selects the option, turns Send on and stores nothing", frame.query_selector("#o2[data-selected]") is not None and not pg.is_disabled(SEND) and answers() == [], answers())
    accent = pg.evaluate("() => { const p = document.createElement('i'); p.style.color = 'var(--acc)'; document.querySelector('form.ianswer.cvcarried').appendChild(p); const c = getComputedStyle(p).color; p.remove(); return c }")
    drawn = frame.evaluate("() => getComputedStyle(document.querySelector('#o2')).outlineColor")
    check(f"{name}: the selected option has the board's selection color", drawn == accent, (drawn, accent))
    frame.click("#o3", force=True); pg.wait_for_timeout(300)
    check(f"{name}: picking another moves the selection", frame.query_selector("#o3[data-selected]") is not None and frame.query_selector("#o2[data-selected]") is None)
    frame.click("#o2", force=True); pg.wait_for_timeout(300)
    pg.fill(FORM + " textarea", "a memo " + where)
    shot(pg, f"{where}-{name[-4:].strip()}-2-picked")
    pg.click(SEND)
    for _ in range(60):
        if answers(): break
        pg.wait_for_timeout(250)
    got = answers()
    check(f"{name}: Send records the chosen option with the note", len(got) == 1 and got[0].get("kind") == "decision" and "Ship" in str(got[0].get("choice")) and ("a memo " + where) in str(got[0].get("text")), got)
    shot(pg, f"{where}-{name[-4:].strip()}-3-sent")
    check(f"{name}: no script error", errors == [], errors)
    ctx.close()


def run(br):
    for where, path, color in (("page", "/items/1", "light"), ("panel", "/?item=1", "light"), ("panel", "/?item=1", "dark")):
        ITEM.write_text(FIXTURE)      # the item asks again, for each run
        scheme(br, color, path, where)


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
