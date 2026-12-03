"""Pending-button check (a browser check; it runs only in CI's browser workflow, never locally). Starts the server in-process on 127.0.0.1 with fixture data
(no live store, no network), signs a browser in, and for each button that goes pending while a request runs records the button's bounding-box width and its
label on every animation frame from the press until it settles, with a slow reply injected (the route holds the request 400 ms), and asserts:

  - the width never changes during the pending window (no ring, no pending word, no layout jump);
  - the label goes from the initial label straight to the final one (Clear to Undo, Undo to Clear), or stays as it is where the page navigates on success (Send): no word between;
  - a cleared row dims at once, before the reply;
  - a second press while the request runs sends nothing;
  - a failed reply (500) puts the label, the row and the width back and shows the short error (the Closed page's .lerr line, the answer form's .aerr line).

    tests/run-suite pending_buttons_check     → exit 0 / 1"""
import json, logging, os, pathlib, re, socket, sys, tempfile, threading, time
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="pendbtn-"); T = pathlib.Path(tmp)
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
ASK = "Decide: whether to ship · Recommend: ship · Stakes: none either way · By: no date"
OPTS = [{"label": "Ship", "line": "Ship it now", "recommended": True}, {"label": "Wait", "line": "Wait a week", "recommended": False}]
def item(i, **meta):
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item a{i}", "description": "A thing. It lives here. Done when it works.",
                                                     "status": "open", "updated": now - 3600, "state_updated": now - 3600, "confirmed": now - 3600,
                                                     "metadata": {"owner": OWNER, "project": "projects/alpha", "next": "the next step", **meta}}))
for i in (1, 2): item(i, needs=["decision"], ask=ASK, options=OPTS)
for i in (31, 32, 33):
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] A finished piece of work number {i}", "description": "- done", "status": "completed", "updated": now - 600, "state_updated": now - 600, "confirmed": now - 600,
                                                     "metadata": {"owner": OWNER, "project": "projects/alpha", "outcome": "done", "reason": f"piece {i} shipped"}}))
(T / "store/next-id").write_text("20"); (T / "store/anchors.json").write_text("{}")
(T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")
import subprocess
def git(*a): subprocess.run(["git", "-C", str(T / "store"), *a], check=True, capture_output=True)
git("init", "-q"); git("config", "user.email", "t@example.org"); git("config", "user.name", "t"); git("add", "-A"); git("commit", "-q", "-m", "fixture")

sys.path.insert(0, STACK); logging.disable(logging.INFO)
import uvicorn; from stackshot.web import server; from stackshot.web.tools import anchors as _wt_anchors; from stackshot.web.tools import route as _wt_route
from stackshot.service import answer as answer_svc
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
COOKIE = {"name": _signin._UI_COOKIE, "value": _signin._ui_sign(json.dumps({"email": EMAIL, "exp": time.time() + 3600})), "url": BASE}
from playwright.sync_api import sync_playwright

from stackshot.web import i18n
from stackshot.service import landed as _ldsvc
REC = """(sel) => { window.__rec = []; window.__stop = false; const t0 = performance.now();
  const f = () => { const b = document.querySelector(sel); if (b && b.offsetParent !== null) { const r = b.getBoundingClientRect(); window.__rec.push([Math.round(performance.now() - t0), r.width, b.textContent.trim()]) } if (!window.__stop) requestAnimationFrame(f) };
  requestAnimationFrame(f) }"""
SETTLED = "window.__rec.length > 0 && window.__rec[window.__rec.length - 1][0] > %d"
def labels(rec):
    out = []
    for _t, _w, lab in rec:
        if not out or out[-1] != lab: out.append(lab)
    return out
def widths(rec): return sorted({round(w, 2) for _t, w, _l in rec})
def holder(delay, fail=False, count=None):
    def h(route):
        if count is not None: count.append(route.request.url)
        time.sleep(delay / 1000)
        if fail: route.fulfill(status=500, content_type="text/plain", body="the board is busy")
        else: route.continue_()
    return h
def reland():
    for f in (T / "state").glob("landed.json*"): f.unlink()
    for i in (31, 32, 33): _ldsvc.record(f"a{i}", time.time() - 300, "done", "", "")

try:
    with sync_playwright() as p:
        try: br = p.chromium.launch()
        except Exception as e:
            print(f"no browser: {str(e).splitlines()[0][:200]}"); sys.exit(1)
        def tab():
            ctx = br.new_context(viewport={"width": 1100, "height": 900}); ctx.add_cookies([COOKIE]); return ctx, ctx.new_page()

        # ---- the Closed page: Clear, Undo, Clear all
        reland(); ctx, pg = tab(); pg.goto(BASE + "/closed")
        keys = pg.eval_on_selector_all("li.lrow[data-key]", "els => els.map(e => e.getAttribute('data-key'))")
        check("closed: the three closes are listed", len(keys) == 3, keys)
        k0 = keys[0]; ROW = f'li.lrow[data-key="{k0}"]'; SEL = ROW + " .ir-act button"
        calls = []; pg.route("**/landed/clear", holder(400, count=calls))
        pg.evaluate(REC, SEL); pg.click(SEL); pg.wait_for_timeout(120)
        early = pg.evaluate("sel => document.querySelector(sel).classList.contains('lcleared')", ROW)
        pg.click(SEL); pg.evaluate("sel => document.querySelector(sel).click()", SEL)          # a second and a third press while the request runs
        pg.wait_for_function(SETTLED % 700); pg.evaluate("window.__stop = true"); rec = pg.evaluate("window.__rec")
        check("clear (slow reply): the label goes Clear to Undo, nothing between", labels(rec) == ["Clear", "Undo"], labels(rec))
        check("clear (slow reply): the width never changes", len(widths(rec)) == 1, widths(rec))
        check("clear (slow reply): the row dims at once, before the reply", early is True, early)
        check("clear (slow reply): one request went, however often the button was pressed", len(calls) == 1, calls)
        pg.unroute("**/landed/clear")
        pg.route("**/landed/unclear", holder(400)); pg.evaluate(REC, SEL); pg.click(SEL)
        pg.wait_for_function(SETTLED % 700); pg.evaluate("window.__stop = true"); rec = pg.evaluate("window.__rec")
        check("undo (slow reply): the label goes Undo to Clear, nothing between, at one width", labels(rec) == ["Undo", "Clear"] and len(widths(rec)) == 1, (labels(rec), widths(rec)))
        pg.unroute("**/landed/unclear")
        # a failure: the row, the label and the width come back, and the short error shows
        reland(); pg.goto(BASE + "/closed"); w0 = pg.eval_on_selector(SEL, "b => b.getBoundingClientRect().width")
        pg.route("**/landed/clear", holder(400, fail=True)); pg.evaluate(REC, SEL); pg.click(SEL)
        pg.wait_for_function(SETTLED % 800); pg.evaluate("window.__stop = true"); rec = pg.evaluate("window.__rec")
        cleared = pg.evaluate("sel => document.querySelector(sel).classList.contains('lcleared')", ROW)
        err = pg.text_content(".lerr") if pg.query_selector(".lerr") else None
        check("clear (failure): Clear, then Undo, then Clear again, at the one width", labels(rec) == ["Clear", "Undo", "Clear"] and widths(rec) == [round(w0, 2)], (labels(rec), widths(rec), w0))
        check("clear (failure): the row is back and the short error shows", cleared is False and err == i18n.EN["js.closed.failed"], (cleared, err))
        pg.unroute("**/landed/clear")
        # Clear all: the rows swap at once and the button keeps its label while it shows
        pg.route("**/landed/clear", holder(400)); ALL = "form.lmark button"; lab = pg.text_content(ALL).strip()
        pg.evaluate(REC, ALL); pg.click(ALL); pg.wait_for_timeout(150)
        n = pg.evaluate("document.querySelectorAll('li.lrow.lcleared').length"); pg.wait_for_timeout(600); pg.evaluate("window.__stop = true"); rec = pg.evaluate("window.__rec")
        check("clear all (slow reply): every row is cleared at once; the button never shows another word or width", n == 3 and set(labels(rec)) <= {lab} and len(widths(rec)) == 1, (n, labels(rec), widths(rec)))
        pg.unroute("**/landed/clear"); ctx.close()

        # ---- the item page: Send
        ctx, pg = tab(); pg.goto(BASE + "/items/a1"); SEND = 'button[name="act"][value="answer"]'
        lab = pg.text_content(SEND).strip(); w0 = pg.eval_on_selector(SEND, "b => b.getBoundingClientRect().width")
        pg.click('label.acard:has(input[value="Ship"])')
        pg.route("**/items/a1/answer", holder(400, fail=True)); pg.evaluate(REC, SEND); pg.click(SEND)
        pg.wait_for_function(SETTLED % 800); pg.evaluate("window.__stop = true"); rec = pg.evaluate("window.__rec"); e = pg.query_selector(".aerr")
        check("send (failure): the label never changes and the width holds through the pending window and after", labels(rec) == [lab] and widths(rec) == [round(w0, 2)], (labels(rec), widths(rec), w0))
        check("send (failure): the error line shows and the form can send again", e is not None and e.is_visible() and not pg.is_disabled(SEND), None)
        pg.unroute("**/items/a1/answer")
        calls = []; pg.route("**/items/a1/answer", holder(500, count=calls)); pg.evaluate(REC, SEND); pg.click(SEND); pg.wait_for_timeout(300)
        rec = pg.evaluate("window.__rec")
        check("send (slow reply): the label and the width hold while it is pending", labels(rec) == [lab] and widths(rec) == [round(w0, 2)], (labels(rec), widths(rec)))
        pg.wait_for_url(BASE + "/items/a1?sent=decision")
        check("send (slow reply): one request went", len(calls) == 1, calls)
        ctx.close(); br.close()
finally:
    srv.should_exit = True; th.join(timeout=10)
print(f"ok: pending buttons check, {len(ran)} checks" if not fails else f"{len(fails)} check(s) failed"); sys.exit(1 if fails else 0)
