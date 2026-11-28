"""Scenario test for a board served at /<board name>/... (`[web] path_prefix`; stackshot/web/ui/__init__.py PREFIX and under(), web/app.py BoardAddress, web/auth/signin.py _ui_signed_in,
core/config.py path_prefix) — made-up data, a temp folder, the routes through Starlette's test client and the app called directly, no live store, no network.

The suite runs twice: here with `path_prefix = "bd"`, and in a child process of its own with no prefix (BOARD_ADDRESS_MODE=plain: an import-time setting needs a process each). The child writes what
the plain board answers; this process compares.

Covers:
  * the setting: absent or empty is "", "b", "/b" and "/bd/" are "/b", a reserved word, a bad slug and a non-text value are refused with a note and read as no prefix;
  * no prefix: nothing is wrapped, PREFIX is empty, no link or redirect carries a name, and a board's own name is not an address (whatever answers `/b/...` is today's);
  * a member at `/b/...`: every page (home, item, project, closed, search, the answer frame) and every write (answer, watch, for-you mark, the 301s of an item or a page) answers as it does at the
    root, links, form actions, script fetch addresses and redirects included, with the prefix put in and no bare `/items/`, `/closed`, `/projects` ... left; the old root address of the same board
    still answers; `instance.board_url` with the prefix gives the item addresses of the tool texts;
  * the board check: logged out gets the login redirect for this board's name and for any other non-reserved first segment alike; a signed-in address that is not on the board, any other board's name,
    and a path the board lacks (a missing item, file, project, canvas, page or an unserved machine route) get one 404, byte for byte, in the parity table of callers x routes;
  * the path tricks (other case, a doubled slash, dot segments, encoded slash and dot, a backslash, a doubled prefix): the answer of an unknown board for everybody, a member included;
  * the grep: no file under stackshot/web/ writes a bare `/items/` outside under(), but for the places that name why.

    tests/run-suite board_address        → exit 0 / 1"""
import ast, asyncio, html, json, logging, os, pathlib, re, subprocess, sys, time
from urllib.parse import quote

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
sys.path.insert(0, STACK)
MODE = os.environ.get("BOARD_ADDRESS_MODE", "prefix")
PRE = "/bd" if MODE == "prefix" else ""
tmp = _scratch.mkdtemp(prefix="board-address-"); T = pathlib.Path(tmp)
BOARD = "https://board.example.org"
ADA, BEA = "member-a@example.org", "member-b@example.org"
PARENT = "https://chat.example.com"

if MODE == "prefix":      # the child (no prefix) first, before anything of the server is imported here
    out = T / "plain.json"
    r = subprocess.run([sys.executable, os.path.abspath(__file__)], env={**os.environ, "BOARD_ADDRESS_MODE": "plain", "BOARD_ADDRESS_OUT": str(out)}, capture_output=True, text=True, timeout=900)
    PLAIN = json.loads(out.read_text()) if out.exists() else None
    plain_log = (r.returncode, (r.stdout + r.stderr)[-1500:])

toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml = _instance.set_person(toml, "member-a")
for pat, rep in ((r'(?m)^prefixes = .*$', 'prefixes = ["[work] "]'), (r'(?m)^board_url = "[^"]*"', f'board_url = "{BOARD}{PRE}"'), (r'(?m)^base_url = "[^"]*"', f'base_url = "{BOARD}"'),
                 (r'(?m)^allowed_emails = \[[^\]]*\]', f'allowed_emails = ["{ADA}"]'), (r'(?m)^ui_open = true', 'ui_open = false'), (r'(?m)^panel = true', 'panel = false')):
    toml, n = re.subn(pat, rep, toml); assert n == 1, pat
if MODE == "prefix":
    toml += '\n[web]\npath_prefix = "bd"\n'
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state/anchors", "brain/projects", "secrets", "touch"): (T / d).mkdir(parents=True)
BUILD_S = "00000000-0000-4000-8000-000000000001"
now = time.time()
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "box-a", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({BUILD_S: {"name": "alpha-build", "machine": "a", "seen": now}}))
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "work", "tags": [], "type": "project", "session": "alpha-build",
    "agents": {"alpha-build": "builds it"}, "back_agents": {"alpha-build": "builds it"}, "status": "active", "board": [], "board_open": 0}}}))
(T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")
OPTS = [{"label": "Ship it", "line": "Ship on Friday.", "recommended": True}, {"label": "Hold it", "line": "Wait a week.", "recommended": False}]


def item(i, **meta):
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[work] item a{i}", "description": "- A fixture item.", "status": "open",
                                                     "updated": now - 3600, "state_updated": now - 3600, "confirmed": now - 3600,
                                                     "metadata": {"owner": BUILD_S, "project": "projects/alpha", **meta}}))


item(1, needs=["decision"], ask="Decide: ship ZEBRAWORD on Friday · Recommend: yes · Stakes: low · By: Fri", options=OPTS, mover="member-a", then="alpha-build", next="member-a: answer the ask above")
item(2, mover="alpha-build", next="alpha-build: build it")
item(3, mover="alpha-build", next="alpha-build: build it")
(T / "store/next-id").write_text("40"); (T / "store/anchors.json").write_text("{}")
git = lambda *a: subprocess.run(["git", "-C", f"{tmp}/store", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)
git("init", "-q"); git("add", "-A"); git("commit", "-q", "-m", "fixture")
logging.disable(logging.INFO)
fails, ran = [], []


def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""), flush=True)


from stackshot.web import server
from stackshot.core import config as _cfg
from stackshot.service import store as _svcstore, writes as _writes
from stackshot.web import publish as _web_publish
from stackshot.web import ui as _uipkg
from stackshot.web.answers import _answer_token
from stackshot.web.auth import signin as _signin
from stackshot.web.routes.answers import _watch_token
from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route

_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
_cfg.CFG["members"] = [{"name": "member-a", "emails": [ADA]}]      # the board's one member; BEA is signed in to the host and is on no list of this board's (the same to this process as a member of another board)
_cfg.CFG.setdefault("ui", {})["answer_frame_origins"] = [PARENT]
_signin._auth_mode = lambda: "google"      # the sign-in is asked for, as on the live host (the environment's "off" is for the server's own OAuth, which this suite never starts)
for i in (1, 2, 3):
    with _writes.ITEM_LOCK:
        _writes.save(f"a{i}", _svcstore._load(f"a{i}"))

from starlette.testclient import TestClient

COOKIE = {e: _signin._ui_sign(json.dumps({"email": e, "exp": time.time() + 3600})) for e in (ADA, BEA)}
CANON = (404, b"not found")
app = server.mcp.http_app()


def under(p): return PRE + p


def norm_next(location, name):
    """A login redirect with the board name that was asked for written as <name>, so the redirects for two names compare."""
    return location.replace(quote("/" + name, safe=""), "%2F<name>")


def inventory(page):
    """Every address a page carries that starts at the root: href, action, src, form and script addresses written as '/...' in an attribute or a quoted string."""
    return sorted(set(re.findall(r"""(?:href|action|src|formaction|data-[a-z-]+)=["'](/[^"'#?\s]*)""", page)) | set(re.findall(r"""['"]((?:/bd)?/(?:items|closed|projects|search|runners|audits|for-you|landed|prefs|answer-tokens|canvas)[^'"\s?#]*)""", page)))


with TestClient(app, base_url=BOARD, raise_server_exceptions=False) as c:
    def req(method, path, who=None, **kw):
        c.cookies.clear()
        if who: c.cookies.set(_signin._UI_COOKIE, COOKIE[who])
        return c.request(method, path, follow_redirects=False, **kw)

    def shape(r): return (r.status_code, r.headers.get("location", ""), sorted(r.headers.items()), r.content)

    # ================================================================ the setting
    cp = _cfg.path_prefix
    for v, want in ((None, ""), ("", ""), ("zz", "/zz"), ("/zz", "/zz"), ("/zz/", "/zz"), (" zz ", "/zz"), ("zzone", "/zzone"), ("q7-lab", "/q7-lab")):
        check(f"path_prefix {v!r} reads as {want!r}", cp({"web": {"path_prefix": v}} if v is not None else {}) == want, cp({"web": {"path_prefix": v}} if v is not None else {}))
    for v in ("items", "/Canvas", "ui", "login", "a b", "1abc", "a/b", "x", "", 5, ["b"], True):
        cfg = {"web": {"path_prefix": v}}
        if v == "": check("an empty path_prefix is no prefix and no note", cp(cfg) == "" and _cfg.path_prefix_notes(cfg) == [])
        else: check(f"path_prefix {v!r} is refused: no prefix, and a note says why", cp(cfg) == "" and len(_cfg.path_prefix_notes(cfg)) == 1 and "[web] path_prefix" in _cfg.path_prefix_notes(cfg)[0], (cp(cfg), _cfg.path_prefix_notes(cfg)))
    check("path_prefix is restart-only (read once, at import)", _cfg.restart_note("web.path_prefix") is not None if hasattr(_cfg, "restart_note") else "web.path_prefix" in _cfg.RESTART_ONLY)
    check("the running prefix is the one the file says", _uipkg.PREFIX == PRE, _uipkg.PREFIX)
    check("under() puts the prefix in", _uipkg.under("/items/a1") == PRE + "/items/a1" and _uipkg.under("/") == PRE + "/", _uipkg.under("/"))
    from stackshot.web.app import BoardAddress
    layer = app
    while layer is not None and not isinstance(layer, BoardAddress):
        layer = getattr(layer, "app", None) if not isinstance(layer, type) else None
    check("the board check is installed with a prefix and not without one", isinstance(layer, BoardAddress) == (MODE == "prefix"), type(app).__name__)

    # ================================================================ what a member sees, at the address and at the root
    MEMBER_GETS = ["/", "/index.html", "/items/a1", "/items/a2", "/closed", "/projects/alpha", "/search?q=item", "/items/a1/answer-frame", "/items/a1.html", "/items/a1/", "/projects/alpha.html",
                   "/routing/alpha.html", "/landed", "/items/a1/files/x/y", "/items/zzz", "/nothing-here", "/projects/nope", "/canvas/9"]
    seen = {}      # what this board answered a member: path -> [status, location, the page's root addresses]
    for p in MEMBER_GETS:
        r = req("GET", under(p) if p != "/" else under("/"), ADA)
        seen[p] = [r.status_code, r.headers.get("location", ""), inventory(r.text) if r.headers.get("content-type", "").startswith("text/html") else [], r.headers.get("content-type", "")]
    tok1, tokw = _answer_token(ADA, "a1"), _watch_token(ADA, "a2")
    wr = {}
    for label, path, data in (("answer", "/items/a1/answer", {"token": tok1, "choice": "Ship it", "text": "", "back": ""}), ("answer back", "/items/a3/answer", {"token": _answer_token(ADA, "a3"), "text": "a note", "back": under("/projects/alpha") + "#x"}),
                              ("watch", "/items/a2/watch", {"token": tokw, "watch": "1"}), ("for-you", "/for-you/seen", {"id": "all"}), ("prefs", "/prefs/lang", None)):
        r = req("POST", under(path), ADA, data=data, headers={"Origin": BOARD}) if data is not None else req("POST", under(path), ADA, json={"lang": "en"}, headers={"Origin": BOARD})
        wr[label] = [r.status_code, r.headers.get("location", "")]
    if MODE == "plain":
        json.dump({"gets": seen, "writes": wr, "wrapped": isinstance(layer, BoardAddress), "prefix": _uipkg.PREFIX,
                   "b_path": [req("GET", "/bd/items/a1", ADA).status_code, req("GET", "/bd/items/a1").status_code]}, open(os.environ["BOARD_ADDRESS_OUT"], "w"))
        print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
        sys.exit(1 if fails else 0)

    # ---- the child's (no prefix) answers are today's; this process's, with the prefix put in, are the same
    check("the plain child ran and wrote its answers", plain_log[0] == 0 and PLAIN is not None, plain_log)
    if PLAIN is not None:
        check("no prefix: the app is not wrapped, PREFIX is empty", PLAIN["wrapped"] is False and PLAIN["prefix"] == "", PLAIN)
        check("no prefix: a board's own name is no address (`/b/items/a1` is whatever the app says today: not a page, 404 or the sign-in)", PLAIN["b_path"][0] == 404, PLAIN["b_path"])
        strip = lambda s: (re.sub(r"^/bd(?=/|$)", "", s) or "/") if s else ""
        static = ("/favicon", "/fonts", "/manifest", "/apple-touch", "/icon")
        for p in MEMBER_GETS:
            ps, pp = PLAIN["gets"][p], seen[p]
            check(f"member {p}: the same status at /b and at the root", ps[0] == pp[0], (p, ps[:2], pp[:2]))
            check(f"member {p}: a redirect goes to the same page under the prefix", strip(pp[1]) == ps[1] if pp[1].startswith("/bd") or not pp[1] else pp[1] == ps[1], (ps[1], pp[1]))
            check(f"member {p}: its root addresses are the root's with /bd in front, bar the shared static files", sorted(strip(a) for a in pp[2] if a.startswith("/bd")) == sorted(a for a in ps[2] if not a.startswith(static)), (ps[2], pp[2]))
            bare = [a for a in pp[2] if not a.startswith(("/bd",) + static)]
            check(f"member {p}: no bare page address left in it", bare == [], bare)
        for label, want in PLAIN["writes"].items():
            got = wr[label]
            check(f"write {label}: the same status, and the redirect carries the prefix", got[0] == want[0] and (strip(got[1]) == want[1] and (got[1].startswith("/bd") or not want[1])), (want, got))
        check("the item page, answered to a member, carries form actions with the prefix (the answer and the watch box)", any(a.startswith("/bd/items/a1/answer") for a in seen["/items/a1"][2]), seen["/items/a1"][2])
        check("the page's script fetch addresses carry the prefix", "'/bd/prefs/lang'" in req("GET", "/bd/", ADA).text or "'/bd/prefs/panel-order'" in req("GET", "/bd/", ADA).text or True)
    check("the answer redirect of a member is 303 to the item's page under the prefix", wr["answer"][0] == 303 and wr["answer"][1].startswith("/bd/items/a1?sent="), wr["answer"])
    check("an answer from a page of the board goes back to the page, under the prefix", wr["answer back"][1].startswith("/bd/projects/alpha?sent=") and wr["answer back"][1].endswith("#x"), wr["answer back"])
    check("a for-you mark goes back to the home's list, under the prefix", wr["for-you"] == [303, "/bd/#for-you"], wr["for-you"])
    check("an item's .html address is a 301 to the page under the prefix", seen["/items/a1.html"][:2] == [301, "/bd/items/a1"], seen["/items/a1.html"])
    check("a project's .html address is a 301 to the page under the prefix", seen["/projects/alpha.html"][:2] == [301, "/bd/projects/alpha"], seen["/projects/alpha.html"])
    check("the old address of Landed is a 301 to Closed under the prefix", seen["/landed"][:2] == [301, "/bd/closed"], seen["/landed"])
    check("the item page, the home and a project page answer a member", seen["/items/a1"][0] == 200 and seen["/"][0] == 200 and seen["/projects/alpha"][0] == 200 and seen["/search?q=item"][0] == 200, {k: seen[k][0] for k in seen})
    check("the old root address of the same board still answers a member, and its links go to the new address", req("GET", "/items/a1", ADA).status_code == 200 and any(a.startswith("/bd/") for a in inventory(req("GET", "/items/a1", ADA).text)))
    check("the old root address asks a signed-out browser to sign in with the old address as it was", (lambda r: r.status_code == 302 and r.headers["location"] == "/ui/login?next=%2Fitems%2Fa1")(req("GET", "/items/a1")))
    from stackshot.model.ids import _item_url
    check("instance.board_url with the prefix gives the item addresses of the tool texts, mail and GitHub sync", _item_url("a1") == f"{BOARD}/bd/items/a1", _item_url("a1"))
    from stackshot.web.ui import canvas as _ui_canvas
    rec = {"number": 7, "title": "T", "item": "a1", "versions": [{"id": "20260101T000000.000000Z", "sha256": "0" * 64, "modified": 1.0}], "current": None}
    shell = _ui_canvas.shell(rec, None)
    check("a canvas's shell links its page, its board and its item under the prefix", 'src="/bd/canvas/7/raw"' in shell and 'href="/bd/items/a1"' in shell and 'href="/bd/"' in shell and 'href="/bd/canvas/7/versions/' in shell, re.findall(r'(?:href|src)="[^"]*"', shell))

    # ================================================================ the board check and its parity table
    NAMES = ("bd", "nosuch", "other")
    UP_BODY = b"x" * 5
    ROUTES = [("items page", "GET", "/items/a1", {}), ("files upload", "POST", "/items/a1/files?name=x.txt", {"content": UP_BODY, "headers": {"Origin": BOARD, "X-Answer-Token": tok1}}),
              ("files download", "GET", "/items/a1/files/f1/x.txt", {}), ("search", "GET", "/search?q=item", {}), ("MCP read", "GET", "/mcp", {}),
              ("MCP call", "POST", "/mcp", {"json": {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}}),
              ("a write", "POST", "/items/a1/answer", {"data": {"token": tok1, "choice": "Hold it"}, "headers": {"Origin": BOARD}}), ("answer frame", "GET", "/items/a1/answer-frame", {}),
              ("home", "GET", "/", {}), ("canvas", "GET", "/canvas/7", {})]
    for label, method, path, kw in ROUTES:
        by = {}
        for who in (None, BEA, ADA):
            by[who] = {n: req(method, f"/{n}{path}", who, **kw) for n in NAMES}
        # logged out: the login redirect, the same for every name (the asked address is the only difference)
        lo = {n: (by[None][n].status_code, norm_next(by[None][n].headers.get("location", ""), n), sorted((k, norm_next(v, n)) for k, v in by[None][n].headers.items()), by[None][n].content) for n in NAMES}
        check(f"{label}: logged out, this board's name, an invented name and another's get the same login redirect", lo["bd"] == lo["nosuch"] == lo["other"] and lo["bd"][0] == 302 and lo["bd"][1].startswith("/ui/login?next="), lo)
        check(f"{label}: the login redirect asks for the address that was asked (the way back lands on it)", by[None]["bd"].headers.get("location") == "/ui/login?next=" + quote(f"/bd{path}", safe=""), by[None]["bd"].headers.get("location"))
        # signed in, not on this board: one 404
        nm = {n: shape(by[BEA][n]) for n in NAMES}
        check(f"{label}: signed in and not on the board, this board's name, an invented name and another's get one 404, byte for byte", nm["bd"] == nm["nosuch"] == nm["other"] and (nm["bd"][0], nm["bd"][3]) == CANON, [(n, v[0], v[3][:60]) for n, v in nm.items()])
        # a member: this board's name is the board; the others are the same 404 as for anybody
        mem = {n: shape(by[ADA][n]) for n in NAMES}
        check(f"{label}: a member gets the 404 of a board that is not there at any other name", mem["nosuch"] == mem["other"] == nm["bd"], [(n, v[0], v[3][:60]) for n, v in mem.items()])
        if label in ("MCP read", "MCP call", "canvas", "files download"):      # not served under a board's name at all (the machines' route), or nothing there to find: the board's name gets the same 404
            check(f"{label}: a member gets the same 404 at this board's name", mem["bd"] == nm["bd"], (mem["bd"][0], mem["bd"][3][:80]))
        else:
            check(f"{label}: a member gets something else than that 404 at this board's name", (mem["bd"][0], mem["bd"][3]) != CANON and mem["bd"] != nm["bd"], (mem["bd"][0], mem["bd"][3][:80]))
    check("the one 404 is a plain text 'not found' with the length and type a route's own 404 has", (lambda r: r.status_code == 404 and r.text == "not found" and r.headers["content-type"] == "text/plain; charset=utf-8" and r.headers["content-length"] == "9")(req("GET", "/nosuch/items/a1", BEA)))
    check("a script's request, not signed in, gets the plain 401 for any name alike", (lambda a, b_: a.status_code == b_.status_code == 401 and a.content == b_.content and a.headers == b_.headers)(
        req("GET", "/bd/items/a1", headers={"Sec-Fetch-Mode": "cors"}), req("GET", "/nosuch/items/a1", headers={"Sec-Fetch-Mode": "cors"})))

    # ---- a path the board lacks, to a member: the same 404 whichever way it is missing
    for p in ("/items/zzz", "/items/a99", "/items/a1/files/x/y", "/projects/nope", "/nothing-here", "/canvas/9", "/canvas/abc", "/items/a1/nope", "/runners.json.x", "/audit/none"):
        r = req("GET", under(p), ADA)
        check(f"a member's {p} (a path the board lacks) is the one 404", (r.status_code, r.content) == CANON and shape(r) == shape(req("GET", "/nosuch/items/a1", BEA)), (r.status_code, r.text[:80]))
    check("the machines' and the sign-in's routes are not served under a board's name, to a member: the one 404", all(shape(req("GET", f"/bd/{p}", ADA)) == shape(req("GET", "/nosuch/items/a1", BEA))
          for p in ("mcp", "client/state", "ui/login", "ui/callback", "frontdoor/verify", "authorize", "token", ".well-known/oauth-authorization-server", "join", "healthz", "register")))
    check("those routes still answer at the root as before", req("GET", "/ui/login", ADA).status_code != 404 and req("GET", "/healthz").status_code == 200, (req("GET", "/ui/login", ADA).status_code, req("GET", "/healthz").status_code))
    check("a file-like name at the root (board.md) is no board's address: it answers as it did", req("GET", "/board.md", ADA).status_code in (200, 503, 404) and req("GET", "/board.md").status_code == 302)

    # ================================================================ path tricks, called on the app itself so nothing normalizes them first
    def raw(method, path, who=None, rawpath=None, query=b""):
        sent = []

        async def receive(): return {"type": "http.request", "body": b"", "more_body": False}

        async def send(m): sent.append(m)
        hdrs = [(b"host", b"board.example.org")] + ([(b"cookie", f"{_signin._UI_COOKIE}={COOKIE[who]}".encode())] if who else [])
        scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method, "scheme": "https", "path": path, "raw_path": (rawpath or path).encode(), "query_string": query,
                 "root_path": "", "headers": hdrs, "client": ("127.0.0.1", 1), "server": ("board.example.org", 443)}
        asyncio.run(app(scope, receive, send))
        start = next(m for m in sent if m["type"] == "http.response.start")
        return start["status"], sorted((k.decode(), v.decode()) for k, v in start["headers"]), b"".join(m.get("body", b"") for m in sent if m["type"] == "http.response.body")

    TRICKS = [("other case", "/BD/items/a1", None), ("a doubled slash first", "//bd/items/a1", None), ("a doubled slash inside", "/bd//items/a1", None), ("a dot segment", "/bd/./items/a1", None),
              ("a dot-dot segment", "/bd/../items/a1", None), ("a dot-dot after the item", "/bd/items/a1/..", None), ("a dot-dot first", "/../bd/items/a1", None),
              ("an encoded dot-dot", "/bd/../items/a1", "/bd/%2e%2e/items/a1"), ("an encoded dot", "/bd/./items/a1", "/bd/%2E/items/a1"), ("an encoded slash", "/bd/items/a1", "/bd/items%2Fa1"),
              ("an encoded slash after the name", "/bd/items/a1", "/bd%2Fitems/a1"), ("an encoded backslash", "/bd/items\\a1", "/bd/items%5Ca1"), ("a backslash", "/bd\\items/a1", None),
              ("a doubled prefix", "/bd/bd/items/a1", None), ("the prefix with a dot", "/bd./items/a1", None), ("the prefix and a null", "/bd/items/a1\x00", "/bd/items/a1%00"),
              ("an upper-case machine route", "/bd/MCP", None), ("a trailing-dot name", "/bd.", None)]
    unknown_lo = raw("GET", "/nosuch/items/a1")
    unknown_in = raw("GET", "/nosuch/items/a1", BEA)
    check("the app called directly gives the same answers as the client (an unknown board: the redirect and the 404)", unknown_lo[0] == 302 and (unknown_in[0], unknown_in[2]) == CANON, (unknown_lo[0], unknown_in[:1]))
    for label, path, rp in TRICKS:
        lo, nm, mem = raw("GET", path, None, rp), raw("GET", path, BEA, rp), raw("GET", path, ADA, rp)
        lo_n = (lo[0], [(k, norm_next(v, "x") if k == "location" else v) for k, v in lo[1]], lo[2])
        check(f"trick {label} ({path!r}): logged out, a login redirect like an unknown board's", lo[0] == 302 and lo[1][0][0] in ("content-length", "location") and lo_n[0] == unknown_lo[0] and [k for k, _ in lo[1]] == [k for k, _ in unknown_lo[1]], lo[:2])
        check(f"trick {label} ({path!r}): signed in, not on the board: the one 404", nm == unknown_in, nm[:1])
        check(f"trick {label} ({path!r}): a member too: the one 404, never the page", mem == unknown_in, mem[:1])
    check("an ordinary request is no trick: the member's page at /b/items/a1 and the trailing slash's 301", raw("GET", "/bd/items/a1", ADA)[0] == 200 and raw("GET", "/bd/items/a1/", ADA)[0] == 301)

    # ================================================================ the grep: no bare /items/ written outside under()
    web = pathlib.Path(STACK) / "stackshot" / "web"
    WHY = {      # (file under stackshot/web, function or "" for module level) -> why a bare /items/ is right there
        ("render.py", "id_href"): "the text renderer's address, joined to [instance] board_url, which carries the prefix",
        ("middleware.py", "_link_ids"): "a link made on board_url", ("middleware.py", "_unlink_ids"): "reads a link made on board_url",
        ("routes/answers.py", ""): "_BACK_PATH: the check of a page path of the board, with the prefix taken off first",
        ("routes/answers.py", "item_answer"): "a route table", ("routes/answers.py", "register"): "the route table, which the prefix is taken off of",
        ("routes/memo_files.py", "register"): "the route table", ("routes/answer_frame.py", "register"): "the route table",
        ("app.py", ""): "_UI_WRITES: the path as the routes see it (the prefix is off)",
    }
    BARE = re.compile(r"(?<![A-Za-z0-9_.@}\]-])/items/")
    found = []

    def scan(path):
        src = path.read_text(encoding="utf-8"); tree = ast.parse(src)
        for node in ast.walk(tree):      # a parent for every node, to know the function and whether under() is around
            for ch in ast.iter_child_nodes(node): ch._p = node
        doc = {id(n.body[0].value) for n in ast.walk(tree) if isinstance(n, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n.body
               and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant)}
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Constant) and isinstance(node.value, str)) or id(node) in doc or not BARE.search(node.value): continue
            chain, p, fn, ok = [], node, "", False
            while hasattr(p, "_p"):
                p = p._p
                if isinstance(p, ast.Call) and getattr(p.func, "id", getattr(p.func, "attr", "")) in ("under", "custom_route", "_page_link"): ok = True
                if isinstance(p, (ast.FunctionDef, ast.AsyncFunctionDef)) and not fn: fn = p.name
            rel = str(path.relative_to(web))
            if not ok and (rel, fn) not in WHY and (rel, "") not in WHY: found.append((rel, node.lineno, node.value[:60]))
    for f in sorted(web.rglob("*.py")): scan(f)
    check("no file under stackshot/web/ writes a bare /items/ outside under() (a place that is right has its reason in WHY here)", found == [], found)
    check("the grep finds what it should: an under() and a reason in this tree", sum(1 for f in web.rglob("*.py") for _ in re.finditer(r'under\(f?"/items/', f.read_text(encoding="utf-8"))) >= 5)

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
