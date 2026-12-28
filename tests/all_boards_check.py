"""All-boards page check (a browser; run by .github/workflows/browser.yml, not in the suite loop). The markup and the numbers of the page at `/` (web/all_boards_view.py, routes/my_boards.py) are pinned in
tests/all_boards_scenario.py; this is what only a browser shows. The rows are the real ones: this check draws them with the board's own renderer (web/home_rows.py) from made-up items in a temporary
folder (no live store, no network), places them as boards the server does not serve (`all_boards_view.place`), and serves the page, and the two read routes the page's script asks (`/answer-tokens`, `/<board>/answer-tokens`)
and the answer's post, from a loopback server of its own, which records every address it is asked. At 390 px (touch) and 1280 px, light and dark, it checks that:

  - the page does not scroll sideways, and every row, section, header card and chip lies inside the window;
  - the header cards come first, then the board chips, then the four state sections (the direct children of `#boards`, boards inside them, a sub-section per board with rows in the state); a card opens its state;
  - every state heading and every board sub-heading shows a chevron (its `::before` is not empty and differs between folded and open) and is not lighter than the heading the home page draws for the same markup (a reference one is
    put in the page to read it from); a state's count is the sum of its boards' counts; the chips share one pill height, centre their labels and leave no band under the row; the "?" after the last chip stays on its line at every row width; at 390 px every fold heading is a 44 px row with a large arrow (at 1280 px it is left as it was);
  - the forms of this server's own board ask this server for their token, a form of another board asks that board's address (`/barn/answer-tokens`), and each then shows its note box;
  - a note sent from a row of another board is posted to `/barn/items/<id>/answer` and to no other address, and the page returns with the notice linking that board's item;
  - the step's Done chip posts act=done to its own board the same way;
  - a list of 12 rows shows all 12 and no "Show N more" fold; a grey section shows its name and reason and no count;
  - every "?" opens its explanation on a click or tap, inside the window, and Escape closes it; a fold opens and closes on a tap of its summary;
  - the canvas line of a decision opens its board's canvas on a click or tap: on a home row (this board's and two other boards'), in the side panel, on the item page and on the item's full view in the shell;
  - `/?board=main`, the same page filtered to one board (`scope-<width>-<scheme>.png`): no sideways scroll, the header's title is the board's name, one section, its chip marked;
  - one shell, one address per view (light only): the Closed card of `/` is plain `/closed` with all of the boards and keeps a subset in the query (`/closed?board=main`, `?board=main,barn`); on `/` and on `/closed`, from all of the boards and from a subset, a tap
    on EACH chip (the all chip and every board's) stays on that view's path and changes only the selection (all: no query; a board: `?board=<name>`), with that chip marked;
  - the Closed review (`/closed`, all boards, a subset, one board): a title of a New or a Last 14 days row, this board's and another's, opens the side panel on that page (the path stays `/closed`, the selection in the query stays, the chips
    and the lists never change, Back and Escape close it there), and a Control-click keeps the link's own way;
  - every list page opens an item in place (`/`, `/closed` and a search of the board, all boards and one): a tap on a row's title opens the side panel with the item and leaves the path, the rest of the query, the chips (the marked one) and the left view as they were;
  - a shell that hosts the page (SHELL: it takes a plain click on an item link without a target, as the hosting app does) never takes a row's title or a link in the panel's text to another item: both open in the
    panel, on that item's board; a Control- or Shift-click stays the browser's;
  - the light and dark grounds differ, and there is no script error.

The time is nearly all the page's own waits, so the parts that share no state (SHARDS: the page at each width and ground; the shell's cards and chips, and its panel, at each width; the canvas lines) each run in a
process of this script (`all_boards_check.py <shard>`: its own temporary folder, server and browser), JOBS of them at a time. The run with no argument makes the checks that need no browser, prints what each shard
printed, sums their counts and compares their grounds; a shard that fails, or ends without its result line, fails the run.

    tests/run-suite all_boards_check     -> exit 0 / 1
    (the browser, once per machine: uvx playwright@1.63.0 install chromium)
    ALL_BOARDS_SHOTS=<folder> also saves a screenshot of each page there, and the page itself (all.html, and shot.html with the tokens filled in, for a screenshot with no server)."""
import json, logging, os, pathlib, re, subprocess, sys, time
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _look_assets
tmp = _scratch.mkdtemp(prefix="allboardschk-"); T = pathlib.Path(tmp)
SHOTS = os.environ.get("ALL_BOARDS_SHOTS", "")
toml = pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8")
toml, _n = re.subn(r'(?m)^session_links = "[^"]*"', 'session_links = ""', toml); assert _n == 1
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml, _n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] "]', toml); assert _n == 1
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n", encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state/site", "secrets", "touch", "brain/projects", "pages"): (T / d).mkdir(parents=True)
now = time.time(); H = 3600; D = 86400
LONG = "acme-with-a-rather-long-board-name-that-must-not-push-the-page-sideways"


def item(i, subject, age, **meta):
    meta = {"owner": "alpha-build", "project": "projects/alpha", **meta}
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": subject, "description": "- A fixture item.", "status": "open", "updated": now - age, "state_updated": now - age,
                                                    "confirmed": now - age, "metadata": meta}))


ASK = "Decide: {q}? · Recommend: yes · Stakes: low, a title long enough to wrap on a phone screen when it is shown · By: Mon"
item(1, "[work] main agent job with a title long enough to wrap on a phone screen when it is shown", 3 * H, mover="alpha-build", next="alpha-build: build it")
item(2, "[work] main decision with a title long enough to wrap on a phone screen when it is shown", 6 * D, needs=["decision"], ask=ASK.format(q="ship the main thing"), next="ada: decide")
item(3, "[work] main second decision", 1 * H, needs=["decision"], ask=ASK.format(q="ship the second thing"), next="ada: decide")
item(4, "[work] main blocked", 2 * D, after=["a1"], next="alpha-build: continue once a1 is done")
(T / "store/a/7.json").write_text(json.dumps({"id": "7", "subject": "[work] main shipped", "description": "- A fixture item.", "status": "completed", "updated": now - 2 * D, "state_updated": now - 2 * D,
                                              "confirmed": now - 2 * D, "metadata": {"owner": "alpha-build", "project": "projects/alpha", "outcome": "done", "reason": "the thing shipped", "needs": []}}))
item(6, "[work] main step", 5 * H, state="your-step", step="run the deploy command", owner_step="run the deploy command", next="run the deploy command")
CLICKS = ["Open GitHub, org settings", "Click GitHub Apps", "Open the app, Permissions", "Check that `Repository contents` reads read-only, then save"]      # a click path: a summary line, then one line per click (one has a value to check in backticks, no command)
item(8, "[work] main click path", 4 * H, state="your-step", step="Open GitHub, org settings (+3 more)", owner_step="Open GitHub, org settings (+3 more)", next="\n".join(["Open GitHub, org settings (+3 more)", *CLICKS]))
(T / "store/next-id").write_text("100"); (T / "store/anchors.json").write_text("{}")
git = lambda *a: subprocess.run(["git", "-C", f"{tmp}/store", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)
git("init", "-q"); git("add", "-A"); git("commit", "-q", "-m", "fixture")
sys.path.insert(0, STACK); logging.disable(logging.INFO)
from stackshot.web import all_boards as _ab, all_boards_view as _view, home_rows as _rows
from stackshot.web.routes import my_boards as _mb, my_boards_links as _mbl

from stackshot.service import landed as _ldsvc
_ldsvc.record("a7", now - 2 * D, "done", by="alpha-build", project="projects/alpha")      # an agent's close he has not cleared: the Closed review's New section draws a row for it, this board's and (copied) the other's

fails = []; ran = []
SHARD = sys.argv[1] if len(sys.argv) > 1 else ""
JOBS = 4
SHARDS = [f"{part}-light-{width}" for part in ("panel", "nav", "page") for width in (390, 1280)] + ["page-dark-390", "page-dark-1280", "canvas"]      # the long ones first: they are started in this order


LOGO_LOADED = "() => { const i = document.querySelector('header.top img.logo'); return !!i && i.complete && i.naturalWidth > 0 }"      # a logo that did not load is a broken-image icon: complete, with no width


def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""), flush=True)


def posted(n, secs=5):
    """wait until the server has recorded n posts (up to `secs` seconds); the checks that follow say what is missing"""
    for _ in range(int(secs * 20)):
        if len([a for a in ASKED if a[0] == "POST"]) >= n: return True
        time.sleep(0.05)
    return False


def board_rows(name, agents=0, waiting=0):
    """The rows this board draws, as another board's server would draw them (its own words in them); `agents` and `waiting`: that many rows of the kind, a long list."""
    d = json.loads(json.dumps(_rows.read("")).replace("main ", name + " "))
    for k, n in (("agents", agents), ("waiting", waiting)):
        if n:
            d["lists"][k] = (d["lists"][k] * n)[:n]; d["counts"][k] = n
    return d


EMPTY = {"v": _rows.VERSION, "prefix": "", "new": 0, "counts": {k: 0 for k in _rows.LISTS + (_rows.CLOSED,)}, "lists": {k: [] for k in _rows.LISTS + (_rows.CLOSED,)}}
READS = [_ab.Read("main", "main", "ok", board_rows("main")),
         _ab.Read("barn", "barn", "ok", board_rows("barn", agents=12, waiting=3)),
         _ab.Read(LONG, LONG, "ok", EMPTY),
         _ab.Read("slow", "slow", _ab.SLOW), _ab.Read("away", "away", _ab.AWAY)]
OWN = {"main"}
_mb._own = lambda name: name in OWN      # this check's server is the board "main": the rest are placed as boards it does not serve
_mb.enabled = _mbl.enabled = lambda: True      # and it offers the sign-in, as a signed-in member's server does: the page has the title's Log out menu, not the bare link at the bottom
page = _mb.with_account(_mb.page(tuple((r.id, r.name) for r in READS), member=True, reads=READS), "ada@example.invalid")      # the app puts the signed-in person's address in on the way out (app.py _board_menu)
page_one = _mb.with_account(_mb.page(tuple((r.id, r.name) for r in READS), member=True, reads=READS[:1], scope=("main",)), "ada@example.invalid")      # `/?board=main`: the same renderer, one board
def shell_page(path, query):
    """The page of a shell view as the server draws it for the scope the query names: `/` and `/closed`, every board (no `board=`) or the named subset, in the file's order."""
    from urllib.parse import parse_qs
    names = [n for v in parse_qs(query).get("board", []) for n in v.split(",") if n]
    scope = tuple(r.name for r in READS if r.name in names)
    return _mb.with_account(_mb.page(tuple((r.id, r.name) for r in READS), member=True, reads=[r for r in READS if r.name in scope] if scope else READS, scope=scope, closed=(path == "/closed")), "ada@example.invalid")


def search_page(query):
    """The results page the server draws at `/search?board=main&q=...` (ui/search.py), as the route hands it out in the shell: the header's chips with this board marked, each hit's link written as its address in the shell."""
    from starlette.datastructures import QueryParams
    from stackshot.web import ui as _ui
    from stackshot.web.ui import render as _R, search as _S
    q = QueryParams(query)
    html = _S.results_html(_R.Board(str(T / "store")), str(q.get("q") or ""), q, chips=_view.chips([r.name for r in READS], _mbl._scope_href, ("main",)))
    return _mb.with_account(_view.item_links(html, "main", _ui.PREFIX), "ada@example.invalid")


def run_shard(name):
    r = subprocess.run([sys.executable, os.path.abspath(__file__), name], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
    said, mark, tail = r.stdout.rpartition("\nRESULT ")
    return name, r.returncode, said if mark else r.stdout, json.loads(tail) if mark else None


if not SHARD:
    check("the page is drawn for the made-up boards (the grey ones their own section, the others in the states)", all(f'id="board-{r.name}"' in page for r in READS[3:]) and all(f'id="{i}"' in page for i in ("your-move", "agents-at-work", "queued-release", "waiting-list")))
    check("the rows are the board's own: decision cards, a step with its Done, in this board and in the other", page.count('class="hanswer" data-cards') >= 4 and page.count("hanswer hstep") >= 2, page.count("hanswer"))
    SHOTS_DIR = pathlib.Path(SHOTS) if SHOTS else None
    if SHOTS_DIR:
        SHOTS_DIR.mkdir(parents=True, exist_ok=True)
        (SHOTS_DIR / "all.html").write_text(page, encoding="utf-8")
        (SHOTS_DIR / "shot.html").write_text(page.replace('name="token" value=""', 'name="token" value="shot"'), encoding="utf-8")
        (SHOTS_DIR / "scope.html").write_text(page_one.replace('name="token" value=""', 'name="token" value="shot"'), encoding="utf-8")
    from concurrent.futures import ThreadPoolExecutor
    total, failed, grounds = len(ran), len(fails), {}
    with ThreadPoolExecutor(JOBS) as pool:
        for name, rc, said, res in pool.map(run_shard, SHARDS):
            if said.strip(): print(said.strip("\n"), flush=True)
            if res is None or rc != bool(res["failed"]):
                failed += 1; print(f"FAIL shard {name} did not finish: exit {rc}", flush=True)
            if res is not None:
                total += res["ran"]; failed += res["failed"]
                for scheme, seen in res["grounds"].items(): grounds.setdefault(scheme, set()).update(seen)
    total += 1
    if not (grounds.get("light") and grounds.get("dark") and not grounds["light"] & grounds["dark"]):
        failed += 1; print(f"FAIL the page's ground differs between light and dark: {grounds}", flush=True)
    print(("ok" if not failed else "FAILED") + f": all-boards check, {total} checks" + (f", {failed} failed" if failed else "")); sys.stdout.flush(); os._exit(1 if failed else 0)

# the server the browser opens: the page, the token routes of this board and of the other, the answer's post
import http.server, threading
ASKED = []      # (method, path) of every request but the page and its icons
HOME = [page]      # the page at `/`
DRAWN = {}      # path -> a page drawn by the real renderer, served in place of the stand-ins below


class H1(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def _send(self, code, body, ctype="application/json"):
        data = body.encode("utf-8"); self.send_response(code); self.send_header("Content-Type", ctype); self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)

    def do_GET(self):
        path = self.path.split("?")[0]
        m = re.fullmatch(r"/\?board=([^&]+)&canvas=(\d+)", self.path)
        if m:      # where a canvas line leads: a stand-in that says which board's canvas was opened
            return self._send(200, f'<!doctype html><title>canvas</title><p id="opened">{m[1]} canvas {m[2]}</p>', "text/html; charset=utf-8")
        if path in DRAWN:
            return self._send(200, DRAWN[path], "text/html; charset=utf-8")
        icon = _look_assets.asset(self.path)      # the logo beside the title: the real icon file, as the board's route serves it
        if icon is not None:
            self.send_response(200); self.send_header("Content-Type", icon[0]); self.send_header("Content-Length", str(len(icon[1]))); self.end_headers(); self.wfile.write(icon[1]); return
        if path.endswith("/answer-tokens"):
            ASKED.append(("GET", self.path))
            ids = [x for x in (re.search(r"ids=([^&]*)", self.path) or [0, ""])[1].replace("%2C", ",").split(",") if x]
            return self._send(200, json.dumps({g: "tok-" + g for g in ids}))
        m = re.fullmatch(r"(?:/(barn))?/items/(a\d+)/brief", path)
        if m:      # the panel's fetch of an item's brief: the article of the board the address names, drawn with that board's own root-relative addresses
            ASKED.append(("GET", self.path)); b = m.group(1) or "main"
            # the read that follows a send (?sent=<code>) is what the board draws: the notice of the recorded answer, and the answer's box again when the item still asks (here: any item of side; main's step is finished by its Done)
            sent = '<div class="bsent" data-ok="1"><p class="isent ok">Sent</p></div>' if "sent=" in self.path else ""
            asks = '<form class="ianswer" method="post" action="/items/%s/answer"></form>' % m.group(2) if sent and b == "barn" else ""
            return self._send(200, f'<article class="bitem" data-fp="{b}-{m.group(2)}"><div class="bbody">{sent}<h1 id="brief-title">{b} item {m.group(2)}</h1>'
                                   f'<a class="inlink" href="/items/{m.group(2)}/files">files</a>'
                                   + ("" if m.group(2) in ("a900", "a901") else f'<a class="rel" href="/items/a900">related</a><a class="abs" href="{URL}{"barn/" if b == "barn" else ""}items/a901">related</a>')
                                   + f'<form class="plain" method="post" action="/items/{m.group(2)}/answer"></form>{asks}</div></article>', "text/html; charset=utf-8")
        if self.path == "/?board=main":
            return self._send(200, page_one, "text/html; charset=utf-8")
        if path == "/search":      # a search of this board (the shell names it: `?board=main`)
            return self._send(200, search_page(self.path.partition("?")[2]), "text/html; charset=utf-8")
        if path == "/closed" or (path == "/" and "board=" in self.path):      # the shell's other views: the Closed review and any scope of the home, drawn by the real renderer for the scope the address names
            return self._send(200, shell_page(path, self.path.partition("?")[2]), "text/html; charset=utf-8")
        if path == "/":
            return self._send(200, HOME[0], "text/html; charset=utf-8")
        self._send(404, "")

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0); body = self.rfile.read(n).decode("utf-8")
        ASKED.append(("POST", self.path, body))
        self._send(200, json.dumps({"sent": "done" if "act=done" in body else "decision"}))


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H1)
threading.Thread(target=srv.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{srv.server_address[1]}/"

GEOM = r"""() => { const vw = document.documentElement.clientWidth, out = [];
  for (const e of document.querySelectorAll('.irow, #boards>section, .bchips, nav.hcards, .bhead')) { const r = e.getBoundingClientRect(); if (r.width && (r.left < -0.5 || r.right > vw + 0.5)) out.push(e.className + ':' + Math.round(r.left) + '-' + Math.round(r.right)); }
  const cards = document.querySelector('nav.hcards'), chips = document.querySelector('nav.bchips'), first = document.querySelector('#boards>section');
  const after = (a, b) => !!(a && b && (a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING));
  return {vw, sw: document.documentElement.scrollWidth, outside: out, order: after(cards, chips) && after(chips, first) || (!!cards && after(cards, first)), bg: getComputedStyle(document.body).backgroundColor}; }"""
# The Closed review's section cards. FOLD_SET folds the section `sid` the way the page stores it (`stackshot.fold.<data-fold>` = '0') and asks, through PAD_INIT, for a 1600px spacer above the
# sections on `/`, so the section is off screen at load; FOLD_CLEAR undoes both. SECTION reads the page's address and the section's state and box (in view: its box meets the window).
FOLD_SET = r"""(sid) => { const d = document.getElementById(sid).querySelector(':scope>details.fold'); localStorage.setItem('stackshot.fold.' + d.getAttribute('data-fold'), '0'); localStorage.setItem('ss.test.pad', '1') }"""
FOLD_CLEAR = r"""() => { for (const k of Object.keys(localStorage)) if (k.startsWith('stackshot.fold.') || k === 'ss.test.pad') localStorage.removeItem(k) }"""
PAD_INIT = r"""document.addEventListener('DOMContentLoaded', () => { try { if (location.pathname === '/' && localStorage.getItem('ss.test.pad')) { const b = document.getElementById('boards'), d = document.createElement('div'); d.style.height = '1600px'; b.parentNode.insertBefore(d, b) } } catch (e) {} })"""
SECTION = r"""(sid) => { const s = document.getElementById(sid), r = s && s.getBoundingClientRect(), d = s && s.querySelector(':scope>details.fold'); return {path: location.pathname, search: location.search, hash: location.hash, found: !!s, open: !!(d && d.open), inView: !!r && r.top < innerHeight && r.bottom > 0, top: r ? Math.round(r.top) : null, bottom: r ? Math.round(r.bottom) : null, vh: innerHeight} }"""
SIDE = r"""() => { const s = document.querySelector('details.fold[data-fold="home.agents-at-work.barn"]'), more = s.querySelectorAll('details.more');
  return {more: more.length, summaries: [...more].map(m => m.querySelector('summary').textContent.trim()), shown: [...document.querySelectorAll('details.fold[data-fold$=".barn"]')].map(d => d.querySelectorAll(':scope > ul > li.irow').length)}; }"""
# the nesting: every state and board heading, folded and open. The reference is the markup the home page draws for a state (ui/render_chrome.py state_fold) and for a scope group (ui/groups.py fold_block), put in the same page.
HEADS = r"""() => {
  const REF = '<section id="refsec"><details class="fold" open><summary><h2>Ref <span class="count">0</span></h2></summary></details></section><details id="refsub" class="fold sfold hscope" open><summary><h3 class="iscope">Ref <span class="count">0</span></h3></summary></details>';
  const holder = document.createElement('div'); holder.id = 'refbox'; holder.innerHTML = REF; document.querySelector('main').appendChild(holder);
  const w = e => parseInt(getComputedStyle(e).fontWeight, 10), pe = (h, o, d) => { d.open = o; return getComputedStyle(h, '::before').content };
  const ref2 = holder.querySelector('h2'), ref3 = holder.querySelector('h3'), out = {states: [], subs: [], ref: [w(ref2), w(ref3)], parents: [], sums: [], refchev: [pe(ref2, false, ref2.closest('details')), pe(ref2, true, ref2.closest('details'))]};
  for (const sec of document.querySelectorAll('#boards>section')) {
    const d = sec.querySelector(':scope>details.fold'); if (!d) continue; const h = d.querySelector(':scope>summary>h2'); const was = d.open;
    const subs = [...d.querySelectorAll(':scope>details.sfold')];
    out.states.push({id: sec.id, h2: !!h, shut: h && pe(h, false, d), open: h && pe(h, true, d), weight: h && w(h), count: h && parseInt(h.querySelector('.count').textContent, 10), subs: subs.length});
    out.sums.push([sec.id, h && (parseInt(h.querySelector('.count').textContent, 10) || 0), subs.reduce((a, x) => a + parseInt(x.querySelector('summary>h3 .count').textContent, 10), 0)]);
    d.open = true;
    for (const x of subs) { const h3 = x.querySelector(':scope>summary>h3.iscope'), wasx = x.open; out.subs.push({key: x.getAttribute('data-fold'), h3: !!h3, shut: h3 && pe(h3, false, x), open: h3 && pe(h3, true, x), weight: h3 && w(h3)}); x.open = wasx; }
    d.open = was;
  }
  out.parents = [document.getElementById('boards').parentElement.id, [...document.querySelectorAll('#boards>section')].map(e => e.id), document.querySelectorAll('#boards details.sfold').length, [...document.querySelectorAll('#boards details.sfold')].filter(x => !x.parentElement.matches('section[id]>details.fold')).length];
  holder.remove(); return out; }"""
PAIR = r"""() => { const o = {}, s = {}; let side_n = 0, tabbed = 0, marked = 0;
  document.querySelectorAll('li.irow.hrow a.ir-link').forEach(a => { const h = a.getAttribute('href'), li = a.closest('li'); let m;
    if ((m = /^\/main\/items\/(a\d+)$/.exec(h))) o[m[1]] = h;
    else if ((m = /^\/barn\/items\/(a\d+)$/.exec(h))) { s[m[1]] = h; side_n++; if (a.hasAttribute('target')) tabbed++; if (li.getAttribute('data-bd') === 'barn') marked++; } });
  return {both: Object.keys(o).filter(k => k in s), side_n, tabbed, marked}; }"""
# the panel's key matcher on made-up rows: the other board's good row, a link that names another board, a longer path, an own row
KEYS = r"""() => { const t = (bd, href) => { const li = document.createElement('li'); li.className = 'irow hrow'; if (bd) li.setAttribute('data-bd', bd); li.innerHTML = '<a class="ir-link" href="' + href + '">x</a>'; document.body.appendChild(li); const r = window.ssBrief.takes(li.firstChild); li.remove(); return r; };
  return [t('barn', '/barn/items/a1'), t('barn', '/other/items/a1'), t('', '/x/y/items/a1'), t('', '/items/a1'), t('barn', '/?board=barn&item=barn/a1'), t('barn', '/?board=other&item=other/a1'), t('', '/?board=main&item=a1'), t('', '/?board=main&item=x/y/a1'), t('barn', '/?item=barn/a1'), t('barn', '/?item=other/a1'), t('', '/?item=a1'), t('', '/?item=x/y/a1'), t('', '/?item=barn/a1'), t('', '/?item=main/a1'), t('', '/?item=main/x/a1'), t('', '/main/items/a1'), t('', '/barn/items/a1')]; }"""
# the hosting app's click rule, registered before the page's own scripts: a plain click on an item link without a target goes to the item's page (recorded here), unless the click was already taken
SHELL = r"""window.__shell = []; document.addEventListener('click', e => { if (e.defaultPrevented || e.button !== 0 || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return; const a = e.target.closest && e.target.closest('a[href]');
  if (!a || (a.target && a.target !== '_self') || a.hasAttribute('download') || a.origin !== location.origin || !a.pathname.includes('/items/')) return; e.preventDefault(); window.__shell.push(a.pathname) })"""
OFF = r"""() => [...document.querySelectorAll('section.bsec.off')].map(s => ({id: s.id, count: s.querySelectorAll('.count').length, rows: s.querySelectorAll('li').length, why: (s.querySelector('p.why') || {}).textContent || ''}))"""
grounds = {}


def live_case(br):
    """A change elsewhere is drawn row by row while a note is half written: the other rows change at once, the typed row keeps its node, text and focus, and the notice shows only while the typed row itself has changed."""
    import re
    url = URL + "?board=main"
    cur = {"html": page_one, "v": 0}
    ctx = br.new_context(viewport={"width": 1280, "height": 600}); pg = ctx.new_page()
    pg.add_init_script("window.EventSource = function () { window.__es = this; this.addEventListener = function () {}; this.close = function () {} }")
    pg.route(lambda u: u == url, lambda r: r.fulfill(status=200, content_type="text/html; charset=utf-8", body=cur["html"]))
    pg.goto(url); pg.wait_for_selector("#boards li[id] form.hanswer:not([hidden]) textarea", timeout=8000); pg.wait_for_timeout(300)
    typed = pg.evaluate("() => document.querySelector('#boards li[id] form.hanswer:not([hidden]) textarea').closest('li[id]').id")
    other = pg.evaluate("(t) => [...document.querySelectorAll('#boards li[id]')].find(l => l.id !== t && l.querySelector('.hgoal')).id", typed)

    def change(rid, word):
        """The server's next copy of the page: row `rid` with `word` in its title, under a new fingerprint."""
        h = cur["html"]; at = h.index(f'id="{rid}"'); g = h.index(">", h.index('class="hgoal', at)) + 1
        cur["v"] += 1
        h = h[:g] + word + " " + h[g:]
        cur["html"] = re.sub(r'(<meta name="stackshot-landing" content=")[^"]*', rf"\g<1>live{cur['v']}", h)
        pg.evaluate("(v) => window.__es.onmessage({data: JSON.stringify({v})})", f"live{cur['v']}")
        pg.wait_for_timeout(700)

    field = f"[id='{typed}'] form.hanswer textarea"
    pg.fill(field, "half a note"); pg.focus(field)
    pg.evaluate("(t) => { window.__row = document.getElementById(t); window.__same = [...document.querySelectorAll('#boards li[id]')]; window.scrollTo(0, 120) }", typed)
    y = pg.evaluate("window.scrollY")
    change(other, "REDRAWN")
    got = pg.evaluate("""([t, o]) => ({other: document.getElementById(o).textContent.includes('REDRAWN'), notice: !document.getElementById('conn').hidden, row: document.getElementById(t) === window.__row,
        text: document.getElementById(t).querySelector('form.hanswer textarea').value, focus: document.getElementById(t).contains(document.activeElement), y: window.scrollY,
        kept: window.__same.filter(l => l.id !== o).every(l => l.isConnected)})""", [typed, other])
    check("live: a changed row is drawn at once while a note is half written elsewhere, with no notice", got["other"] and not got["notice"], got)
    check("live: the typed row keeps its node, text and focus, the scroll stays, and unchanged rows are not redrawn", got["row"] and got["text"] == "half a note" and got["focus"] and got["y"] == y and got["kept"], (got, y))
    change(typed, "MINE")
    got = pg.evaluate("(t) => [!document.getElementById('conn').hidden, document.getElementById(t).textContent.includes('MINE'), document.getElementById(t).querySelector('form.hanswer textarea').value]", typed)
    check("live: a change to the typed row itself waits, with the notice, and the text stays", got == [True, False, "half a note"], got)
    pg.fill(field, ""); pg.evaluate("document.activeElement.blur()"); pg.wait_for_timeout(700)
    got = pg.evaluate("(t) => [!document.getElementById('conn').hidden, document.getElementById(t).textContent.includes('MINE')]", typed)
    check("live: leaving the row draws it and takes the notice away, with no reload", got == [False, True], got)
    ctx.close()


def finish():
    """a shard's end: its counts and the grounds it saw, on the last line, for the run that started it"""
    print("\nRESULT " + json.dumps({"ran": len(ran), "failed": len(fails), "grounds": {k: sorted(v) for k, v in grounds.items()}}), flush=True); os._exit(1 if fails else 0)


from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    try: br = p.chromium.launch()
    except Exception as e:
        print(f"no browser: {str(e).splitlines()[0][:200]}\n  install it once: uvx playwright@1.63.0 install chromium"); sys.exit(1)
    if SHARD == "page-light-1280":
        live_case(br)
    if SHARD != "canvas":
        part, scheme, width = SHARD.split("-"); width = int(width); phone = width == 390
        tag = f"{width} px, {scheme}"
        ctx = br.new_context(viewport={"width": width, "height": 800}, color_scheme=scheme, **({"has_touch": True, "is_mobile": True} if phone else {})); pg = ctx.new_page(); errs = []; pg.add_init_script(PAD_INIT); pg.add_init_script(SHELL)
        pg.on("pageerror", lambda e, errs=errs: errs.append(str(e)))
        if part == "page":
            ASKED.clear(); pg.goto(URL); pg.wait_for_timeout(500)
            g = pg.evaluate(GEOM)
            check(f"{tag}: the page does not scroll sideways", g["sw"] <= g["vw"] + 0.5, (g["sw"], g["vw"]))
            check(f"{tag}: every row, section, header card and chip lies inside the window", not g["outside"], g["outside"][:5])
            check(f"{tag}: the header cards come first, then the states", g["order"])
            hd = pg.evaluate(HEADS)
            STATES = ["your-move", "agents-at-work", "queued-release", "waiting-list"]
            check(f"{tag}: #boards sits directly in the page's main", hd["parents"][0] == "top", hd["parents"])
            check(f"{tag}: #boards' section children are the four states then the grey boards, and every board sub-section sits directly in a state's fold", [i for i in hd["parents"][1] if not i.startswith("board-")] == STATES and hd["parents"][3] == 0 and hd["parents"][2] >= 3, hd["parents"])
            check(f"{tag}: every state heading is an h2 with a chevron that differs between folded and open, and the same weight as the home page's heading",
                  [x["id"] for x in hd["states"]] == STATES and all(x["h2"] and x["shut"] and x["open"] and x["shut"] != x["open"] and x["weight"] >= hd["ref"][0] for x in hd["states"]), hd["states"])
            check(f"{tag}: every board sub-heading is an h3.iscope with a chevron that differs between folded and open, no lighter than a scope group's heading on the home page", len(hd["subs"]) >= 3 and all(x["h3"] and x["shut"] and x["open"] and x["shut"] != x["open"] and x["weight"] >= hd["ref"][1] for x in hd["subs"]), hd["subs"])
            check(f"{tag}: the home page's own heading, put in this page, shows a chevron too (so the two checks above are not vacuous)", hd["refchev"][0] and hd["refchev"][1] and hd["refchev"][0] != hd["refchev"][1] and hd["ref"][0] >= 600, (hd["refchev"], hd["ref"]))
            check(f"{tag}: a state's count is the sum of its boards' counts", all(a == b for _i, a, b in hd["sums"]) and all(a > 0 for _i, a, _b in hd["sums"] if _i != "queued-release") and hd["sums"][2][1] == 0, hd["sums"])
            so = pg.evaluate("() => ({forms: [...document.querySelectorAll('form[action=\"/ui/logout\"]')].map(f => !!f.closest('header.top')), links: document.querySelectorAll('a[href*=logout]').length})")
            check(f"{tag}: no sign-out control of the page's own (no form[action=/ui/logout], no a[href*=logout]; the sala app's account popup has it)", so["forms"] == [] and so["links"] == 0, so)
            SUB = "() => { const s = e => { const c = getComputedStyle(e); return {fw: c.fontWeight, tt: c.textTransform, ls: c.letterSpacing, color: c.color, rule: c.borderBottomColor, fs: parseFloat(c.fontSize)} }; return {st: s(document.querySelector('#boards>section>details.fold>summary>h2')), sub: s(document.querySelector('#boards details.sfold>summary>h3'))} }"
            sty = pg.evaluate(SUB)
            grounds.setdefault(scheme, set()).add(g["bg"])
            chip = pg.evaluate("() => [...document.querySelectorAll('nav.bchips a')].map(a => [a.getAttribute('href'), a.textContent, a.hasAttribute('aria-current')])")
            check(f"{tag}: the chips are links, all first and marked", chip[0] == ["/", "all", True] and [c[0] for c in chip[1:3]] == ["/?board=main", "/?board=barn"] and sum(1 for c in chip if c[2]) == 1, chip)
            ACC = """() => { const lum = c => { const m = c.match(/[\\d.]+/g).map(Number).slice(0, 3).map(v => { v /= 255; return v <= .03928 ? v / 12.92 : Math.pow((v + .055) / 1.055, 2.4); }); return .2126 * m[0] + .7152 * m[1] + .0722 * m[2]; };
              const h = document.querySelector('header.top'), n = h.querySelector('p.acct-n'), a = n && n.querySelector('a'), r = n && n.getBoundingClientRect(), c = a && getComputedStyle(a), g = lum(getComputedStyle(h).backgroundColor), f = a && lum(c.color);
              return {title: document.title, name: n ? n.textContent.trim() : '', link: a ? a.getAttribute('href') : null, color: c ? c.color : '', bodyColor: getComputedStyle(document.body).color, contrast: a ? (Math.max(f, g) + .05) / (Math.min(f, g) + .05) : 0, left: r ? r.left : -1, right: r ? r.right : -1, vw: document.documentElement.clientWidth,
                emails: (h.innerText.match(/[^\\s@:]+@[^\\s@]+/g) || []), tags: h.querySelectorAll('.btag').length, board: [...document.querySelectorAll('nav.bchips a')].some(a => h.querySelector('.site').textContent.includes(a.textContent) && a.textContent !== 'all' ),
                menus: h.querySelectorAll('details.bsw, summary, .bmenu').length, checks: h.querySelectorAll('.bmc').length, arrow: h.textContent.includes('\\u25be')}; }"""
            sel = pg.evaluate(ACC)
            check(f"{tag}: the title is `stackshot: <name>` in one link to / and nothing else (the tab says the same), in the page's text color (not the accent) at 4.5:1 or more, whole inside the window, no board name, no tag, no address, no menu, no triangle", re.fullmatch(r"stackshot: [^@]+", sel["name"]) is not None and sel["title"] == sel["name"] and sel["link"] == "/" and sel["color"] == sel["bodyColor"] and sel["contrast"] >= 4.5 and sel["left"] >= -0.5 and sel["right"] <= sel["vw"] + 0.5 and not sel["emails"] and not sel["tags"] and not sel["board"] and not sel["arrow"] and not sel["checks"] and not sel["menus"], sel)
            GONE = "() => ({theme: document.querySelectorAll('#theme, .theme').length, logout: document.querySelectorAll('#logout-open, #logout-dialog, .lbtn').length, lang: document.querySelectorAll('#panel-lang, .plg').length, panel: document.querySelectorAll('header.top #panel-open').length, title: document.querySelector('p.acct-n').getBoundingClientRect().right, pbtn: document.querySelector('#panel-open').getBoundingClientRect().left, inside: document.querySelector('#panel-open').getBoundingClientRect().right <= document.documentElement.clientWidth + 0.5})"
            gone = pg.evaluate(GONE)
            check(f"{tag}: the header's icon group holds the panel button alone: no theme button, no Log out button or dialog, no language switch (the sala app's account popup has them), the button inside the window and clear of the title", gone["theme"] == 0 and gone["logout"] == 0 and gone["lang"] == 0 and gone["panel"] == 1 and gone["inside"] and gone["title"] <= gone["pbtn"] + 0.5, gone)
            url0 = pg.url
            # the tokens: this board's forms ask this server, another board's ask its own address
            asked = [a[1] for a in ASKED if a[0] == "GET"]
            check(f"{tag}: the forms of this board ask /answer-tokens and the forms of side ask /barn/answer-tokens", any(a.startswith("/answer-tokens") for a in asked) and any(a.startswith("/barn/answer-tokens") for a in asked) and not any(a.startswith("/main/") for a in asked), asked)
            shown = pg.evaluate("() => ({main: document.querySelectorAll('details[data-fold$=\".main\"] form.hanswer:not([hidden])').length, barn: document.querySelectorAll('details[data-fold$=\".barn\"] form.hanswer:not([hidden])').length, hidden: document.querySelectorAll('form.hanswer[hidden]').length})")
            check(f"{tag}: every form is shown once its board's token came (no form stays hidden)", shown["main"] >= 3 and shown["barn"] >= 3 and shown["hidden"] == 0, shown)
            # a step that holds a click path: numbered lines, no command template, and the Done help a tooltip that a click opens
            CP = "() => { const a = document.querySelector('details[data-fold$=\".main\"] a[href=\"/main/items/a8\"]'), li = a && a.closest('li'); if (!li) return null; const ol = li.querySelector('ol.stepol'), items = ol ? [...ol.querySelectorAll(':scope>li')] : [], r = ol && ol.getBoundingClientRect(), pop = li.querySelector('.xp-pop'), b = li.querySelector('.xp-b'); return {ol: !!ol, lines: items.map(x => x.textContent.trim()), tops: items.map(x => Math.round(x.getBoundingClientRect().top)), markers: ol ? getComputedStyle(items[0] || ol).listStyleType : '', text: li.innerText, copy: li.querySelectorAll('button.copy, .copy').length, pop: !!pop, hidden: !!pop && (pop.hidden || getComputedStyle(pop).display === 'none'), help_in_text: li.innerText.includes('Finishes the step'), b: !!b, inside: !!r && r.left >= -0.5 && r.right <= document.documentElement.clientWidth + 0.5} }"
            pg.evaluate("() => { window.__foldsWere = [...document.querySelectorAll('details.fold')].map(d => d.open); document.querySelectorAll('details.fold').forEach(d => d.open = true) }")      # the folds the block opens are put back as they were below
            cp = pg.evaluate(CP)
            check(f"{tag}: the click path row is found in this board's Your move", cp is not None, cp)
            if cp:
                check(f"{tag}: the click path is one numbered list, one line each (the summary's words are no line), each line below the one before, inside the window",
                      cp["ol"] and len(cp["lines"]) == 4 and cp["lines"][0].startswith("Open GitHub, org settings") and "(+3 more)" not in " ".join(cp["lines"]) and cp["tops"] == sorted(set(cp["tops"])) and cp["inside"] and cp["markers"] != "none", cp)
                check(f"{tag}: no command template on a click path (no `set the command below to`, no `command below`) and no stray Copy control, the backticked value kept as it is",
                      "set the command below to" not in cp["text"].lower() and "command below" not in cp["text"].lower() and cp["copy"] == 0 and "Repository contents" in cp["text"], cp)
                check(f"{tag}: the Done help is a tooltip: it is there, hidden, and not in the row's text", cp["pop"] and cp["b"] and cp["hidden"] and not cp["help_in_text"], cp)
                if cp["b"]:
                    pg.evaluate("() => document.querySelector('details[data-fold$=\".main\"] a[href=\"/main/items/a8\"]').closest('li').querySelector('.xp-b').scrollIntoView({block: 'center'})")
                    pg.click("details[data-fold$='.main'] a[href='/main/items/a8'] >> xpath=ancestor::li[1] >> .xp-b"); pg.wait_for_timeout(80)
                    tip = pg.evaluate("() => { const p = document.querySelector('details[data-fold$=\".main\"] a[href=\"/main/items/a8\"]').closest('li').querySelector('.xp-pop'), r = p.getBoundingClientRect(); return {shown: !p.hidden && getComputedStyle(p).display !== 'none', text: p.textContent.trim(), inside: r.left >= -0.5 && r.right <= document.documentElement.clientWidth + 0.5, absolute: ['absolute', 'fixed'].includes(getComputedStyle(p).position)} }")
                    check(f"{tag}: a click on the help's `?` shows it as a tooltip, inside the window and out of the text's flow, and a second click hides it again", tip["shown"] and tip["text"].startswith("Finishes the step") and tip["inside"] and tip["absolute"], tip)
                    pg.click("details[data-fold$='.main'] a[href='/main/items/a8'] >> xpath=ancestor::li[1] >> .xp-b"); pg.wait_for_timeout(80)
                    check(f"{tag}: a second click on the help's `?` hides it again", pg.evaluate("() => { const p = document.querySelector('details[data-fold$=\".main\"] a[href=\"/main/items/a8\"]').closest('li').querySelector('.xp-pop'); return p.hidden || getComputedStyle(p).display === 'none' }"))
            pg.evaluate("() => { const w = window.__foldsWere || []; document.querySelectorAll('details.fold').forEach((d, i) => { d.open = !!w[i] }); delete window.__foldsWere }")
            pg.evaluate("() => { document.activeElement && document.activeElement.blur(); window.scrollTo(0, 0) }"); pg.wait_for_timeout(80)      # the checks above scrolled the page to the row: the chips row's checks below measure from the top, as before
            xp = pg.evaluate("() => { const b = document.querySelector('nav.bchips .xp-b'), h = document.querySelector('header.top'), s0 = document.querySelector('#boards>*'), r = b && b.getBoundingClientRect(), c = [...document.querySelectorAll('nav.bchips a.bchip')].pop().getBoundingClientRect(); return {in_row: !!b, tips: document.querySelectorAll('main .xp').length, same_line: !!r && Math.abs((r.top + r.bottom) / 2 - (c.top + c.bottom) / 2) < 20, gap: h && s0 ? s0.getBoundingClientRect().top - h.getBoundingClientRect().bottom : -1} }")
            check(f"{tag}: the totals `?` sits in the chips row on the line of the last chip (not alone at the right under a rule), and the boards follow the header with no empty row", xp["in_row"] and xp["same_line"] and 0 <= xp["gap"] <= 80, xp)
            pg.click("nav.bchips .xp-b"); pg.wait_for_timeout(80)
            o1 = pg.evaluate("() => !document.querySelector('nav.bchips .xp-pop').hidden")
            pg.click("nav.bchips .xp-b"); pg.wait_for_timeout(80)
            o2 = pg.evaluate("() => !document.querySelector('nav.bchips .xp-pop').hidden")
            pg.click("nav.bchips .xp-b"); pg.wait_for_timeout(80); pg.keyboard.press("Escape"); pg.wait_for_timeout(80)
            o3 = pg.evaluate("() => !document.querySelector('nav.bchips .xp-pop').hidden")
            check(f"{tag}: the `?` opens on a click, a second click closes it, and Escape closes it", o1 and not o2 and not o3, (o1, o2, o3))
            chipg = pg.evaluate("() => { const cs = [...document.querySelectorAll('nav.bchips a.bchip')], nav = document.querySelector('nav.bchips'), s0 = document.querySelector('#boards>*'), s1 = document.querySelector('#boards>section'), note = document.querySelector('#boards>.bdown'), xp = nav.querySelector('.xp-b'); return {note: !!note, under: note ? s1.getBoundingClientRect().top - note.getBoundingClientRect().bottom : 0, chips: cs.map(a => { const r = a.getBoundingClientRect(), g = document.createRange(); g.selectNodeContents(a); const t = g.getBoundingClientRect(); return {h: r.height, w: r.width, dy: (t.top + t.bottom) / 2 - (r.top + r.bottom) / 2, lh: parseFloat(getComputedStyle(a).lineHeight)} }), gap: s0.getBoundingClientRect().top - nav.getBoundingClientRect().bottom, xph: xp.getBoundingClientRect().height} }")
            one_line = [c for c in chipg["chips"] if c["h"] < 2 * c["lh"]]  # the 72-character board name wraps on a phone, and its chip is as tall as its lines
            hs = [c["h"] for c in one_line]
            check(f"{tag}: the one-line chips are one height, under 40 px and within 12 px of their line height (a 44 px `?` in the row does not stretch them)", len(one_line) >= 3 and max(hs) - min(hs) <= 1 and max(hs) < 40 and all(c["h"] <= c["lh"] + 12 for c in one_line), chipg)
            check(f"{tag}: every chip's label, a wrapped one too, is centred in its box, and the one-line chips are pills (wider than tall)", all(abs(c["dy"]) <= 1 for c in chipg["chips"]) and all(c["w"] > c["h"] for c in one_line), chipg)
            if phone: check(f"{tag}: the `?` is a 44 px target on a phone (so the chip height check is not vacuous)", chipg["xph"] >= 44, chipg)
            check(f"{tag}: no empty band under the chips row (the notice of the board that cannot be reached starts within 80 px of it, and the first state within 80 px of the notice: the home page's heading margin)", chipg["note"] and 0 <= chipg["gap"] <= 80 and 0 <= chipg["under"] <= 80, chipg)
            cl = pg.evaluate("() => { const c = [...document.querySelectorAll('nav.hcards a.hcard')]; const k = c[4]; return {n: c.length, href: k && k.getAttribute('href'), text: k && k.textContent} }")
            check(f"{tag}: five header cards, the fifth Closed: it counts every board and opens the review page, never an anchor", cl["n"] == 5 and cl["href"].startswith("/closed") and cl["text"].startswith("2"), cl)
            # fold headings as tap targets: on a touch screen a row of 44 px and a large arrow, on a desktop the heading's own size and no floor
            rows = pg.evaluate("() => { const ds = [...document.querySelectorAll('details.fold')], was = ds.map(d => d.open); ds.forEach(d => d.open = true); const out = [...document.querySelectorAll('details.fold>summary')].filter(s => s.getClientRects().length).map(s => { const h = s.querySelector('h2,h3'); return h && {tag: h.tagName, height: s.getBoundingClientRect().height, floor: parseFloat(getComputedStyle(s).minHeight) || 0, arrow: parseFloat(getComputedStyle(h, '::before').fontSize), text: parseFloat(getComputedStyle(h).fontSize)} }).filter(Boolean); ds.forEach((d, i) => d.open = was[i]); return out }")
            sized = [r for r in rows if (r["height"] >= 44 and r["arrow"] >= 22 if phone else r["floor"] == 0 and r["arrow"] == r["text"])]
            check(f"{tag}: every fold heading, h2 and h3, " + ("is 44 px high or more with an arrow of 22 px or more" if phone else "keeps its own arrow size and has no height floor"), {r["tag"] for r in rows} == {"H2", "H3"} and len(sized) == len(rows), rows[:6])
            # the chips row at every width it can have: the "?" stays on the line of the last chip
            lone = pg.evaluate("() => { const nav = document.querySelector('nav.bchips'), full = Math.floor(nav.getBoundingClientRect().width), bad = []; for (let w = 150; w <= full; w++) { nav.style.width = w + 'px'; const c = [...nav.querySelectorAll('a.bchip')].pop().getBoundingClientRect(), q = nav.querySelector('.xp-b').getBoundingClientRect(), m = (q.top + q.bottom) / 2; if (m < c.top || m > c.bottom || q.right > nav.getBoundingClientRect().right + 0.5) bad.push(w) } nav.style.width = ''; return bad }")
            check(f"{tag}: at every row width from 150 px up, the `?` sits beside the last chip and inside the row", not lone, (len(lone), lone[:8]))
            # a card opens its state
            pg.click("nav.hcards a[href='#agents-at-work']", force=True); pg.wait_for_timeout(150)
            op = pg.evaluate("() => { const sec = document.getElementById('agents-at-work'), d = sec.querySelector(':scope>details.fold'), r = sec.getBoundingClientRect(); return {open: d.open, top: r.top, subs: d.querySelectorAll(':scope>details.sfold').length} }")
            check(f"{tag}: a card opens its state (closed by default) with a sub-section per board that has rows in it, and brings it to the top of the window", op["open"] and op["subs"] == 2 and -2 <= op["top"] <= 400, op)
            pg.evaluate("() => document.querySelectorAll('details.fold[data-fold$=\".barn\"]').forEach(d => d.open = true)")
            s = pg.evaluate(SIDE)
            check(f"{tag}: side's long On agent list shows every row (12) and no 'Show N more' fold", s["more"] == 0 and not s["summaries"] and 12 in s["shown"], s)
            off = pg.evaluate(OFF)
            check(f"{tag}: a grey section shows its name and a reason, and no count or row", len(off) == 2 and all(o["count"] == 0 and o["rows"] == 0 and o["why"] for o in off), off)
            fold = "section#waiting-list > details.fold"
            was = pg.evaluate(f"() => document.querySelector('{fold}').open")
            pg.click(f"{fold} > summary", force=True); pg.wait_for_timeout(60)
            check(f"{tag}: a tap on a fold's summary toggles it", pg.evaluate(f"() => document.querySelector('{fold}').open") != was)
            pg.click(f"{fold} > summary", force=True); pg.wait_for_timeout(60)
            btns = [b for b in pg.query_selector_all("button.xp-b") if b.is_visible()]
            check(f"{tag}: the page has its '?' controls (the cards' note, each grey board, the rows')", len(btns) >= 3, len(btns))
            for b in btns[:3] + btns[-1:]:
                b.evaluate("e => e.scrollIntoView({block: 'center', behavior: 'instant'})"); b.click(force=True); pg.wait_for_timeout(60)
                pop = pg.evaluate("() => { const b = document.querySelector('button.xp-b[aria-expanded=true]'); if (!b) return null; const p = document.getElementById(b.getAttribute('aria-controls')), r = p.getBoundingClientRect(); return {hidden: p.hidden, w: r.width, left: r.left, right: r.right, vw: document.documentElement.clientWidth} }")
                check(f"{tag}: a click on '?' opens its explanation, inside the window", bool(pop) and not pop["hidden"] and pop["w"] > 0 and pop["left"] >= -0.5 and pop["right"] <= pop["vw"] + 0.5, pop)
                pg.keyboard.press("Escape"); pg.wait_for_timeout(60)
                check(f"{tag}: Escape closes the explanation", pg.evaluate("() => !document.querySelector('button.xp-b[aria-expanded=true]')"))
            check(f"{tag}: the all-boards page's logo beside the site title loads (no broken-image icon)", pg.evaluate(LOGO_LOADED))
            if SHOTS:
                pg.evaluate("() => window.scrollTo(0, 0)"); pg.screenshot(path=os.path.join(SHOTS, f"all-boards-{width}-{scheme}.png"), full_page=True)
            # an action on a row of another board: a note typed in the box of side's decision goes to /barn/..., to nobody else
            ASKED.clear()
            fsel = 'details[data-fold$=".barn"] form.hanswer[data-cards]'
            pg.evaluate("(s) => document.querySelector(s).scrollIntoView({block: 'center'})", fsel)
            pg.fill(fsel + " textarea", "a note for side"); pg.wait_for_timeout(100)
            check(f"{tag}: the Send of a row of another board takes the typed note", pg.evaluate("(s) => !document.querySelector(s + ' button.sendbtn').disabled", fsel))
            before = pg.evaluate("() => { window.__same = 1; return [location.href, Math.round(window.scrollY)] }")
            rid = pg.evaluate("(s) => document.querySelector(s).closest('li').id", fsel)      # the row that is answered, by its id
            ROWLINES = "(i) => { const r = document.getElementById(i); return r ? [r.querySelectorAll('.bsentline').length, r.classList.contains('sent'), !!r.querySelector('form.hanswer') && !r.querySelector('form.hanswer').hidden] : null }"
            pg.click(fsel + " button.sendbtn", force=True)
            posted(1)
            try: pg.wait_for_function("(i) => { const r = document.getElementById(i); return !!r && r.querySelectorAll('.bsentline').length === 1 }", arg=rid, timeout=5000)
            except Exception: pass      # the check below says what is missing
            try: pg.wait_for_function("(s) => { const i = document.querySelector(s + ' input[name=token]'), f = document.querySelector(s); return !!i && !!i.value && !f.hidden }", arg=fsel, timeout=5000)      # the row drawn again gets its token like any row
            except Exception: pass
            posts = [a for a in ASKED if a[0] == "POST"]
            check(f"{tag}: the note is posted once, to /barn/items/<id>/answer and no other address, with the note and the board's token", len(posts) == 1 and re.fullmatch(r"/barn/items/a\d+/answer", posts[0][1]) and "a+note+for+side" in posts[0][2] and "token=tok-a" in posts[0][2], posts)
            after = pg.evaluate("() => [location.href, Math.round(window.scrollY), window.__same === 1, !!document.querySelector('a.isentl')]"); line = pg.evaluate(ROWLINES, rid)
            check(f"{tag}: the answer is marked on the row, in place: same address and scroll, the document not reloaded, no ?sent= landing and no notice at the top",
                  bool(rid) and after[:3] == before + [True] and after[3] is False and "sent=" not in after[0], (rid, before, after))
            check(f"{tag}: the read after the send (the stub's, a crafted answer that still draws the item's box; the real server's case is brief_check's sc_inplace_again) says the item still asks, so its row has exactly one Sent line, is not dimmed, and its form is live", line == [1, False, True], (rid, line))
            # a second send from that row goes out, and the row still has one Sent line
            pg.evaluate("(i) => { window.__line = document.getElementById(i).querySelector('.bsentline') }", rid)
            pg.fill(fsel + " textarea", "a second note for side"); pg.wait_for_timeout(100)
            pg.click(fsel + " button.sendbtn", force=True)
            posted(2)
            try: pg.wait_for_function("(i) => { const l = document.getElementById(i).querySelector('.bsentline'); return !!l && l !== window.__line }", arg=rid, timeout=5000)
            except Exception: pass
            posts = [a for a in ASKED if a[0] == "POST"]; line = pg.evaluate(ROWLINES, rid)
            redrawn = pg.evaluate("(i) => { const l = document.getElementById(i).querySelector('.bsentline'); return !!l && l !== window.__line }", rid)      # the line is the one the second send drew, not the first one left in place
            check(f"{tag}: a second send from the row posts the second note to the same address, the page still where it was, one Sent line on the row",
                  len(posts) == 2 and posts[1][1] == posts[0][1] and "a+second+note+for+side" in posts[1][2] and line == [1, False, True] and redrawn
                  and pg.evaluate("() => [location.href, Math.round(window.scrollY), window.__same === 1]") == before + [True], (posts, line, redrawn))
            # the step's Done chip of this board posts to this board
            ASKED.clear()
            pg.goto(URL); pg.wait_for_timeout(500)
            dsel = 'details[data-fold$=".main"] form.hstep button[value=done]'
            pg.evaluate("(s) => document.querySelector(s).scrollIntoView({block: 'center'})", dsel)
            pg.evaluate("() => { window.__same = 1 }"); y0 = pg.evaluate("() => Math.round(window.scrollY)")
            did = pg.evaluate("(s) => document.querySelector(s).closest('li').id", dsel)
            pg.click(dsel, force=True); posted(1)
            try: pg.wait_for_function("(i) => { const r = document.getElementById(i); return !!r && r.querySelectorAll('.bsentline').length === 1 }", arg=did, timeout=5000)
            except Exception: pass
            check(f"{tag}: the Done chip leaves the page where it was (same address, scroll and document)", pg.evaluate("() => [location.pathname, location.search, window.__same === 1]") == ["/", "", True] and pg.evaluate("() => Math.round(window.scrollY)") == y0, pg.url)
            check(f"{tag}: the Done chip's row says Sent (one Sent line, dimmed as answered)", bool(did) and (pg.evaluate(ROWLINES, did) or [])[:2] == [1, True], (did, pg.evaluate(ROWLINES, did)))
            posts = [a for a in ASKED if a[0] == "POST"]
            check(f"{tag}: the Done chip of this board's step posts act=done to /items/<id>/answer", len(posts) == 1 and re.fullmatch(r"/items/a\d+/answer", posts[0][1]) and "act=done" in posts[0][2], posts)
            # the side panel: an item's title on any row, another board's too, opens it on this page (the Done chip's post leaves the page where it is; the load below starts from a fresh page all the same)
            pg.goto(URL); pg.wait_for_timeout(500)
            pg.evaluate("() => document.querySelectorAll('details.fold').forEach(d => d.open = true)")
            pr = pg.evaluate(PAIR)
            check(f"{tag}: the other board's rows carry their board (data-bd), and no title of theirs opens a tab of its own", bool(pr["both"]) and pr["side_n"] >= 3 and pr["tabbed"] == 0 and pr["marked"] == pr["side_n"], pr)
            check(f"{tag}: the panel's key reads an item address whole and by the row's board: the other board's row names its board, a longer path or another board's name is no item", pg.evaluate(KEYS) == [True, False, False, True, True, False, True, False, True, False, True, False, False, True, False, True, False], pg.evaluate(KEYS))
            if pr["both"]:
                n = pr["both"][0]; ASKED.clear()
                asked_brief = lambda: [a[1] for a in ASKED if a[0] == "GET" and a[1].endswith("/brief")]
                shot = lambda: pg.evaluate("() => ({shown: !document.getElementById('brief').hidden, path: location.pathname, search: location.search, title: (document.getElementById('brief-title') || {}).textContent || ''})")
                for sel, want, board_path in ((f'a.ir-link[href="/main/items/{n}"]', f"main item {n}", f"/items/{n}/brief"), (f'a.ir-link[href="/barn/items/{n}"]', f"barn item {n}", f"/barn/items/{n}/brief")):
                    pg.locator(sel).first.scroll_into_view_if_needed(); pg.locator(sel).first.click(force=True); pg.wait_for_timeout(500)
                    st = shot()
                    check(f"{tag}: a click on the title {sel} opens the panel with {want!r}, the path stays /, and no tab opens", st["shown"] and st["path"] == "/" and st["title"] == want and len(ctx.pages) == 1, st)
                    check(f"{tag}: that title's brief is fetched from {board_path} and from no other address", asked_brief() == [board_path], asked_brief())
                    inner = pg.evaluate("() => { const b = document.getElementById('brief-main'); return {href: b.querySelector('a.inlink').getAttribute('href'), action: b.querySelector('form.plain').getAttribute('action'), base: b.querySelector('form.plain').getAttribute('data-base')} }")
                    own = want.startswith("main")
                    check(f"{tag}: the brief's own addresses are the board's own ({want})", inner["href"] == (f"/items/{n}/files" if own else f"/barn/items/{n}/files") and inner["action"] == (f"/items/{n}/answer" if own else f"/barn/items/{n}/answer") and inner["base"] == (None if own else "/barn"), inner)
                    pg.go_back(); pg.wait_for_timeout(400)
                    st = shot()
                    check(f"{tag}: Back closes the panel on {want!r} and leaves the page at /", not st["shown"] and st["path"] == "/" and "item=" not in st["search"], st)
                    ASKED.clear()
                for row, base in (("main", ""), ("barn", "/barn")):
                    title = pg.locator(f'a.ir-link[href="/{row}/items/{n}"]').first
                    for cls, to in (("rel", "a900"), ("abs", "a901")):
                        title.scroll_into_view_if_needed(); title.click(force=True); pg.wait_for_timeout(500); ASKED.clear()
                        pg.click(f"#brief-main a.{cls}"); pg.wait_for_timeout(500)
                        st = shot(); got = (st, asked_brief(), pg.evaluate("() => window.__shell"), len(ctx.pages))
                        check(f"{tag}: a click on the {cls} link to another item inside {row}'s brief opens that board's item in the panel", st["shown"] and st["path"] == "/" and st["title"] == f"{row} item {to}" and got[1] == [f"{base}/items/{to}/brief"] and got[2] == [] and got[3] == 1, got)
                        pg.go_back(); pg.wait_for_timeout(400)
                for key in ("Control", "Shift"):
                    title = pg.locator(f'a.ir-link[href="/barn/items/{n}"]').first
                    title.scroll_into_view_if_needed(); title.click(force=True, modifiers=[key]); pg.wait_for_timeout(500)
                    check(f"{tag}: a {key}-click on another board's title leaves the panel shut and the page at /", not shot()["shown"] and shot()["path"] == "/", shot())
                    for extra in ctx.pages[1:]: extra.close()
                check(f"{tag}: the shell took no click", pg.evaluate("() => window.__shell") == [], pg.evaluate("() => window.__shell"))
                ASKED.clear()
                pg.locator(f'a.ir-link[href="/barn/items/{n}"]').first.click(force=True); pg.wait_for_timeout(400)
                check(f"{tag}: the address of the open item names its board (?item=barn/{n}), so a reload or a sent link opens that board's item", pg.evaluate("() => new URLSearchParams(location.search).get('item')") == f"barn/{n}", pg.url)
                pg.keyboard.press("Escape"); pg.wait_for_timeout(300)
            # the page filtered to one board, `/?board=main`: the same renderer, drawn at this width
            pg.goto(URL + "?board=main"); pg.wait_for_timeout(500)
            g1 = pg.evaluate(GEOM)
            check(f"{tag}: /?board=main does not scroll sideways and everything lies inside the window", g1["sw"] <= g1["vw"] + 0.5 and not g1["outside"], (g1["sw"], g1["vw"], g1["outside"][:5]))
            one = pg.evaluate("() => { const h = document.querySelector('header.top'), s0 = document.querySelector('#boards>section'), site = document.querySelector('header.top p.acct-n'); return {title: document.title, site: site ? site.textContent.trim() : '', tags: document.querySelectorAll('header.top .btag').length, heads: document.querySelectorAll('.bhead').length, tips: document.querySelectorAll('[data-xp=totals]').length, gap: h && s0 ? s0.getBoundingClientRect().top - h.getBoundingClientRect().bottom : -1, sections: [...document.querySelectorAll('#boards>section')].map(s => s.id), subs: document.querySelectorAll('#boards details.sfold').length, cur: [...document.querySelectorAll('nav.bchips a[aria-current]')].map(a => a.textContent), cards: document.querySelectorAll('nav.hcards a.hcard').length} }")
            check(f"{tag}: /?board=main is one board's page: the header's title is `stackshot: <name>` with no tag, no repeated count line, no `?` of its own, no empty gap under the header, the four states with the rows flat under each heading (no board sub-section), its chip marked, five cards", re.fullmatch(r"stackshot: [^@]+", one["site"]) is not None and one["title"] == one["site"] and one["tags"] == 0 and one["heads"] == 0 and one["tips"] == 0 and 0 <= one["gap"] <= 80 and one["sections"] == ["your-move", "agents-at-work", "queued-release", "waiting-list"] and one["subs"] == 0 and one["cur"] == ["main"] and one["cards"] == 5, one)
            home1 = pg.evaluate("() => { const c = getComputedStyle(document.querySelector('#boards>section>details.fold>summary>h2')); return {fw: c.fontWeight, tt: c.textTransform, ls: c.letterSpacing, color: c.color, rule: c.borderBottomColor, fs: parseFloat(c.fontSize)} }")
            st, sub = sty["st"], sty["sub"]
            check(f"{tag}: a state heading of the all-boards page draws like the single-board home's section heading (weight, case, spacing, colour, rule)", st == home1, (st, home1))
            check(f"{tag}: a board's sub-heading is flat and dim like the single-board home's section heading: its weight, case, spacing, text colour and rule colour, and no larger", all(sub[k] == home1[k] for k in ("fw", "tt", "ls", "color", "rule")) and sub["fs"] <= home1["fs"], (sub, home1))
            check(f"{tag}: /?board=main's logo beside the site title loads (no broken-image icon)", pg.evaluate(LOGO_LOADED))
            if SHOTS:
                pg.evaluate("() => window.scrollTo(0, 0)"); pg.screenshot(path=os.path.join(SHOTS, f"scope-{width}-{scheme}.png"), full_page=True)
        else:
            if part == "nav":
                # one shell, one address per view: the Closed card is plain /closed for all of the boards and keeps a subset in the query as `/` does; a chip changes the selection and never the view, on every view of the shell
                for start, card_want in (("", "/closed"), ("?board=main", "/closed?board=main"), ("?board=main,barn", "/closed?board=main,barn")):
                    pg.goto(URL + start); pg.wait_for_timeout(200)
                    card = pg.evaluate("() => { const a = document.querySelectorAll('nav.hcards a.hcard')[4]; return a ? a.pathname + a.search : '' }")
                    check(f"{tag}: on `/{start}` the Closed card opens `{card_want}` (plain /closed with all of the boards, no `board=`)", card == card_want, card)
                pg.goto(URL); pg.wait_for_timeout(200)
                with pg.expect_navigation(): pg.locator("nav.hcards a.hcard").nth(4).click()
                check(f"{tag}: tapping the Closed card on `/` lands on plain /closed", pg.evaluate("() => location.pathname + location.search") == "/closed", pg.evaluate("() => location.href"))
                # the Closed review's four section cards go to `/` at their section (the board subset kept in the query as `/` keeps it), the Closed card stays on /closed
                for start, home_search in (("", ""), ("?board=main,barn", "?board=main,barn")):
                    for i, sid in enumerate(("your-move", "agents-at-work", "queued-release", "waiting-list")):
                        # the section starts folded (its own fold key, as the page stores it) and, with a spacer drawn above the sections on `/`, off screen: only the tap can open it and bring it into view
                        pg.goto(URL); pg.wait_for_timeout(200)
                        pg.evaluate(FOLD_SET, sid)
                        pg.goto(URL + start); pg.wait_for_timeout(300)
                        before = pg.evaluate(SECTION, sid)
                        pg.goto(URL + "closed" + start); pg.wait_for_timeout(300)
                        with pg.expect_navigation(): pg.locator("nav.hcards a.hcard").nth(i).click()
                        pg.wait_for_timeout(800)      # the tap's scroll settles
                        land = pg.evaluate(SECTION, sid)
                        pg.evaluate(FOLD_CLEAR)
                        check(f"{tag}: on `/closed{start}` the card {i + 1} lands on `/{home_search}` with the section `{sid}`, folded and off screen before the tap, open and in view after", before["found"] and not before["open"] and not before["inView"] and land["path"] == "/" and land["search"] == home_search and land["hash"] == "#" + sid and land["found"] and land["open"] and land["inView"], {"before": before, "after": land})
                    pg.goto(URL + "closed" + start); pg.wait_for_timeout(300)
                    with pg.expect_navigation(): pg.locator("nav.hcards a.hcard").nth(4).click()
                    check(f"{tag}: on `/closed{start}` the Closed card stays on /closed", pg.evaluate("() => location.pathname + location.search") == "/closed" + home_search, pg.evaluate("() => location.href"))
                for view in ("", "closed"):
                    for start in ("", "?board=main", "?board=main,barn"):
                        pg.goto(URL + view + start); pg.wait_for_timeout(200)
                        here = "/" + view
                        chips = pg.evaluate("() => [...document.querySelectorAll('nav.bchips a.bchip')].map(a => ({label: a.textContent.trim(), path: a.pathname, search: a.search}))")
                        check(f"{tag}: `{here}{start}` draws the all chip and one chip per board, each addressed on `{here}` (the view), none on another path", len(chips) == len(READS) + 1 and all(c["path"] == here for c in chips) and chips[0]["search"] == "", chips)
                        for i in range(len(chips)):
                            pg.goto(URL + view + start); pg.wait_for_timeout(200)
                            with pg.expect_navigation(): pg.locator("nav.bchips a.bchip").nth(i).click()
                            pg.wait_for_timeout(100)
                            now_ = pg.evaluate("() => ({path: location.pathname, search: location.search, cur: [...document.querySelectorAll('nav.bchips a.bchip[aria-current]')].map(a => a.textContent.trim())})")
                            want_search = "" if i == 0 else "?board=" + chips[i]["label"]
                            check(f"{tag}: on `{here}{start}` a tap on the chip `{chips[i]['label'][:12]}` stays on `{here}` with {want_search or 'no selection (all)'} and marks that chip", now_["path"] == here and now_["search"] == want_search and len(now_["cur"]) == 1 and now_["cur"][0] == chips[i]["label"], now_)
            if part == "panel":
                # the Closed review opens an item's brief in the side panel, in place, like the home: the title of a row of New and of Last 14 days, this board's (a link of its own tab) and another's, opens the panel
                # beside the SAME list, the path stays /closed, the query keeps its board selection and only adds `item`, the chips (which one is marked) and the lists never change; Back and Escape close it on that page
                CHIPS = "() => [...document.querySelectorAll('nav.bchips a.bchip')].map(a => a.textContent.trim() + '|' + (a.getAttribute('aria-current') || ''))"
                LISTS = "() => [...document.querySelectorAll('#boards details.sfold')].map(d => d.getAttribute('data-fold') + ':' + d.querySelectorAll('li.irow').length)"
                SEEN = "() => { const q = new URLSearchParams(location.search); return {shown: !document.getElementById('brief').hidden, path: location.pathname, search: location.search, item: q.get('item'), board: q.get('board'), title: (document.getElementById('brief-title') || {}).textContent || ''} }"
                for start, boards_in in (("", ("main", "barn")), ("?board=main,barn", ("main", "barn")), ("?board=barn", ("barn",))):
                    for sect in ("new", "completed"):
                        for who in boards_in:
                            pg.goto(URL + "closed" + start); pg.wait_for_timeout(400)
                            pg.evaluate("() => document.querySelectorAll('details.fold').forEach(d => d.open = true)")
                            sel = f'#{sect} details[data-fold="closed.{sect}.{who}"] a.ir-link'
                            chips_0, lists_0 = pg.evaluate(CHIPS), pg.evaluate(LISTS)
                            href = pg.locator(sel).first.get_attribute("href"); key = "/".join(re.search(r"^/([a-z0-9][a-z0-9-]*)/items/([^&/?#]+)$", href or "").groups())      # the link names its board, and the panel keeps that address whole in the query
                            want_board = (re.search(r"board=([^&]+)", start) or [0, None])[1]
                            where = f"`/closed{start}` {sect} row of {who}"
                            pg.locator(sel).first.scroll_into_view_if_needed(); pg.locator(sel).first.click(force=True); pg.wait_for_timeout(500)
                            st = pg.evaluate(SEEN)
                            check(f"{tag}: on {where} a click on the title opens the panel with the item, and no tab opens", st["shown"] and st["title"] == f"{who} item {key.split('/')[-1]}" and st["item"] == key and len(ctx.pages) == 1, st)
                            check(f"{tag}: on {where} the page stays `/closed` with its own selection ({want_board or 'all'}) and only `item` added", st["path"] == "/closed" and st["board"] == want_board, st)
                            check(f"{tag}: on {where} the chips (the marked one) and the lists are what they were before the click", pg.evaluate(CHIPS) == chips_0 and pg.evaluate(LISTS) == lists_0, (chips_0, pg.evaluate(CHIPS), lists_0, pg.evaluate(LISTS)))
                            pg.go_back(); pg.wait_for_timeout(400)
                            st = pg.evaluate(SEEN)
                            check(f"{tag}: on {where} Back closes the panel and leaves the page as it was, chips and lists included", not st["shown"] and st["path"] == "/closed" and st["search"] == start and pg.evaluate(CHIPS) == chips_0 and pg.evaluate(LISTS) == lists_0, st)
                            pg.locator(sel).first.click(force=True); pg.wait_for_timeout(400); pg.keyboard.press("Escape"); pg.wait_for_timeout(400)
                            st = pg.evaluate(SEEN)
                            check(f"{tag}: on {where} Escape closes the panel on the same page, no `item` left, chips unchanged", not st["shown"] and st["path"] == "/closed" and st["item"] is None and st["board"] == want_board and pg.evaluate(CHIPS) == chips_0, st)
                # every list page opens an item in place: the home, the Closed review and a search, on all boards and on one. A tap (a click on a wide screen) on a row's title opens the panel with the item and
                # changes nothing else: the same path, the query with only `item` added, the same chips (the marked one included), the same rows and headings on the left, no new tab; Escape closes it again
                LEFT = "() => JSON.stringify({title: document.title, heads: [...document.querySelectorAll('#top h1, #top h2, #top h3, #top .se-summary')].map(e => e.textContent.trim()), rows: [...document.querySelectorAll('#top li.irow')].map(li => (li.querySelector('a.ir-link') || {}).href || li.id)})"
                OWNROW = 'a.ir-link[href^="/main/items/a"]'
                for start in ("/", "/?board=main", "/?board=main,barn", "/closed", "/closed?board=main", "/closed?board=main,barn", "/search?board=main&q=main"):
                    where = f"`{start}`"
                    pg.goto(URL + start.lstrip("/")); pg.wait_for_timeout(400)
                    pg.evaluate("() => document.querySelectorAll('details.fold').forEach(d => d.open = true)")
                    chips_0, left_0, n_pages = pg.evaluate(CHIPS), pg.evaluate(LEFT), len(ctx.pages)
                    row = pg.locator("li.irow " + OWNROW).first
                    check(f"{tag}: {where} has a row of this board with an item to open", row.count() == 1 and len(chips_0) >= 3, (row.count(), chips_0))
                    if row.count() != 1: continue
                    key = "/".join(re.search(r"^/([a-z0-9][a-z0-9-]*)/items/([^&/?#]+)$", row.get_attribute("href")).groups())      # the link names its board (a link without one finds no key here), and the query keeps the address whole
                    row.scroll_into_view_if_needed(); (row.tap(force=True) if phone else row.click(force=True)); pg.wait_for_timeout(600)
                    st = pg.evaluate(SEEN); q_now = dict(x.split("=", 1) for x in st["search"].lstrip("?").split("&") if x); q_was = dict(x.split("=", 1) for x in start.partition("?")[2].split("&") if x)
                    check(f"{tag}: on {where} a {'tap' if phone else 'click'} on a row's title opens the panel with the item, in place (no tab)", st["shown"] and st["title"] == f"main item {key.split('/')[-1]}" and len(ctx.pages) == n_pages, st)
                    check(f"{tag}: on {where} the path is still `{start.partition('?')[0]}` and the query is what it was with only `item={key}` added", st["path"] == start.partition("?")[0] and q_now == {**q_was, "item": key}, (st, q_was))
                    check(f"{tag}: on {where} the chips (the marked one) and the left view (heading, rows, summary) are what they were before the tap", pg.evaluate(CHIPS) == chips_0 and pg.evaluate(LEFT) == left_0, (chips_0, pg.evaluate(CHIPS)))
                    pg.keyboard.press("Escape"); pg.wait_for_timeout(400)
                    st = pg.evaluate(SEEN)
                    check(f"{tag}: on {where} Escape closes the panel on the same page, `item` gone from the address, chips and left view unchanged", not st["shown"] and st["item"] is None and st["path"] == start.partition("?")[0] and pg.evaluate(CHIPS) == chips_0 and pg.evaluate(LEFT) == left_0, st)
                # a click with a modifier key keeps the link's own way (this board's row is a link of its own tab): the panel stays shut and the page stays where it is
                pg.goto(URL + "closed"); pg.wait_for_timeout(400)
                pg.evaluate("() => document.querySelectorAll('details.fold').forEach(d => d.open = true)")
                pg.locator('#completed details[data-fold="closed.completed.main"] a.ir-link').first.click(force=True, modifiers=["Control"]); pg.wait_for_timeout(500)
                st = pg.evaluate(SEEN)
                check(f"{tag}: a Control-click on a Closed row's title leaves the panel shut and the page at /closed", not st["shown"] and st["path"] == "/closed" and st["item"] is None, st)
                for extra in ctx.pages[1:]: extra.close()
        check(f"{tag}: no script error" + ("" if part == "page" else f" ({part})"), not errs, errs)
        ctx.close(); br.close(); finish()

    # the canvas line of a decision's row. Another board's rows go through `_rows.checked` before they are placed, as web/all_boards.py does with that board's answer
    d = json.loads((T / "store/a/2.json").read_text()); d["metadata"]["canvas"] = 1
    (T / "store/a/2.json").write_text(json.dumps(d))
    (T / "state/canvas/1").mkdir(parents=True)
    (T / "state/canvas/1/canvas.json").write_text(json.dumps({"schema": 1, "number": 1, "title": "Shape", "item": "a2", "current": {"sha256": "0" * 64, "bytes": 1, "modified": now}, "versions": []}))
    _rows._kept.clear()      # the rows read at the start are kept for a while: draw them again, with the canvas on the item
    drawn = lambda b: json.dumps(board_rows(b))
    link = r"/\?board=[^&\"\\]*&amp;canvas="
    check("the board's own renderer draws the canvas line of the decision", bool(re.search(link + "1", drawn("main"))), drawn("main")[:300])
    named = lambda b: json.loads(re.sub(link, f"/?board={b}&amp;canvas=", drawn(b)))      # each board's rows name that board in the address
    mine, theirs = named("main"), lambda b: _rows.checked(named(b), b)
    reads = [_ab.Read("main", "main", "ok", mine), _ab.Read("barn", "barn", "ok", theirs("barn")), _ab.Read("shed", "shed", "ok", theirs("shed"))]
    HOME[0] = _mb.with_account(_mb.page(tuple((r.id, r.name) for r in reads), member=True, reads=reads), "ada@example.invalid")
    # the same line in the side panel, on the item page and on the item's full view in the shell, for an item of another board (that board's server draws these, so no row check runs on them)
    from stackshot.web.ui import brief as _brief, render as _render
    B = _render.Board(str(T / "store"))
    of_barn = lambda html: re.sub(link, "/?board=barn&amp;canvas=", html)
    DRAWN["/barn/items/a2/brief"] = of_barn(_brief.article(B, "a2", None)[0])
    DRAWN["/barn/items/a2"] = of_barn(B.item_html("a2"))
    DRAWN["/full-view"] = of_barn(_brief.page(B, "a2", None))

    for width, phone in ((390, True), (1280, False)):
        ctx = br.new_context(viewport={"width": width, "height": 800}, **({"has_touch": True, "is_mobile": True} if phone else {})); pg = ctx.new_page()
        press = lambda target: target.tap() if phone else target.click()

        def opens(where, b, line):
            try: press(line.first); pg.wait_for_url("**canvas=1", timeout=5000)
            except Exception: pass      # the check below says where the page stayed
            said = pg.evaluate("() => (document.getElementById('opened') || {}).textContent || ''")
            check(f"{width} px: the canvas line {where} of board {b} opens its canvas", said == f"{b} canvas 1", (pg.url, said))

        def home():
            pg.goto(URL); pg.wait_for_timeout(400)
            pg.evaluate("() => document.querySelectorAll('details.fold').forEach(d => d.open = true)")

        for b in ("main", "barn", "shed"):
            home()
            opens("on a home row", b, pg.locator(f'#your-move details[data-fold$=".{b}"] li.irow .askcanvas a'))
        home()
        press(pg.locator('#your-move a.ir-link[href="/barn/items/a2"]').first)
        pg.wait_for_selector("#brief:not([hidden]) #brief-main .askcanvas a", timeout=10000)
        opens("in the side panel", "barn", pg.locator("#brief #brief-main .askcanvas a >> visible=true"))
        for where, path in (("on the item page", "barn/items/a2"), ("on the full view", "full-view")):
            pg.goto(URL + path); pg.wait_for_timeout(400)
            opens(where, "barn", pg.locator(".askcanvas a >> visible=true"))
        ctx.close()
    br.close()
finish()
