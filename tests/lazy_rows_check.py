"""The rows of the closed states on the all-boards page come when their fold opens (a browser; run by .github/workflows/browser.yml, not in the suite loop). The page and its rows part are drawn by the real renderers from
made-up items in a temporary folder and served from a loopback server of its own (no live store, no network). It checks that: the page is sent with no row of a closed state and with the headers' counts; opening a fold
fetches and draws them once; a link into such a row opens its folds and brings it into view; a note kept in this browser is back on its row; an in-place update keeps the rows drawn and current; a failed fetch says so
and offers a retry, never an empty fold; back leaves the fold open with its rows and the scroll where it was.

    tests/run-suite lazy_rows_check     -> exit 0 / 1
    (the browser, once per machine: uvx playwright@1.63.0 install chromium)"""
import http.server, json, logging, os, pathlib, re, subprocess, sys, threading, time, urllib.parse
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _env
tmp = _scratch.mkdtemp(prefix="lazyrowschk-"); T = pathlib.Path(tmp)
toml = pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8")
toml, _n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] "]', toml); assert _n == 1
_env.write(tmp, toml, rulebook=False)
(T / "RULES.md").write_text("# rules\n", encoding="utf-8")
for d in ("store/a", "fleet/a", "state/site", "secrets", "touch", "brain/projects", "pages"): (T / d).mkdir(parents=True)
now = time.time(); D = 86400


def item(i, subject, **meta):
    meta = {"owner": "alpha-build", "project": "projects/alpha", **meta}
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": subject, "description": "- A fixture item.", "status": "open", "updated": now - 3600, "state_updated": now - 3600,
                                                    "confirmed": now - 3600, "metadata": meta}))


item(1, "[work] a decision", needs=["decision"], ask="Decide: ship it? · Recommend: yes · Stakes: low · By: Mon", next="ada: decide")
for i in range(10, 40):
    item(i, f"[work] waiting job {i}", until=time.strftime("%Y-%m-%d", time.gmtime(now + (i - 5) * D)), wait_reason="a date")
(T / "store/next-id").write_text("100"); (T / "store/anchors.json").write_text("{}")
git = lambda *a: subprocess.run(["git", "-C", f"{tmp}/store", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)
git("init", "-q"); git("add", "-A"); git("commit", "-q", "-m", "fixture")
sys.path.insert(0, STACK); logging.disable(logging.INFO)
from stackshot.web import all_boards as _ab, home_rows as _rows
from stackshot.web.routes import my_boards as _mb, my_boards_links as _mbl
_mb._own = lambda name: True
_mb.enabled = _mbl.enabled = lambda: True

fails = []; ran = []


def check(name, cond, got=None):
    ran.append(name)
    print(("ok   " if cond else "FAIL ") + name + ("" if cond or got is None else f": {str(got)[:600]}"), flush=True)
    if not cond: fails.append(name)


ASKED, BROKEN = [], [False]
PUSH, STOP = threading.Event(), threading.Event()      # the update stream: one event when PUSH is set


def reads():
    _rows.clear()
    return [_ab.Read("main", "main", "ok", _rows.read(""))]


class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def do_GET(self):
        u = urllib.parse.urlsplit(self.path); q = urllib.parse.parse_qs(u.query)
        code, body = 404, "not found"
        if "live" in q:
            self.send_response(200); self.send_header("Content-Type", "text/event-stream"); self.end_headers()
            try:
                while not STOP.is_set():
                    if PUSH.wait(0.1):
                        PUSH.clear(); self.wfile.write(b'data: {"v": "changed"}\n\n'); self.wfile.flush()
            except OSError:
                pass
            return
        if u.path == "/":
            if q.get("part") == ["rows"]:
                ASKED.append(q["list"][0])
                if not BROKEN[0]: code, body = 200, _mb.rows_part(reads(), q["list"][0])
            else:
                code, body = 200, _mb.page((("main", "main"),), member=True, reads=reads(), scope=("main",))
        elif u.path.endswith("/answer-tokens"):      # as the board answers: a form that stays without its token changes the rows' height
            code, body = 200, json.dumps({g: "tok-" + g for g in ",".join(q.get("ids", [])).split(",") if g})
        elif u.path == "/away":
            code, body = 200, "<!doctype html><p id=away>away</p>"
        data = body.encode()
        self.send_response(code); self.send_header("Content-Type", "text/html; charset=utf-8"); self.send_header("Cache-Control", "no-store"); self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{srv.server_address[1]}/"
first = _mb.page((("main", "main"),), member=True, reads=reads(), scope=("main",))
WAIT = "#waiting-list li.irow"
check("the page is sent without the closed state's rows, with its header's count", "waiting job" not in first and 'data-part="waiting"' in first and re.search(r'Waiting.*?<span class="count">30</span>', first) is not None)
try:
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        br = p.chromium.launch()
        try:
            def fresh():
                ctx = br.new_context(viewport={"width": 390, "height": 844}); pg = ctx.new_page(); errors = []
                pg.on("pageerror", lambda e: errors.append(str(e)))
                return ctx, pg, errors
            ctx, pg, errors = fresh(); ASKED.clear()
            pg.goto(URL + "?board=main"); pg.wait_for_timeout(300)
            check("nothing is fetched while the fold is closed", not ASKED and pg.locator(WAIT).count() == 0, ASKED)
            pg.click("#waiting-list summary h2"); pg.wait_for_selector(WAIT)
            pg.click("#waiting-list summary h2"); pg.click("#waiting-list summary h2"); pg.wait_for_timeout(200)
            check("opening the fold draws every row, fetched once", pg.locator(WAIT).count() == 30 and ASKED == ["waiting"], (pg.locator(WAIT).count(), ASKED))
            rid = pg.locator(WAIT).nth(25).get_attribute("id")
            item(12, "[work] waiting job renamed", until=time.strftime("%Y-%m-%d", time.gmtime(now + 7 * D)), wait_reason="a date")
            PUSH.set(); pg.wait_for_selector("text=waiting job renamed", timeout=15000)
            check("an in-place update keeps the fold open with its rows, now current", pg.locator(WAIT).count() == 30 and pg.evaluate("document.querySelector('#waiting-list details.fold').open"), pg.locator(WAIT).count())
            pg.evaluate("window.scrollTo(0, 900)"); pg.wait_for_timeout(800)
            row, top = pg.evaluate("() => { const l = [...document.querySelectorAll('#waiting-list li.irow')].find(l => l.getBoundingClientRect().top > 100); return [l.id, l.getBoundingClientRect().top] }")
            pg.goto(URL + "away"); pg.go_back(); pg.wait_for_selector(WAIT); pg.wait_for_timeout(800)
            back = pg.evaluate("i => document.getElementById(i).getBoundingClientRect().top", row)
            check("back keeps the fold open with its rows drawn, the row that was on screen where it was", pg.locator(WAIT).count() == 30 and abs(back - top) < 20, (top, back, pg.locator(WAIT).count()))
            check("no script error", not errors, errors); ctx.close()

            check("a row has an id a link can name", bool(rid), rid)
            ctx, pg, errors = fresh()
            pg.goto(URL + "?board=main#" + str(rid)); pg.wait_for_selector("#" + str(rid), state="visible")
            pg.wait_for_timeout(300)
            top = pg.evaluate("i => document.getElementById(i).getBoundingClientRect().top", rid)
            check("a link into a row of a closed fold opens it and brings the row into view", 0 <= top < 844, top); ctx.close()

            ctx, pg, errors = fresh()
            pg.add_init_script("""sessionStorage.setItem('ss-brief-drafts', JSON.stringify({a12: {e: 'kept words'}}))""")
            pg.goto(URL + "?board=main"); pg.click("#waiting-list summary h2"); pg.wait_for_selector(WAIT); pg.wait_for_timeout(200)
            check("what this browser kept for a row is put back on it when it is drawn", pg.locator("#waiting-list li.irow", has_text="kept words").count() == 1, errors); ctx.close()

            ctx, pg, errors = fresh(); BROKEN[0] = True
            pg.goto(URL + "?board=main"); pg.click("#waiting-list summary h2"); pg.wait_for_selector("#waiting-list .lfail", state="visible")
            check("a failed fetch says the list could not be loaded and offers a retry", "Could not load this list." in pg.inner_text("#waiting-list") and pg.locator("#waiting-list button.lretry").is_visible(), pg.inner_text("#waiting-list"))
            BROKEN[0] = False; pg.click("#waiting-list button.lretry"); pg.wait_for_selector(WAIT)
            check("the retry draws the rows and takes the failure away", pg.locator(WAIT).count() == 30 and pg.locator("#waiting-list .lfail").count() == 0 and not errors, (pg.locator(WAIT).count(), errors)); ctx.close()
        finally:
            br.close()
finally:
    STOP.set(); srv.shutdown()
print(("ok" if not fails else "FAILED") + f": lazy rows check, {len(ran)} checks" + (f", {len(fails)} failed" if fails else ""))
sys.exit(1 if fails else 0)
