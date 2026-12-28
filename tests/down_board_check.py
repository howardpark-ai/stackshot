"""The page at `/` while a board cannot be reached (a browser; run by .github/workflows/browser.yml, not in the suite loop). web/all_boards.py reads the boards, web/all_boards_view.py draws them, and the
page's own update script (web/landing_live.py) swaps the new draw in; this check takes one board away and brings it back under that script. The reads are the real `read_all`: only the other board's
HTTP call is replaced, by rows this board's renderer drew from made-up items (a temporary folder, no live store, no network), or by a refused connection while the board is "down". At 390 and 1280 px:

  - a board that goes down after a good load keeps its counts and rows, a notice names it, and the notice goes when it answers again;
  - a board that is down from the first load shows a dash, never 0, on the cards and the headings (of `/` and of `/closed`), a notice names it, and its numbers appear when it answers;
  - with another board that does answer, no card or heading reads 0 while one board is unknown;
  - after a restart (at 390 px, light and dark) a board that is down keeps its counts and rows, marked as last known with their time, and the page refills when it answers, with no reload;
  - after a restart, rows kept only seconds ago are shown with no late notice;
  - on the real `/closed` route with its real event stream, a board that answers after 2 s is shown from its last read as slow, then its new rows are swapped in and the notice goes, with no reload;
  - after the script reads the board again, changed or not, the header's age reads now, not the time since the page was loaded;
  - in each state the page does not scroll sideways and the notice, the cards and the sections lie inside the window.

    tests/run-suite down_board_check     -> exit 0 / 1
    (the browser, once per machine: uvx playwright@1.63.0 install chromium)"""
import asyncio, importlib, json, logging, os, pathlib, re, subprocess, sys, threading, time, types
import http.server
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _look_assets, _live_stub
tmp = _scratch.mkdtemp(prefix="downboardchk-"); T = pathlib.Path(tmp)
toml = pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8")
toml, _n = re.subn(r'(?m)^session_links = "[^"]*"', 'session_links = ""', toml); assert _n == 1
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml, _n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] "]', toml); assert _n == 1
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n", encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state/site", "secrets", "touch", "brain/projects"): (T / d).mkdir(parents=True)
now = time.time()


def item(i, subject, age, status="open", **meta):
    meta = {"owner": "alpha-build", "project": "projects/alpha", **meta}
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": subject, "description": "- A fixture item.", "status": status, "updated": now - age, "state_updated": now - age,
                                                    "confirmed": now - age, "metadata": meta}))


item(1, "[work] agent job", 3 * 3600, mover="alpha-build", next="alpha-build: build it")
item(2, "[work] decision", 6 * 86400, needs=["decision"], ask="Decide: ship it? · Recommend: yes · Stakes: low · By: Mon", next="ada: decide")
item(3, "[work] blocked", 2 * 86400, after=["a1"], next="alpha-build: continue once a1 is done")
(T / "store/next-id").write_text("100"); (T / "store/anchors.json").write_text("{}")
git = lambda *a: subprocess.run(["git", "-C", f"{tmp}/store", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)
git("init", "-q"); git("add", "-A"); git("commit", "-q", "-m", "fixture")
sys.path.insert(0, STACK); logging.disable(logging.WARNING)
from stackshot.web import all_boards as _ab, home_rows as _rows, landing_live as _ll
from stackshot.web.routes import my_boards as _mb, my_boards_links as _mbl

WHO = "ada@example.invalid"
BOARDS = (("main", "main"), ("side", "side"))
DOWN = set()      # the boards that refuse a connection
REFUSE = set()    # the boards that answer that the person may not read them
ROWS = _rows.read("")
DELAY = [0.0]      # seconds the other board takes to answer


async def over_http(settings, backend, member, page=1, lang="en", lean=False, cards=True):
    await asyncio.sleep(DELAY[0])
    if backend.name in DOWN:
        raise ConnectionRefusedError
    if backend.name in REFUSE:
        return _ab.Read(backend.name, "", _ab.REFUSED)
    return _ab.Read(backend.name, "", _ab.OK, json.loads(json.dumps(ROWS)))


def wire():
    """this server is the board "main"; "side" is asked over HTTP (the call above)"""
    _ab._members = types.SimpleNamespace(board_ids_of=lambda address: BOARDS, member_key_of=lambda address: "ada")
    _ab._door = types.SimpleNamespace(settings=lambda: types.SimpleNamespace(board="main"))
    _ab._fc = types.SimpleNamespace(parse=lambda: (types.SimpleNamespace(backends=[types.SimpleNamespace(name="side", kind="board")], identity_secret_file="x"),))
    _ab._over_http = over_http
    _ab.CACHE_SECONDS = 0      # each request reads again
    _ab.QUIET_SECONDS = 0.0      # a late board is named at once, however young its copy (the young copy has its own check below)
    if hasattr(_ab, "_kept_rows"):
        _ab._kept_rows.rights = lambda address: "ada"      # no members file here: the one person's rights, unchanging


wire()
_mb._own = lambda name: name == "main"
_mb.enabled = _mbl.enabled = lambda: True


def draw(path, query):
    scope = tuple(n for v in re.findall(r"(?:^|&)board=([^&]*)", query) for n in v.split(",") if n)
    reads = asyncio.run(_ab.read_all(WHO, frozenset(scope) if scope else None))
    return _mb.with_account(_mb.page(BOARDS, member=True, reads=reads, scope=scope, closed=(path == "/closed")), WHO)


class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def _send(self, code, body, ctype):
        self.send_response(code); self.send_header("Content-Type", ctype); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)

    def do_GET(self):
        path, _, query = self.path.partition("?")
        icon = _look_assets.asset(self.path)
        if icon is not None:
            return self._send(200, icon[1], icon[0])
        if path.endswith("/answer-tokens"):
            return self._send(200, b"{}", "application/json")
        if path in ("/", "/closed"):
            if "live=1" in query.split("&"):      # what the page's event stream says (routes/my_boards.py _stream), read once per connection (_live_stub.py)
                return self._send(200, json.dumps({"v": _ll.version(draw(path, query))}).encode("utf-8"), "application/json")
            return self._send(200, draw(path, query).encode("utf-8"), "text/html; charset=utf-8")
        self._send(404, b"", "text/plain")


fails = []; ran = []


def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:600]}" if got is not None else ""), flush=True)


STATE = r"""() => { const shown = e => !!e && e.getClientRects().length > 0; const vw = document.documentElement.clientWidth;
  const boxes = [...document.querySelectorAll('nav.hcards a.hcard, #boards > *')].filter(shown);
  return {cards: [...document.querySelectorAll('nav.hcards a.hcard b')].map(b => b.textContent.trim()),
    heads: [...document.querySelectorAll('#boards > section > details.fold > summary > h2 .count, #boards h2.lsec .count')].map(c => c.textContent.trim()),
    rows: [...document.querySelectorAll('#boards li.irow')].map(li => (li.querySelector('.ir-id') || {}).textContent),
    notice: [...document.querySelectorAll('#boards .conn.down')].filter(shown).map(e => e.innerText.trim()).join(' | '),
    wide: document.documentElement.scrollWidth - vw, outside: boxes.filter(e => { const r = e.getBoundingClientRect(); return r.left < -0.5 || r.right > vw + 0.5 }).map(e => e.id || e.className),
    mark: document.querySelector('meta[name="stackshot-landing"]').content}; }"""


def fits(tag, s):
    check(f"{tag}: no sideways scroll, and the notice, cards and sections lie inside the window", s["wide"] <= 0 and not s["outside"], (s["wide"], s["outside"]))


def update(pg, down):
    """Take `down` away and let the page's own script fetch and swap, as it does when its event stream says the page changed (a reconnect asks at once)."""
    mark = pg.evaluate(STATE)["mark"]
    DOWN.clear(); DOWN.update(down)
    pg.wait_for_timeout(2100)
    pg.evaluate("() => window.dispatchEvent(new Event('online'))")
    try: pg.wait_for_function("m => document.querySelector('meta[name=\"stackshot-landing\"]').content !== m", arg=mark, timeout=8000)
    except Exception: pass      # no change drawn: the checks that follow say what is missing
    return pg.evaluate(STATE)


# the header's age: how old its time stamp is and what it says
AGE = "() => { const s = document.querySelector('#rendered [data-ts]'); return s && {seconds: Date.now() / 1000 - +s.getAttribute('data-ts'), text: s.textContent}; }"
BACKDATE = "() => { const s = document.querySelector('#rendered [data-ts]'); s.setAttribute('data-ts', String(Math.floor(Date.now() / 1000) - 2760)); s.textContent = '46 min ago'; }"


def age_after(pg, down):
    """The header's age once the script has read again, the page having been made to look 46 minutes old."""
    pg.evaluate(BACKDATE); DOWN.clear(); DOWN.update(down)
    pg.wait_for_timeout(2100)
    pg.evaluate("() => window.dispatchEvent(new Event('online'))")
    try: pg.wait_for_function("() => document.querySelector('#rendered [data-ts]').textContent !== '46 min ago'", timeout=8000)
    except Exception: pass      # still the old age: the check says so
    return pg.evaluate(AGE)


def fresh(ctx, url, down):
    _ab.clear(); DOWN.clear(); DOWN.update(down); REFUSE.clear()
    pg = ctx.new_page(); errs = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.goto(url); pg.wait_for_timeout(300)
    return pg, errs


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{srv.server_address[1]}"

from playwright.sync_api import sync_playwright
try:
    with sync_playwright() as p:
        br = p.chromium.launch()
        for width in (390, 1280):
            ctx = br.new_context(viewport={"width": width, "height": 800}); ctx.add_init_script(_live_stub.ONE_SHOT)

            tag = f"{width} px, down after a good load"
            pg, errs = fresh(ctx, URL + "/?board=side", ())
            good = pg.evaluate(STATE)
            check(f"{tag}: the good load has counts, rows and no notice", good["rows"] and good["cards"][:2] != ["0", "0"] and not good["notice"], good)
            a = age_after(pg, ())
            check(f"{tag}: a read that finds nothing changed leaves the header's age at now", a["seconds"] < 60 and "46" not in a["text"], a)
            a = age_after(pg, {"side"})
            check(f"{tag}: ... and so does one that swaps a change in", a["seconds"] < 60 and "46" not in a["text"], a)
            a = age_after(pg, ())
            s = update(pg, {"side"})
            check(f"{tag}: the cards and headings keep the last counts", s["cards"] == good["cards"] and s["heads"] == good["heads"], (good["cards"], s["cards"], s["heads"]))
            check(f"{tag}: the list keeps its last rows", s["rows"] == good["rows"], (good["rows"], s["rows"]))
            check(f"{tag}: a visible notice names the board", "side" in s["notice"], s["notice"])
            fits(tag, s)
            pg.reload(); r = pg.evaluate(STATE)
            check(f"{tag}: a reload keeps them too", r["cards"] == good["cards"] and r["rows"] == good["rows"] and "side" in r["notice"], r)
            s = update(pg, ())
            check(f"{tag}: the board answers again and the notice goes", not s["notice"] and s["cards"] == good["cards"] and s["rows"] == good["rows"], s)
            REFUSE.add("side"); pg.reload(); r = pg.evaluate(STATE); REFUSE.clear()
            check(f"{tag}: a board that then refuses the read keeps nothing on the page", not r["rows"], r)
            DOWN.add("side"); pg.reload(); r = pg.evaluate(STATE); DOWN.clear()
            check(f"{tag}: ... and nothing comes back when it goes down after that", not r["rows"] and "0" not in r["cards"], r)
            check(f"{tag}: no script error", not errs, errs); pg.close()

            tag = f"{width} px, down from the first load"
            pg, errs = fresh(ctx, URL + "/?board=side", {"side"})
            s = pg.evaluate(STATE)
            dash = chr(0x2013)
            check(f"{tag}: every card shows a dash, no number", s["cards"] == [dash] * 5, s["cards"])
            check(f"{tag}: every heading shows a dash", s["heads"] == [dash] * 4, s["heads"])
            check(f"{tag}: a visible notice names the board", "side" in s["notice"], s["notice"])
            fits(tag, s)
            s = update(pg, ())
            check(f"{tag}: the numbers and rows appear when the board answers", not s["notice"] and s["rows"] == good["rows"] and s["cards"] == good["cards"], s)
            check(f"{tag}: no script error", not errs, errs); pg.close()

            tag = f"{width} px, one of two boards down from the first load"
            pg, errs = fresh(ctx, URL + "/", {"side"})
            s = pg.evaluate(STATE)
            check(f"{tag}: the answering board's rows are shown and no card or heading reads 0", s["rows"] and "0" not in s["cards"] + s["heads"] and "side" in s["notice"], s)
            fits(tag, s); pg.close()

            tag = f"{width} px, the Closed page, down from the first load"
            pg, errs = fresh(ctx, URL + "/closed?board=side", {"side"})
            s = pg.evaluate(STATE)
            check(f"{tag}: no count reads 0 and a notice names the board", s["heads"] == [chr(0x2013)] * 2 and "0" not in s["cards"] and "side" in s["notice"], s)
            fits(tag, s); pg.close()
            ctx.close()
        shade = []
        for scheme in ("light", "dark"):
            tag = f"390 px {scheme}, down after a restart"
            ctx = br.new_context(viewport={"width": 390, "height": 800}, color_scheme=scheme); ctx.add_init_script(_live_stub.ONE_SHOT)
            pg, errs = fresh(ctx, URL + "/?board=side", ())
            good = pg.evaluate(STATE)
            importlib.reload(_ab); wire(); DOWN.add("side")      # a restart: nothing of the board is held in memory
            pg.reload(); s = pg.evaluate(STATE)
            check(f"{tag}: the cards and headings keep the last counts", s["cards"] == good["cards"] and s["heads"] == good["heads"], (good, s))
            check(f"{tag}: the rows of the last good answer stay on screen", good["rows"] and s["rows"] == good["rows"], (good["rows"], s["rows"]))
            marks = [m.strip() for m in pg.locator("#boards p.lastk").all_text_contents()]   # text, not inner text: a mark in a folded section is not rendered
            check(f"{tag}: the notice and each section say the numbers are last known, with their time", "side" in s["notice"] and marks and all(re.match(r"Last known, .*\d\d:\d\d", m) for m in marks), (s["notice"], marks))
            check(f"{tag}: the marks are drawn", pg.locator("#boards details[open] p.lastk").first.is_visible())
            fits(tag, s)
            shade.append(pg.evaluate("() => getComputedStyle(document.body).backgroundColor"))
            pg.evaluate("() => { window.stayed = true }")
            s = update(pg, ())
            check(f"{tag}: the board answers and the page refills with no reload", not s["notice"] and s["rows"] == good["rows"] and pg.evaluate("() => window.stayed === true && !document.querySelector('#boards p.lastk')"), s)
            check(f"{tag}: no script error", not errs, errs); ctx.close()
        check("the light and dark pages differ", len(set(shade)) == 2, shade)
        ctx = br.new_context(viewport={"width": 390, "height": 800}); ctx.add_init_script(_live_stub.ONE_SHOT)
        tag = "390 px, a restart of seconds"
        pg, errs = fresh(ctx, URL + "/?board=side", ())
        good = pg.evaluate(STATE)
        importlib.reload(_ab); wire(); _ab.QUIET_SECONDS = 60.0; DOWN.add("side")
        pg.reload(); s = pg.evaluate(STATE); DOWN.clear()
        check(f"{tag}: the rows stay and nothing calls the board late", good["rows"] and s["rows"] == good["rows"] and not s["notice"] and not pg.locator("#boards p.lastk").count(), s)
        check(f"{tag}: no script error", not errs, errs); ctx.close(); wire()
        # the real route and its real event stream, served by uvicorn: a board that is only slow
        import socket, uvicorn
        from starlette.applications import Starlette
        from starlette.routing import Route
        from stackshot.web.routes import board_pages as _bp

        async def no_panel(request):
            return (), {}

        _bp.panel_state = no_panel
        _mb._signin = types.SimpleNamespace(_ui_signed_address=lambda r: WHO, _ui_email=lambda r: WHO, _ui_session_of=lambda r: 0, _ui_is_navigation=_mb._signin._ui_is_navigation)
        _mb._door_members = types.SimpleNamespace(listed=lambda w: True, boards_of=lambda w: BOARDS, board_ids_of=lambda w: BOARDS)

        def side_rows(n):
            item(n, f"[work] close {n}", 3600, status="completed")
            _rows.clear()
            return _rows.read("")

        old = side_rows(4)
        new = side_rows(5)
        assert old["counts"] != new["counts"], (old["counts"], new["counts"])
        sock = socket.socket(); sock.bind(("127.0.0.1", 0))
        real = uvicorn.Server(uvicorn.Config(Starlette(routes=[Route("/closed", _mb.closed_review)]), log_level="warning", timeout_graceful_shutdown=1))
        serving = threading.Thread(target=real.run, kwargs={"sockets": [sock]}, daemon=True); serving.start()
        for _ in range(100):
            if real.started: break
            time.sleep(0.1)
        assert real.started, "the server did not start"
        closed_url = f"http://127.0.0.1:{sock.getsockname()[1]}/closed?board=side"
        try:
            for width in (390, 1280):
                tag = f"{width} px, a slow board on the real stream"
                ctx = br.new_context(viewport={"width": width, "height": 800})
                ROWS, DELAY[0] = old, 0.0
                _ab.clear(); DOWN.clear(); REFUSE.clear()
                pg = ctx.new_page(); errs = []
                pg.on("pageerror", lambda e: errs.append(str(e)))
                pg.goto(closed_url); good = pg.evaluate(STATE)
                pg.goto("about:blank")
                ROWS, DELAY[0] = new, 2.0
                _ab.drop()
                pg.goto(closed_url); pg.evaluate("() => { window.stayed = true }"); s = pg.evaluate(STATE)
                check(f"{tag}: the page shows the old rows and says the board is slow", good["rows"] and s["rows"] == good["rows"] and "Slow to answer: side." in s["notice"], (good["rows"], s))
                try:
                    pg.wait_for_function("() => !document.querySelector('#boards .conn.down')", timeout=20000)
                except Exception: pass      # still there: the check below says so
                s = pg.evaluate(STATE)
                check(f"{tag}: the fresh rows are swapped in and the notice goes, with no reload", not s["notice"] and len(s["rows"]) > len(good["rows"]) and pg.evaluate("() => window.stayed === true"), (good["rows"], s))
                fits(tag, s)
                check(f"{tag}: no script error", not errs, errs); ctx.close()
        finally:
            DELAY[0] = 0.0
            real.should_exit = True; serving.join(10)
        br.close()
finally:
    srv.shutdown()

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
