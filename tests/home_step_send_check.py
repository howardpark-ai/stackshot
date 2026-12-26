"""Home step-buttons check (CONTRIBUTING.md; not in the suite loop, it needs a browser: CI runs it in the home-look job of browser.yml). Starts the server in-process on 127.0.0.1 with a temporary
config and fixture data (no live store, no network), signs a browser in with the board's cookie, and loads the home page in Chromium:

  - a "your step" row's Done is enabled once the page script has shown the form, with the box empty (Done finishes the step with or without a note), and stays enabled after a note
    is typed and after it is cleared again; its note arrow is disabled while the box is empty, enabled once a note is typed, and disabled again when it is cleared;
  - the step row's note box starts one line high and grows with the text up to six lines, then scrolls; it is one line again once cleared or sent, and nothing around it moves (also with
    field-sizing switched off, where the page script fits it);
  - a decision row's Send (the form with option cards) is disabled until a card is picked or a note is typed, and goes back to disabled when the note is cleared.

    tests/run-suite home_step_send_check     → exit 0 / 1
    (the browser, once per machine: uvx playwright@1.63.0 install chromium)"""
import json, logging, os, pathlib, re, socket, sys, tempfile, threading, time
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="stepsend-"); T = pathlib.Path(tmp)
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
item(1, needs=["decision"], ask=ASK, options=OPTS)
item(2, state="your-step", step="Call the office and say done")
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
STATE = """() => { const q = (s) => document.querySelector(s), v = (f) => !!f && !f.hidden && f.getClientRects().length > 0;
  const st = q('li#task-a-2 form.hstep'), dc = q('li#task-a-1 form[data-cards]');
  return {step: st && {shown: v(st), dis: st.querySelector('button[value=done]').disabled, note: st.querySelector('button[value=note]').disabled}, dec: dc && {shown: v(dc), dis: dc.querySelector('button[name=act]').disabled}}; }"""
BOX = """() => { const t = document.getElementById('astep-a2'), r = t.getBoundingClientRect(), f = t.form, b = f.querySelector('button[value=note]').getBoundingClientRect(), fr = f.getBoundingClientRect(), cap = 0.4 * window.innerHeight;
  return {h: r.height, top: r.top + window.scrollY, formTop: fr.top + window.scrollY, sy: window.scrollY, vh: window.innerHeight, gap: b.bottom - r.bottom, over: t.scrollHeight > t.clientHeight, rows: t.rows, grip: !!f.querySelector('.rsz'), cap: cap, sh: t.scrollHeight, ch: t.clientHeight, sty: t.getAttribute('style'), fs: getComputedStyle(t).fieldSizing, lh: getComputedStyle(t).lineHeight, pad: getComputedStyle(t).paddingTop, fonts: document.fonts.status}; }"""
def grow_checks(pg, how):
    """The step row's note box, one row as sala's composer: one line high at rest (22px line, 4px above and below: 30px), a line more for each typed line up to 40% of the window's height, then it scrolls inside; one line again once cleared or after the form resets (a send);
    the form's top and the box's top (page positions) and the arrow's offset from the text's bottom edge stay put while it changes height; the page scrolls no further than the browser needs to keep the growing box's bottom in view."""
    pg.wait_for_selector("#astep-a2", state="visible"); pg.fill("#astep-a2", ""); pg.wait_for_timeout(100)      # at rest = empty: the checks before this one leave two lines of spaces in the box
    r0 =pg.evaluate(BOX)
    check(f"{how}: step note box has rows=1, no resize grip, and rests one line high (30px)", r0["rows"] == 1 and not r0["grip"] and abs(r0["h"] - 30) <= 1, r0)
    pg.fill("#astep-a2", "one"); pg.wait_for_timeout(100); r1 = pg.evaluate(BOX)
    check(f"{how}: one typed line keeps it one line high", abs(r1["h"] - r0["h"]) <= 1, r1)
    pg.fill("#astep-a2", "one\ntwo\nthree"); pg.wait_for_timeout(100); r3 = pg.evaluate(BOX)
    check(f"{how}: three typed lines make it three lines high (74px), still under the cap, no inner scroll", abs(r3["h"] - 74) <= 2 and not r3["over"], r3)
    pg.fill("#astep-a2", "\n".join(f"line {i}" for i in range(60))); pg.wait_for_timeout(100); r12 = pg.evaluate(BOX)
    check(f"{how}: sixty lines stop at the cap (40% of the window's height) and scroll inside the box", abs(r12["h"] - r12["cap"]) <= 2 and r12["over"], r12)
    check(f"{how}: the form's top, the box's top and the arrow's offset from the text's bottom do not move as it grows", all(abs(r[k] - r0[k]) <= 1 for r in (r1, r3, r12) for k in ("top", "formTop", "gap")), (r0, r3, r12))
    check(f"{how}: the page scrolls only forward, and only as far as the grown box's bottom needs", all(-1 <= r["sy"] - r0["sy"] <= max(0, r["top"] + r["h"] - r0["sy"] - r["vh"]) + 1 for r in (r1, r3, r12)), (r0, r3, r12))
    pg.fill("#astep-a2", ""); pg.wait_for_timeout(100); rc = pg.evaluate(BOX)
    check(f"{how}: clearing the box brings it back to one line", abs(rc["h"] - r0["h"]) <= 1 and not rc["over"], rc)
    pg.fill("#astep-a2", "one\ntwo\nthree"); pg.wait_for_timeout(100)
    pg.evaluate("document.getElementById('astep-a2').form.reset()"); pg.wait_for_timeout(100); rr = pg.evaluate(BOX)
    check(f"{how}: the form's reset (what a send does) brings it back to one line", abs(rr["h"] - r0["h"]) <= 1 and pg.evaluate("document.getElementById('astep-a2').value") == "", rr)
try:
    with sync_playwright() as p:
        try: br = p.chromium.launch()
        except Exception as e:
            print(f"no browser: {str(e).splitlines()[0][:200]}\n  install it once: uvx playwright@1.63.0 install chromium"); sys.exit(1)
        ctx = br.new_context(viewport={"width": 1000, "height": 900}); ctx.add_cookies([COOKIE]); pg = ctx.new_page()
        pg.goto(BASE + "/"); pg.wait_for_selector("li#task-a-2 form.hstep:not([hidden])", timeout=8000); pg.wait_for_selector("li#task-a-1 form[data-cards]:not([hidden])", timeout=8000); pg.wait_for_timeout(300)
        s0 = pg.evaluate(STATE)
        check("both rows are on the page with their forms shown", s0["step"] and s0["step"]["shown"] and s0["dec"] and s0["dec"]["shown"], s0)
        check("step row: Done is enabled and Send note is disabled with the box empty", s0["step"]["dis"] is False and s0["step"]["note"] is True, s0)
        check("decision row: Send is disabled with nothing picked and no note", s0["dec"]["dis"] is True, s0)
        pg.fill("#astep-a2", "a note on the step"); pg.wait_for_timeout(100)
        check("step row: after a note is typed Done stays enabled and Send note is enabled", pg.evaluate(STATE)["step"]["dis"] is False and pg.evaluate(STATE)["step"]["note"] is False, pg.evaluate(STATE))
        pg.fill("#astep-a2", ""); pg.wait_for_timeout(100)
        check("step row: after the note is cleared Done stays enabled and Send note is disabled again", pg.evaluate(STATE)["step"]["dis"] is False and pg.evaluate(STATE)["step"]["note"] is True, pg.evaluate(STATE))
        pg.fill("#astep-a2", "   \n  "); pg.wait_for_timeout(100)
        check("step row: a note of spaces only leaves Send note disabled", pg.evaluate(STATE)["step"]["note"] is True, pg.evaluate(STATE))
        grow_checks(pg, "native")
        pg.fill("#atext-a1", "a note"); pg.wait_for_timeout(100)
        check("decision row: typing a note enables Send", pg.evaluate(STATE)["dec"]["dis"] is False, pg.evaluate(STATE))
        pg.fill("#atext-a1", ""); pg.wait_for_timeout(100)
        check("decision row: clearing the note disables Send again", pg.evaluate(STATE)["dec"]["dis"] is True, pg.evaluate(STATE))
        pg.click("li#task-a-1 form[data-cards] .acard"); pg.wait_for_timeout(100)
        check("decision row: picking a card enables Send", pg.evaluate(STATE)["dec"]["dis"] is False, pg.evaluate(STATE))
        ctx.close()
        # the same checks where the browser has no field-sizing: the script fits the box (CSS.supports says no, and the style is forced off)
        ctx2 = br.new_context(viewport={"width": 1000, "height": 900}); ctx2.add_cookies([COOKIE])
        ctx2.add_init_script("(() => { const o = CSS.supports.bind(CSS); CSS.supports = function (a) { return String(a).indexOf('field-sizing') >= 0 ? false : o.apply(CSS, arguments); }; })()")
        pg2 = ctx2.new_page(); pg2.goto(BASE + "/"); pg2.wait_for_selector("li#task-a-2 form.hstep:not([hidden])", timeout=8000)
        pg2.add_style_tag(content="textarea{field-sizing:fixed !important}"); pg2.wait_for_timeout(300)
        grow_checks(pg2, "script fit")
        ctx2.close()
        # the Done chip is the board's orange in both themes at phone width (390 px): the computed fill is the accent, the label is the on-accent colour, and the chip sits inside the window
        DONE = """() => { const b = document.querySelector('li#task-a-2 form.hstep button[value=done]'), c = getComputedStyle(b), r = b.getBoundingClientRect();
          return {bg: c.backgroundColor, fg: c.color, left: r.left, right: r.right, w: document.documentElement.clientWidth, dis: b.disabled}; }"""
        for scheme, bg, fg in (("light", "rgb(173, 70, 8)", "rgb(255, 255, 255)"), ("dark", "rgb(240, 160, 106)", "rgb(31, 31, 33)")):
            ctx3 = br.new_context(viewport={"width": 390, "height": 800}, color_scheme=scheme); ctx3.add_cookies([COOKIE])
            pg3 = ctx3.new_page(); pg3.goto(BASE + "/"); pg3.wait_for_selector("li#task-a-2 form.hstep:not([hidden])", timeout=8000); pg3.wait_for_timeout(300)
            d = pg3.evaluate(DONE)
            check(f"{scheme} theme at 390 px: the step row's Done is the board's orange (fill {bg}, label {fg}), enabled and inside the window", d["bg"] == bg and d["fg"] == fg and d["dis"] is False and d["left"] >= 0 and d["right"] <= d["w"], d)
            ctx3.close()
        br.close()
finally:
    srv.should_exit = True; th.join(timeout=10)
print(f"ok: home step-buttons check, {len(ran)} checks" if not fails else f"{len(fails)} check(s) failed"); sys.exit(1 if fails else 0)
