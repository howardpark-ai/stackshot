"""Account pages check (a browser; run by .github/workflows/browser.yml, not in the suite loop). The Runners and Audits pages belong to the account, not to a board: tests/no_board_picked_scenario.py pins their markup
(no board's name, no `?board=`, no board's search box or Projects panel); this is what only a browser shows. The two pages are drawn by the real app (a made-up board `northwind` and its one member, in a temporary
folder, no live store, no network) and served from a loopback server that answers the page and the logo's file (the real icon) and 404s the rest. At 1280 px and 390 px (touch), light and dark, each page:

  - opens under the account title (`stackshot: <name>`, the title's link goes to `/`), not under the board's name;
  - the top bar of every page here (also the board home and Closed) holds no theme, language, account, log-out or notification control, and the board pages keep their count cards and chips;
  - draws no count cards (`#counts`, `.hcards`), no board chips (`.bchips`) and no search box over one board;
  - draws no Projects section in the side panel;
  - does not scroll sideways (`documentElement.scrollWidth` is not wider than the window) and every header part lies inside the window;
  - raises no script error;
  - the update-time chip (#rendered) beside the title keeps a text contrast of at least 4.5 to its background, ancestors' opacity counted, on every page here;
  - on Runners, draws each running job's name on one line (a ref too long for the phone is cut off, not wrapped);
  - on Runners, at 1280 px draws each machine's runners (our machine's and the GitHub-hosted row's) in two columns, read down the first then the second, and at 390 px in one; no two
    runners overlap and no name is cut at 1280 px (but for the ref of an unknown shape); the GitHub-hosted jobs are a row of the machines' table;
  - on Runners, with router variables and recent jobs as long as the real ones: the page is no wider than the viewport set here (not `innerWidth`, which mobile emulation may widen with the content), the router
    variables, recent jobs and machines tables each lie inside it, each repo name of the router variables reads on one line, and each value and set-time lies inside its cell and the viewport, with its variable
    named by the column head or, where that is hidden, in the cell;
  - as the board's owner sees them, with the panel button alone in the header (no Sessions icon; the theme, language, log-out and notification controls are in the sala app account popup), at 390 px the title keeps room to read: its link is at least 96 px wide, on one line, whole,
    clear of the icon, the panel button keeps its 44 px touch size, and the page does not scroll sideways.

    tests/run-suite account_pages_check     -> exit 0 / 1
    (the browser, once per machine: uvx playwright@1.63.0 install chromium)
    ACCOUNT_PAGES_SHOTS=<folder> also saves a screenshot of each page there."""
import http.server, json, logging, os, pathlib, re, subprocess, sys, threading, time
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _page_files, _scratch, _instance, _look_assets
sys.path.insert(0, STACK)
tmp = _scratch.mkdtemp(prefix="account-pages-"); T = pathlib.Path(tmp)
SHOTS = os.environ.get("ACCOUNT_PAGES_SHOTS", "")
BOARD = "https://board.example.invalid"
NAME = "northwind"
ADA = "ada@example.invalid"
MEMBERS = T / "members.json"
SECRET = "[masked secret]" + "s" * 32
MEMBERS.write_text(json.dumps({"ada": {"boards": [NAME], "emails": [ADA]}}), encoding="utf-8")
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
SHELL_TOML = f'''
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
(T / "stackshot.toml").write_text(toml + SHELL_TOML, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state/anchors", "brain/projects", "touch"): (T / d).mkdir(parents=True)
now = time.time(); H = 3600
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "box-a", "claude": "1.0.0"}))
(T / "store/a/1.json").write_text(json.dumps({"id": "1", "subject": "[work] the agent job", "description": "- A fixture item.", "status": "open", "updated": now - 3 * H, "state_updated": now - 3 * H,
    "confirmed": now - 3 * H, "metadata": {"project": "projects/alpha", "mover": "alpha-build", "next": "alpha-build: build it"}}))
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

from stackshot.web import server, publish as _web_publish, app as _webapp, ui as _ui
from stackshot.web.auth import signin as _signin
from stackshot.core import config as _cfg
from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route
from stackshot.audit import audit as _audit, audit_overview as _ov
from stackshot.web import runners as _runners
from stackshot.web.ui import runners as _runners_ui

_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
_cfg.CFG["sessions_proxy"] = {"url": "https://127.0.0.1:9", "host": "sessions.example.test"}      # a named manager listener: a manager listener is named, and the header still draws no Sessions icon (nothing is sent to it)
_signin._ui_client_id = lambda: "test-client"
_signin._auth_mode = lambda: "google"
_audit.status = lambda *a, **k: {"enabled": True, "running": False, "last": None}
_ov.card = lambda *a, **k: {"groups": [], "note": ""}
_runners.enabled = lambda: True
_runners_ui.enabled = _runners.enabled      # ui/runners.py holds the name itself, and the app imports it (web/page_assets.py) before this line
_runners.peek = lambda: {"ts": time.time(), "runners": [{"name": "r1"}], "failed": [], "errors": {}}
_runners.counts = lambda snap: [{"box": "box-a", "online": 1, "active": 0, "state": "idle"}]
_runners.card_total = lambda c: {"cls": "", "text": "0/1"}
SHA = "0123456789abcdef0123456789abcdef01234567"
LONG_REF = f"gh-readonly-queue/main/a-shape-the-page-does-not-know-{SHA}-{SHA}"
def _busy(name, branch):
    return {"name": name, "box": "box-a", "repo": "salamander", "state": "running", "disabled": False, "kind": "", "reason": "", "stopping": False,
            "job": {"repo": "salamander", "full": "o/salamander", "pr": 0, "branch": branch, "event": "merge_group", "workflow": "tests", "url": "", "started": time.time() - 300, "run": "", "phase": "", "gap": 0.0}}
def _idle(name):
    return {"name": name, "box": "box-a", "repo": "o/r", "state": "idle", "disabled": False, "kind": "", "reason": "", "job": None}
def _hj(name, pr, **k):
    return {"pr": pr, "full": "o/salamander", "branch": "b", "url": "", "job": name, "shard": "", "started": time.time() - 500, **k}
HOSTED = {"salamander": {"repo": "salamander", "owner": "o", "private": False, "plan": "free", "limit": {"n": 20, "running": 4, "plan": "free"}, "minutes": {"used": 166902, "included": None, "total": None, "late": False, "at": 0, "read": True},
                         "jobs": {"at": 0, "late": False, "skipped": 0, "running": [_hj(f"web-shard ({i})", 1083) for i in range(1, 5)], "queued": [_hj("suites", 1094, created=time.time() - 40)]}}}
SET = 1797961200.0      # the time each router variable was set: the page says it in Korea time, "set Wed Dec 23rd 02:40 KST"
def _var(value):
    return {"ok": True, "set": True, "value": value, "changed": SET}
VARS = {repo: {"HEAVY_RUNNER": _var("ubuntu-latest"), "LIGHT_RUNNER": _var("ubuntu-latest"), "QUEUE_RUNNER": _var("self-hosted, queue"), "WEB_RUNNER": _var("ubuntu-latest")} for repo in ("stackshot", "salamander")}
_runners.vars_view = lambda: VARS
_side = {"jobs": 128, "median": 5400.0, "longest": 93780.0, "started": 120, "waiting": 8, "waiting_longest": 5400.0}
RECENT = {repo: {"ok": True, "runs": 50, "at": now, "skipped": 0, "local": dict(_side), "hosted": dict(_side)} for repo in VARS}
_runners.serve = lambda: {"hosted": HOSTED, "ts": time.time(), "runners": [{"name": "r1", "box": "box-a", "repo": "o/r", "state": "idle", "disabled": False, "kind": "", "reason": "", "job": None},
                                                       _busy("r2", f"gh-readonly-queue/main/pr-705-{SHA}"), _busy("r3", LONG_REF), _idle("r4"), _idle("r5"), _idle("r6")], "failed": [], "errors": {},
                          "switch": {"box-a": {"ok": True, "mode": "on"}}, "route": {}, "recent": RECENT}
from stackshot.service import decision_figure as _figure      # the decision-to-live cards at the top of Runners, from a record handed here (nothing counts it)
def _went(name, n, minutes, slow):
    return [{"repos": {f"o/{name}": slow if i >= n * 85 // 100 else minutes}, "merged_repos": ["o/ai-hub", "o/gbrain"], "completed": time.time()} for i in range(n)]
_figure.DATA = {"generated": time.time(), "days": 14, "unreadable": [], "per_day": {"o/stackshot": 29, "o/salamander": 30}, "merged": {"o/stackshot": 29, "o/salamander": 30},
                "boards": [{"config": "", "board": "stackshot-dev", "left_out": 0, "recent_left_out": 0, "open": {"n": 74, "median_text": "1d", "oldest_text": "22d"}, "items": _went("stackshot", 756, 143, 886)},
                           {"config": "", "board": "a-board-with-a-long-name", "left_out": 2, "recent_left_out": 2, "open": {"n": 14, "median_text": "26d", "oldest_text": "74d"}, "items": _went("salamander", 212, 2879, 31680)}]}

PAGES = {}
ACCOUNT = ("/runners", "/audits")      # the pages of the account: no board's counts, chips or search
BOARD_PAGES = ("/", "/closed")      # the shell's board pages (the fixture serves no board-prefixed address): their counts stay in the top bar, the chips on `/`; the all-boards pages draw no search box on main either
app = server.mcp.http_app()
COOKIE = _signin._ui_sign(json.dumps({"email": ADA, "exp": time.time() + 3600}))
with _page_files.whole(TestClient(app, base_url=BOARD, raise_server_exceptions=False)) as c:
    for path in ACCOUNT + BOARD_PAGES:
        c.cookies.clear(); c.cookies.set(_signin._UI_COOKIE, COOKIE)
        r = c.get(path, follow_redirects=False)
        check(f"{path} answers 200 at its bare address", r.status_code == 200, (r.status_code, r.headers.get("location")))
        PAGES[path.split("?", 1)[0]] = r.text
print(f"drew {len(PAGES)} account pages: {[len(v) for v in PAGES.values()]}", flush=True)


class H1(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = PAGES.get(self.path.split("?", 1)[0])
        icon = _look_assets.asset(self.path)      # the logo beside the title: the real icon file, as the board's route serves it
        if icon is not None:
            self.send_response(200); self.send_header("Content-Type", icon[0]); self.end_headers(); self.wfile.write(icon[1]); return
        self.send_response(200 if body is not None else 404); self.send_header("Content-Type", "text/html; charset=utf-8"); self.end_headers()
        self.wfile.write((body or "").encode("utf-8"))

    def log_message(self, *a):
        pass


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H1)
threading.Thread(target=srv.serve_forever, daemon=True).start()
ORIGIN = f"http://127.0.0.1:{srv.server_address[1]}"
MEASURE = """() => {
  const vw = innerWidth, q = s => Array.from(document.querySelectorAll(s));
  const head = document.querySelector('header.top'), title = document.querySelector('header.top .hbar a, header.top .hbar p, header.top .hbar h1');
  const wide = q('header.top *').filter(e => { const r = e.getBoundingClientRect(); return r.width > 0 && (r.right > vw + 1 || r.left < -1); }).map(e => e.tagName + '.' + e.className);
  return {vw, sw: document.documentElement.scrollWidth, wide, title: title ? title.textContent.trim() : '', head: !!head,
          cards: q('#counts, .hcards').length, chips: q('.bchips, .bchip').length, search: q('header.top form[action$="/search"], header.top input[type=search], header.top .sbox').length,
          projects: q('#projects-panel, #projects-panel *').length, body: document.body.innerText,
          sess: q('header.top .sbtn, header.top a[href$="/sessions/"]').length,
          icons: ['.pbtn'].map(s => { const e = document.querySelector('header.top ' + s), r = e && e.getBoundingClientRect(); return r ? {s, l: r.left, r: r.right, w: r.width, h: r.height} : {s}; }),
          t: title ? (() => { const r = title.getBoundingClientRect(); return {l: r.left, r: r.right, w: r.width, h: r.height, line: parseFloat(getComputedStyle(title).lineHeight) || 1.4 * parseFloat(getComputedStyle(title).fontSize), cut: title.scrollWidth > title.clientWidth}; })() : null};
}"""
TOPBAR = """() => {
  const q = (s, r) => Array.from((r || document).querySelectorAll(s)), h = document.querySelector('header.top');
  const own = h ? q('button, a, [role=switch], input', h).map(e => ({tag: e.tagName, id: e.id, cls: String(e.className), label: (e.getAttribute('aria-label') || e.textContent || '').trim().slice(0, 40)})) : [];
  const words = /theme|dark|light mode|language|log ?out|sign ?out|switch account|notification|push/i;
  return {own, theme: q('#theme, .theme').length, logout: q('#logout-open, #logout-dialog, .lbtn').length, lang: q('#panel-lang, .plg, [data-lang]').length,
          notif: q('[id*=notif], [class*=notif], [id*=push], [class*=push], [role=switch]', h || document).length,
          words: own.filter(o => words.test(o.id + ' ' + o.cls + ' ' + o.label)).map(o => o.id || o.cls || o.label),
          counts: q('#counts, .hcards, header.top .hcard').length, panel: q('#panel-open').length, sbox: q('header.top .sbox, header.top input[type=search]').length}; }"""
AGE = """() => {
  const e = document.getElementById('rendered');
  if (!e) return null;
  const rgb = c => (c.match(/[\\d.]+/g) || []).map(Number), cs = getComputedStyle(e);
  let op = 1; for (let n = e; n && n.nodeType === 1; n = n.parentElement) op *= parseFloat(getComputedStyle(n).opacity);
  let bg = [0, 0, 0]; const chain = []; for (let n = e; n; n = n.parentElement) chain.unshift(n);
  for (const n of chain) { const c = rgb(getComputedStyle(n).backgroundColor); if (c.length >= 3) { const a = c.length > 3 ? c[3] : 1; bg = bg.map((v, i) => v * (1 - a) + c[i] * a); } }
  const fg = rgb(cs.color), a0 = (fg.length > 3 ? fg[3] : 1) * op, mix = fg.slice(0, 3).map((v, i) => v * a0 + bg[i] * (1 - a0));
  const lum = c => { const f = c.map(v => { v /= 255; return v <= .03928 ? v / 12.92 : Math.pow((v + .055) / 1.055, 2.4); }); return .2126 * f[0] + .7152 * f[1] + .0722 * f[2]; };
  const l1 = lum(mix), l2 = lum(bg);
  return {ratio: (Math.max(l1, l2) + .05) / (Math.min(l1, l2) + .05), opacity: op, text: e.textContent.trim()};
}"""
JOBS = """() => Array.from(document.querySelectorAll('.rtab tbody tr:not(.rhrow) .rjob')).map(j => { const w = j.querySelector('.rwhat'), t = j.querySelector('.rtail').getBoundingClientRect();
  return {text: w.textContent, h: j.getBoundingClientRect().height, line: parseFloat(getComputedStyle(j.closest('li')).lineHeight), cut: w.scrollWidth > w.clientWidth, right: t.right, tail: t.width, vw: document.documentElement.clientWidth}; })"""
TABLES = """() => {
  const box = e => { const r = e.getBoundingClientRect(); return {l: r.left, r: r.right, t: Math.round(r.top)}; };
  const lines = e => { const range = document.createRange(); range.selectNodeContents(e); return new Set(Array.from(range.getClientRects()).map(r => Math.round(r.top))).size; };
  const shown = e => !!e && e.getClientRects().length > 0;
  const vars = document.querySelector('table.rvars'), head = vars && vars.querySelector('thead');
  return {sw: document.documentElement.scrollWidth,
    tables: Array.from(document.querySelectorAll('#rn-body table')).map(t => ({cls: t.className, ...box(t)})),
    headed: shown(head),
    cols: head ? Array.from(head.querySelectorAll('th')).slice(1).map(e => e.textContent) : [],
    rows: vars ? Array.from(vars.querySelectorAll('tbody tr')).map(tr => ({repo: tr.querySelector('th').textContent, lines: lines(tr.querySelector('th')), top: box(tr.querySelector('th')).t,
      cells: Array.from(tr.querySelectorAll('td')).map(td => ({text: td.innerText, label: getComputedStyle(td, '::before').content, over: td.scrollWidth > td.clientWidth + 1, ...box(td)}))})) : []}; }"""
COLS = """() => Array.from(document.querySelectorAll('.rtab tbody tr')).map(tr => ({hosted: tr.classList.contains('rhrow'),
  items: Array.from(tr.querySelectorAll('.rl > li')).map(li => { const r = li.getBoundingClientRect(), cell = li.closest('td').getBoundingClientRect();
    return {l: Math.round(r.left), t: r.top, b: r.bottom, out: r.right > cell.right + 1,
            cut: Array.from(li.querySelectorAll('.rname, .rst, .rwhat')).some(e => !e.textContent.includes('a-shape-the-page') && e.scrollWidth > e.clientWidth + 1 && e.clientWidth > 0)}; })}))"""
try:
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        try:
            br = p.chromium.launch()
        except Exception as e:
            print(f"no browser: {str(e).splitlines()[0][:200]}\n  install it once: uvx playwright@1.63.0 install chromium"); sys.exit(1)
        for width, phone in ((1280, False), (390, True)):
            for scheme in ("light", "dark"):
                ctx = br.new_context(viewport={"width": width, "height": 800}, color_scheme=scheme, **({"has_touch": True, "is_mobile": True} if phone else {}))
                for path in PAGES:
                    label = f"{path} at {width} px, {scheme}"
                    pg = ctx.new_page(); errs = []
                    pg.on("pageerror", lambda e, errs=errs: errs.append(str(e)[:200]))
                    pg.goto(ORIGIN + path, wait_until="load"); pg.wait_for_timeout(300)
                    m = pg.evaluate(MEASURE)
                    check(f"{label}: the page has its header", m["head"], m)
                    if path in ACCOUNT:
                        check(f"{label}: it opens under the account title, not the board's name ({m['title']!r})", m["title"].startswith("stackshot") and NAME not in m["title"].lower(), m["title"])
                        check(f"{label}: no board count cards ({m['cards']}) and no chips ({m['chips']})", m["cards"] == 0 and m["chips"] == 0, m)
                        check(f"{label}: no search box over one board ({m['search']})", m["search"] == 0, m)
                        check(f"{label}: no Projects panel ({m['projects']})", m["projects"] == 0, m)
                    tb = pg.evaluate(TOPBAR)
                    check(f"{label}: the top bar holds no theme button ({tb['theme']})", tb["theme"] == 0, tb)
                    check(f"{label}: the top bar holds no log-out button or dialog ({tb['logout']})", tb["logout"] == 0, tb)
                    check(f"{label}: no language switch is in the page ({tb['lang']})", tb["lang"] == 0, tb)
                    check(f"{label}: the top bar holds no notification switch ({tb['notif']})", tb["notif"] == 0, tb)
                    check(f"{label}: no control of the top bar is named theme, language, account or notifications ({tb['words']})", not tb["words"], tb["own"])
                    check(f"{label}: the summary panel button stays ({tb['panel']})", tb["panel"] == 1, tb)
                    if path not in ACCOUNT:
                        check(f"{label}: the board's count cards stay in the top bar ({tb['counts']})", tb["counts"] >= 1, tb)
                        if path == "/":
                            check(f"{label}: the board filters (chips) stay ({m['chips']})", m["chips"] >= 1, m)
                    check(f"{label}: no sideways scroll (page {m['sw']} px in a window of {m['vw']})", m["sw"] <= m["vw"], m)
                    check(f"{label}: every header part lies inside the window ({m['wide'][:3]})", not m["wide"], m["wide"])
                    check(f"{label}: no script error", not errs, errs)
                    age = pg.evaluate(AGE)
                    check(f"{label}: the update-time chip beside the title reads (contrast >= 4.5 against its background, opacity counted)", bool(age) and age["ratio"] >= 4.5, age)
                    if path in ACCOUNT:
                        check(f"{label}: the owner's header has the panel button and no Sessions icon", all("w" in i for i in m["icons"]) and m["sess"] == 0, m["icons"])
                    if phone and path in ACCOUNT:
                        t = m["t"] or {}
                        check(f"{label}: the title link is at least 96 px wide ({t.get('w')} px)", t.get("w", 0) >= 96, t)
                        check(f"{label}: the title stands on one line ({t.get('h')} px high) and whole, not cut", bool(t) and t["h"] < 2 * t["line"] and not t["cut"], t)
                        check(f"{label}: the title ends before the first icon starts", bool(t) and all("l" in i and t["r"] <= i["l"] + 0.5 for i in m["icons"]), (t, m["icons"]))
                        check(f"{label}: the panel button keeps its 44 px touch size", all(i.get("w", 0) >= 44 and i.get("h", 0) >= 44 for i in m["icons"]), m["icons"])
                    if path == "/runners":
                        fig = pg.evaluate("""() => { const b = e => e.getBoundingClientRect();
                            return {cards: Array.from(document.querySelectorAll('.dcards .rcard')).map(c => ({l: b(c).left, r: b(c).right, b: b(c).bottom, over: c.scrollWidth > c.clientWidth})),
                                    counts: b(document.querySelector('.rcards')).top, ref: b(document.querySelector('.dref')).right,
                                    tip: document.getElementById('xp-runners-decision').hidden} }""")
                        cards = fig["cards"]
                        check(f"{label}: a big card per repository, above the runner counts, inside the window", len(cards) == 2 and all(c["l"] >= 0 and c["r"] <= width + 0.5 and c["b"] <= fig["counts"] and not c["over"] for c in cards) and fig["ref"] <= width + 0.5, fig)
                        check(f"{label}: the definition is closed until it is tapped", fig["tip"], fig)
                        rows = pg.evaluate(COLS)
                        busy = [r for r in rows if r["items"]]      # a configured machine with no runners is a row too, with nothing to lay out
                        check(f"{label}: our machines and the GitHub-hosted row are rows of one table", [r["hosted"] for r in rows] == [False] * (len(rows) - 1) + [True] and [len(r["items"]) for r in busy] == [6, 5], rows)
                        for r in busy:
                            it = r["items"]; lefts = sorted({i["l"] for i in it}); who = "GitHub-hosted" if r["hosted"] else "the machine"
                            if phone:
                                check(f"{label}: {who}: one column", len(lefts) == 1, it)
                            else:
                                first = [i for i in it if lefts and i["l"] == lefts[0]]
                                check(f"{label}: {who}: two columns, read down the first then the second", len(lefts) == 2 and it[:len(first)] == first and len(first) == (len(it) + 1) // 2, it)
                                check(f"{label}: {who}: no name cut", not any(i["cut"] for i in it), it)
                            check(f"{label}: {who}: no runner overlaps another or leaves its cell", not any(i["out"] for i in it) and all(a["b"] <= b["t"] + 1 for a, b in zip(it, it[1:]) if a["l"] == b["l"]), it)
                        tv = pg.evaluate(TABLES)
                        check(f"{label}: the whole page is no wider than the viewport ({tv['sw']} px in {width})", tv["sw"] <= width, tv["tables"])
                        check(f"{label}: the router variables, recent jobs and machines tables are drawn", [t["cls"] for t in tv["tables"]] == ["rrec rvars", "rrec", "rtab"], tv["tables"])
                        for t in tv["tables"]:
                            check(f"{label}: the table {t['cls']!r} lies inside the viewport", t["l"] >= 0 and t["r"] <= width + 0.5, t)
                        check(f"{label}: the router variables have a row for each repo", [r["repo"] for r in tv["rows"]] == list(VARS), tv["rows"])
                        check(f"{label}: each repo name of the router variables reads on one line", bool(tv["rows"]) and all(r["lines"] == 1 for r in tv["rows"]), [(r["repo"], r["lines"]) for r in tv["rows"]])
                        for r in tv["rows"]:
                            want = [v["value"] for v in VARS.get(r["repo"], {}).values()]
                            check(f"{label}: {r['repo']}: every variable's value and set-time are there", len(r["cells"]) == 4 and all(v in c["text"] and "set Wed Dec 23rd 02:40 KST" in " ".join(c["text"].split()) for v, c in zip(want, r["cells"])), r["cells"])
                            check(f"{label}: {r['repo']}: every value and set-time lies inside its cell and the viewport", all(c["l"] >= 0 and c["r"] <= width + 0.5 and not c["over"] for c in r["cells"]), r["cells"])
                            check(f"{label}: {r['repo']}: each value's variable is named, by its column head or in its cell", len(tv["cols"]) == 4 and (tv["headed"] or all(n in c["label"] for n, c in zip(tv["cols"], r["cells"]))), (tv["headed"], r["cells"]))
                            if not phone:
                                check(f"{label}: {r['repo']}: the variables stay one row of the table", tv["headed"] and all(c["t"] == r["top"] for c in r["cells"]), r)
                        jobs = pg.evaluate(JOBS)
                        check(f"{label}: each running job's name stands on one line, its time inside the window", len(jobs) == 2 and all(j["h"] < 1.5 * j["line"] and j["tail"] > 0 and j["right"] <= j["vw"] for j in jobs), jobs)
                        check(f"{label}: the merge queue job reads short and whole", bool(jobs) and jobs[0]["text"] == "salamander · PR 705 merge queue / tests" and not jobs[0]["cut"], jobs)
                        if phone:
                            check(f"{label}: a ref of an unknown shape is cut off by the style, not wrapped", len(jobs) == 2 and LONG_REF in jobs[1]["text"] and jobs[1]["cut"], jobs)
                    if SHOTS:
                        pathlib.Path(SHOTS).mkdir(parents=True, exist_ok=True)
                        pg.screenshot(path=f"{SHOTS}/{path.strip('/')}-{width}-{scheme}.png", full_page=True)
                    pg.close()
                ctx.close()
        br.close()
finally:
    srv.shutdown()      # the temporary folder goes with _scratch at exit
print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
