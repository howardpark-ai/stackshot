"""Memo-box attachments check (a browser; run by .github/workflows/browser.yml (the light-checks job), not in the suite loop). Starts the server in-process on 127.0.0.1 with a temporary
config and fixture data (no live store, no network), signs a browser in with the board's cookie, and loads the home page in Chromium:

  - a row's note box carries the attach button, and the form keeps its own two send buttons (the module draws none);
  - a small text file chosen in the box uploads and shows as a chip, and the note arrow is enabled with the note box empty (files alone are a note);
  - sending records the file on the item, and the file downloads as an attachment;
  - at 390 px, three files leave the attach button and the text box as wide as before, on the home's decision row and step row, the item page and the side panel; the chips sit under the box, one can be
    removed, and the decision row's send records the two left.

    tests/run-suite memo_box_attach_check     → exit 0 / 1
    (the browser, once per machine: uvx playwright@1.63.0 install chromium)"""
import json, logging, os, pathlib, re, socket, sys, tempfile, threading, time
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="attachbox-"); T = pathlib.Path(tmp)
EMAIL = "oliver@example.org"
with socket.socket() as s:
    s.bind(("127.0.0.1", 0)); PORT = s.getsockname()[1]
BASE = f"http://127.0.0.1:{PORT}"

toml = _instance.apply(pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8"))
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml = _instance.set_person(toml)
for pat, rep in ((r'(?m)^prefixes = .*$', 'prefixes = ["[home] "]'), (r'(?m)^board_url = "[^"]*"', f'board_url = "{BASE}"'),
                 (r'(?m)^base_url = "[^"]*"', f'base_url = "{BASE}"'),
                 (r'(?m)^emails = \[[^\]]*\]', f'emails = ["{EMAIL}"]'), (r'(?m)^ui_open = true', 'ui_open = false')):
    toml, n = re.subn(pat, rep, toml); assert n == 1, pat
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state/site", "state/anchor-hub", "brain/projects", "secrets"): (T / d).mkdir(parents=True)
OWNER = "00000000-0000-4000-8000-000000000001"
now = time.time()
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({OWNER: {"name": "home-here", "machine": "a", "seen": now}}))
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project",
                                                                                "session": "home-here", "status": "active", "board": [], "board_open": 0}}}))
def item(i, **meta):
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item a{i}", "description": "A thing. It lives here. Done when it works.",
                                                     "status": "open", "updated": now - 3600, "state_updated": now - 3600, "confirmed": now - 3600,
                                                     "metadata": {"owner": OWNER, "project": "projects/alpha", "next": "the next step", **meta}}))
item(2, state="your-step", step="Call the office and say done")
item(3, needs=["decision"], ask="Decide: whether to ship · Recommend: ship · Stakes: none · By: no date")
item(4, needs=["decision"], ask="Decide: whether to ship · Recommend: ship · Stakes: none · By: no date")
(T / "store/next-id").write_text("20"); (T / "store/anchors.json").write_text("{}")
(T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")
import subprocess
def git(*a): subprocess.run(["git", "-C", str(T / "store"), *a], check=True, capture_output=True)
git("init", "-q"); git("config", "user.email", "t@example.org"); git("config", "user.name", "t"); git("add", "-A"); git("commit", "-q", "-m", "fixture")

sys.path.insert(0, STACK); logging.disable(logging.INFO)
import uvicorn; from stackshot.web import server; from stackshot.web.tools import anchors as _wt_anchors; from stackshot.web.tools import route as _wt_route
from stackshot.web import publish as _web_publish
from stackshot.web import page_debts as _web_page_debts
from stackshot.web.auth import signin as _signin
from stackshot.service import telling
_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
_web_page_debts._owing_note = lambda debtor: ""
telling.tell_woken = lambda *a, **k: None
def rd(i): return json.loads((T / f"store/a/{i}.json").read_text())

fails, ran = [], []
def check(name, cond, got=None):
    ran.append(name); print(("ok   " if cond else "FAIL ") + name + ("" if cond or got is None else f": {got}"))
    if not cond: fails.append(name)

srv = uvicorn.Server(uvicorn.Config(server.mcp.http_app(), host="127.0.0.1", port=PORT, log_level="warning", lifespan="on"))
th = threading.Thread(target=srv.run, daemon=True); th.start()
for _ in range(200):
    if srv.started: break
    time.sleep(0.05)
if not srv.started: print("the test server did not start"); sys.exit(1)

COOKIE = {"name": _signin._UI_COOKIE, "value": _signin._ui_sign(json.dumps({"email": EMAIL, "exp": time.time() + 3600})), "url": BASE}
from playwright.sync_api import sync_playwright
F = "li#task-a-2 form.hstep"
try:
    with sync_playwright() as p:
        try: br = p.chromium.launch()
        except Exception as e:
            print(f"no browser: {str(e).splitlines()[0][:200]}\n  install it once: uvx playwright@1.63.0 install chromium"); sys.exit(1)
        ctx = br.new_context(viewport={"width": 1000, "height": 900}); ctx.add_cookies([COOKIE]); pg = ctx.new_page()
        pg.goto(BASE + "/"); pg.wait_for_selector(F + ":not([hidden])", timeout=8000); pg.wait_for_selector(F + " .attach-btn", timeout=8000); pg.wait_for_timeout(300)
        check("the note box has the attach button", pg.locator(F + " .attach-btn").count() == 1)
        check("the attach button is a .b like every button of the board", pg.locator(F + " .attach-btn.b").count() == 1)
        pg.hover(F + " .attach-btn"); pg.wait_for_timeout(300)
        check("a hovered attach button paints no fill of the board's .b over its 44px box (the module's 30px square is its ::before)", pg.eval_on_selector(F + " .attach-btn.b", "e=>getComputedStyle(e).backgroundColor") == "rgba(0, 0, 0, 0)")
        pg.eval_on_selector(F + " .attach-btn.b", "e=>{e.classList.add('busy');e.setAttribute('aria-busy','true')}"); pg.wait_for_timeout(100)
        _bz = pg.eval_on_selector(F + " .attach-btn.b", "e=>{const c=getComputedStyle(e,'::before');return [c.width,c.height,c.borderTopWidth,c.animationName]}")
        check("while uploading (.busy, aria-busy) the button's ::before stays the module's 30px square, not the board's 12px ring", _bz == ["30px", "30px", "0px", "none"], _bz)
        pg.eval_on_selector(F + " .attach-btn.b", "e=>{e.classList.remove('busy');e.removeAttribute('aria-busy')}"); pg.wait_for_timeout(100)
        check("the form keeps its own two send buttons and the module adds none", pg.locator(F + " button[type=submit]").count() == 2, pg.locator(F + " button[type=submit]").count())
        check("the note arrow is disabled with nothing in the box", pg.locator(F + " button[value=note]").is_disabled())
        pg.set_input_files(F + " #file-input", {"name": "notes.txt", "mimeType": "text/plain", "buffer": b"hello attachment"})
        pg.wait_for_selector(F + " .attach-chips .chip", timeout=8000); pg.wait_for_timeout(1000)
        check("the file shows as a chip", pg.locator(F + " .attach-chips .chip").count() == 1)
        check("a file alone enables the note arrow", not pg.locator(F + " button[value=note]").is_disabled())
        pg.click(F + " button[value=note]"); pg.wait_for_timeout(2500)
        kept = [q for q in T.rglob("*") if q.is_file() and ".git" not in q.parts and q.read_bytes() == b"hello attachment"]
        check("the file is kept by the server", len(kept) == 1, [str(q) for q in kept])
        ctx.close()

        # a phone, with three files in the box. The server keeps 8 uploads of an item waiting for a send, removed chips included, so the decision row (3, sent) has an item of its own, apart from the page and panel (4)
        WIDTHS = "f=>({attach:f.querySelector('.attach-btn').getBoundingClientRect().width,text:f.querySelector('textarea').getBoundingClientRect().width})"
        THREE = [{"name": f"phone-{n}.txt", "mimeType": "text/plain", "buffer": f"phone file {n}".encode()} for n in (1, 2, 3)]
        def three(pg, place, form):
            pg.wait_for_selector(form + " .attach-btn", timeout=8000); pg.wait_for_timeout(300)
            before = pg.eval_on_selector(form, WIDTHS)
            pg.set_input_files(form + " #file-input", THREE)
            pg.wait_for_function("s=>document.querySelectorAll(s).length===3", arg=form + " .attach-chips .chip:not(.uploading):not(.failed)", timeout=8000); pg.wait_for_timeout(300)
            after = pg.eval_on_selector(form, WIDTHS)
            check(f"{place}, 390 px: three files leave the attach button and the text box as wide as before", before["attach"] > 0 and before["text"] > 0 and after == before, (before, after))
            top, bottom = pg.eval_on_selector(form, "f=>[f.querySelector('.attach-chips').getBoundingClientRect().top,f.querySelector('.abox').getBoundingClientRect().bottom]")
            check(f"{place}, 390 px: the chips sit under the box", top >= bottom, (top, bottom))
            pg.click(form + " .attach-chips button[aria-label='Remove phone-2.txt']"); pg.wait_for_timeout(200)
            check(f"{place}, 390 px: a removed chip goes", pg.locator(form + " .attach-chips .chip").count() == 2, pg.locator(form + " .attach-chips .chip").count())
        ctx = br.new_context(viewport={"width": 390, "height": 844}); ctx.add_cookies([COOKIE]); pg = ctx.new_page()
        pg.goto(BASE + "/items/a4"); three(pg, "item page", "main form.ianswer")
        pg.goto(BASE + "/"); pg.click("li#task-a-4 a.ir-link"); three(pg, "side panel", "#brief #brief-main form.ianswer")
        pg.goto(BASE + "/"); pg.wait_for_selector(F + ":not([hidden])", timeout=8000); three(pg, "home step row", F)
        D = "li#task-a-3 form.hanswer"
        pg.goto(BASE + "/"); pg.wait_for_selector(D + ":not([hidden])", timeout=8000); three(pg, "home decision row", D)
        pg.click(D + " button[value=answer]"); pg.wait_for_timeout(2500)
        sent = [f["name"] for a in rd(3)["metadata"].get("answers", []) for f in a.get("files", [])]
        check("home decision row, 390 px: the send records the two files left", sent == ["phone-1.txt", "phone-3.txt"], sent)
        ctx.close(); br.close()
finally:
    srv.should_exit = True; th.join(timeout=10)
print(f"ok: memo box attachments check, {len(ran)} checks" if not fails else f"{len(fails)} check(s) failed"); sys.exit(1 if fails else 0)
