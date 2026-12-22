"""An item's link (`/?item=<board>/<id>`) in a browser (run by .github/workflows/browser.yml, not in the suite loop). The page comes with the item and without the lists, which arrive afterwards
(routes/my_boards.py item_first, web/landing_live.py). This check serves the real server over TLS on loopback, from a temporary folder of made-up items (no live store, no network), with a stand-in for a second
board, and holds the lists' request back to see the page before they arrive:

  - the first answer holds the item, shown in the panel, and no list; no count reads as a number; the plain `/` comes whole, as ever;
  - Back lands on the page the link was opened from, and Close leaves `/` with the lists, before and after they arrive;
  - when the lists arrive, the open item's row is marked, a draft written meanwhile is in it, a stored fold choice holds and the counts are numbers; the live refresh then changes a row in place;
  - an answer sent before the lists arrive is recorded, "Next" waits for them, and a list read begun before the answer is not drawn;
  - lists that cannot be read are said so, with a button that asks again, and never drawn as empty or zero;
  - a reload keeps the lists' scroll position; another board's item is read from that board at once; the narrow sheet closes onto the lists.

    tests/run-suite item_link_check     -> exit 0 / 1
    (the browser, once per machine: uvx playwright@1.63.0 install chromium)"""
import http.server, json, logging, os, pathlib, re, socket, subprocess, sys, threading, time
from urllib.parse import urlsplit
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="itemlinkchk-"); T = pathlib.Path(tmp)
EMAIL = "oliver@example.org"
SECRET = "s" * 48


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0)); return s.getsockname()[1]


PORT, BARN = free_port(), free_port()
BOARD = f"https://localhost:{PORT}"
subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1", "-subj", "/CN=localhost", "-addext", "subjectAltName=DNS:localhost,IP:127.0.0.1",
                "-keyout", str(T / "tls.key"), "-out", str(T / "tls.crt")], check=True, capture_output=True)
MEMBERS = T / "members.json"
MEMBERS.write_text(json.dumps({"oliver": {"boards": ["main", "barn"], "emails": [EMAIL]}}), encoding="utf-8")
(T / "secrets").mkdir()
for name in ("identity", "barn-token"):
    (T / "secrets" / name).write_text(SECRET); (T / "secrets" / name).chmod(0o600)
toml = _instance.apply(pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8"))
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml = _instance.set_person(toml)
for pat, rep in ((r'(?m)^prefixes = .*$', 'prefixes = ["[home] "]'), (r'(?m)^board_url = "[^"]*"', f'board_url = "{BOARD}"'), (r'(?m)^base_url = "[^"]*"', f'base_url = "{BOARD}"'),
                 (r'(?m)^emails = \[[^\]]*\]', f'emails = ["{EMAIL}"]'), (r'(?m)^ui_open = true', 'ui_open = false')):
    toml, n = re.subn(pat, rep, toml); assert n == 1, pat
toml += f'''
[behind_frontdoor]
members_file = "{MEMBERS}"
board_name = "main"
identity_secret_file = "{tmp}/secrets/identity"

[frontdoor]
identity_header = "x-forwarded-user"
identity_secret_file = "{tmp}/secrets/identity"
members_file = "{MEMBERS}"

[[frontdoor.backends]]
name = "main"
url = "http://127.0.0.1:{PORT}/mcp"
token_file = "{tmp}/secrets/barn-token"

[[frontdoor.backends]]
name = "barn"
url = "http://127.0.0.1:{BARN}/mcp"
token_file = "{tmp}/secrets/barn-token"
'''
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state/site", "brain/projects", "touch"): (T / d).mkdir(parents=True)
OWNER = "00000000-0000-4000-8000-000000000001"
now = time.time()
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({OWNER: {"name": "home-here", "machine": "a", "seen": now}}))
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project",
                                                                                "session": "home-here", "status": "active", "board": [], "board_open": 0}}}))
(T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")
ASK = "Decide: whether to ship the sample app · Recommend: ship · Stakes: low · By: no date"
OPTS = [{"label": "Wait", "line": "Wait for the next window", "recommended": False}, {"label": "Ship", "line": "Ship it now", "recommended": True}]


def git(*a): subprocess.run(["git", "-C", str(T / "store"), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)


def item(i, subject, ask=True, **meta):
    m = {"owner": OWNER, "project": "projects/alpha", "next": "the next step", **meta}
    if ask: m.update(needs=["decision"], ask=ASK, options=OPTS)
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] {subject}", "description": "- A fixture item.", "status": "open",
                                                     "updated": now - 3600 - i, "state_updated": now - 3600 - i, "confirmed": now - 3600, "metadata": m}))


for i in range(1, 5):
    item(i, f"sample question a{i}")
for i in range(10, 60):
    item(i, f"work under way a{i}", ask=False)
(T / "store/next-id").write_text("1000"); (T / "store/anchors.json").write_text("{}")
git("init", "-q"); git("add", "-A"); git("commit", "-q", "-m", "fixture")

sys.path.insert(0, STACK); logging.disable(logging.INFO)
import uvicorn
from stackshot.web import server, board_home, home_rows as _rows, all_boards as _ab
from stackshot.service import answer as answer_svc, telling
from stackshot.web import publish as _web_publish, page_debts as _web_page_debts
from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route
from stackshot.web.auth import signin as _signin
_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
_signin._ui_client_id = lambda: "test-client"      # a board with a browser sign-in of its own, so it serves the lists of every board at `/` (my_boards.enabled)
_signin._auth_mode = lambda: "google"
_web_page_debts._owing_note = lambda debtor: ""
telling.tell_woken = lambda *a, **k: None
answer_svc._answer_deliver = lambda *a, **k: []

BARN_ROWS = json.dumps(_rows.read(_rows.viewer_of(EMAIL))).replace("sample question", "barn question").replace("work under way", "barn work").encode()


class Barn(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(BARN_ROWS))); self.end_headers(); self.wfile.write(BARN_ROWS)

    def log_message(self, *a): pass


fails, ran = [], []


def check(name, cond, got=None):
    ran.append(name); print(("ok   " if cond else "FAIL ") + name + ("" if cond or got is None else f": {str(got)[:900]}"), flush=True)
    if not cond: fails.append(name)


def cookie():
    return {"name": _signin._UI_COOKIE, "value": _signin._ui_sign(json.dumps({"email": EMAIL, "exp": time.time() + 3600})), "domain": "localhost", "path": "/",
            "secure": True, "httpOnly": True, "sameSite": "Lax"}


class Lists:
    """The page's own fetches of `/` (the lists): held until `release`, or failed while `broken`."""
    def __init__(self, pg):
        self.page, self.held, self.hold, self.broken, self.seen = pg, [], True, False, 0
        self.early = False      # held after the server has answered, so the rows are from before anything sent later
        pg.route(lambda url: urlsplit(url).path == "/", self.on)

    def on(self, route):
        if route.request.resource_type != "fetch": return route.continue_()
        self.seen += 1
        if self.broken: return route.abort()
        if not self.hold: return route.continue_()
        if not self.early: return self.held.append(route)
        got = route.fetch()
        self.held.append(lambda: route.fulfill(response=got))

    def wait(self, n):
        """whether the page has asked for the lists `n` times, within 8 s"""
        for _ in range(80):
            if self.seen >= n: return True
            self.page.wait_for_timeout(100)
        return False

    def holds(self):
        """whether a fetch of the lists comes to be held, within 8 s (with `early`, the server has answered it by then)"""
        for _ in range(80):
            if self.held: return True
            self.page.wait_for_timeout(100)
        return False

    def release(self):
        self.hold = False
        while self.held: self.let(self.held.pop(0))

    @staticmethod
    def let(held):
        held() if callable(held) else held.continue_()


def shows(pg, js, timeout=8000, arg=None):
    """whether `js` comes to hold"""
    try:
        pg.wait_for_function(js, arg=arg, timeout=timeout); return True
    except Exception:  # noqa: BLE001  — the check reports it
        return False


def markup(html):
    """the page without its scripts: what is drawn"""
    return re.sub(r"(?s)<script\b.*?</script>", "", html)


PENDING = "() => !!document.querySelector('#boards[data-pending]')"
ARRIVED = "() => !!document.querySelector('#boards') && !document.querySelector('#boards[data-pending]') && !!document.querySelector('#boards li.irow')"
ITEM = "(k) => { const p = document.getElementById('brief'), a = p && p.querySelector('article.bitem'); return !!a && !p.hidden && a.getClientRects().length > 0 && a.getAttribute('data-key') === k }"
ROW = "li.irow.hrow:has(a.ir-link[href='/?item=main/a{}'])"
COUNTS = "() => [...document.querySelectorAll('#counts .hcard b')].map(b => b.textContent)"


def poll(pg):
    pg.wait_for_timeout(2100); pg.evaluate("() => window.dispatchEvent(new Event('focus'))")


def run(br):
    errors = []

    def fresh(width=1280, height=800, **kw):
        ctx = br.new_context(ignore_https_errors=True, viewport={"width": width, "height": height}, **kw); ctx.add_cookies([cookie()]); ctx.set_default_timeout(10000)
        pg = ctx.new_page(); pg.on("pageerror", lambda e: errors.append(str(e)))
        return ctx, pg

    def came(pg, url):
        """open `url` as a link does, from the Closed page; the response of the navigation"""
        pg.goto(BOARD + "/closed")
        return pg.goto(BOARD + url)

    # the plain home comes whole
    ctx, pg = fresh()
    r = pg.goto(BOARD + "/")
    check("plain / comes with its lists", "data-pending" not in markup(r.text()) and pg.locator("#boards li.irow").count() > 10)
    ctx.close()

    # before and after the lists; drafts, marking, folds, live refresh, Back
    ctx, pg = fresh(); lists = Lists(pg)
    ctx.add_init_script("localStorage.setItem('stackshot.fold.agents-at-work', '1')")
    r = came(pg, "/?item=main/a2")
    html = r.text()
    check("the first answer holds the item and no list row", 'data-key="a2"' in html and 'class="irow' not in markup(html), html[:200])
    check("the item is on screen before the lists", shows(pg, ITEM, arg="a2") and pg.evaluate(PENDING) and "sample question a2" in pg.inner_text("#brief"))
    got = pg.evaluate(COUNTS)
    check("no count reads as a number before the lists", len(got) == 5 and not any(c.strip().isdigit() for c in got), got)
    check("the page asked for the lists", lists.wait(1), lists.seen)
    pg.fill("#brief textarea[name=text]", "a draft written early")
    lists.release()
    check("the lists arrive", shows(pg, ARRIVED))
    check("the counts are numbers then", all(c.strip().isdigit() for c in pg.evaluate(COUNTS)), pg.evaluate(COUNTS))
    check("the open item's row is marked", shows(pg, "() => [...document.querySelectorAll('li.irow.is-open a.ir-link')].map(a => a.getAttribute('href')).join() === '/?item=main/a2'"))
    row_note = pg.locator(ROW.format(2) + " form.hanswer textarea[name=text]")
    check("the draft written before the lists is in the panel and the row", pg.input_value("#brief textarea[name=text]") == "a draft written early" and row_note.count() == 1 and row_note.input_value() == "a draft written early")
    check("a stored fold choice holds on the rows that came late", pg.evaluate("() => document.querySelector('#agents-at-work > details').open"))
    check("the other board's rows came too", "barn question" in pg.text_content("#boards"))
    pg.fill("#brief textarea[name=text]", "")      # a row with a half-written note holds the live refresh
    item(3, "sample question a3 rewritten"); git("add", "-A"); git("commit", "-q", "-m", "a3"); time.sleep(6); board_home._board_home_drop(); _rows.clear(); _ab.clear()
    poll(pg)
    check("the live refresh changes a row in place", shows(pg, "() => document.querySelector('#boards').textContent.includes('a3 rewritten')"))
    pg.go_back()
    check("Back lands where the link was opened from", urlsplit(pg.url).path == "/closed", pg.url)
    ctx.close()

    # close before and after the lists
    ctx, pg = fresh(); lists = Lists(pg)
    came(pg, "/?item=main/a2"); shows(pg, PENDING)
    pg.click("#brief [data-bact=close]")
    check("Close before the lists leaves /", pg.is_hidden("#brief") and urlsplit(pg.url).path == "/" and not urlsplit(pg.url).query, pg.url)
    lists.release()
    check("the lists arrive after Close, no row marked", shows(pg, ARRIVED) and pg.locator("li.irow.is-open").count() == 0)
    pg.go_back()
    check("Back after Close lands where the link was opened from", urlsplit(pg.url).path == "/closed", pg.url)
    ctx.close()

    # lists that cannot be read
    ctx, pg = fresh(); lists = Lists(pg); lists.broken = True
    came(pg, "/?item=main/a2")
    check("lists that fail are said so", shows(pg, "() => { const e = document.querySelector('#boards [role=alert]'); return !!e && e.getClientRects().length > 0 }"))
    got = pg.evaluate(COUNTS)
    check("failed lists are not zero or empty", pg.evaluate(PENDING) and not any(c.strip().isdigit() for c in got), got)
    check("the item stays usable", pg.evaluate(ITEM, "a2") and pg.locator("#brief button[name=act]").count() > 0)
    lists.broken = False; lists.hold = False
    pg.click("[data-lists-retry]")
    check("the button asks again and the lists arrive", shows(pg, ARRIVED))
    ctx.close()

    # an answer sent before the lists
    ctx, pg = fresh(); lists = Lists(pg); lists.early = True
    came(pg, "/?item=main/a4"); shows(pg, ITEM, arg="a4")
    check("the lists were read before the answer", lists.holds() and lists.seen == 1, (lists.seen, len(lists.held)))
    pg.click('#brief label.acard:has(input[value="Ship"])')
    pg.click('#brief button[name=act][value=answer]')
    check("an answer before the lists is sent", shows(pg, "() => !!document.querySelector('#brief .bsent .bnext')", 15000))
    said = [a for a in json.loads((T / "store/a/4.json").read_text())["metadata"].get("answers", []) if a.get("ts", 0) > now]
    check("and recorded", len(said) == 1 and said[0].get("choice") == "Ship", said)
    pg.click("#brief .bnext")
    check("Next waits for the lists", pg.is_visible("#brief") and pg.evaluate(ITEM, "a4"))
    first = lists.held.pop(0) if lists.held else None
    lists.early = False      # the next fetch is held before the server sees it
    if first: lists.let(first)
    check("a list read begun before the answer is not drawn: it asks again", lists.wait(2) and pg.evaluate(PENDING), lists.seen)
    lists.release()
    check("the lists then arrive", shows(pg, ARRIVED))
    check("and Next goes on to another item", shows(pg, "() => { const a = document.querySelector('#brief article.bitem'); return !!a && a.getAttribute('data-key') !== 'a4' }"))
    check("the answered row says it was sent", shows(pg, "(s) => { const l = document.querySelector(s); return !!l && !!l.querySelector('.bsentline') }", arg=ROW.format(4)))
    check("and takes no second answer", pg.locator(ROW.format(4) + " form.hanswer:visible").count() == 0)
    ctx.close()

    # a reload keeps the lists' scroll
    ctx, pg = fresh(height=500); lists = Lists(pg); lists.hold = False
    came(pg, "/?item=main/a2"); shows(pg, ARRIVED)
    pg.evaluate("() => window.scrollTo(0, 400)")
    y = pg.evaluate("() => window.scrollY")
    pg.reload()
    check("a reload puts the lists' scroll back", y > 0 and shows(pg, "(y) => Math.abs(window.scrollY - y) < 3", arg=y), (y, pg.evaluate("() => window.scrollY")))
    ctx.close()

    # another board's item
    ctx, pg = fresh(); lists = Lists(pg)
    article = '<article class="bitem" data-key="a2" data-fp="f"><header class="bhead"><h2 id="brief-title">barn item text</h2></header><div class="bbody"></div></article>'
    pg.route("**/barn/items/a2/brief", lambda route: route.fulfill(status=200, content_type="text/html", body=article))
    r = came(pg, "/?item=barn/a2")
    check("another board's item: the first answer holds no list row", 'class="irow' not in markup(r.text()))
    check("its text is read from that board before the lists", shows(pg, "() => document.getElementById('brief').innerText.includes('barn item text')") and pg.evaluate(PENDING))
    lists.release()
    check("then the lists arrive", shows(pg, ARRIVED))
    ctx.close()

    # the narrow sheet
    ctx, pg = fresh(390, 844, is_mobile=True, has_touch=True); lists = Lists(pg)
    came(pg, "/?item=main/a2")
    check("narrow: the item is on screen before the lists", shows(pg, ITEM, arg="a2") and pg.evaluate(PENDING))
    lists.release(); shows(pg, ARRIVED)
    pg.click("#brief [data-bact=close]")
    check("narrow: Close shows the lists, usable", pg.is_hidden("#brief") and pg.evaluate("() => !document.querySelector('#layout').inert"))
    pg.go_back()
    check("narrow: Back lands where the link was opened from", urlsplit(pg.url).path == "/closed", pg.url)
    ctx.close()

    check("no script error on any page", errors == [], errors)


barn = http.server.ThreadingHTTPServer(("127.0.0.1", BARN), Barn)
threading.Thread(target=barn.serve_forever, daemon=True).start()
srv = uvicorn.Server(uvicorn.Config(server.mcp.http_app(), host="127.0.0.1", port=PORT, log_level="warning", lifespan="on", ssl_certfile=str(T / "tls.crt"), ssl_keyfile=str(T / "tls.key")))
th = threading.Thread(target=srv.run, daemon=True); th.start()
try:
    for _ in range(200):
        if srv.started: break
        time.sleep(0.05)
    if not srv.started: print("the test server did not start"); sys.exit(1)
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        try: br = p.chromium.launch()
        except Exception as e:  # noqa: BLE001
            print(f"no browser: {str(e).splitlines()[0][:200]}\n  install it once: uvx playwright@1.63.0 install chromium"); sys.exit(1)
        try: run(br)
        finally: br.close()
except Exception as e:  # noqa: BLE001
    import traceback; traceback.print_exc(); fails.append(f"stopped: {type(e).__name__}")
finally:
    srv.should_exit = True; th.join(timeout=10); barn.shutdown(); barn.server_close()

print(("ok" if not fails else "FAILED") + f": item link check, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)
