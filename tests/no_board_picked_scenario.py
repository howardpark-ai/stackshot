"""Scenario test for the rule that no page picks a board the request did not name (stackshot/web/routes/my_boards_links.py `resolve_board`, `needs_board`; web/legacy_redirect.py; every page route of web/routes/).

A server holds one board, so a page drawn from its store is that board's page. The user names a board by the address (`/<board>/...`) or by `?board=`; nothing else may choose one: no default, no first of a list, no
remembered last board, and no redirect that adds a board to an address that named none. A page that needs a board and was given none shows every board (the `/` shell) and the account pages (Runners, Audits,
the sign-in, the lists of boards) never carry one.

One made-up board named `northwind`, whose one member is on it alone, drawn two ways: behind the board's path prefix (`BoardAddress`, the prefix `/northwind`) and as the bare app. Each GET page is asked
at its bare address, with no `?board=` and no board in the path, and its redirects are followed. The chain fails when a Location names the board (`?board=`, `scope=`, a `/northwind` path) and when it ends on anything but a page of
the account or of every board: `/`, `/closed`, `/runners`, `/audits`. A page the account owns carries no board name in its text. The addresses that do name a board (`/northwind/projects`, `?board=northwind`) still
answer. A lint reads `stackshot/web/` and fails when `own_name()` is read anywhere but `my_boards_links.py`, so a new route has to take its board from the request.

    tests/run-suite no_board_picked        → exit 0 / 1"""
import json, logging, os, pathlib, re, sys, time
from urllib.parse import urlsplit, parse_qs

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
sys.path.insert(0, STACK)
tmp = _scratch.mkdtemp(prefix="no-board-picked-"); T = pathlib.Path(tmp)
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
BUILD_S = "00000000-0000-4000-8000-000000000001"
now = time.time(); H = 3600; D = 86400
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "box-a", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({BUILD_S: {"name": "alpha-build", "machine": "a", "seen": now}}))
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "work", "tags": [], "type": "project", "session": "alpha-build",
    "agents": {"alpha-build": "builds it"}, "back_agents": {"alpha-build": "builds it"}, "status": "active", "board": [], "board_open": 0}}}))
(T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")
(T / "store/a/1.json").write_text(json.dumps({"id": "1", "subject": "[work] the agent job", "description": "- A fixture item.", "status": "open", "updated": now - 3 * H, "state_updated": now - 3 * H,
    "confirmed": now - 3 * H, "metadata": {"owner": BUILD_S, "project": "projects/alpha", "mover": "alpha-build", "next": "alpha-build: build it"}}))
(T / "store/next-id").write_text("40"); (T / "store/anchors.json").write_text("{}")
import subprocess
git = lambda *a: subprocess.run(["git", "-C", f"{tmp}/store", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)
git("init", "-q"); git("add", "-A"); git("commit", "-q", "-m", "fixture")
logging.disable(logging.INFO)
fails, ran = [], []


def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:1500]}" if got is not None else ""), flush=True)


from starlette.testclient import TestClient

from stackshot.web import server, all_boards as _ab, home_rows as _rows, publish as _web_publish, app as _webapp, ui as _ui
from stackshot.service import store as _svcstore, writes as _writes
from stackshot.web.auth import signin as _signin
from stackshot.web.routes import canvas as _routes_canvas
from stackshot.web.routes import my_boards as _mb, my_boards_links as _mbl
from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route
from stackshot.audit import audit as _audit, audit_overview as _ov
from stackshot.web import runners as _runners

_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
_signin._ui_client_id = lambda: "test-client"
_signin._auth_mode = lambda: "google"
with _writes.ITEM_LOCK:
    _writes.save("a1", _svcstore._load("a1"))
_audit.status = lambda *a, **k: {"enabled": True, "running": False, "last": None}
_ov.card = lambda *a, **k: {"groups": [], "note": ""}
_runners.enabled = lambda: True
_runners.peek = lambda: {"ts": time.time(), "runners": [{"name": "r1"}], "failed": [], "errors": {}}
_runners.counts = lambda snap: [{"box": "box-a", "online": 1, "active": 0, "state": "idle"}]
_runners.card_total = lambda c: {"cls": "", "text": "0/1"}
_runners.serve = lambda: {"ts": time.time(), "runners": [{"name": "r1", "box": "box-a", "repo": "o/r", "state": "idle", "disabled": False, "kind": "", "reason": "", "job": None}], "failed": [], "errors": {},
                          "switch": {"box-a": {"ok": True, "mode": "on"}}, "route": {}, "recent": {}}
# a canvas the store has: the canvas routes read it through `lookup`
CANVAS = ({"number": 1, "item": "", "title": "a canvas", "current": {"id": "x", "sha256": "0" * 64}, "versions": []}, None, {"id": "x", "sha256": "0" * 64})
_routes_canvas.lookup = lambda number, version=None: CANVAS if str(number) == "1" else None

# The pages that may end a chain from a bare address: the account's own and the every-board shell. Nothing else is a page a bare address may land on.
ALL_BOARDS = {"/", "/closed"}
ACCOUNT = {"/runners", "/audits"}
BARE = (
    "/", "/boards", "/closed", "/closed?page=2", "/runners", "/audits", "/runners.json",
    "/projects", "/projects/alpha", "/projects/alpha.html", "/projects/alpha/", "/routing/projects/alpha.html",
    "/search", "/search?q=job",
    "/items/a1", "/items/a1.html", "/items/a1/", "/items/a1?sent=done", "/items/a1/brief",
    "/canvas/1", "/canvas/1/versions/20260101T000000Z",
    "/index.html", "/landed", "/landed?page=2",
)
API = re.compile(r"/" + NAME + r"/(?:prefs|colors|audit|runners)\b")
# An item's address says where the item lives (`/<board>/items/<key>`) and filters nothing: its older spellings with no board in them go there.
ITEM = {"/items/a1", "/items/a1.html", "/items/a1/", "/items/a1?sent=done", "/items/a1/brief"}
HOPS = (301, 302, 303, 307, 308)


def names_board(loc):
    """True when a Location (or a link) carries the board: a path segment `/northwind`, or a `board=` or `scope=` value that holds it."""
    a = urlsplit(loc)
    q = parse_qs(a.query)
    vals = [n for k in ("board", "scope") for v in q.get(k, []) for n in v.split(",")]
    return a.path.split("/")[1:2] == [NAME] or NAME in vals


def walk(req, path):
    """The chain a bare address makes: [(address, status, location)...] and the last response."""
    chain, url = [], path
    for _ in range(6):
        r = req(url)
        loc = r.headers.get("location")
        chain.append((url, r.status_code, loc))
        if r.status_code in HOPS and loc:
            url = loc
            continue
        return chain, r, url
    return chain, r, url


def sweep(label, req):
    for path in BARE:
        chain, last, end = walk(req, path)
        locs = [c[2] for c in chain if c[2]]
        picked = [l for l in locs if names_board(l)]
        if path in ITEM:
            to = f"/{NAME}/items/a1" + (f"?{urlsplit(path).query}" if urlsplit(path).query else "")
            check(f"[{label}] {path}: ends on the item's one address {to}, every Location a path", last.status_code == 200 and end == to and locs and all(l.startswith("/") and not l.startswith("//") for l in locs), chain)
            continue
        check(f"[{label}] {path}: no redirect names a board the address did not ({locs})", not picked, chain)
        endp = urlsplit(end)
        if path.endswith(".json"):
            check(f"[{label}] {path}: the data answers as it is", last.status_code == 200 and not locs, chain)
            continue
        ok = last.status_code == 200 and endp.path in (ALL_BOARDS | ACCOUNT) and not names_board(end)
        check(f"[{label}] {path}: ends on a page of every board or of the account ({endp.path}), not a board's", ok, chain)
        if endp.path in ACCOUNT | ALL_BOARDS and last.status_code == 200:
            body = last.text.replace("&amp;", "&")
            check(f"[{label}] {path}: the page links no board's own views (`/projects?board=`) and holds no board's search box", not re.search(r"/projects\?board=|action=\"[^\"]*/search\"", body),
                  re.findall(r"[^\"']{0,120}(?:/projects\?board=|/search\")[^\"']{0,120}", body)[:5])
        if endp.path in ACCOUNT and last.status_code == 200:
            body = API.sub("", last.text.replace("&amp;", "&")).lower()      # the page's own script endpoints (/prefs, /colors, /audit, /runners) are the server's, not a board's page
            check(f"[{label}] {path}: the account page's text never holds the board's name", NAME not in body, [body[m.start() - 60:m.end() + 30] for m in re.finditer(NAME, body)][:5])
            check(f"[{label}] {path}: the account page links no `?board=`", not re.search(r"[?&]board=", body), re.findall(r"[^\"']{0,120}[?&]board=[^\"']{0,120}", body)[:5])


SHELL = {"X-Sala-Shell": "1"}      # a shell's fetch of a page's fragment (web/ui/fragment.py)
SCRIPT = {"Sec-Fetch-Dest": "empty"}      # the panel's fetch of the brief's article


def follow(req, path, headers):
    url, chain = path, []
    for _ in range(6):
        r = req(url, headers=headers)
        chain.append((url, r.status_code, r.headers.get("location")))
        if r.status_code not in HOPS or not r.headers.get("location"):
            break
        url = r.headers["location"]
    return chain, r, url


def item_subpages(label, req):
    """Every GET sub-page of an item asked with no board in the address lands on the same sub-page under `/<board>/items/<key>`, however it is asked: never on a home. A page load of the brief keeps going to
    the item's address, which draws it."""
    item = f"/{NAME}/items/a1"
    cases = [("a page load", p, {}, item + q) for p, q in (("/items/a1", ""), ("/items/a1/brief", ""), ("/items/a1/brief?sent=done", "?sent=done"))]
    for who, hdr in (("a shell's fetch", SHELL), ("a script's fetch", SCRIPT)):
        cases += [(who, "/items/a1/brief", hdr, item + "/brief"), (who, "/items/a1/brief?sent=done", hdr, item + "/brief?sent=done")]
    cases += [("a shell's fetch", p, SHELL, item) for p in ("/items/a1", "/items/a1.html", "/items/a1/")]
    for who, path, hdr, to in cases:
        chain, r, end = follow(req, path, hdr)
        check(f"[{label}] {who} of {path} ends on {to}", r.status_code == 200 and end == to and "the agent job" in r.text, (chain, r.text[:80]))
        if hdr is SHELL:
            check(f"[{label}] ... as the fragment", r.text.startswith('<div data-ss-fragment="1"'), r.text[:80])
    for hdr in (SHELL, SCRIPT):      # `board=` naming this board: the same page (the prefix's own move of an old address keeps the query, which changes nothing there)
        chain, r, end = follow(req, f"/items/a1/brief?board={NAME}", hdr)
        check(f"[{label}] a fetch of the brief with ?board= lands on it ({hdr})", r.status_code == 200 and urlsplit(end).path == item + "/brief" and "the agent job" in r.text, chain)
    chain, r, _ = follow(req, "/items/a1/brief?board=nobody", {})
    check(f"[{label}] another board's name on a brief address is the one 404", r.status_code == 404, chain)
    # the data sub-pages (a frame, an attachment) have no shell page: whatever they answer, they never turn into another page
    for sub in ("/answer-frame", "/files/1/note.txt"):
        for hdr in ({}, SHELL, SCRIPT):
            chain, r, end = follow(req, "/items/a1" + sub, hdr)
            check(f"[{label}] /items/a1{sub} stays that sub-page ({hdr})", urlsplit(end).path.endswith("/items/a1" + sub), chain)


def shell_names(req):
    """The addresses that DO name a board still answer."""
    for path in (f"/projects?board={NAME}", f"/projects/alpha?board={NAME}", f"/?board={NAME}", f"/closed?board={NAME}"):
        r = req(path)
        check(f"a named address {path} answers 200", r.status_code == 200, (r.status_code, r.headers.get("location")))
    page = req(f"/?board={NAME}").text.replace("&amp;", "&")
    check("the board named in the address keeps its search box and its Projects links", re.search(r'action="[^"]*/search"', page) is not None and f"/projects?board={NAME}" in page, (len(page),))
    r = req("/projects?board=nobody")
    check("a board that is not this one's is the one 404", r.status_code == 404, r.status_code)


app = server.mcp.http_app()
COOKIE = _signin._ui_sign(json.dumps({"email": ADA, "exp": time.time() + 3600}))
try:
    _ui.PREFIX = "/" + NAME
    with TestClient(_webapp.BoardAddress(app, "/" + NAME), base_url=BOARD, raise_server_exceptions=False) as c:
        def req(path, **kw):
            c.cookies.clear(); c.cookies.set(_signin._UI_COOKIE, COOKIE)
            return c.get(path, follow_redirects=False, **kw)
        _ab.clear(); _rows.clear()
        check("the shell is offered here", _mb.enabled())
        sweep("prefix", req)
        item_subpages("prefix", req)
        shell_names(req)
        r = req(f"/{NAME}/projects")
        check("the board's own address names it: /northwind/projects is one hop to the shell's address", r.status_code == 302 and r.headers.get("location") == f"/projects?board={NAME}", (r.status_code, r.headers.get("location")))
        r = req(f"/{NAME}/items/a1")
        check("... and /northwind/items/a1 is the item's full view, where it is", r.status_code == 200 and 'id="brief-page"' in r.text, (r.status_code, r.headers.get("location")))
        r = req(f"/{NAME}?item={NAME}/a1")
        check("... and /northwind?item=northwind/a1 (the canonical item address under the board's own address) opens the item: one hop to /northwind/items/a1, no chip", r.status_code == 302 and r.headers.get("location") == f"/{NAME}/items/a1", (r.status_code, r.headers.get("location")))
        r = req(f"/{NAME}?item=side/a1")
        check("... another board's name in `item` opens nothing of this one (no item kept)", r.status_code == 302 and "item" not in str(r.headers.get("location")), (r.status_code, r.headers.get("location")))
    _ui.PREFIX = ""
    with TestClient(app, base_url=BOARD, raise_server_exceptions=False) as c:
        def req(path, **kw):
            c.cookies.clear(); c.cookies.set(_signin._UI_COOKIE, COOKIE)
            return c.get(path, follow_redirects=False, **kw)
        _ab.clear(); _rows.clear()
        sweep("bare", req)
        item_subpages("bare", req)
        shell_names(req)
finally:
    _ui.PREFIX = ""

# An answer that returns to no page of the shell has no board to keep unless the request named one.
from starlette.requests import Request
_sent_at = getattr(_mbl, "sent_at", None)
mk = lambda own: Request({"type": "http", "method": "GET", "path": "/", "query_string": b"", "headers": [], "board_own_address": own})
check("an answer sent from an unnamed address returns to every board, with no board kept", _sent_at is not None and NAME not in _sent_at(mk(False), "a1", "done") and _sent_at(mk(False), "a1", "done").startswith("/?"),
      _sent_at and _sent_at(mk(False), "a1", "done"))
check("... and from the board's own address it keeps the board", _sent_at is not None and NAME in _sent_at(mk(True), "a1", "done"), _sent_at and _sent_at(mk(True), "a1", "done"))

# The lint: `own_name()` is the board of this server with no request behind it, so it is read in one module, which is where a request's board is resolved.
ALLOWED = {"stackshot/web/routes/my_boards_links.py"}
reads = []
for p in sorted(pathlib.Path(STACK, "stackshot/web").rglob("*.py")):
    rel = p.relative_to(STACK).as_posix()
    for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
        code = line.split("#", 1)[0]
        if re.search(r"\bown_name\(", code) and rel not in ALLOWED and not re.match(r"\s*(def |from |import )", code):
            reads.append(f"{rel}:{n}")
check("own_name() is read only in my_boards_links.py (a route takes its board from resolve_board(request))", not reads, reads)

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
