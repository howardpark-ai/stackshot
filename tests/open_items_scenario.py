"""Scenario test for the Open items page (`GET /open`; stackshot/web/ui/open_items.py, Board.open_html in ui/render_panel.py, `open_page` and `open_counts` in web/routes/ui_api.py) and its count feed
(`GET /open-counts.json`) -- made-up data, a temp folder, the routes through Starlette's test client, no browser, no network.

The suite runs twice: here with `path_prefix = "bd"` (a board mounted by prefix) and in a child process of its own with no prefix (OPEN_ITEMS_MODE=plain: an import-time setting needs a process each).

Covers, at each mount:
  * the four tabs, `?state=mine|active|release|waiting`: each answers 200 as a page and as a fragment (`X-Sala-Shell: 1`, `Vary: X-Sala-Shell`, no validator), as links (a real `href` on each tab), the tab asked marked
    `aria-current`, the address of each tab under the mount;
  * the counts on the tabs are the home page's own count cards, for the same board, and the rows of a tab are the items of that list;
  * an unknown state, an empty one and none at all draw the default tab: Your move when it holds anything, else In progress;
  * the feed: {mine, active, release, waiting, total} in that order, `total` the number of open items, no-store and `Vary`; signed out the bare 401 (no body, no redirect, no-store, Vary), with and without the header;
  * an item file is parsed once per write: a second render parses none, a write by another process, one that keeps size and time, and a removal are seen at the next render, and a caller's change to an item is its own;
  * the item page and the project page are built in a worker thread, off the event loop;
  * a page signed out with the header is the bare 401 at the root; the names `open` and `open-counts.json` are reserved and the old root address of the page moves under the prefix.

    tests/run-suite open_items -> exit 0 / 1"""
import gc
import asyncio, json, logging, os, pathlib, re, subprocess, sys, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
sys.path.insert(0, STACK)
MODE = os.environ.get("OPEN_ITEMS_MODE", "prefix")
PRE = "/bd" if MODE == "prefix" else ""
tmp = _scratch.mkdtemp(prefix="open-items-"); T = pathlib.Path(tmp)
BOARD = "https://board.example.org"
ADA = "member-a@example.org"

child = None
if MODE == "prefix":      # the board with no prefix first, in a process of its own, before anything of the server is imported here
    child = subprocess.run([sys.executable, os.path.abspath(__file__)], env={**os.environ, "OPEN_ITEMS_MODE": "plain"}, capture_output=True, text=True, timeout=900)

toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml = _instance.set_person(toml, "member-a")
for pat, rep in ((r'(?m)^prefixes = .*$', 'prefixes = ["[work] "]'), (r'(?m)^board_url = "[^"]*"', f'board_url = "{BOARD}{PRE}"'), (r'(?m)^base_url = "[^"]*"', f'base_url = "{BOARD}"'),
                 (r'(?m)^emails = \[[^\]]*\]', f'emails = ["{ADA}"]'), (r'(?m)^ui_open = true', 'ui_open = false'), (r'(?m)^panel = true', 'panel = true')):
    toml, n = re.subn(pat, rep, toml); assert n == 1, pat
if PRE:
    toml += '\n[web]\npath_prefix = "bd"\n'
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state/anchors", "brain/projects", "secrets", "touch"): (T / d).mkdir(parents=True)
now = time.time(); H = 3600
(T / "secrets/identity").write_text("[masked secret]" + "s" * 32)
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "box-a", "claude": "1.0.0"}))


def item(i, subject, **meta):
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[work] {subject}", "description": "- A fixture item.", "status": "open", "updated": now - 3 * H, "state_updated": now - 3 * H,
        "confirmed": now - 3 * H, "metadata": {"project": "projects/alpha", **meta}}))


def agent(i, subject):
    item(i, subject, mover="alpha-build", next="alpha-build: build it")


def mine(i, subject):
    item(i, subject, needs=["decision"], ask="Decide: ship it? · Recommend: yes · Stakes: low · By: Fri", next="member-a: decide")


agent(1, "the first agent job"); agent(2, "the second agent job"); agent(3, "the third agent job"); agent(4, "the job whose release is queued")
mine(5, "a question for the member"); mine(6, "another question for the member")
item(7, "blocked on a job", after=["a1"], mover="alpha-build", next="alpha-build: continue once a1 is done")
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "status": "active"}}}))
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
from stackshot.web import server, publish as _web_publish
from stackshot.web.auth import signin as _signin
from stackshot.web.ui import fragment as _frag, open_items as _open, render as _render
from stackshot.core import config as _cfg, board_names as _bn
from stackshot.web import legacy_redirect as _lr
from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route
from stackshot.audit import audit as _audit, audit_overview as _ov
from stackshot.web import runners as _runners

_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
_cfg.CFG["members"] = [{"name": "member-a", "emails": [ADA]}]
_signin._ui_client_id = lambda: "test-client"
_signin._auth_mode = lambda: "google"
_audit.status = lambda *a, **k: {"enabled": True, "running": False, "last": None}
_ov.card = lambda *a, **k: {"groups": [], "note": ""}
_runners.enabled = lambda: False
QUEUED = {"a4"}      # the item whose pull request is in the release queue (the queue is the release script's, not the fixture's)
_render.Board.queued_release_ids = lambda self: QUEUED

HDR = {"X-Sala-Shell": "1"}
COOKIE = _signin._ui_sign(json.dumps({"email": ADA, "exp": time.time() + 3600}))
OPEN, FEED = PRE + _open.ROUTE, PRE + _open.COUNTS_PATH
HOME = PRE + "/"
app = server.mcp.http_app()
LABEL = {"mine": "Your move", "active": "On agent", "release": "Queued for release", "waiting": "Waiting"}      # the home page's own words for its four lists
CARD = {"mine": "#your-move", "active": "#agents-at-work", "release": "#queued-release", "waiting": "#waiting-list"}      # the anchor of each home count card


def vary_has(r):
    return "x-sala-shell" in r.headers.get("vary", "").lower()


def bare(r):
    return r.status_code == 401 and r.content == b"" and "location" not in r.headers and r.headers.get("cache-control") == "no-store" and vary_has(r)


def tabs(html):
    """{key: (href, count, label, current)} of the page's tab links."""
    out = {}
    for m in re.finditer(r'<a class="otab[^"]*" href="([^"]*)" data-state="(\w+)"( aria-current="page")?><span>([^<]*)</span><b>(\d+)</b></a>', html):
        out[m.group(2)] = (m.group(1), int(m.group(5)), m.group(4), bool(m.group(3)))
    return out


def current(html):
    return [k for k, v in tabs(html).items() if v[3]]


def rows(html):
    """The item numbers of the rows the page draws, in order."""
    sec = re.search(r'<section id="open-list".*?</section>', html, re.S)
    if not sec: return []
    out = []
    for li in re.split(r"<li\b", sec.group(0))[1:]:      # a row's own link is its first item link (a blocked row links its blocker after it)
        m = re.search(r'href="[^"]*/items/[^"]*?(\d+)"', li)
        if m: out.append(m.group(1))
    return out


with TestClient(app, base_url=BOARD, raise_server_exceptions=False) as c:
    def req(path, signed=True, headers=None):
        c.cookies.clear()
        if signed:
            c.cookies.set(_signin._UI_COOKIE, COOKIE)
        return c.get(path, headers=headers or {}, follow_redirects=False)

    label = f"[{PRE or 'no prefix'}]"
    home = req(HOME)
    cards = {k: int(m.group(1)) for k in CARD if (m := re.search(r'<a class="hcard[^"]*" href="[^"]*' + CARD[k] + r'"[^>]*><b>(\d+)</b>', home.text))}
    check(f"{label} the home page draws the four count cards ({cards})", home.status_code == 200 and sorted(cards) == sorted(CARD), home.text[:200])
    check(f"{label} the fixture holds every state: your move, on agent, release, waiting ({cards})", all(cards.get(k) for k in CARD), cards)

    # ---- the page and its fragment, one tab at a time
    for key in _open.KEYS:
        url = f"{OPEN}?state={key}"
        page, frag = req(url), req(url, headers=HDR)
        check(f"{label} {key}: the page answers 200 ({page.status_code})", page.status_code == 200 and "<html" in page.text, page.headers.get("location"))
        check(f"{label} {key}: with the header it answers 200 as a fragment, with Vary and no validator ({frag.status_code})",
              frag.status_code == 200 and 'data-ss-fragment="1"' in frag.text and "<html" not in frag.text and "<main" in frag.text and vary_has(frag)
              and "etag" not in frag.headers and "last-modified" not in frag.headers, frag.text[:200])
        check(f"{label} {key}: the page answers no-store and with Vary", page.headers.get("cache-control") == "no-store" and vary_has(page), dict(page.headers))
        for how, r in (("page", page), ("fragment", frag)):
            t = tabs(r.text)
            check(f"{label} {key} {how}: four tab links in the table's order ({list(t)})", list(t) == list(_open.KEYS), r.text[:300])
            check(f"{label} {key} {how}: each tab is a link under the mount to its own state", all(v[0] == f"{OPEN}?state={k}" for k, v in t.items()), t)
            check(f"{label} {key} {how}: only the tab asked is marked ({current(r.text)})", current(r.text) == [key], t)
            check(f"{label} {key} {how}: each tab says the home's word for its list", {k: v[2] for k, v in t.items()} == LABEL, t)
            check(f"{label} {key} {how}: each tab's count is the home page's count card ({[v[1] for v in t.values()]} / {cards})", {k: v[1] for k, v in t.items()} == cards, (t, cards))
        got = rows(page.text)
        check(f"{label} {key}: the rows are the {cards[key]} items of its list ({got})", len(got) == cards[key] and len(set(got)) == len(got), got)
        check(f"{label} {key}: the page's own heading and tab title say Open items", "<h1>Open items</h1>" in page.text and "<title>Open items" in page.text and 'data-title="Open items' in frag.text, page.text[:300])
    by = {k: rows(req(f"{OPEN}?state={k}").text) for k in _open.KEYS}
    want = {"mine": {"5", "6"}, "active": {"1", "2", "3"}, "release": {"4"}, "waiting": {"7"}}
    check(f"{label} the rows of each tab are the items of that state ({by})", {k: set(v) for k, v in by.items()} == want, by)

    # ---- the default tab
    for how, url in (("no state", OPEN), ("an unknown state", f"{OPEN}?state=bogus"), ("an empty state", f"{OPEN}?state="), ("a state in capitals", f"{OPEN}?state=MINE")):
        r = req(url)
        check(f"{label} {how}: the default tab, Your move ({r.status_code}, {current(r.text)})", r.status_code == 200 and current(r.text) == ["mine"], r.text[:200])
    check(f"{label} the default tab through the fragment", current(req(OPEN, headers=HDR).text) == ["mine"])
    for k in ("5", "6"):      # Your move holds nothing: the default is In progress
        (T / f"store/a/{k}.json").rename(T / f"store/a/{k}.moved")
    r = req(OPEN)
    check(f"{label} with nothing on Your move the default tab is In progress ({current(r.text)}, mine={tabs(r.text).get('mine', ('', None))[1]})", current(r.text) == ["active"] and tabs(r.text)["mine"][1] == 0, r.text[:200])
    check(f"{label} an unknown state falls back the same way", current(req(f"{OPEN}?state=bogus").text) == ["active"])
    check(f"{label} a tab asked by name still wins over the default (Your move, empty)", current(req(f"{OPEN}?state=mine").text) == ["mine"] and "nothing waits on you" in req(f"{OPEN}?state=mine").text)
    feed0 = req(FEED).json()
    for k in ("5", "6"):
        (T / f"store/a/{k}.moved").rename(T / f"store/a/{k}.json")
    check(f"{label} the feed follows the store: mine is {feed0['mine']} with the two questions away", feed0["mine"] == 0, feed0)

    # ---- the feed
    r = req(FEED)
    body = r.json() if r.status_code == 200 else {}
    check(f"{label} the feed answers 200 JSON ({r.status_code}, {r.headers.get('content-type')})", r.status_code == 200 and r.headers.get("content-type", "").startswith("application/json"), r.text[:200])
    check(f"{label} the feed is no-store and carries Vary: X-Sala-Shell", r.headers.get("cache-control") == "no-store" and vary_has(r), dict(r.headers))
    check(f"{label} the feed is exactly {{mine, active, release, waiting, total}} in that order ({body})", list(body) == ["mine", "active", "release", "waiting", "total"] and all(type(v) is int for v in body.values()), body)
    check(f"{label} the feed's counts are the home page's count cards", {k: body.get(k) for k in CARD} == cards, (body, cards))
    check(f"{label} the feed's total is the number of open items ({body.get('total')})", body.get("total") == 7 == sum(body[k] for k in CARD), body)
    check(f"{label} the feed answers the same with the header", req(FEED, headers=HDR).json() == body)
    for how, hdr in (("no header", {}), ("with the header", HDR), ("a script's fetch", {"Sec-Fetch-Mode": "cors"}), ("a browser opening it", {"Sec-Fetch-Mode": "navigate", "Accept": "text/html"})):
        out = req(FEED, signed=False, headers=hdr)
        if PRE:      # a prefix mount's own gate answers first (a sign-in redirect or a text 401); the bare 401 there is the route list's change, so assert only that nothing is given away
            check(f"{label} the feed signed out, {how}: no counts are given ({out.status_code})", out.status_code in (302, 401) and b"mine" not in out.content, dict(out.headers))
        else:
            check(f"{label} the feed signed out, {how}: a bare 401, no-store, Vary ({out.status_code}, {len(out.content)})", bare(out), dict(out.headers))

    # ---- signed out, and the address
    out = req(f"{OPEN}?state=mine", signed=False, headers=HDR)
    if not PRE:
        check(f"{label} the page signed out with the header: the bare 401 ({out.status_code})", bare(out), dict(out.headers))
    page = req(f"{OPEN}?state=mine", signed=False, headers={"Sec-Fetch-Mode": "navigate"})
    check(f"{label} the page signed out without the header goes to the sign-in ({page.status_code})", page.status_code in (302, 401) and (vary_has(page) or bool(PRE)) and "otab" not in page.text, dict(page.headers))
    if PRE:
        moved = req(f"/open?state=waiting")
        check(f"{label} the old root address moves under the prefix, its query kept ({moved.status_code}, {moved.headers.get('location')})", moved.status_code == 302 and moved.headers.get("location") == f"{PRE}/open?state=waiting", dict(moved.headers))
    check(f"{label} the page and the feed are reserved names, not boards", "open" in _bn.RESERVED and "open-counts.json" in _bn.RESERVED)
    check(f"{label} the page moves with the prefix and the feed stays a data file", "open" in _lr.REDIRECTED and "open-counts.json" in _lr.EXEMPT and "/open" in _lr.SHELL_VIEWS)

    # ---- item files parsed once per written file (core/filecache.py read_json_dir), and never a stale or a shared one
    counted = []
    real_load = json.load

    def counting(f, *a, **k):
        if str(getattr(f, "name", "")).startswith(f"{tmp}/store/a/"):
            counted.append(pathlib.Path(f.name).name)
        return real_load(f, *a, **k)

    def parses(fn):
        counted.clear()
        json.load = counting
        try:
            fn()
        finally:
            json.load = real_load
        return sorted(counted)

    def subjects():
        return {t["id"]: t["subject"] for t in _render.load_dir(f"{tmp}/store/a").values()}

    def other_process_write(i, subject):      # as a writer in another process does it: a temp file beside the item, then a rename
        path = T / f"store/a/{i}.json"
        tmpf = path.with_name(f".{i}.tmp")
        tmpf.write_text(path.read_text().replace(subjects()[str(i)], subject))
        os.replace(tmpf, path)

    time.sleep(0.3)      # a file written a moment ago is read again on each call
    req(FEED)
    again = parses(lambda: req(FEED))
    check(f"{label} a second render parses no item file ({again})", again == [])
    first = _render.load_dir(f"{tmp}/store/a")
    first["1"]["subject"] = "changed by a caller"
    first["1"]["metadata"]["next"] = "changed by a caller"
    second = _render.load_dir(f"{tmp}/store/a")
    check(f"{label} what one caller writes into an item no other caller sees", second["1"]["subject"] == "[work] the first agent job" and second["1"]["metadata"]["next"] == "alpha-build: build it", second["1"])
    other_process_write(1, "[work] renamed by another process")
    seen = []
    one = parses(lambda: seen.append(req(f"{OPEN}?state=active").text))
    check(f"{label} a replaced file is shown at the next render, and it alone is parsed ({one})", one == ["1.json"] and "renamed by another process" in seen[0], one)
    time.sleep(0.3)
    req(FEED)
    path = T / "store/a/2.json"
    before = path.stat()
    path.write_text(path.read_text().replace("the second agent job", "the 2nd agent job!!!"))      # in place, the same size, and the old times put back
    os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
    check(f"{label} a same-size write in place with its old time put back is seen", path.stat().st_size == before.st_size and subjects()["2"] == "[work] the 2nd agent job!!!", subjects()["2"])
    total = req(FEED).json()["total"]
    (T / "store/a/3.json").rename(T / "store/a/3.moved")
    check(f"{label} a removed file leaves the next render", "3" not in subjects() and req(FEED).json()["total"] == total - 1)
    (T / "store/a/3.moved").rename(T / "store/a/3.json")
    check(f"{label} and is back with the file", "3" in subjects() and req(FEED).json()["total"] == total)

    # ---- the feed loads the open items alone (Board open_only): the same counts, and a status change is seen
    full, only = _render.Board(f"{tmp}/store"), _render.Board(f"{tmp}/store", open_only=True)
    check(f"{label} a Board of the open items alone counts as the whole Board ({only.open_counts()} / {full.open_counts()})",
          only.open_counts() == full.open_counts() and not only.done and all(r["status"] != "completed" for r in only.rows))
    check(f"{label} the collector is on again after a load", gc.isenabled())
    was = (T / "store/a/2.json").read_text()
    (T / "store/a/2.json").write_text(json.dumps({**json.loads(was), "status": "completed"}))
    check(f"{label} a closed item leaves the feed", req(FEED).json()["total"] == total - 1, req(FEED).json())
    time.sleep(0.3)
    req(FEED)      # the closed file is kept now: it is skipped without being unpacked, and the whole board still reads it
    check(f"{label} and stays out once its parse is kept, while a whole load has it", req(FEED).json()["total"] == total - 1 and "2" in subjects()
          and "2" not in _render.load_dir(f"{tmp}/store/a", skip_status="completed"))
    (T / "store/a/2.json").write_text(was)
    check(f"{label} and is back when it is open again", req(FEED).json()["total"] == total)

    # ---- the item and project pages are built off the event loop
    on_loop = {}

    real_item, real_routing = _render.Board.item_html, _render.Board.routing_html

    def saw(name):
        try:
            asyncio.get_running_loop()
            on_loop[name] = True
        except RuntimeError:
            on_loop[name] = False

    def item_html(self, gid, answer=None, contact=None, parts=None, chips=""):      # the route reads this signature to choose what it passes
        saw("item_html")
        return real_item(self, gid, answer=answer, contact=contact, parts=parts, chips=chips)

    def routing_html(self, k, chips=""):
        saw("routing_html")
        return real_routing(self, k, chips=chips)

    _render.Board.item_html, _render.Board.routing_html = item_html, routing_html
    (T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha"}}}))
    pages = [req(f"{PRE}/items/a1"), req(f"{PRE}/projects/alpha")]
    check(f"{label} an item page and a project page answer 200 ({[r.status_code for r in pages]})", [r.status_code for r in pages] == [200, 200])
    check(f"{label} and both are built in a worker thread ({on_loop})", on_loop == {"item_html": False, "routing_html": False}, on_loop)
    check(f"{label} an item the store does not hold is still a 404", req(f"{PRE}/items/a999").status_code == 404)

if MODE == "prefix":
    check("the board with no prefix passes the same checks, in its own process", child is not None and child.returncode == 0, (child.returncode, (child.stdout + child.stderr)[-1500:]) if child else None)
    if child is not None and child.stdout:
        sys.stdout.write(child.stdout)

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
