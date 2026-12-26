"""Scenario test for the route list a shell reads (`GET /fragment-routes.json`; stackshot/web/ui/fragment.py `PAGES` and `listing`, web/routes/ui_api.py `fragment_routes`) and for the sign-in of the
fragment routes on a board served at `/<name>/...` (web/app.py BoardAddress) -- made-up data, a temp folder, the routes through Starlette's test client, no browser, no network.

The suite runs twice: here with `path_prefix = "bd"` (a board mounted by prefix, as every board but the first is, whether it shares the server or is the separately hosted one the front door sends
`/<name>/...` to), and in a child process of its own with no prefix (FRAGMENT_ROUTES_MODE=plain: an import-time setting needs a process each).

Covers:
  * the list: present for a signed-in person, as {"pages": [{route, fragment_url, title}]}, no-store, `Vary: X-Sala-Shell`, one entry per page of the registry (a project page once per page directory), the titles
    in English, the routes under the board's own mount (the same list at the root and at `/bd/`);
  * signed out: a bare 401 (no body, no redirect, no-store, Vary) with the header, without it and for a script's fetch; at `/bd/` the same, and for any other board name alike;
  * every listed route answers as a fragment: the test fills each route's placeholders and asks it with the header, signed in (200, the fragment's wrapper) and signed out (the bare 401), at the mount;
  * one registry: a page added to `PAGES` is listed, a page taken out is not, and no listed page is a canvas, the join page or a route the registry lacks; the canvas is a box a shell frames (`boxes`), listed apart and answered whole;
  * a signed-in person who is on no list of the board gets the board's one 404 for the list and for a fragment, not the list;
  * a fragment request at `/bd/...` is signed in by the same cookie as the page, and the signed-out page request (no header) still gets the sign-in redirect, now with the Vary;
  * the Audits fragment keeps the panel cards a shell shows nowhere else (the Audit card, the GitHub calls, the Anchor hub receivers, the machine list's notes, the recycle line), in the person's section order and language, and its Audit now buttons work:
    the fragment's script, run in node against a stand-in of the few elements, posts to /audit/now and writes the answer;
  * the front door's Caddyfile keeps the header and the cookie on the way to the board (no line that removes or rewrites either).

    tests/run-suite fragment_routes -> exit 0 / 1"""
import hashlib, json, logging, os, pathlib, re, shutil, subprocess, sys, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
sys.path.insert(0, STACK)
MODE = os.environ.get("FRAGMENT_ROUTES_MODE", "prefix")
PRE = "/bd" if MODE == "prefix" else ""
tmp = _scratch.mkdtemp(prefix="fragment-routes-"); T = pathlib.Path(tmp)
BOARD = "https://board.example.org"
ADA, BEA = "member-a@example.org", "member-b@example.org"

child = None
if MODE == "prefix":      # the board with no prefix first, in a process of its own, before anything of the server is imported here
    child = subprocess.run([sys.executable, os.path.abspath(__file__)], env={**os.environ, "FRAGMENT_ROUTES_MODE": "plain"}, capture_output=True, text=True, timeout=900)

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
(T / "store/a/1.json").write_text(json.dumps({"id": "1", "subject": "[work] the agent job", "description": "- A fixture item.", "status": "open", "updated": now - 3 * H, "state_updated": now - 3 * H,
    "confirmed": now - 3 * H, "metadata": {"project": "projects/alpha", "mover": "alpha-build", "next": "alpha-build: build it"}}))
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
from stackshot.web.ui import fragment as _frag
from stackshot.core import config as _cfg, board_names as _bn
from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route
from stackshot.audit import audit as _audit, audit_overview as _ov
from stackshot.web import runners as _runners
from stackshot.github import ghsync as _gh

_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
_cfg.CFG["members"] = [{"name": "member-a", "emails": [ADA]}]      # the board's one member; BEA is signed in to the host and is on no list of this board's
_signin._ui_client_id = lambda: "test-client"
_signin._auth_mode = lambda: "google"
_audit.status = lambda *a, **k: {"enabled": True, "running": False, "last": None}
_ov.card = lambda *a, **k: {"groups": [], "note": ""}
_runners.enabled = lambda: False

_cfg.CFG.setdefault("pages", {})["dirs"] = ["projects"]      # the fixture's one page directory (the example config names more); the last block below makes two
HDR = {"X-Sala-Shell": "1"}
VALUES = {"id": _gh.href_id("a1"), "page": "alpha"}      # what each placeholder of a listed route is filled with
COOKIE = {e: _signin._ui_sign(json.dumps({"email": e, "exp": time.time() + 3600})) for e in (ADA, BEA)}
LIST = PRE + _frag.ROUTES_PATH
app = server.mcp.http_app()


def vary_has(r):
    return "x-sala-shell" in r.headers.get("vary", "").lower()


def bare(r):
    return r.status_code == 401 and r.content == b"" and "location" not in r.headers and r.headers.get("cache-control") == "no-store" and vary_has(r)


def fill(route):
    return re.sub(r"\{(\w+)\}", lambda m: VALUES[m.group(1)], route)


with TestClient(app, base_url=BOARD, raise_server_exceptions=False) as c:
    def req(path, who=None, headers=None):
        c.cookies.clear()
        if who:
            c.cookies.set(_signin._UI_COOKIE, COOKIE[who])
        return c.get(path, headers=headers or {}, follow_redirects=False)

    label = f"[{PRE or 'no prefix'}]"
    # ---- the list, signed in
    r = req(LIST, ADA)
    body = r.json() if r.status_code == 200 else {}
    pages = body.get("pages") if isinstance(body, dict) else None
    check(f"{label} the list answers 200 JSON to a signed-in person ({r.status_code}, {r.headers.get('content-type')})", r.status_code == 200 and r.headers.get("content-type", "").startswith("application/json"), r.text[:200])
    check(f"{label} the list is no-store and carries Vary: X-Sala-Shell", r.headers.get("cache-control") == "no-store" and vary_has(r), dict(r.headers))
    check(f"{label} the body is {{pages: [...], boxes: [...]}} and nothing else", isinstance(pages, list) and sorted(body) == ["boxes", "pages"], body)
    pages = pages or []
    check(f"{label} each entry is exactly {{route, fragment_url, title}}, all text", bool(pages) and all(sorted(p) == ["fragment_url", "route", "title"] and all(isinstance(v, str) and v for v in p.values()) for p in pages), pages[:2])
    check(f"{label} the routes are addresses under the mount, with no prefix in them", all(p["route"].startswith("/") and not p["route"].startswith("/bd") and p["fragment_url"] == p["route"] for p in pages), pages)
    check(f"{label} the list is what the registry draws ({len(pages)})", pages == _frag.listing(), pages)
    want = {"/", "/items/{id}", "/projects/{page}", "/items/{id}/brief", "/runners", "/closed", "/projects", "/audits", "/search", "/open", "/canvas"}
    check(f"{label} it lists the eleven pages the fragment check proves", {p["route"] for p in pages} == want, sorted(p["route"] for p in pages))
    titles = {p["route"]: p["title"] for p in pages}
    check(f"{label} the titles are English ({titles})", titles.get("/closed") == "Closed" and titles.get("/projects") == "Projects" and titles.get("/audits") == "Audits"
          and titles.get("/runners") == "CI runners" and titles.get("/search") == "Search" and titles.get("/") == "Board" and titles.get("/items/{id}") == "Item"
          and titles.get("/items/{id}/brief") == "Item summary" and titles.get("/open") == "Open items" and titles.get("/projects/{page}") == "Project" and titles.get("/canvas") == "Canvases", titles)
    check(f"{label} none is a canvas, the join page or a machine route", not [p for p in pages if p["route"].split("/")[1] in ("join", "client", "mcp", "ui", "mockup") or p["route"].startswith("/canvas/")], pages)
    # ---- the boxes: pages a shell frames, whole, instead of mounting (the canvases)
    boxes = body.get("boxes") if isinstance(body, dict) else None
    boxes = boxes if isinstance(boxes, list) else []
    check(f"{label} each box is exactly {{route, box_url, title}}, all text", bool(boxes) and all(sorted(b) == ["box_url", "route", "title"] and all(isinstance(v, str) and v for v in b.values()) for b in boxes), boxes)
    check(f"{label} the boxes are what the box registry draws, the canvas alone, in English, under the mount with no prefix", boxes == _frag.box_listing()
          and boxes == [{"route": "/canvas/{n}", "box_url": "/canvas/{n}", "title": "Canvas"}], boxes)
    check(f"{label} no box is also a fragment page", not {b["route"] for b in boxes} & {p["route"] for p in pages}, boxes)
    from stackshot.service import canvas as _cv
    data = b"<!doctype html><title>box</title><p>hello</p>"
    _cv._store(7, None, data, {"sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data), "modified": time.time(), "session": "t"}, {"title": "A box"})
    for b in boxes:
        path = PRE + re.sub(r"\{n\}", "7", b["box_url"])
        got = req(path, ADA)
        csp = got.headers.get("content-security-policy", "")
        check(f"{label} {b['route']}: a signed-in person gets the shell page, to be framed by the board's own page ({got.status_code}, {got.headers.get('x-frame-options')})",
              got.status_code == 200 and "<iframe" in got.text and got.headers.get("x-frame-options") == "SAMEORIGIN" and "frame-ancestors 'self'" in csp and 'data-ss-fragment="1"' not in got.text,(got.status_code, got.headers.get("location"), csp))
        out = req(path, None, {"Sec-Fetch-Mode": "navigate"})
        check(f"{label} {b['route']}: signed out it is no page ({out.status_code})", out.status_code in (302, 401) and "<iframe" not in out.text, dict(out.headers))
    r2 = req(LIST, ADA, HDR)
    check(f"{label} the same list with the header", r2.status_code == 200 and r2.json() == body and vary_has(r2), r2.text[:200])

    # ---- the list, signed out: the bare 401, whatever the request carries
    for how, hdr in (("no header", {}), ("with the header", HDR), ("a script's fetch", {"Sec-Fetch-Mode": "cors"}), ("a browser opening it", {"Sec-Fetch-Mode": "navigate", "Accept": "text/html"})):
        out = req(LIST, None, hdr)
        check(f"{label} the list signed out, {how}: a bare 401, no-store, Vary ({out.status_code}, {len(out.content)})", bare(out), dict(out.headers))

    # ---- every listed route answers as a fragment at the mount, and is signed in by the page's own cookie
    for p in pages:
        path = PRE + fill(p["fragment_url"])
        full, frag = req(path, ADA), req(path, ADA, HDR)
        check(f"{label} {p['route']}: the page answers 200 ({full.status_code})", full.status_code == 200, full.headers.get("location"))
        check(f"{label} {p['route']}: with the header it answers 200 as a fragment ({frag.status_code})", frag.status_code == 200 and 'data-ss-fragment="1"' in frag.text and "<html" not in frag.text and "<main" in frag.text, frag.text[:200])
        check(f"{label} {p['route']}: the fragment carries Vary and no validator", vary_has(frag) and "etag" not in frag.headers and "last-modified" not in frag.headers, dict(frag.headers))
        left = re.findall(r"fetch\((?:SSI_loc\(\)\.|location\.|SSI_url\(\)(?![^)]*X-Sala-Shell)).{0,160}", frag.text)
        check(f"{label} {p['route']}: every fetch of the page's own address in the fragment asks for the fragment", not left, left)
        out = req(path, None, HDR)
        check(f"{label} {p['route']}: signed out with the header, the bare 401 ({out.status_code}, {len(out.content)}, {out.headers.get('location')})", bare(out), dict(out.headers))
        page = req(path, None, {"Sec-Fetch-Mode": "navigate"})
        check(f"{label} {p['route']}: signed out without the header, still the sign-in, with the Vary ({page.status_code})", page.status_code in (302, 401) and vary_has(page), dict(page.headers))
        if PRE:
            non = req(path, BEA, HDR)
            check(f"{label} {p['route']}: a signed-in person on no list of the board's gets the one 404, no fragment ({non.status_code})", non.status_code == 404 and "data-ss-fragment" not in non.text, non.text[:100])
    if PRE:
        non = req(LIST, BEA)
        check(f"{label} the list is not served to a signed-in person on no list of the board's ({non.status_code})", non.status_code == 404 and "pages" not in non.text, non.text[:100])
        for other in ("/zz/closed", "/zz/fragment-routes.json", "/zz/items/a1"):      # any other board's name: the same bare 401 as this board's, so the answer names no board
            out = req(other, None, HDR)
            check(f"{label} {other}: signed out with the header, the same bare 401 ({out.status_code})", bare(out), dict(out.headers))

    # ---- no fragment keeps the panel button in the person's language either (the shell has its own), while the full page keeps it in that language
    from stackshot.web import uiprefs as _uiprefs
    (T / "locale").mkdir()
    (T / "locale/ko.json").write_text(json.dumps({"panel.button": "Panel (ko)", "panel.hide": "Hide (ko)", "panel.show": "Show (ko)"}))      # a second language with made-up words
    ui = _cfg.CFG.setdefault("ui", {})
    had = ui.get("locale_dir")
    ui["locale_dir"] = str(T / "locale")
    try:
        for lang, word in (("ko", "Panel (ko)"), ("en", "Summary panel")):
            _uiprefs.set_lang(ADA, lang)
            for p in pages:
                path = PRE + fill(p["fragment_url"])
                full, frag = req(path, ADA), req(path, ADA, HDR)
                check(f"{label} {p['route']} in {lang}: the full page has the panel button, labelled in that language", 'id="panel-open"' in full.text and f'aria-label="{word}"' in full.text, (full.status_code, re.findall(r'<button[^>]*id="panel-open"[^>]*>', full.text)))
                left = [m for m in ('id="panel-open"', 'id="panel"', 'id="reload"', 'id="totop"') if m in frag.text]
                check(f"{label} {p['route']} in {lang}: the fragment is in that language, with none of the panel, its button or the floating buttons", f'data-lang="{lang}"' in frag.text and not left, (re.findall(r'data-lang="[^"]*"', frag.text), left))
    finally:
        if had is None:
            ui.pop("locale_dir", None)
        else:
            ui["locale_dir"] = had

    # ---- one registry: the list is drawn from PAGES and from nothing else
    keep = _frag.PAGES
    try:
        _frag.PAGES = keep + (_frag.Page("extra", "/extra/{id}", "audit.title"),)
        got = req(LIST, ADA).json()["pages"]
        check(f"{label} a page added to the registry is listed, in English", {"route": "/extra/{id}", "fragment_url": "/extra/{id}", "title": "Audits"} in got, got)
        _frag.PAGES = tuple(x for x in keep if x.key != "audits")
        got = req(LIST, ADA).json()["pages"]
        check(f"{label} a page taken out of the registry is not listed", "/audits" not in [p["route"] for p in got] and len(got) == len(pages) - 1, got)
    finally:
        _frag.PAGES = keep
    keep_b = _frag.BOXES
    try:
        _frag.BOXES = keep_b + (_frag.Page("extra", "/extra/{n}", "audit.title"),)
        got = req(LIST, ADA).json()["boxes"]
        check(f"{label} a box added to the registry is listed", {"route": "/extra/{n}", "box_url": "/extra/{n}", "title": "Audits"} in got, got)
        _frag.BOXES = ()
        check(f"{label} a box taken out is not listed", req(LIST, ADA).json()["boxes"] == [], req(LIST, ADA).text[:200])
    finally:
        _frag.BOXES = keep_b
    check(f"{label} the registry's keys are unique and every title key is in the catalog", len({x.key for x in keep}) == len(keep) and all(_frag._i18n.EN.get(x.title_key) for x in keep), [x.title_key for x in keep])
    _cfg.CFG.setdefault("pages", {})["dirs"] = ["projects", "infra"]
    try:
        got = [p["route"] for p in req(LIST, ADA).json()["pages"]]
        check(f"{label} with two page directories there are two project routes ({got})", "/projects/{page}" in got and "/infra/{page}" in got, got)
    finally:
        _cfg.CFG["pages"]["dirs"] = ["projects"]

    # ---- where a page's time goes (core/timing.py): a `Server-Timing` header on a page, one line for a slow one; names and milliseconds only
    import contextlib, io
    from stackshot.core import timing as _timing
    from stackshot.web import board_home as _board_home
    _board_home._board_home_drop()
    entry = re.compile(r"[a-z]+;dur=\d+\.\d")
    for path, want_phases in (("/", {"auth", "home", "load", "draw", "queue", "post"}), ("/closed", {"auth", "load", "draw", "queue", "post"}),
                              ("/open", {"auth", "load", "draw", "queue", "post"}), ("/projects", {"auth", "load", "draw", "queue", "post"}),
                              ("/items/" + VALUES["id"], {"auth", "load", "draw", "queue", "post"})):
        r = req(PRE + path, ADA)
        parts = r.headers.get("server-timing", "").split(", ")
        names = {x.split(";")[0] for x in parts}
        check(f"{label} {path} says where its time went ({r.status_code}, {parts})", r.status_code == 200 and want_phases | {"total", "cpu"} <= names and all(entry.fullmatch(x) for x in parts), parts)
    check(f"{label} a signed-out answer and a JSON answer carry no timing", "server-timing" not in req(PRE + "/open").headers and "server-timing" not in req(LIST, ADA).headers)
    out, out_in = req("/ui/logout"), req("/ui/logout", ADA)
    check(f"{label} the sign-out page says no timing to a caller with no sign-in ({out.status_code}, {out.headers.get('server-timing')})", out.status_code == 200 and "server-timing" not in out.headers, dict(out.headers))
    check(f"{label} and says it to a signed-in one", out_in.status_code == 200 and "server-timing" in out_in.headers, dict(out_in.headers))
    said = io.StringIO()
    with contextlib.redirect_stderr(said):
        req(PRE + "/open", ADA)
    check(f"{label} a page under the limit leaves no line", "slow page" not in said.getvalue(), said.getvalue())
    limit, _timing.SLOW_MS = _timing.SLOW_MS, 0.0
    try:
        with contextlib.redirect_stderr(said):
            req(PRE + "/open", ADA)
    finally:
        _timing.SLOW_MS = limit
    slow = [x for x in said.getvalue().splitlines() if x.startswith("slow page: ")]
    check(f"{label} a slow page leaves one line, of names and times alone ({slow})", len(slow) == 1 and re.fullmatch(r"slow page: page=open_page status=200(( openrows=\d+)|( [a-z]+=\d+ms))+", slow[0]) is not None and " total=" in slow[0] and " draw=" in slow[0], said.getvalue())

# ---- the Audits fragment: the panel cards a shell shows nowhere else, and both Audit now buttons working
AUDIT_DOM = """
const parts = JSON.parse(require('fs').readFileSync(0, 'utf8')), calls = [], said = {};
const el = (extra) => Object.assign({textContent: '', className: '', childNodes: [], listeners: {}, addEventListener(t, f) { this.listeners[t] = f }, setAttribute() {}, removeAttribute() {}, getAttribute() { return null }, querySelector() { return null }}, extra);
const PRESS = process.argv[1], button = el({disabled: false}), message = el({className: 'apmsg'});
const ids = {'audit': el({querySelector: () => el({})}), 'audit-now': el({disabled: false}), 'audit-now-page': button, 'audit-page-msg': message};
globalThis.SSI_id = (i) => ids[i] || null;
globalThis.SST = (k) => k;
globalThis.document = {createElement: () => el({}), addEventListener() {}};
globalThis.fetch = (url, opts) => { calls.push([(opts && opts.method) || 'GET', url]); return opts && opts.method === 'POST' ? Promise.resolve({status: 202, redirected: false, text: () => Promise.resolve('started')}) : new Promise(() => {}) };
for (const p of parts) new Function(p)();
if (ids[PRESS].listeners.click) ids[PRESS].listeners.click();
setImmediate(() => setImmediate(() => { console.log(JSON.stringify({bound: !!ids[PRESS].listeners.click, calls: calls, said: message.textContent})); process.exit(0) }));
"""
from stackshot.service import machines_panel as _mpanel
audit_cfg = _cfg.CFG.setdefault("audit", {})
had, audit_cfg["enabled"] = audit_cfg.get("enabled"), True
view, _mpanel.view = _mpanel.view, lambda now: {"list": True, "age": 9e6, "stale": True, "received": 0.0, "machines": [], "not_read": ["unread.toml"]}
item = (T / "store/a/1.json").read_text()
seeded = {T / "state/anchor-hub/status.json": json.dumps({"receivers": {"hook-a": {"ok": True, "checked": time.strftime("%Y-%m-%d %H:%M:%S")}}}), T / "state/github/budget.json": '{"w": [], "r": []}'}
try:
    for path, text in seeded.items():
        path.parent.mkdir(parents=True, exist_ok=True); path.write_text(text)
    doc = json.loads(item); doc["metadata"]["recycle"] = True; (T / "store/a/1.json").write_text(json.dumps(doc))
    with TestClient(app, base_url=BOARD, raise_server_exceptions=False) as c:
        c.cookies.set(_signin._UI_COOKIE, COOKIE[ADA])
        frag, other, full = c.get(PRE + "/audits", headers=HDR).text, c.get(PRE + "/closed", headers=HDR).text, c.get(PRE + "/audits").text
    cards = frag[frag.find('<div class="ss-cards">'):frag.find("</main>")]
    want = {"the Audit card": 'id="audit"', "the GitHub calls card": 'id="ghcalls"', "the receiver card": 'data-rcv="hook-a"', "the stale machine list note": "fl-stale",
            "the unread files note": "unread.toml", "the recycle line": 'id="recycle"'}
    check(f"{label} the Audits fragment keeps the panel cards a shell shows nowhere else, inside its <main>", all(v in cards for v in want.values()), [k for k, v in want.items() if v not in cards])
    check(f"{label} it keeps no reorder grip, no panel and no machine card, and the panel's card styles reach the block", "pgrip-" not in cards and '<aside id="panel"' not in frag and 'class="pc mach' not in cards
          and ":is(#panel,.ss-cards) .ghc" in frag, cards[:300])
    check(f"{label} neither another page's fragment nor the full Audits page has the block", '<div class="ss-cards">' not in other and '<div class="ss-cards">' not in full and "/audit/now" not in other, "/closed, /audits")
    from stackshot.web import uiprefs as _uiprefs
    (T / "locale").mkdir(exist_ok=True)
    (T / "locale/ko.json").write_text(json.dumps({"panel.sec.machines": "Machines (ko)"}))      # a second language with a made-up word
    ui = _cfg.CFG.setdefault("ui", {})
    had_dir, ui["locale_dir"] = ui.get("locale_dir"), str(T / "locale")
    try:
        _uiprefs.set_lang(ADA, "ko"); _uiprefs.set_panel_order(ADA, ["audit-panel", "anchorhub", "machines", "runners", "projects-panel"])
        with TestClient(app, base_url=BOARD, raise_server_exceptions=False) as c:
            c.cookies.set(_signin._UI_COOKIE, COOKIE[ADA])
            said = c.get(PRE + "/audits", headers=HDR).text
    finally:
        _uiprefs.set_lang(ADA, "en"); _uiprefs.set_panel_order(ADA, list(_uiprefs.PANEL_SECTIONS))
        ui["locale_dir"] = had_dir
    said = said[said.find('<div class="ss-cards">'):said.find("</main>")]
    check(f"{label} the machine notes' heading is in the person's language", ">Machines (ko)</h2>" in said, re.findall(r'<h2 class="hdr">[^<]*</h2>', said))
    at = [said.find(m) for m in ('id="audit-panel"', 'id="anchorhub"', 'id="recycle"')]
    check(f"{label} the kept sections come in the person's order", -1 not in at and at == sorted(at), at)
    if not shutil.which("node"):
        print("skipped: the Audit now buttons of the Audits fragment (node is not installed)")
    else:
        parts = [p for p in re.findall(r'<script type="text/plain" data-ss-part>(.*?)</script>', frag, re.S) if "audit-now-page" in p]
        for press in ("audit-now-page", "audit-now"):
            run = subprocess.run(["node", "-e", AUDIT_DOM, press], input=json.dumps(parts), capture_output=True, text=True, timeout=60)
            got = json.loads(run.stdout) if run.returncode == 0 and run.stdout else {}
            check(f"{label} a press of #{press} in the fragment posts to /audit/now and writes the answer", got.get("bound") is True and ["POST", PRE + "/audit/now"] in got.get("calls", []) and got.get("said") == "started", (got, run.stderr[-600:]))
finally:
    audit_cfg["enabled"] = had
    _mpanel.view = view
    (T / "store/a/1.json").write_text(item)
    for path in seeded:
        path.unlink(missing_ok=True)

# ---- the front door passes the header and the cookie on (docs/front-door.md): the splitter's Caddyfile names neither, rewrites no request header and strips only the identity headers
if MODE == "prefix":
    caddy = pathlib.Path(STACK, "units/stackshot-splitter.Caddyfile.in").read_text(encoding="utf-8")
    lines = [ln.strip() for ln in caddy.splitlines() if ln.strip() and not ln.strip().startswith("#")]
    strips = [ln for ln in lines if ln.startswith("request_header")]
    check("the splitter's Caddyfile never names X-Sala-Shell or the cookie", "sala-shell" not in caddy.lower() and not re.search(r"(?i)\bcookie\b", "\n".join(lines)), strips)
    check(f"the splitter's Caddyfile removes only identity headers ({len(strips)} lines)", bool(strips) and all(re.fullmatch(r"request_header -(@IDENTITY_HEADER@|X-Forwarded-User|X-Verified-User|X-Stackshot-Identity|X-Stackshot-Verify)", ln) for ln in strips), strips)
    check("the splitter's Caddyfile rewrites no header on the way to the board (no header_up or header_down)", not [ln for ln in lines if ln.startswith(("header_up", "header_down", "header "))], lines)
    check("the plain board (no prefix) passes the same checks, in its own process", child is not None and child.returncode == 0, (child.returncode, (child.stdout + child.stderr)[-1500:]) if child else None)
    if child is not None and child.stdout:
        sys.stdout.write(child.stdout)

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
