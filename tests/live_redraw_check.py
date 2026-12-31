"""An open board page draws a change at once, under what the reader is doing (a browser; run by .github/workflows/browser.yml through tools/browser_lanes.py, not in the suite loop). Both pages that keep themselves current are driven:
the list at `/` (web/landing_live.py) and the board's home (ui/static/live.js), with the redraw they share (ui/static/redraw.js). A loopback server of its own draws them with the board's own renderer from
made-up items in a temporary folder (no live store, no network: the browser's requests to any other address are refused). At 390 px (touch, taps) and 1280 px (clicks), after an item changes on the board:

  - the changed row is drawn anew and every other row stays the same element, with no reload and no "newer board" notice;
  - a note typed in another row stays, and so does the caret of a box that has the focus, while the rest of the list is drawn;
  - a change of the very row whose box has the focus waits, the notice says so, and it is drawn when the box is left, the typed note still in it;
  - a picked card whose question changed is not carried over: the row says to pick again and the typed note stays;
  - a change heard while a send is under way does not bring the answered row back, whether its read ends before the answer or after it;
  - a note with no pick waits where its question changed, and a step's note where the step changed, in the row and in the panel;
  - the row the reader is looking at stays where it is on the screen when rows are added above it, a row in view that moves to another list does not take the page with it, and the open side panel stays open;
  - a row held (its text selected) is never shown twice, and once let go the page's lists and counts are those of a fresh read: every item in exactly one list, whether rows moved between any two lists, earlier or
    later, moved and came back, or left the board while held.

    tests/run-suite live_redraw_check     -> exit 0 / 1
    (the browser, once per machine: uvx playwright@1.63.0 install chromium)"""
import asyncio, json, logging, os, pathlib, re, subprocess, sys, threading, time, types
import http.server
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _look_assets, _live_stub, _env
tmp = _scratch.mkdtemp(prefix="redrawchk-"); T = pathlib.Path(tmp)
toml = pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8")
toml, _n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] "]', toml); assert _n == 1
_env.write(tmp, toml, rulebook=False)
(T / "RULES.md").write_text("# rules\n", encoding="utf-8")
for d in ("store/a", "fleet/a", "state/site", "secrets", "touch", "brain/projects"): (T / d).mkdir(parents=True)
NOW = time.time()
ASK = "Decide: {q}? · Recommend: yes · Stakes: low · By: Mon"
OPTS = [{"label": "Ship", "line": "Ship it now", "recommended": True}, {"label": "Wait", "line": "Wait a week", "recommended": False}]


def item(i, subject, age=3600, **meta):
    meta = {"owner": "alpha-build", "project": "projects/alpha", **meta}
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[work] {subject}", "description": "- A fixture item.", "status": "open", "updated": NOW - age, "state_updated": NOW - age,
                                                    "confirmed": NOW - age, "metadata": meta}))


def decision(i, subject, q="ship it", age=3600):
    item(i, subject, age, needs=["decision"], ask=ASK.format(q=q), options=OPTS, next="ada: decide")


def seed():
    for f in (T / "store/a").glob("*.json"): f.unlink()
    for i in range(1, 9): decision(i, f"decision {i}", age=3600 * i)
    item(9, "agent job", mover="alpha-build", next="alpha-build: build it")


seed()
(T / "store/next-id").write_text("100"); (T / "store/anchors.json").write_text("{}")
git = lambda *a: subprocess.run(["git", "-C", f"{tmp}/store", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)
git("init", "-q"); git("add", "-A"); git("commit", "-q", "-m", "fixture")
sys.path.insert(0, STACK); logging.disable(logging.WARNING)
from stackshot.core import store as _store
from stackshot.web import all_boards as _ab, home_rows as _rows, landing_live as _ll
from stackshot.web.routes import my_boards as _mb, my_boards_links as _mbl
from stackshot.web.ui import brief as _brief, render

RELEASING = set()      # the ids the release queue holds, which puts an item in Queued for release: stands in for the real queue, read through systemctl
render.Board.queued_release_ids = lambda self: {r["gid"] for r in self.rows if r["gid"].rsplit("-", 1)[-1] in RELEASING}

WHO = "ada@example.invalid"
BOARDS = (("main", "main"),)
_ab._members = types.SimpleNamespace(board_ids_of=lambda address: BOARDS, member_key_of=lambda address: "ada")
_ab._door = types.SimpleNamespace(settings=lambda: types.SimpleNamespace(board="main"))
_ab._fc = types.SimpleNamespace(parse=lambda: (types.SimpleNamespace(backends=[], identity_secret_file="x"),))
_ab.CACHE_SECONDS = 0
if hasattr(_ab, "_kept_rows"):
    _ab._kept_rows.rights = lambda address: "ada"
_mb._own = lambda name: True
_mb.enabled = _mbl.enabled = lambda: True
DRAWN = threading.Lock()
SLOW = []      # (seconds, records): the next read of a list page is made at once and answered that much later; the next answer records `records`
RECORD = []


PANEL = []      # not empty: the side panel's Projects block is served changed, as after a change of a project


def draw(path):
    with DRAWN:
        _rows.clear(); _ab.clear()
        if path == "/home":
            page = render.Board(str(_store.STORE)).html()
            if PANEL: page = re.sub(r'projects-panel=[^ "]+', "projects-panel=changed", page.replace("0 projects", "7 projects"))
            return page
        reads = asyncio.run(_ab.read_all(WHO, None))
        return _mb.page(BOARDS, member=True, reads=reads, scope=())


def meta(page, name):
    return re.search(rf'<meta name="{name}" content="([^"]*)">', page).group(1)


class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def _send(self, code, body, ctype):
        self.send_response(code); self.send_header("Content-Type", ctype); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)

    def _json(self, value):
        self._send(200, json.dumps(value).encode("utf-8"), "application/json")

    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length", 0)))
        if self.path.endswith("/answer"):
            time.sleep(3)      # long enough for a change to be heard while the send is under way
            if RECORD: RECORD.pop()()
            return self._json({"sent": "decision"})
        self._json({})

    def do_GET(self):
        path, _, query = self.path.partition("?")
        icon = _look_assets.asset(self.path)
        if icon is not None:
            return self._send(200, icon[1], icon[0])
        if path.endswith("/answer-tokens"):
            ids = (re.search(r"ids=([^&]*)", query) or [0, ""])[1].replace("%2C", ",").split(",")
            return self._json({g: "tok-" + g for g in ids if g})
        if path == "/render-stamp":
            page = draw("/home")
            return self._json({"ts": int(meta(page, "stackshot-rendered")), "v": meta(page, "stackshot-shell") + "|" + meta(page, "stackshot-blocks")})
        if path.endswith("/brief") and "sent=" in query:      # the item as read after a recorded answer: it asks nothing and says so
            return self._send(200, b'<article class="bitem" data-key="a6" data-fp="sent"><div class="bbody"><div class="bsent" data-ok="1"><p class="isent ok">Sent</p></div></div></article>', "text/html; charset=utf-8")
        m = re.search(r"/items/(a\d+)/brief$", path)
        if m:
            with DRAWN:
                article = _brief.article(render.Board(str(_store.STORE)), m.group(1), {"action": f"/items/{m.group(1)}/answer", "token": "t", "sent": "", "member": ""})[0]
            return self._send(200, article.encode("utf-8"), "text/html; charset=utf-8")
        if path in ("/", "/home"):
            if "live=1" in query.split("&"):
                return self._json({"v": _ll.version(draw(path))})
            page = draw(path).encode("utf-8")
            if SLOW: time.sleep(SLOW.pop())
            return self._send(200, page, "text/html; charset=utf-8")
        self._send(404, b"", "text/plain")


fails = []; ran = []


def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name)
    print(("ok   " if cond else "FAIL ") + name + ("" if cond or got is None else f": {str(got)[:600]}"), flush=True)


ROW = "li#task-a-{}"


def soon(pg, js, arg=None, timeout=5000):
    try:
        pg.wait_for_function(js, arg=arg, timeout=timeout); return True
    except Exception:      # the check that follows says what is missing
        return False


def changed(pg, change):
    """`change` the board, then let the page hear of it, as its event stream would tell it. The home's stamp is in whole seconds, so the new draw comes a second later."""
    pg.wait_for_timeout(1100)
    change()
    pg.evaluate("() => window.dispatchEvent(new Event('online'))")


def says(pg, i, text, timeout=5000):
    return soon(pg, "a => (document.querySelector(a[0]) || {textContent: ''}).textContent.includes(a[1])", [ROW.format(i), text], timeout)


def mark(pg):
    pg.evaluate("() => { window.stayed = true; document.querySelectorAll('li.irow').forEach(li => { li.__same = li.id }) }")


def kept(pg, but=()):
    """The rows that are not the elements `mark` saw, apart from `but`."""
    return pg.evaluate("but => [...document.querySelectorAll('li.irow')].filter(li => li.__same !== li.id && !but.includes(li.id)).map(li => li.id)", [f"task-a-{i}" for i in but])


NOTICE = "() => { const c = document.getElementById('conn'); return !!c && !c.hidden && c.classList.contains('new') }"
BOX = "i => { const t = document.querySelector('li#task-a-' + i + ' form.hanswer textarea'); return t && {text: t.value, focus: document.activeElement === t, at: t.selectionStart} }"


def context(br, width):
    ctx = br.new_context(viewport={"width": width, "height": 800}, **({"has_touch": True, "is_mobile": True} if width < 700 else {}))
    ctx.route(lambda url: not url.startswith(URL), lambda route: route.abort())      # the example config names a font stylesheet on the network
    ctx.add_init_script(_live_stub.ONE_SHOT)
    return ctx


# ---- held rows: after they are let go, the page holds what a fresh read holds

LISTS = ("your-move", "agents-at-work", "queued-release", "waiting-list")
READ = """async () => {
  const read = d => ({
    rows: [...d.querySelectorAll('li.irow')].map(li => [li.closest('section').id, li.id, li.querySelector('a.ir-link').textContent.trim()].join(' | ')).sort(),
    counts: [...d.querySelectorAll('#counts, .bchips, section h2, section h3, section summary')].filter(e => !e.closest('li.irow')).map(e => e.textContent.replace(/\\s+/g, ' ').trim())});
  const t = await (await fetch(location.pathname + location.search, {cache: 'no-store'})).text();
  return {page: read(document), fresh: read(new DOMParser().parseFromString(t, 'text/html'))};
}"""
TWICE = "() => { const ids = [...document.querySelectorAll('li.irow')].map(li => li.id); return ids.filter((x, i) => ids.indexOf(x) !== i) }"
SELECT = """ids => {
  document.querySelectorAll('details.fold, section details').forEach(d => d.open = true);
  const links = ids.map(i => document.querySelector('li#task-a-' + i + ' a.ir-link')).sort((a, b) => a.compareDocumentPosition(b) & 4 ? -1 : 1);
  const r = document.createRange(); r.setStart(links[0], 0); r.setEnd(links[links.length - 1], links[links.length - 1].childNodes.length);
  getSelection().removeAllRanges(); getSelection().addRange(r);
}"""


def put(i, where, subject=None):
    """Item `i` as one that the home draws in the list `where`; None takes it off the board."""
    RELEASING.discard(str(i)); subject = subject or f"item {i}"
    if where is None: (T / f"store/a/{i}.json").unlink()
    elif where == "your-move": decision(i, subject)
    elif where == "waiting-list": item(i, subject, needs=["external"], mover="alpha-build", next="Bob: reply")
    else:
        item(i, subject, mover="alpha-build", next="alpha-build: build it")
        if where == "queued-release": RELEASING.add(str(i))


def board(places):
    for f in (T / "store/a").glob("*.json"): f.unlink()
    RELEASING.clear()
    for i, where in places.items(): put(i, where)


def matches(pg, name):
    for _ in range(20):
        got = pg.evaluate(READ)
        if got["page"] == got["fresh"]: break
        pg.wait_for_timeout(200)
    ids = [r.split(" | ")[1] for r in got["page"]["rows"]]
    diff = {k: {"page only": sorted(set(got["page"][k]) - set(got["fresh"][k])), "board only": sorted(set(got["fresh"][k]) - set(got["page"][k]))} for k in ("rows", "counts") if got["page"][k] != got["fresh"][k]}
    check(f"{name}: let go, the lists and counts are a fresh read's", not diff, diff)
    check(f"{name}: ... every item in one list", len(ids) == len(set(ids)), ids)


def held(br, path, width):
    ctx = context(br, width); pg = ctx.new_page(); errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    tag = f"{path} at {width} px, held"

    def case(name, places, select, *steps):
        """Draw `places`, select the rows `select`, make each step's changes ({id: list}) one read at a time, then let go."""
        board(places)
        pg.goto(URL + path); pg.wait_for_selector("li.irow", state="attached", timeout=8000); pg.wait_for_timeout(600)
        pg.evaluate(SELECT, select); pg.wait_for_timeout(600)
        for step in steps:
            changed(pg, lambda step=step: [put(i, *(v if isinstance(v, tuple) else (v,))) for i, v in step.items()])
            pg.wait_for_timeout(900)
        twice = pg.evaluate(TWICE)
        check(f"{tag}: {name}: no row is shown twice while held", not twice, twice)
        check(f"{tag}: {name}: the selection is still there", pg.evaluate("() => String(getSelection()) !== ''"))
        pg.evaluate("() => getSelection().removeAllRanges()")
        matches(pg, f"{tag}: {name}")

    stay = {90 + n: where for n, where in enumerate(LISTS)}      # one row in each list that never moves, so no list empties
    case("to an earlier list", {**stay, 1: "agents-at-work"}, [1], {1: "your-move"})
    case("to a later list", {**stay, 1: "your-move"}, [1], {1: "agents-at-work"})
    pairs = [(a, b) for a in LISTS for b in LISTS if a != b]
    moving = {i: a for i, (a, _) in enumerate(pairs, 1)}
    case("several rows, between every two lists", {**stay, **moving}, list(moving), {i: b for i, (_, b) in enumerate(pairs, 1)})
    case("rows that are not held, past a held one", {**stay, 1: "agents-at-work", 2: "your-move", 3: "waiting-list"}, [1], {2: "waiting-list", 3: "your-move"})
    case("the only row of its list, to a list that had none", {1: "agents-at-work", 2: "your-move"}, [1], {1: "waiting-list"})
    case("moved and moved back", {**stay, 1: "agents-at-work"}, [1], {1: "your-move"}, {1: "agents-at-work"})
    case("another row changed and changed back", {**stay, 1: "agents-at-work", 2: "your-move"}, [1], {2: ("your-move", "renamed"), 1: "your-move"}, {2: "your-move", 1: "your-move"})
    case("removed", {**stay, 1: "agents-at-work", 2: "your-move"}, [1, 2], {1: None, 2: None})
    if path == "/home":      # the side panel: while its move menu is open or a section is dragged (#panel[data-pbusy]), nothing in it is drawn
        board(stay); pg.goto(URL + path); pg.wait_for_selector("li.irow", state="attached", timeout=8000); pg.wait_for_timeout(600)
        TEXT = "() => document.getElementById('projects-panel').textContent"
        pg.evaluate("() => document.getElementById('panel').setAttribute('data-pbusy', '')")
        changed(pg, lambda: PANEL.append(1))
        SAYS7 = "() => document.getElementById('projects-panel').textContent.includes('7 projects')"
        check(f"{tag}: a panel block that changed waits while a section is moved, with the notice", soon(pg, NOTICE) and not pg.evaluate(SAYS7), pg.evaluate(TEXT))
        pg.evaluate("() => { document.getElementById('panel').removeAttribute('data-pbusy'); document.body.click() }")
        check(f"{tag}: ... and is drawn when the move ends", soon(pg, SAYS7), pg.evaluate(TEXT))
        check(f"{tag}: ... the notice gone", not pg.evaluate(NOTICE))
        PANEL.clear()
    check(f"{tag}: no script error", not errs, errs)
    ctx.close()


def run(br, path, width):
    phone = width < 700
    seed()
    ctx = context(br, width)
    pg = ctx.new_page(); errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    tag = f"{path} at {width} px"
    tap = (lambda s: pg.tap(s)) if phone else (lambda s: pg.click(s))
    box = lambda i: ROW.format(i) + " form.hanswer textarea"
    card = lambda i, label: ROW.format(i) + f" form.hanswer .acard:has-text('{label}')"
    away = (lambda: pg.touchscreen.tap(2, 300)) if phone else (lambda: pg.mouse.click(2, 300))      # the page's bare margin
    pg.goto(URL + path)
    pg.wait_for_selector(ROW.format(1) + " form.hanswer:not([hidden])", timeout=8000); pg.wait_for_timeout(600)

    # nothing in hand: only the changed row is drawn
    mark(pg); changed(pg, lambda: decision(3, "decision 3 renamed", age=3 * 3600))
    check(f"{tag}: a change is drawn", says(pg, 3, "renamed"))
    check(f"{tag}: ... only that row", kept(pg, [3]) == [], kept(pg, [3]))

    # a note typed in one row, the box left: another row changes
    tap(box(2)); pg.keyboard.type("my note on two"); away()
    mark(pg); changed(pg, lambda: decision(5, "decision 5 renamed", age=5 * 3600))
    check(f"{tag}: a note typed in another row holds nothing back", says(pg, 5, "renamed"))
    check(f"{tag}: ... the note stays", (pg.evaluate(BOX, 2) or {}).get("text") == "my note on two", pg.evaluate(BOX, 2))
    check(f"{tag}: ... with no notice", not pg.evaluate(NOTICE))

    # the noted row changes itself, the box not focused: drawn, the note carried into it
    changed(pg, lambda: decision(2, "decision 2 renamed", age=2 * 3600))
    check(f"{tag}: the noted row is drawn anew", says(pg, 2, "renamed"))
    check(f"{tag}: ... with the note in its box", soon(pg, "() => document.querySelector('li#task-a-2 form.hanswer textarea').value === 'my note on two'"), pg.evaluate(BOX, 2))
    check(f"{tag}: ... with no notice", not pg.evaluate(NOTICE))

    # the caret is in a box: other rows are drawn under it, typing goes on
    tap(box(4)); pg.keyboard.type("half a")
    mark(pg); changed(pg, lambda: decision(6, "decision 6 renamed", age=6 * 3600))
    check(f"{tag}: with the caret in a box another row is drawn", says(pg, 6, "renamed"))
    pg.keyboard.type(" sentence")
    s = pg.evaluate(BOX, 4)
    check(f"{tag}: ... the caret and the text stay", s == {"text": "half a sentence", "focus": True, "at": 15}, s)
    check(f"{tag}: ... with no notice", not pg.evaluate(NOTICE))

    # the row with the caret changes: it waits for the box to be left
    changed(pg, lambda: decision(4, "decision 4 renamed", age=4 * 3600))
    check(f"{tag}: a change of the row being typed in shows the notice", soon(pg, NOTICE))
    s = pg.evaluate(BOX, 4)
    check(f"{tag}: ... and leaves the box alone", s["focus"] and s["text"] == "half a sentence" and "renamed" not in pg.inner_text(ROW.format(4)), s)
    away()
    check(f"{tag}: leaving the box draws it, with no other event", says(pg, 4, "renamed", 4000))
    check(f"{tag}: ... the text in it and the notice gone", soon(pg, "() => document.querySelector('li#task-a-4 form.hanswer textarea').value === 'half a sentence'") and not pg.evaluate(NOTICE), pg.evaluate(BOX, 4))

    # a picked card whose question changed
    tap(card(7, "Wait")); tap(box(7)); pg.keyboard.type("because of the freeze"); away()
    changed(pg, lambda: decision(7, "decision 7 renamed", q="ship it after all", age=7 * 3600))
    check(f"{tag}: a picked row whose question changed is drawn", says(pg, 7, "renamed"))
    check(f"{tag}: ... and says to pick again, the note kept", says(pg, 7, "pick") and soon(pg, "() => document.querySelector('li#task-a-7 form.hanswer textarea').value === 'because of the freeze' && !document.querySelector('li#task-a-7 input[name=choice]:checked')"),
          (pg.inner_text(ROW.format(7)), pg.evaluate(BOX, 7)))

    # where the reader is looking stays put
    pg.evaluate("() => document.querySelector('li#task-a-5').scrollIntoView({block: 'start'})"); pg.evaluate("() => window.scrollBy(0, -120)"); pg.wait_for_timeout(200)
    TOP = "() => document.querySelector('li#task-a-5').getBoundingClientRect().top"
    before = pg.evaluate(TOP)
    changed(pg, lambda: [decision(n, f"a new one {n}", age=20) for n in (20, 21)] and decision(1, "decision 1 with a title long enough to wrap onto several lines at any width of this page, so that the rows under it move down by a good deal more than a pixel or two", age=3600))
    check(f"{tag}: the change above is drawn", says(pg, 1, "several lines"))
    after = pg.evaluate(TOP)
    check(f"{tag}: the row in view stays where it was", abs(after - before) <= 2, (before, after))

    # the first row in view moves to another list (answered, taken by an agent): the page stays with the rows that did not move and does not follow it
    pg.evaluate("() => document.querySelector('li#task-a-5').scrollIntoView({block: 'start'})"); pg.wait_for_timeout(200)
    NEXT = "() => { let n = document.querySelector('li#task-a-5').nextElementSibling; return n && n.id }"
    nxt = pg.evaluate(NEXT); NEXT_TOP = "i => document.getElementById(i).getBoundingClientRect().top"
    y0 = pg.evaluate("() => window.scrollY"); before = pg.evaluate(NEXT_TOP, nxt)
    changed(pg, lambda: item(5, "decision 5 moved on", mover="alpha-build", next="alpha-build: build it"))
    check(f"{tag}: the moved row is drawn in its new list", soon(pg, "() => !!document.querySelector('#agents-at-work li#task-a-5')"))
    y1 = pg.evaluate("() => window.scrollY")
    check(f"{tag}: ... and the page does not follow it: the row after it holds its place or comes up by the row that left", y1 <= y0 + 2 and pg.evaluate(NEXT_TOP, nxt) <= before + 2, (nxt, y0, y1, before, pg.evaluate(NEXT_TOP, nxt)))

    # the side panel
    tap(ROW.format(8) + " a.ir-link"); pg.wait_for_selector("#brief article.bitem", timeout=8000); pg.wait_for_timeout(300)
    mark(pg); changed(pg, lambda: decision(6, "decision 6 once more", age=6 * 3600))
    check(f"{tag}: with the panel open the list is drawn", says(pg, 6, "once more"))
    check(f"{tag}: ... and the panel stays on its item", pg.is_visible("#brief") and "decision 8" in pg.inner_text("#brief"))
    pg.fill("#brief textarea[name=text]", "a panel note"); pg.evaluate("() => document.activeElement.blur()")
    changed(pg, lambda: decision(8, "decision 8 renamed", age=8 * 3600))
    check(f"{tag}: the open item is drawn anew with its note, the question being the same", soon(pg, "() => document.querySelector('#brief').textContent.includes('decision 8 renamed')")
          and pg.input_value("#brief textarea[name=text]") == "a panel note" and pg.locator("#brief .bchanged").count() == 0, pg.inner_text("#brief"))

    # a note alone never moves under a question that changed, nor under a step that changed (a step form has no reference to compare)
    pg.keyboard.press("Escape"); pg.wait_for_selector("#brief", state="hidden")
    tap(box(3)); pg.keyboard.type("yes, go ahead"); away()
    changed(pg, lambda: decision(3, "decision 3 renamed", q="delete it instead", age=3 * 3600))
    check(f"{tag}: a note's row whose question changed waits, with the notice", soon(pg, NOTICE) and "delete it instead" not in pg.inner_text(ROW.format(3)), pg.inner_text(ROW.format(3)))

    def step(i, words):
        item(i, f"step {i}", age=60, state="your-step", step=words, next=f"ada: {words}")

    for i in (40, 41): changed(pg, lambda i=i: step(i, "plug in the spare drive"))
    pg.wait_for_selector(ROW.format(41) + " form.hstep:not([hidden])", timeout=8000); pg.wait_for_timeout(600)
    tap(box(40)); pg.keyboard.type("done, the blue one"); away()
    changed(pg, lambda: step(40, "wipe the main drive")); pg.wait_for_timeout(1500)
    check(f"{tag}: a note's row whose step changed keeps the old step", "plug in the spare drive" in pg.inner_text(ROW.format(40)), pg.inner_text(ROW.format(40)))
    tap(ROW.format(41) + " a.ir-link"); pg.wait_for_selector("#brief textarea[name=text]", timeout=8000); pg.wait_for_timeout(300)
    pg.fill("#brief textarea[name=text]", "done, the red one"); pg.evaluate("() => document.activeElement.blur()")
    changed(pg, lambda: step(41, "wipe the other drive"))
    said = soon(pg, "() => !!document.querySelector('#brief .bchanged') || (" + NOTICE + ")()")      # the panel's own line, or the page's notice where the row held is all that changed
    pg.wait_for_timeout(600)
    check(f"{tag}: the open item's changed step is not drawn under its note, and a notice says so", said and "wipe the other drive" not in pg.inner_text("#brief"), pg.inner_text("#brief"))

    # a change heard while a send is under way is not drawn over the answered row from the read made before the answer
    pg.keyboard.press("Escape"); pg.wait_for_selector("#brief", state="hidden")
    tap(card(6, "Wait")); tap(ROW.format(6) + " form.hanswer button[value=answer]")
    changed(pg, lambda: decision(6, "decision 6 during the send", age=6 * 3600))
    SENT = "() => { const li = document.querySelector('li#task-a-6'); return li.classList.contains('sent') && li.querySelector('form.hanswer').hidden }"
    check(f"{tag}: the answered row says it was sent", soon(pg, SENT, timeout=8000), pg.inner_text(ROW.format(6)))
    pg.wait_for_timeout(1200)
    check(f"{tag}: ... and stays so: the read made before the answer is not drawn over it", pg.evaluate(SENT), pg.inner_text(ROW.format(6)))

    # a read still under way when the answer is recorded was made before it: it is read again, not drawn
    RECORD.append(lambda: item(2, "decision 2 answered", mover="alpha-build", next="alpha-build: build it"))
    tap(card(2, "Wait")); tap(ROW.format(2) + " form.hanswer button[value=answer]")
    SLOW.append(4)
    changed(pg, lambda: decision(2, "decision 2 before the slow read", age=2 * 3600))
    pg.wait_for_timeout(5000)
    ASKS = "() => !!document.querySelector('li#task-a-2 form.hanswer:not([hidden]) button[value=answer]')"
    check(f"{tag}: a read made before the answer and returned after it does not bring the question back", not pg.evaluate(ASKS), pg.inner_text(ROW.format(2)))

    check(f"{tag}: the document was never reloaded", pg.evaluate("() => window.stayed === true"))
    check(f"{tag}: no script error", not errs, errs)
    ctx.close()


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{srv.server_address[1]}"

from playwright.sync_api import sync_playwright
try:
    with sync_playwright() as p:
        try: br = p.chromium.launch()
        except Exception as e:
            print(f"no browser: {str(e).splitlines()[0][:200]}\n  install it once: uvx playwright@1.63.0 install chromium"); sys.exit(1)
        for path in ("/", "/home"):
            for width in (390, 1280):
                for part in (run, held):
                    try:
                        part(br, path, width)
                    except Exception as e:      # a page that never got there: the rest still runs
                        check(f"{path} at {width} px: {part.__name__} finished", False, str(e).splitlines()[0])
        br.close()
finally:
    srv.shutdown()

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails or not ran else 0)
