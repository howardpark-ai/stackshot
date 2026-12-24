"""Pending-button check (a browser check; it runs only in CI's browser workflow, never locally). Starts the server in-process on 127.0.0.1 with fixture data
(no live store, no network), signs a browser in, and for each button that goes pending while a request runs records the button's bounding-box width and its
label on every animation frame from the press until it settles, with a slow reply injected (the route keeps the request unanswered, without blocking the page, while the test reads the page and presses the button again, then releases it), and asserts:

  - the width never changes during the pending window (no ring, no pending word, no layout jump);
  - the label goes from the initial label straight to the final one (Clear to Undo, Undo to Clear), or stays as it is where the page navigates on success (Send): no word between;
  - a cleared row dims at once, before the reply;
  - a second press while the request runs sends nothing;
  - the check can fail: first it runs the same measurement on a button that does swap its word and grow, and on one that does not, and a press counter on a real and a script click;
  - a failed reply (500) puts the label, the row and the width back and shows the short error (the Closed page's .lerr line, the answer form's .aerr line);
  - a tap on Send that sends nothing (greyed, a repeat within 8 s, a row with no token) shows a short message and leaves a send line naming the reason, at 390 px, light and dark;
  - a send under way says Sending on the form's line, and a list refresh between a pick and Send keeps the pick;
  - what is typed in the panel while its send is under way stays in the row too, when the row cannot be read again after the send;
  - a send that gets no reply says it may or may not have been recorded and releases the row at once; a second tap sends again, and an answer the server had already recorded is not recorded twice;
  - the Still sending line goes when the send ends;
  - a save that comes back after the page gave up (the page's clock is run past 29 and 30 s) shows as saved on the panel, on a row and on the full-screen brief page;
    a late save behind a newer send of the item that failed, from the row or from the panel, changes nothing and leaves that failure's words.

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
for i in (1, 2, 3, 4, 5, 6, 7, 8): item(i, needs=["decision"], ask=ASK, options=OPTS)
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
from stackshot.web import board_home
from stackshot.web.routes import board_pages as _rt_board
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

from stackshot.web import i18n
from stackshot.service import landed as _ldsvc
REC = """(arg) => { const sel = typeof arg === 'string' ? arg : arg.sel, pin = typeof arg !== 'string' && !!arg.pin;
  if (window.__run) window.__run.stop = true;
  const run = window.__run = {stop: false, rec: [], frames: 0, hidden: 0, html: '', n: document.querySelectorAll(sel).length}; window.__rec = run.rec;
  const el = pin ? document.querySelector(sel) : null; const t0 = performance.now();
  const f = () => { if (run.stop) return; run.frames++;
    const b = pin ? el : document.querySelector(sel);
    if (b) run.html = b.outerHTML.slice(0, 140);
    if (b && b.isConnected && b.offsetParent !== null) { const r = b.getBoundingClientRect(); run.rec.push([Math.round(performance.now() - t0), r.width, b.textContent.trim()]) } else run.hidden++;
    requestAnimationFrame(f) };
  requestAnimationFrame(f) }"""
# one recorder is one run: it keeps its own stop flag and its own list, so a recorder started before an older one drew its last frame cannot feed it (the old loop ends on its own flag), and what it watched is kept for a failure to name
PRESSES = """(sel) => { window.__presses = 0; document.addEventListener('click', (e) => { if (e.target.closest && e.target.closest(sel)) window.__presses++ }, true) }"""
def labels(rec):
    out = []
    for _t, _w, lab in rec:
        if not out or out[-1] != lab: out.append(lab)
    return out
def widths(rec): return sorted({round(w, 2) for _t, w, _l in rec})
STOP = "() => { window.__run.stop = true; return window.__run.rec }"
META = {}
def stop(pg):
    rec = pg.evaluate(STOP)
    META.update(pg.evaluate("() => { const r = window.__run; return {matches: r.n, frames: r.frames, hidden_frames: r.hidden, element: r.html} }")); return rec
def who(): return dict(META)       # what the last recorder watched: how many elements matched, the frames it saw hidden, the element's start
def frames(pg, n=3):
    """n animation frames have drawn: a wait on the page's own clock, not a time"""
    pg.evaluate("n => new Promise(done => { let i = 0; const f = () => (++i >= n ? done() : requestAnimationFrame(f)); requestAnimationFrame(f) })", n)

class Hold:
    """a route that keeps each matching request without answering it, and never blocks the page: the test reads the page while the reply is outstanding, then calls release()"""
    def __init__(self, pg, pattern):
        self.pg, self.pattern, self.calls, self.held = pg, pattern, [], []
        pg.route(pattern, lambda route: (self.calls.append(route.request.url), self.held.append(route)))
    def arrived(self, n=1):
        for _ in range(300):
            if len(self.held) >= n: return True
            self.pg.wait_for_timeout(50)
        return False
    def release(self, settled=None, arg=None, fail=False):
        """answer the held requests, wait until the page has handled the reply (the JS condition `settled` holds), then let a few more frames be recorded"""
        for r in self.held:
            if fail: r.fulfill(status=500, content_type="text/plain", body="the board is busy")
            else: r.continue_()
        self.held.clear()
        if settled is not None: self.pg.wait_for_function(settled, arg=arg, timeout=15000); frames(self.pg, 4)
    def done(self): self.pg.unroute(self.pattern)

def press_again(pg, sel):
    """a second and a third press while the request is out: one a real click that must land on the button, one a script click"""
    try: pg.click(sel, force=True, timeout=1500)
    except Exception: pass                              # a button the page has already turned off takes no click; the press count below says which landed
    pg.evaluate("sel => { const b = document.querySelector(sel); if (b) b.click() }", sel); frames(pg, 4)

def lines(n):
    """the send lines the pages reported for item a<n>"""
    got = []
    for f in (T / "state/requests").glob("requests-*.jsonl"):
        for x in f.read_text(encoding="utf-8").splitlines():
            d = json.loads(x)
            if d.get("kind") == "send" and d.get("source") == "page" and d.get("item") == f"a{n}": got.append(d)
    return got

def empty_log():
    """the send lines so far, gone: cut in place, since the server holds the day's file open and a removed one would take every later line with it"""
    for f in (T / "state/requests").glob("requests-*.jsonl"): os.truncate(f, 0)

def logged(pg, n, reason):
    for _ in range(60):
        if any(d.get("error") == reason for d in lines(n)): return True
        pg.wait_for_timeout(50)
    return False

def tap(pg, sel):
    """a finger on the middle of the element, whether or not it takes presses"""
    el = pg.locator(sel).first; el.evaluate("e => e.scrollIntoView({block: 'center'})"); b = el.bounding_box()      # mid-screen, clear of the page's floating buttons
    pg.touchscreen.tap(b["x"] + b["width"] / 2, b["y"] + b["height"] / 2)

def told(pg, form, words):
    """the form's message line shows `words`, inside the 390 px screen"""
    try:
        pg.wait_for_function("([f, w]) => [...document.querySelectorAll(f + ' .aerr, ' + f + ' ~ .isent')].some(e => { const r = e.getBoundingClientRect(); return e.textContent === w && r.width > 0 && r.height > 0 && r.left >= 0 && r.right <= innerWidth })", arg=[form, words], timeout=3000)
        return True
    except Exception: return False  # noqa: BLE001  (the check says what was missing)

def shot(pg, name):
    if os.environ.get("RUNNER_TEMP"): pg.screenshot(path=f"{os.environ['RUNNER_TEMP']}/browser-shots/pending-buttons/{name}.png")

def redraw(pg):
    """the server draws its home again after another item changed, and the page asks for it"""
    time.sleep(1.1); item(5, needs=["decision"], ask=ASK.replace("to ship", "to hold"), options=OPTS)
    with _rt_board._BOARD_HOME_LOCK: board_home._BOARD_HOME["html"] = None; board_home._BOARD_HOME["at"] = 0; board_home._BOARD_HOME["failed"] = 0
    _rt_board._board_home(); pg.wait_for_timeout(2200); pg.evaluate("window.dispatchEvent(new Event('online'))"); pg.wait_for_timeout(1500)

def dead_taps(br, scheme):
    ctx = br.new_context(viewport={"width": 390, "height": 844}, has_touch=True, color_scheme=scheme); ctx.add_cookies([COOKIE]); ctx.set_default_timeout(10000)
    pg = ctx.new_page(); errs, posts = [], []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.on("request", lambda q: posts.append(q.url) if q.method == "POST" and q.url.endswith("/answer") else None)
    F = "li#task-a-3 form.hanswer"; SEND = F + " button.sendbtn"; G = "li#task-a-4 form.hanswer"
    empty_log()
    pg.goto(BASE + "/"); pg.wait_for_selector(F + ":not([hidden])")
    tap(pg, SEND)
    check(f"{scheme}: a tap on the greyed Send says to pick or write first", told(pg, F, "Choose an option or write a note first."))
    check(f"{scheme}: … and is logged", logged(pg, 3, "empty"), lines(3))
    shot(pg, f"greyed-{scheme}")
    pg.click(F + " textarea"); pg.keyboard.press("Control+Enter")
    pg.wait_for_timeout(500)
    check(f"{scheme}: Ctrl+Enter on the greyed Send is logged too", len([d for d in lines(3) if d.get("error") == "empty"]) == 2, lines(3))
    pg.click(F + " .acard:has-text('Wait')"); pg.fill(F + " textarea", "kept words")
    check(f"{scheme}: a pick puts the line away", pg.locator(F + " .aerr").first.is_hidden())
    pg.evaluate("document.activeElement.blur()"); redraw(pg)
    got = pg.evaluate("f => { const q = document.querySelector(f); const c = q.querySelector('input[name=choice]:checked'); return [c && c.value, q.querySelector('textarea').value, q.querySelector('button[name=act]').disabled] }", F)
    check(f"{scheme}: a list refresh keeps the pick, the note and a live Send", got == ["Wait", "kept words", False], got)
    pg.evaluate("f => { document.querySelector(f)._up = true; ssCards.sync(document.querySelector(f)) }", F); tap(pg, SEND)
    check(f"{scheme}: a tap while a file uploads says so", told(pg, F, "Your file is still uploading."))
    check(f"{scheme}: … and is logged", logged(pg, 3, "uploading"), lines(3))
    pg.evaluate("""f => { const q = document.querySelector(f); q._up = false; ssCards.sync(q); q._sent = Date.now()
        const t0 = performance.now(), seen = window.__seen = []; let last = ''
        const say = w => { const x = JSON.stringify(w); if (x !== last && seen.length < 40) { last = x; seen.push([Math.round(performance.now() - t0), w]) } }
        document.addEventListener('stackshot:swapped', () => say('swapped'))
        document.addEventListener('submit', e => say(['submit', e.target === q, Date.now() - (e.target._sent || 0)]), true)
        new MutationObserver(() => { const n = document.querySelector(f), a = n && n.querySelector('.aerr'); say([n === q, a && a.textContent, a && a.hidden]) }).observe(document.body, {subtree: true, childList: true, attributes: true, characterData: true}) }""", F); tap(pg, SEND)
    said = told(pg, F, "You just pressed Send. Wait a moment.")
    pg.evaluate("() => new Promise(done => setTimeout(done, 0))")      # queued after any zero-delay timer the press queued: the line is read as those leave it, not in the moment before
    said = said and told(pg, F, "You just pressed Send. Wait a moment.")
    check(f"{scheme}: a repeat within 8 s says so", said, None if said else pg.evaluate("""f => { const a = document.querySelector(f + ' .aerr'), r = a && a.getBoundingClientRect()
        return {seen: window.__seen, line: a && a.outerHTML, box: r && [r.left, r.right, r.width, r.height], width: innerWidth} }""", F))
    check(f"{scheme}: … and leaves Send ready, nothing shown as under way", pg.locator(SEND).is_enabled() and pg.locator(F + "[aria-busy]").count() == 0, pg.locator(F).evaluate("f => f.outerHTML.slice(0, 300)"))
    check(f"{scheme}: … and is logged once, as a repeat", logged(pg, 3, "repeat") and not any(d.get("error") == "not-sent" for d in lines(3)), lines(3))
    check(f"{scheme}: none of these sent anything", posts == [], posts)
    pg.click(G + " .acard:has-text('Wait')")
    H = Hold(pg, "**/items/a4/answer"); pg.click(G + " button.sendbtn"); H.arrived()
    check(f"{scheme}: the card says Sending while the send is under way", told(pg, G, "Sending…"))
    shot(pg, f"sending-{scheme}")
    tap(pg, G + " button.sendbtn")
    check(f"{scheme}: a tap while the send is under way says so", told(pg, G, "Still sending. Wait a moment."))
    check(f"{scheme}: … and is logged, one request only", logged(pg, 4, "busy") and len(H.calls) == 1, (lines(4), H.calls))
    H.release(None, fail=True); H.done()
    pg.goto(BASE + "/items/a3"); tap(pg, "form.ianswer button.sendbtn")
    said = told(pg, "form.ianswer", "Choose an option or write a note first.")
    check(f"{scheme}: the item page says it too", said, None if said else pg.evaluate("""() => { const f = document.querySelector('form.ianswer'), b = f.querySelector('button.sendbtn'), r = b.getBoundingClientRect(), t = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2);
        return {disabled: b.disabled, under: t && t.outerHTML.slice(0, 120), line: f.querySelector('.aerr').textContent, note: f.querySelector('textarea').value, picked: !!f.querySelector('input[name=choice]:checked'), box: [r.x, r.y, r.width, r.height]} }"""))
    pg.route("**/answer-tokens*", lambda r: r.fulfill(status=500, body="down")); pg.goto(BASE + "/")
    check(f"{scheme}: a row whose token cannot be read says why it has no Send", told(pg, F, "Can't send from here now. Reload the page."))
    check(f"{scheme}: … and is logged", logged(pg, 3, "no-token"), lines(3))
    shot(pg, f"no-token-{scheme}")
    check(f"{scheme}: no script error", errs == [], errs)
    ctx.close()

def unread_row(br):
    """the question changes while the panel's send is under way, so the pick is kept as a comment and the item still asks; the lists' page then cannot be read, so the row is kept, not drawn again"""
    item(2, needs=["decision"], ask=ASK, options=OPTS)
    ctx = br.new_context(viewport={"width": 1280, "height": 800}); ctx.add_cookies([COOKIE]); ctx.set_default_timeout(10000)
    pg = ctx.new_page(); F = "li#task-a-2 form.hanswer"; P = "#brief form.ianswer"; LATER = "typed while it was sending"
    pg.goto(BASE + "/"); pg.wait_for_selector(F + ":not([hidden])")
    pg.click("li#task-a-2 a.ir-link"); pg.click(P + " .acard:has-text('Wait')"); pg.fill(P + " textarea", "first words")
    H = Hold(pg, "**/items/a2/answer"); pg.click(P + " button.sendbtn"); H.arrived()
    pg.fill(P + " textarea", LATER)
    item(2, needs=["decision"], ask=ASK.replace("to ship", "to hold"), options=OPTS)
    reread = []
    pg.route(lambda u: u.split("?")[0] == BASE + "/", lambda r: (reread.append(r.request.url), r.abort()))
    H.release(None); pg.wait_for_selector("li#task-a-2 .bsentline"); frames(pg, 4)
    kinds = [a.get("kind") for a in rd(2)["metadata"].get("answers") or []]
    check("unread row: the first pick is kept as a comment, the item still asks, and the lists' page was asked for", kinds == ["comment"] and "decision" in rd(2)["metadata"].get("needs", []) and bool(reread), (kinds, reread))
    got = pg.input_value(F + " textarea")
    check("unread row: the row keeps what was typed while the send was under way", got == LATER, got)
    ctx.close()

def until(pg, js, arg=None):
    try: pg.wait_for_function(js, arg=arg, timeout=5000); return True
    except Exception: return False  # noqa: BLE001  (the check says what was missing)

def lost_reply(br):
    """the reply to a row's send never comes: offline before the server, after the server recorded it, and a proxy's 502"""
    ctx = br.new_context(viewport={"width": 390, "height": 844}, has_touch=True); ctx.add_cookies([COOKIE]); ctx.set_default_timeout(10000)
    pg = ctx.new_page(); errs, calls = [], []; pg.on("pageerror", lambda e: errs.append(str(e)))
    empty_log()
    unsure = i18n.EN["js.brief.unsure"]
    SENT = "n => !!document.querySelector('li#task-a-' + n + ' .bsentline')"
    def answers(n): return rd(n)["metadata"].get("answers") or []
    def fill(n):
        F = f"li#task-a-{n} form.hanswer"; pg.wait_for_selector(F + ":not([hidden])")
        pg.click(F + " .acard:has-text('Wait')"); pg.fill(F + " textarea", "once only"); pg.evaluate("document.activeElement.blur()")
        return F, F + " button.sendbtn"
    pg.goto(BASE + "/"); F, SEND = fill(6)
    pg.route("**/items/a6/answer", lambda r: (calls.append(1), r.abort()))
    tap(pg, SEND)
    check("offline: the row says the send may or may not have been recorded", told(pg, F, unsure), pg.locator(F + " .aerr").first.text_content())
    check("offline: … and is logged", logged(pg, 6, "network"), lines(6))
    shot(pg, "offline")
    pg.unroute("**/items/a6/answer"); tap(pg, SEND)
    check("offline, then tap again: the second tap sends, once", until(pg, SENT, 6) and len(answers(6)) == 1 and len(calls) == 1, (answers(6), calls))
    F, SEND = fill(7)
    pg.route("**/items/a7/answer", lambda r: (r.fetch(), r.abort()))
    tap(pg, SEND)
    check("reply lost after the server recorded it: the row does not claim nothing was sent", told(pg, F, unsure), pg.locator(F + " .aerr").first.text_content())
    check("reply lost: the server holds the one answer", len(answers(7)) == 1, answers(7))
    pg.unroute("**/items/a7/answer"); tap(pg, SEND)
    ok = until(pg, SENT, 7)
    check("reply lost, then tap again: the row reads Sent and the answer is recorded once", ok and len(answers(7)) == 1, (ok, answers(7)))
    F, SEND = fill(8)
    pg.route("**/items/a8/answer", lambda r: r.fulfill(status=502, content_type="text/plain", body="bad gateway"))
    tap(pg, SEND)
    check("a 502 does not claim nothing was sent", told(pg, F, unsure), pg.locator(F + " .aerr").first.text_content())
    check("lost reply: no script error", errs == [], errs)
    ctx.close()

def busy_line(br):
    """a row's send is under way, so the panel's Send for that item is shut and a tap on it writes Still sending; the send then fails, and the line must not outlive it"""
    ctx = br.new_context(viewport={"width": 390, "height": 844}, has_touch=True); ctx.add_cookies([COOKIE]); ctx.set_default_timeout(10000)
    pg = ctx.new_page(); F = "li#task-a-8 form.hanswer"; P = "#brief form.ianswer"
    pg.goto(BASE + "/"); pg.wait_for_selector(F + ":not([hidden])")
    pg.click(F + " .acard:has-text('Wait')")
    H = Hold(pg, "**/items/a8/answer"); pg.click(F + " button.sendbtn"); H.arrived()
    pg.evaluate("() => document.querySelector('li#task-a-8 a.ir-link').click()"); pg.wait_for_selector(P + "[data-lock]")      # the card under way takes no press, so the panel is opened by script
    tap(pg, P + " button.sendbtn")
    check("panel: a tap while the row's send is under way says so", told(pg, P, "Still sending. Wait a moment."))
    H.release(None, fail=True); H.done()
    gone = until(pg, "f => { const b = document.querySelector(f + ' button.sendbtn'), e = document.querySelector(f + ' .aerr'); return !!b && !b.disabled && (!e || e.hidden || e.textContent !== 'Still sending. Wait a moment.') }", P)
    check("panel: the Still sending line goes when the send ends", gone, pg.evaluate("f => document.querySelector(f + ' .aerr')?.textContent", P))
    ctx.close()

class Late:
    """the first answer of an item is kept until release(), which saves it on the server and hands the page the reply; any later one is refused at once"""
    def __init__(self, pg, n):
        self.pg, self.n, self.held, self.later = pg, n, [], []
        self.pattern = f"**/items/a{n}/answer"
        pg.route(self.pattern, lambda r: self.held.append(r) if not self.held else (self.later.append(1), r.fulfill(status=400, content_type="text/plain", body="the board is busy")))
    def give_up(self):
        for _ in range(100):
            if self.held: break
            self.pg.wait_for_timeout(50)
        self.pg.clock.fast_forward(31000)
    def release(self):
        r = self.held[0]
        try: r.fulfill(response=r.fetch())
        except Exception: pass  # noqa: BLE001  (a page that cancelled the request takes no reply; the checks after it say so)
        self.pg.wait_for_timeout(1500)      # nothing to wait on where the late reply is rightly ignored: long enough for a reply to be read and the item drawn again

def late_save(br):
    """the reply to a send comes after the page stopped waiting"""
    ids = range(11, 16)
    for i in range(1, 9): (T / f"store/a/{i}.json").unlink()
    for i in ids: item(i, needs=["decision"], ask=ASK, options=OPTS)
    with _rt_board._BOARD_HOME_LOCK: board_home._BOARD_HOME["html"] = None; board_home._BOARD_HOME["at"] = 0; board_home._BOARD_HOME["failed"] = 0
    time.sleep(1.1); _rt_board._board_home()
    unsure, busy = i18n.EN["js.brief.unsure"], i18n.EN["js.answer.nothing_sent"].format(why="the board is busy")
    PANEL, FULL = "#brief form.ianswer", "#brief-page form.ianswer"
    def row(n): return f"li#task-a-{n} form.hanswer"
    def saved(n): return len(rd(n)["metadata"].get("answers") or [])
    def says(pg, form, words):      # the panel's and the full page's line carries a Dismiss button after the words, so the line is read from its start
        return until(pg, "([f, w]) => [...document.querySelectorAll(f + ' .aerr')].some(e => e.offsetParent !== null && e.textContent.startsWith(w))", [form, words])
    def open_at(path):
        ctx = br.new_context(viewport={"width": 1280, "height": 900}); ctx.add_cookies([COOKIE]); ctx.set_default_timeout(10000)
        pg = ctx.new_page(); errs = []; pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.clock.install(); pg.goto(BASE + path)
        return ctx, pg, errs
    def pick(pg, form):
        pg.wait_for_selector(form + ":not([hidden])"); pg.click(form + " .acard:has-text('Wait')")
    def panel(pg, n):
        pg.click(f"li#task-a-{n} a.ir-link"); pg.wait_for_selector(PANEL + " .acard")

    ctx, pg, errs = open_at("/"); panel(pg, 11); pick(pg, PANEL); H = Late(pg, 11); pg.click(PANEL + " button.sendbtn"); H.give_up()
    check("late save, panel: the give-up says it may or may not have been recorded", says(pg, PANEL, unsure))
    H.release()
    check("late save, panel: the reply shows the item as saved, on the panel and its row", until(pg, "() => !!document.querySelector('#brief .bsent[data-ok=\"1\"]') && !!document.querySelector('li#task-a-11 .bsentline')") and saved(11) == 1, saved(11))
    check("late save, panel: no script error", errs == [], errs); ctx.close()

    ctx, pg, errs = open_at("/"); pick(pg, row(12)); H = Late(pg, 12); pg.click(row(12) + " button.sendbtn"); H.give_up()
    check("late save, row: the give-up says it may or may not have been recorded", says(pg, row(12), unsure))
    H.release()
    check("late save, row: the reply shows the row as sent", until(pg, "() => !!document.querySelector('li#task-a-12 .bsentline')") and saved(12) == 1, saved(12))
    check("late save, row: no script error", errs == [], errs); ctx.close()

    ctx, pg, errs = open_at("/items/a13/brief"); pick(pg, FULL); H = Late(pg, 13); pg.click(FULL + " button.sendbtn"); H.give_up()
    check("late save, full-screen brief page: the give-up says it may or may not have been recorded", says(pg, FULL, unsure))
    H.release()
    check("late save, full-screen brief page: the reply shows the item as saved", until(pg, "() => !!document.querySelector('#brief-page .bsent[data-ok=\"1\"]')") and saved(13) == 1, saved(13))
    check("late save, full-screen brief page: no script error", errs == [], errs); ctx.close()

    ctx, pg, errs = open_at("/"); panel(pg, 14); pick(pg, PANEL); H = Late(pg, 14); pg.click(PANEL + " button.sendbtn"); H.give_up()
    pg.keyboard.press("Escape"); pg.wait_for_selector("#brief", state="hidden"); pg.click(row(14) + " button.sendbtn")
    check("late save behind a newer row send that failed: the row says why", says(pg, row(14), busy), pg.locator(row(14) + " .aerr").first.text_content())
    H.release()
    got = (saved(14), pg.locator("li#task-a-14 .bsentline").count(), pg.locator(row(14) + " .aerr").first.text_content())
    check("late save behind a newer row send that failed: the late panel reply changes nothing", got == (1, 0, busy) and len(H.later) == 1, got)
    check("late save behind a newer row send that failed: no script error", errs == [], errs); ctx.close()

    ctx, pg, errs = open_at("/"); pick(pg, row(15)); H = Late(pg, 15); pg.click(row(15) + " button.sendbtn"); H.give_up()
    panel(pg, 15); pg.click(PANEL + " button.sendbtn")
    check("late save behind a newer panel send that failed: the panel says why", says(pg, PANEL, busy), pg.locator(PANEL + " .aerr").first.text_content())
    H.release()
    got = (saved(15), pg.locator("li#task-a-15 .bsentline").count(), pg.locator(row(15) + " .aerr").first.text_content())
    check("late save behind a newer panel send that failed: the late row reply puts no Sent on the row", got[:2] == (1, 0) and got[2] != i18n.EN["js.brief.sent"] and len(H.later) == 1, got)
    check("late save behind a newer panel send that failed: no script error", errs == [], errs); ctx.close()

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

        # ---- the check's own power: the same measurement run on a button that does widen and rename itself must see it
        ctx, pg = tab(); pg.set_content("<button id=m style='padding:0 10px'>Clear</button>"); pg.evaluate(REC, "#m"); frames(pg, 3)
        pg.evaluate("() => { const b = document.getElementById('m'); b.textContent = 'Clearing…'; b.style.paddingRight = '40px' }"); frames(pg, 4)
        rec = stop(pg)
        check("self-test: a button that swaps its word and grows is seen by the measurement (two labels, more than one width)", labels(rec) == ["Clear", "Clearing…"] and len(widths(rec)) > 1, (labels(rec), widths(rec)))
        pg.set_content("<button id=m style='padding:0 10px'>Clear</button>"); pg.evaluate(REC, "#m"); frames(pg, 12); rec = stop(pg)
        check("self-test: a button left alone reads as one label at one width", labels(rec) == ["Clear"] and len(widths(rec)) == 1, (labels(rec), widths(rec)))
        # a recorder started right after another was stopped (no frame between) must not inherit the old one's element: the Clear-all step once read the row button of the step before it
        pg.set_content("<button id=a>A</button><button id=b>B</button>")
        pg.evaluate(f"() => {{ const rec = {REC}, stp = {STOP}; rec('#a'); stp(); rec('#b') }}"); frames(pg, 4); rec = stop(pg)
        check("self-test: a recorder started right after another one was stopped records its own element only", labels(rec) == ["B"], (labels(rec), len(rec)))
        pg.set_content("<button id=a>A</button><button id=b hidden>B</button>"); pg.evaluate(REC, {"sel": "#b", "pin": True}); frames(pg, 3); rec = stop(pg)
        check("self-test: the recorder keeps what it watched: a hidden button records no frame, and the element and its hidden frames are named", rec == [] and who()["hidden_frames"] > 0 and "hidden" in who()["element"] and who()["matches"] == 1, (rec, who()))
        pg.set_content("<button id=m>Clear</button>"); pg.evaluate(PRESSES, "#m"); pg.click("#m"); pg.evaluate("document.getElementById('m').click()")
        check("self-test: the press counter sees a real click and a script click", pg.evaluate("window.__presses") == 2, pg.evaluate("window.__presses"))
        ctx.close()

        # ---- the Closed page: Clear, Undo, Clear all (the reply is held until the test has read the page)
        # a state is waited for as the page shows it (a row cleared, its Undo drawn, its pending mark on), never by a time; the reply is done when no pending mark is left
        NO_PENDING = "() => !document.querySelector('[data-pending]')"
        ROW_PENDING = "([sel, cleared]) => { const r = document.querySelector(sel); return !!r && r.classList.contains('lcleared') === cleared && !!r.querySelector(cleared ? 'form.lundo button' : 'form.lclear button') && r.hasAttribute('data-pending') }"
        ROW_DONE = "([sel, cleared]) => { const r = document.querySelector(sel); return !!r && r.classList.contains('lcleared') === cleared && !!r.querySelector(cleared ? 'form.lundo button' : 'form.lclear button') && !document.querySelector('[data-pending]') }"
        reland(); ctx, pg = tab(); pg.goto(BASE + "/closed")
        keys = pg.eval_on_selector_all("li.lrow[data-key]", "els => els.map(e => e.getAttribute('data-key'))")
        check("closed: the three closes are listed", len(keys) == 3, keys)
        k0 = keys[0]; ROW = f'li.lrow[data-key="{k0}"]'; SEL = ROW + " .ir-act button"
        H = Hold(pg, "**/landed/clear"); pg.evaluate(PRESSES, SEL); pg.evaluate(REC, SEL); frames(pg, 2); pg.click(SEL)
        sent = H.arrived(); pg.wait_for_function(ROW_PENDING, arg=[ROW, True], timeout=10000); frames(pg, 3)
        early = pg.evaluate("sel => document.querySelector(sel).classList.contains('lcleared')", ROW)
        mid = pg.evaluate("window.__rec"); press_again(pg, SEL)
        pressed = pg.evaluate("window.__presses")
        check("clear (slow reply): the request is out and unanswered while the page is read", sent and len(H.held) == 1, (sent, len(H.held)))
        check("clear (slow reply): the row dims at once, before the reply", early is True, early)
        check("clear (slow reply): the label is already Undo, at the one width, while the reply is outstanding", labels(mid) == ["Clear", "Undo"] and len(widths(mid)) == 1, (labels(mid), widths(mid)))
        H.release(ROW_DONE, [ROW, True]); rec = stop(pg)
        check("clear (slow reply): the label goes Clear to Undo, nothing between", labels(rec) == ["Clear", "Undo"], (labels(rec), who()))
        check("clear (slow reply): the width never changes", len(widths(rec)) == 1, (widths(rec), who()))
        check("clear (slow reply): the button was pressed three times while the request was out, and one request went", pressed == 3 and len(H.calls) == 1, (pressed, H.calls))
        H.done()
        H = Hold(pg, "**/landed/unclear"); pg.evaluate(REC, SEL); frames(pg, 2); pg.click(SEL)
        sent = H.arrived(); pg.wait_for_function(ROW_PENDING, arg=[ROW, False], timeout=10000); frames(pg, 3); mid = pg.evaluate("window.__rec")
        check("undo (slow reply): the request is out", sent, (sent, len(H.held)))
        check("undo (slow reply): the label is already Clear while the reply is outstanding", labels(mid) == ["Undo", "Clear"], labels(mid))
        H.release(ROW_DONE, [ROW, False]); rec = stop(pg)
        check("undo (slow reply): the label goes Undo to Clear, nothing between, at one width", labels(rec) == ["Undo", "Clear"] and len(widths(rec)) == 1, (labels(rec), widths(rec), who()))
        H.done()
        # a failure: the row, the label and the width come back, and the short error shows
        reland(); pg.goto(BASE + "/closed")
        k0 = pg.eval_on_selector_all("li.lrow[data-key]", "els => els.map(e => e.getAttribute('data-key'))")[0]      # a close's key carries the time it was recorded, so a land again makes new keys
        ROW = f'li.lrow[data-key="{k0}"]'; SEL = ROW + " .ir-act button"; w0 = pg.eval_on_selector(SEL, "b => b.getBoundingClientRect().width")
        H = Hold(pg, "**/landed/clear"); pg.evaluate(REC, SEL); frames(pg, 2); pg.click(SEL)
        sent = H.arrived(); pg.wait_for_function(ROW_PENDING, arg=[ROW, True], timeout=10000); frames(pg, 3)
        check("clear (failure): the request is out", sent, (sent, len(H.held)))
        H.release("([sel]) => !document.querySelector('[data-pending]') && !!document.querySelector('.lerr') && !document.querySelector(sel).classList.contains('lcleared')", [ROW], fail=True); rec = stop(pg)
        cleared = pg.evaluate("sel => document.querySelector(sel).classList.contains('lcleared')", ROW)
        err = pg.text_content(".lerr") if pg.query_selector(".lerr") else None
        check("clear (failure): Clear, then Undo, then Clear again, at the one width", labels(rec) == ["Clear", "Undo", "Clear"] and widths(rec) == [round(w0, 2)], (labels(rec), widths(rec), w0, who()))
        check("clear (failure): the row is back and the short error shows", cleared is False and err == i18n.EN["js.closed.failed"], (cleared, err))
        H.done()
        # Clear all: the rows swap at once and the button keeps its label while it shows. The recorder is pinned to the one Clear all button (the page has one), so it can read no other element.
        ALL = "form.lmark button"; lab = pg.text_content(ALL).strip(); H = Hold(pg, "**/landed/clear")
        pg.evaluate(REC, {"sel": ALL, "pin": True}); frames(pg, 2); pg.click(ALL)
        sent = H.arrived()
        pg.wait_for_function("() => { const rows = [...document.querySelectorAll('li.lrow')]; return rows.length === 3 && rows.every(r => r.classList.contains('lcleared') && !!r.querySelector('form.lundo button') && r.hasAttribute('data-pending')) }", timeout=10000)
        frames(pg, 3)
        n = pg.evaluate("document.querySelectorAll('li.lrow.lcleared').length"); mid = pg.evaluate("window.__rec")
        check("clear all (slow reply): every row is cleared at once, while the reply is outstanding", sent and n == 3 and len(H.held) == 1, (sent, n, len(H.held)))
        H.release("() => !document.querySelector('[data-pending]') && [...document.querySelectorAll('li.lrow')].every(r => !!r.querySelector('form.lundo button'))"); rec = stop(pg)
        check("clear all (slow reply): one Clear all button was watched, and the recorder saw it", who()["matches"] == 1 and len(rec) > 0, (who(), len(rec)))
        check("clear all (slow reply): the button never shows another word or width", labels(rec) == [lab] and len(widths(rec)) == 1, (labels(rec), widths(rec), who()))
        H.done(); ctx.close()

        # ---- the item page: Send
        ctx, pg = tab(); pg.goto(BASE + "/items/a1"); SEND = 'button[name="act"][value="answer"]'
        BUSY = "sel => { const b = document.querySelector(sel); return b.disabled && b.getAttribute('aria-busy') === 'true' }"
        lab = pg.text_content(SEND).strip(); w0 = pg.eval_on_selector(SEND, "b => b.getBoundingClientRect().width")
        pg.click('label.acard:has(input[value="Ship"])')
        H = Hold(pg, "**/items/a1/answer"); pg.evaluate(REC, {"sel": SEND, "pin": True}); frames(pg, 2); pg.click(SEND)
        sent = H.arrived(); pg.wait_for_function(BUSY, arg=SEND, timeout=10000); frames(pg, 3)
        check("send (failure): the request is out", sent, (sent, len(H.held)))
        H.release("sel => { const e = document.querySelector('.aerr'); return !!e && e.offsetParent !== null && !document.querySelector(sel).disabled }", SEND, fail=True); rec = stop(pg); e = pg.query_selector(".aerr")
        check("send (failure): the label never changes and the width holds through the pending window and after", labels(rec) == [lab] and widths(rec) == [round(w0, 2)], (labels(rec), widths(rec), w0, who()))
        check("send (failure): the error line shows and the form can send again", e is not None and e.is_visible() and not pg.is_disabled(SEND), None)
        H.done()
        H = Hold(pg, "**/items/a1/answer"); pg.evaluate(PRESSES, SEND); pg.evaluate(REC, {"sel": SEND, "pin": True}); frames(pg, 2); pg.click(SEND)
        sent = H.arrived(); pg.wait_for_function(BUSY, arg=SEND, timeout=10000); frames(pg, 4)
        mid = pg.evaluate("window.__rec"); press_again(pg, SEND); pressed = pg.evaluate("window.__presses")
        check("send (slow reply): the request is out", sent, (sent, len(H.held)))
        check("send (slow reply): the label and the width hold while it is pending", labels(mid) == [lab] and widths(mid) == [round(w0, 2)], (labels(mid), widths(mid)))
        off = pg.evaluate("sel => { const b = document.querySelector(sel); return [b.disabled, b.getAttribute('aria-busy')] }", SEND)
        check("send (slow reply): the button is off and busy while the request is out (a press on it reaches nothing), and one request went", off == [True, "true"] and pressed == 1 and len(H.calls) == 1, (off, pressed, H.calls))
        H.release(None); pg.wait_for_url(BASE + "/items/a1?sent=decision")
        ctx.close()

        for scheme in ("light", "dark"): dead_taps(br, scheme)
        unread_row(br)
        lost_reply(br)
        busy_line(br)
        late_save(br)      # last: it replaces the fixture's open items
        br.close()
finally:
    srv.should_exit = True; th.join(timeout=10)
print(f"ok: pending buttons check, {len(ran)} checks" if not fails else f"{len(fails)} check(s) failed"); sys.exit(1 if fails else 0)
