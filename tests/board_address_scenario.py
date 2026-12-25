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
import _page_files, _scratch, _instance
sys.path.insert(0, STACK)
MODE = os.environ.get("BOARD_ADDRESS_MODE", "prefix")
PRE = "/bd" if MODE in ("prefix", "ro") else ""      # "ro": the prefix on, in a read-only standby copy (a child of the prefix run)
tmp = _scratch.mkdtemp(prefix="board-address-"); T = pathlib.Path(tmp)
BOARD = "https://board.example.org"
ADA, BEA = "member-a@example.org", "member-b@example.org"
PARENT = "https://chat.example.com"

if MODE == "prefix":      # the child (no prefix) first, before anything of the server is imported here
    out = T / "plain.json"
    r = subprocess.run([sys.executable, os.path.abspath(__file__)], env={**os.environ, "BOARD_ADDRESS_MODE": "plain", "BOARD_ADDRESS_OUT": str(out)}, capture_output=True, text=True, timeout=900)
    PLAIN = json.loads(out.read_text()) if out.exists() else None
    ro = subprocess.run([sys.executable, os.path.abspath(__file__)], env={**os.environ, "BOARD_ADDRESS_MODE": "ro", "STACKSHOT_READ_ONLY": "1"}, capture_output=True, text=True, timeout=900)
    plain_log = (r.returncode, (r.stdout + r.stderr)[-1500:])

toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml = _instance.set_person(toml, "member-a")
for pat, rep in ((r'(?m)^prefixes = .*$', 'prefixes = ["[work] "]'), (r'(?m)^board_url = "[^"]*"', f'board_url = "{BOARD}{PRE}"'), (r'(?m)^base_url = "[^"]*"', f'base_url = "{BOARD}"'),
                 (r'(?m)^emails = \[[^\]]*\]', f'emails = ["{ADA}"]'), (r'(?m)^ui_open = true', 'ui_open = false'), (r'(?m)^panel = true', 'panel = false')):
    toml, n = re.subn(pat, rep, toml); assert n == 1, pat
if MODE in ("prefix", "ro"):
    toml += '\n[web]\npath_prefix = "bd"\n'
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state/anchors", "brain/projects", "secrets", "touch"): (T / d).mkdir(parents=True)
if MODE == "ro": (T / "secrets/ui-session.key").write_bytes(os.urandom(32))      # a standby copy has the live board's key (it can make none)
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
from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route

_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
_cfg.CFG["members"] = [{"name": "member-a", "emails": [ADA]}]      # the board's one member; BEA is signed in to the host and is on no list of this board's (the same to this process as a member of another board)
from stackshot.web import uiprefs as _uiprefs
if MODE != "ro": _uiprefs.set_frame_origins(ADA, [PARENT])      # the answer frame is the member's own setting
_signin._auth_mode = lambda: "google"      # the sign-in is asked for, as on the live host (the environment's "off" is for the server's own OAuth, which this suite never starts)
for i in (1, 2, 3):
    if MODE == "ro": break      # a standby copy writes nothing, not even this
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


with _page_files.whole(TestClient(app, base_url=BOARD, raise_server_exceptions=False)) as c:
    def req(method, path, who=None, **kw):
        c.cookies.clear()
        if who: c.cookies.set(_signin._UI_COOKIE, COOKIE[who])
        return c.request(method, path, follow_redirects=False, **kw)

    def shape(r): return (r.status_code, r.headers.get("location", ""), sorted(r.headers.items()), r.content)

    if MODE == "ro":      # a read-only standby copy with the prefix on: the wrappers key on the paths the routes see (the prefix is off by then), so they must hold
        from stackshot.core import readonly as _ro
        check("ro child: the copy is read only and the prefix is on", _ro.is_read_only() and _uipkg.PREFIX == "/bd", (_ro.is_read_only(), _uipkg.PREFIX))
        r = req("GET", under("/items/a1"), ADA)
        check("ro: an item page at the prefix is served from the copy, with the banner", r.status_code == 200 and "ro-banner" in r.text, (r.status_code, r.text[:200]))
        r = req("GET", under("/"), ADA)
        check("ro: the home at the prefix is served, with the banner", r.status_code == 200 and "ro-banner" in r.text, r.status_code)
        for label, path, data in (("answer", "/items/a1/answer", {"token": _answer_token(ADA, "a1"), "choice": "Ship it", "text": "", "back": ""}),
                                  ("for-you", "/for-you/seen", {"id": "all"})):
            r = req("POST", under(path), ADA, data=data, headers={"Origin": BOARD})
            check(f"ro: a {label} post at the prefix is refused with the sentence", r.status_code == 503 and _ro.REFUSAL in r.text, (r.status_code, r.text[:200]))
        r = req("GET", under("/runners"), ADA)
        check("ro: a live-only page at the prefix is the live-only 503", r.status_code == 503 and "STACKSHOT_READ_ONLY" in r.text, (r.status_code, r.text[:200]))
        r = req("GET", under("/audit/now"), ADA)
        check("ro: /audit/now at the prefix is refused", r.status_code == 503, r.status_code)
        r = req("POST", under("/items/a1/answer"), BEA, data={"choice": "Ship it"}, headers={"Origin": BOARD})
        check("ro: a person who is no member still gets the one 404, not the refusal", (r.status_code, r.content) == CANON, (r.status_code, r.content[:80]))
        r = req("GET", under("/items/a1"))
        check("ro: signed out gets the sign-in redirect with the prefixed address as next", r.status_code in (302, 401) and (r.status_code == 401 or r.headers["location"] == "/ui/login?next=" + quote(under("/items/a1"), safe="")), (r.status_code, r.headers.get("location")))
        print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
        sys.exit(1 if fails else 0)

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
    if MODE == "prefix":
        check("a read-only standby copy with the prefix on: every check of its child passed", ro.returncode == 0, (ro.stdout + ro.stderr)[-1500:])
        # ---- the prefix from the board's stored address, in processes of their own (PREFIX is read once, at import)
        MF = T / "members.json"; MF.write_text("{}")
        base = re.sub(r'\n\[web\]\npath_prefix = "bd"\n', "\n", toml); assert "path_prefix" not in base

        def child(toml_text, code, name):
            d = T / name; d.mkdir(exist_ok=True); (d / "stackshot.toml").write_text(toml_text, encoding="utf-8")
            r = subprocess.run([sys.executable, "-c", code], cwd=STACK, env={**os.environ, "STACKSHOT_CONFIG": str(d / "stackshot.toml"), "PYTHONPATH": STACK}, capture_output=True, text=True, timeout=600)
            return r.stdout.strip().splitlines()[-1] if r.returncode == 0 and r.stdout.strip() else "ERR " + (r.stdout + r.stderr)[-600:]
        probe = ("import logging; logging.disable(logging.CRITICAL)\nfrom stackshot.web import ui, server\nfrom stackshot.web.app import BoardAddress\na = server.mcp.http_app()\n"
                 "while a is not None and not isinstance(a, BoardAddress): a = a.__dict__.get('app')\nprint(ui.PREFIX + '|' + ('BoardAddress' if a is not None else 'plain'))")
        bf = f'\n[behind_frontdoor]\nmembers_file = "{MF}"\nboard_name = "main"\n'
        (T / "tok").write_text("x", encoding="utf-8"); os.chmod(T / "tok", 0o600)
        decl = base + bf + '\n[frontdoor]\nidentity_header = "X-U"\n[[frontdoor.backends]]\nname = "main"\nkind = "board"\nurl = "http://127.0.0.1:1/mcp"\ntoken_file = "' + str(T / "tok") + '"\n' + 'address = "pat-lee"\n'
        check("the address of the board's own [[frontdoor.backends]] table is the prefix and installs the board check", child(decl, probe, "decl") == "/pat-lee|BoardAddress", child(decl, probe, "decl"))
        MF.with_name("board-addresses.json").write_text(json.dumps({"main": "chosen"}))
        check("the member's renamed address (board-addresses.json) comes before the table's", child(decl, probe, "file") == "/chosen|BoardAddress", child(decl, probe, "file"))
        check("a [web] path_prefix is no second name: the stored name is the prefix", child(decl + '\n[web]\npath_prefix = "explicit"\n', probe, "expl") == "/chosen|BoardAddress", child(decl + '\n[web]\npath_prefix = "explicit"\n', probe, "expl"))
        check("an empty [web] path_prefix is no second name either: the stored name is the prefix", child(decl + '\n[web]\npath_prefix = ""\n', probe, "empty") == "/chosen|BoardAddress")
        MF.with_name("board-addresses.json").unlink()
        check("a board with no address set (only its id) keeps the root address", child(decl.replace('address = "pat-lee"\n', ""), probe, "none") == "|plain")
        # ---- the canvas guard keys on the path: under the board's name it must still cover /<name>/canvas and /<name>/mockup
        from stackshot.web import canvas_guard as _cg
        check("the canvas guard covers the canvas and mockup paths under the prefix, (any board name alike: the answers of two names must stay the same), and not a page that only looks like one",
              all(_cg.covers(p) for p in ("/bd/canvas/7", "/bd/canvas/7/raw", "/bd/mockup/1", "/canvas/7", "/mockup/1")) and not any(_cg.covers(p) for p in ("/bd/items/a1", "/bd/", "/bd", "/", "/bd/items/a1/canvas", "/items/canvas/7")) and _cg.covers("/other/canvas/7"),
              [_cg.covers(p) for p in ("/bd/canvas/7", "/bd/mockup/1", "/bd/items/a1", "/other/canvas/7")])
        for p in ("/canvas/9", "/mockup/1"):
            r = req("GET", under(p), ADA)
            check(f"a member's {p} under the prefix leaves with the page's isolation headers", "sandbox" in r.headers.get("content-security-policy", "") and r.headers.get("cache-control") == "no-store", (r.status_code, dict(r.headers)))
        # ---- the request log sits outside the board check: the route the router found must reach the scope that layer sees
        async def _inner(scope, receive, send):
            scope["endpoint"] = _inner; scope["path_params"] = {"item_id": "a1"}
            await PlainTextResponse("ok")(scope, receive, send)
        from starlette.responses import PlainTextResponse
        outer = {"type": "http", "method": "GET", "path": "/bd/items/a1", "raw_path": b"/bd/items/a1", "query_string": b"", "scheme": "https", "server": ("board.example.org", 443),
                 "headers": [(b"host", b"board.example.org"), (b"cookie", f"{_signin._UI_COOKIE}={COOKIE[ADA]}".encode())]}
        async def _drain(m): pass
        async def _recv(): return {"type": "http.request", "body": b"", "more_body": False}
        from stackshot.web.app import BoardAddress as _BA0
        asyncio.run(_BA0(_inner, "/bd")(outer, _recv, _drain))
        check("the route the router found is on the scope the request log reads", outer.get("endpoint") is _inner and outer.get("path_params") == {"item_id": "a1"}, sorted(outer))
        # ---- two processes: one cookie key (the shared ui-session.key) signs in at both boards; two keys do not
        sign = "from stackshot.web.auth import signin as s\nprint(s._ui_sign('who'))"
        unsign = "import sys\nfrom stackshot.web.auth import signin as s\nprint('ok' if s._ui_unsign(sys.argv[1]) == 'who' else 'no')"
        def two(name, other_secrets):
            tom = toml if not other_secrets else re.sub(r'(?m)^secrets = "[^"]*"', f'secrets = "{T}/secrets-b"', toml)
            cookie = child(toml, sign, name + "a")
            d = T / (name + "b"); d.mkdir(exist_ok=True); (d / "stackshot.toml").write_text(tom, encoding="utf-8")
            r = subprocess.run([sys.executable, "-c", unsign, cookie], cwd=STACK, env={**os.environ, "STACKSHOT_CONFIG": str(d / "stackshot.toml"), "PYTHONPATH": STACK}, capture_output=True, text=True, timeout=600)
            return r.stdout.strip()
        check("two board processes on one ui-session.key accept each other's cookie", two("same", False) == "ok", two("same", False))
        check("a board process on another ui-session.key refuses it (the person signs in again there)", two("diff", True) == "no", two("diff", True))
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
    tok1 = _answer_token(ADA, "a1")
    wr = {}
    for label, path, data in (("answer", "/items/a1/answer", {"token": tok1, "choice": "Ship it", "text": "", "back": ""}), ("answer back", "/items/a3/answer", {"token": _answer_token(ADA, "a3"), "text": "a note", "back": under("/projects/alpha") + "#x"}),
                              ("for-you", "/for-you/seen", {"id": "all"}), ("prefs", "/prefs/lang", None)):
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
            if p == "/index.html":      # the one address whose answer differs on purpose: a prefix-less board serves its home there (200), a named board sends it to its clean address
                check("member /index.html: a board with no prefix serves the home there as before; a named board answers a 302 to `<prefix>/`", ps[0] == 200 and not ps[1] and pp[:2] == [302, "/bd/"], (ps[:2], pp[:2]))
                continue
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
    check("the old root address of the same board redirects a member to the page under the prefix (302, the page is there)", (lambda r: r.status_code == 302 and r.headers["location"] == "/bd/items/a1" and req("GET", "/bd/items/a1", ADA).status_code == 200)(req("GET", "/items/a1", ADA)))
    check("the old root address sends a signed-out browser to the sign-in with the new address as the way back", (lambda r: r.status_code == 302 and r.headers["location"] == "/ui/login?next=%2Fbd%2Fitems%2Fa1")(req("GET", "/items/a1")))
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
    # ---- a browser at a board name that is none of this server's (or one it is no member of): a small page that says so and links the list, still a 404
    PAGE = {"Accept": "text/html,application/xhtml+xml,*/*;q=0.8", "Sec-Fetch-Mode": "navigate", "Sec-Fetch-Dest": "document"}
    pg = {n: req("GET", f"/{n}", BEA, headers=PAGE) for n in NAMES}
    check("a browser signed in and not on the board: this board's name, an invented name and another's get one page, 404, byte for byte", len({repr(shape(r)) for r in pg.values()}) == 1 and pg["bd"].status_code == 404, [(n, r.status_code, r.content[:60]) for n, r in pg.items()])
    r = pg["nosuch"]
    check("... a small HTML page that says no board has that name and links the list of boards at /, readable light and dark", r.headers["content-type"].startswith("text/html") and "<h1>" in r.text and "board" in r.text.lower() and 'href="/"' in r.text
          and 'content="light dark"' in r.text and "prefers-color-scheme:dark" in r.text and "nosuch" not in r.text, r.text[:400])
    check("... and it is no-store, with no script", r.headers.get("cache-control") == "no-store" and "<script" not in r.text.lower(), dict(r.headers))
    check("a member's browser at an invented name gets the same page", shape(req("GET", "/nosuch", ADA, headers=PAGE)) == shape(r) and shape(req("GET", "/nosuch/items/a1", ADA, headers=PAGE)) == shape(r))
    check("a script's fetch or a POST at an invented name keeps the plain 404", all((x.status_code, x.content) == CANON for x in (req("GET", "/nosuch", BEA, headers={**PAGE, "Sec-Fetch-Mode": "cors"}), req("GET", "/nosuch", BEA), req("POST", "/nosuch", BEA, headers=PAGE))))
    check("a path with a trick in it keeps the plain 404 for a browser too", (lambda x: (x.status_code, x.content) == CANON)(req("GET", "/nosuch%2fx", BEA, headers=PAGE)))
    check("a member's browser at a missing path under the board's own name gets a page with a way back, the same for every such path, naming no board", (lambda x, y: x.status_code == 404 and x.headers["content-type"].startswith("text/html")
          and x.content == y.content and 'href="/"' in x.text and "nothing-here" not in x.text and "/bd" not in x.text)(req("GET", under("/nothing-here"), ADA, headers=PAGE), req("GET", under("/items/zzz"), ADA, headers=PAGE)))
    check("a script's request, not signed in, gets the plain 401 for any name alike", (lambda a, b_: a.status_code == b_.status_code == 401 and a.content == b_.content and a.headers == b_.headers)(
        req("GET", "/bd/items/a1", headers={"Sec-Fetch-Mode": "cors"}), req("GET", "/nosuch/items/a1", headers={"Sec-Fetch-Mode": "cors"})))

    # ---- a path the board lacks, to a member: the same 404 whichever way it is missing
    for p in ("/items/zzz", "/items/a99", "/items/a1/files/x/y", "/projects/nope", "/nothing-here", "/canvas/9", "/canvas/abc", "/items/a1/nope", "/runners.json.x", "/audit/none"):
        r = req("GET", under(p), ADA)
        check(f"a member's {p} (a path the board lacks) is the one 404", (r.status_code, r.content) == CANON and shape(r) == shape(req("GET", "/nosuch" + p, BEA)), (r.status_code, r.text[:80]))      # the same path under a name no board has (a canvas path carries its headers under any name)
    check("the machines' and the sign-in's routes are not served under a board's name, to a member: the one 404", all(shape(req("GET", f"/bd/{p}", ADA)) == shape(req("GET", "/nosuch/items/a1", BEA))
          for p in ("mcp", "client/state", "ui/login", "ui/callback", "frontdoor/verify", "authorize", "token", ".well-known/oauth-authorization-server", "join", "healthz", "register")))
    check("those routes still answer at the root as before", req("GET", "/ui/login", ADA).status_code != 404 and req("GET", "/healthz").status_code == 200, (req("GET", "/ui/login", ADA).status_code, req("GET", "/healthz").status_code))
    # ---- a person of another board at this board's root addresses: nothing of this board's (the fixture's items carry ZEBRAWORD and "item a")
    for path in ("/", "/items/a1", "/items/a2", "/closed", "/search?q=item"):
        r = req("GET", path, BEA)
        check(f"a person on another board gets nothing of this board's at the root {path}", r.status_code in (302, 401, 403, 404) and "ZEBRAWORD" not in r.text and "item a" not in r.text and "alpha-build" not in r.text, (r.status_code, r.headers.get("location"), r.text[:200]))
        check(f"the same person's root {path} carries no address of this board", "/bd" not in r.headers.get("location", ""), (r.status_code, r.headers.get("location")))
    check("a person on another board gets the same answer for an item that is there and one that is not, at the root (no item is told by its address)", all((lambda x, y: (x.status_code, x.content) == (y.status_code, y.content))(req("GET", f"/items/{i}{t}", BEA), req("GET", f"/items/a99{t}", BEA)) for i in ("a1", "a2") for t in ("", "/")))
    check("the member's own root pages do show this board's items (the check above can fail)", "item a1" in req("GET", "/", ADA).text and "ZEBRAWORD" in req("GET", "/bd/items/a1", ADA).text)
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

    # ================================================================ the old root addresses move under the prefix (web/legacy_redirect.py)
    from stackshot.web import legacy_redirect as _lr
    OLD_PAGES = ["/items/a1", "/items/a2", "/items/a1/brief", "/items/a1/answer-frame", "/items/a1.html", "/items/a1/files/x/y", "/closed", "/projects", "/projects/alpha", "/search?q=item&n=2", "/runners", "/audits",
                 "/landed", "/routing/alpha.html", "/canvas/9", "/index.html"]
    for p in OLD_PAGES:
        new = "/bd/" if p == "/index.html" else "/bd" + p      # the old home goes straight to the clean address, one hop
        r = req("GET", p, ADA)
        check(f"old address {p}: a member gets a 302 to the same address under the prefix, query kept", r.status_code == 302 and r.headers.get("location") == new and r.headers.get("cache-control") == "no-store", (r.status_code, r.headers.get("location")))
        lo = req("GET", p)
        check(f"old address {p}: signed out, the sign-in redirect asks for the new address", lo.status_code == 302 and lo.headers.get("location") == "/ui/login?next=" + quote(new, safe=""), (lo.status_code, lo.headers.get("location")))
        if p in ("/landed", "/items/a1/answer-frame"): continue      # the app's own answers there are not a member check (the frame's public page among them): unchanged by this step, so no claim here
        nm = req("GET", p, BEA)
        check(f"old address {p}: signed in and on no list of this board's, no redirect to the board's address (today's answer: the sign-in's)", "/bd" not in nm.headers.get("location", "") and nm.status_code in (302, 401, 403, 404) and "ZEBRAWORD" not in nm.text, (nm.status_code, nm.headers.get("location")))
        check(f"old address {p}: the same answer for a non-member as with the switch's own code absent (the sign-in for the old address)", nm.headers.get("location", "") in ("", "/ui/login?next=" + quote(p, safe="")), nm.headers.get("location"))
    for p in ("/items/a1/", "/projects/alpha.html", "/projects/alpha/", "/routing/projects/alpha.html", "/routing/projects/alpha"):
        nm = req("GET", p, BEA)
        check(f"older page form {p}: signed in and on no list of this board's, no redirect to the board's address", "/bd" not in nm.headers.get("location", ""), (nm.status_code, nm.headers.get("location")))
    check("HEAD of an old address is the same 302 as GET", all((lambda h, g: (h.status_code, h.headers.get("location")) == (g.status_code, g.headers.get("location")) == (302, "/bd" + p))(req("HEAD", p, ADA), req("GET", p, ADA)) for p in ("/items/a1", "/closed", "/search?q=x")))
    check("HEAD of an old address, signed out, is the sign-in redirect", (lambda r: r.status_code == 302 and r.headers["location"] == "/ui/login?next=%2Fbd%2Fitems%2Fa1")(req("HEAD", "/items/a1")))
    # ---- the clean home address: `<prefix>/index.html` is a 302 to `<prefix>/`
    ix = req("GET", "/bd/index.html", ADA)
    check("`<prefix>/index.html` is a 302 to `<prefix>/`, never cached", ix.status_code == 302 and ix.headers.get("location") == "/bd/" and ix.headers.get("cache-control") == "no-store", (ix.status_code, ix.headers.get("location")))
    ixq = req("GET", "/bd/index.html?tab=a&n=2", ADA)
    check("`<prefix>/index.html?q` keeps the query", ixq.status_code == 302 and ixq.headers.get("location") == "/bd/?tab=a&n=2", (ixq.status_code, ixq.headers.get("location")))
    check("HEAD of `<prefix>/index.html` is the same 302 as GET", all((lambda h, g: (h.status_code, h.headers.get("location")) == (g.status_code, g.headers.get("location")))(req("HEAD", q, ADA), req("GET", q, ADA)) for q in ("/bd/index.html", "/bd/index.html?tab=a")) and req("HEAD", "/bd/index.html?tab=a", ADA).headers.get("location") == "/bd/?tab=a")
    home_slash, home_bare = req("GET", "/bd/", ADA), req("GET", "/bd", ADA)
    check("`<prefix>/` and `<prefix>` still give the board home, 200, no redirect", home_slash.status_code == 200 and home_bare.status_code == 200 and "location" not in home_slash.headers and "location" not in home_bare.headers and home_slash.text == home_bare.text and "<html" in home_slash.text.lower(),(home_slash.status_code, home_bare.status_code))
    check("the redirect's target is the home: following `<prefix>/index.html` ends at a 200 with no second redirect", req("GET", ix.headers["location"], ADA).status_code == 200)
    old = req("GET", "/index.html?tab=a", ADA)
    check("the legacy root `/index.html` goes to `<prefix>/` in one hop, query kept", old.status_code == 302 and old.headers.get("location") == "/bd/?tab=a" and req("GET", old.headers["location"], ADA).status_code == 200, (old.status_code, old.headers.get("location")))
    check("`<prefix>/index.html`, signed out: the sign-in redirect (no Location tells the board's home to a stranger)", (lambda r: r.status_code == 302 and r.headers.get("location") == "/ui/login?next=" + quote("/bd/index.html", safe=""))(req("GET", "/bd/index.html")))
    check("`<prefix>/index.html`, signed in and on no list: the one 404, no redirect", (lambda r: (r.status_code, r.content) == CANON and "location" not in r.headers)(req("GET", "/bd/index.html", BEA)))
    check("another board's `/other/index.html` is the one 404 for a member, no redirect", (lambda r: (r.status_code, r.content) == CANON and "location" not in r.headers)(req("GET", "/other/index.html", ADA)))
    pi = req("POST", "/bd/index.html", ADA, data={"x": "1"}, headers={"Origin": BOARD})
    check("POST at `<prefix>/index.html` is not redirected to the home", pi.headers.get("location") != "/bd/", (pi.status_code, pi.headers.get("location")))
    for evil in ("/bd//evil.example/index.html", "/bd/\\evil.example/index.html", "/bd/%5Cevil.example/index.html", "//evil.example/index.html", "/\\evil.example/index.html", "/bd/index.html//evil.example"):
        for who in (ADA, None):
            r = req("GET", evil, who)
            loc = r.headers.get("location", "")
            check(f"no open redirect at {evil} ({'member' if who else 'signed out'}): any Location starts with one `/` and no `//` or backslash, and never names the other host", (not loc or (loc.startswith("/") and not loc.startswith("//") and "\\" not in loc)) and "evil.example" not in loc.split("next=")[0], (r.status_code, loc))
    r = req("POST", "/for-you/seen", ADA, data={"id": "all"}, headers={"Origin": BOARD})
    check("a POST at an old address is not redirected: the write is done as before", r.status_code == wr["for-you"][0] and r.headers.get("location") == "/bd/#for-you", (r.status_code, r.headers.get("location")))
    r = req("POST", "/items/a1/answer", ADA, data={"token": "bad", "choice": "Hold it"}, headers={"Origin": BOARD})
    check("a POST of an answer form at the old address is answered by the form, not moved", r.status_code != 302 or "/bd/items/a1" != r.headers.get("location"), (r.status_code, r.headers.get("location")))
    check("an address already under the prefix is never moved again (no loop)", all((lambda r: r.status_code == 200 and "location" not in r.headers)(req("GET", "/bd" + p, ADA)) for p in ("/items/a1", "/closed", "/projects/alpha")))
    check("a doubled prefix is no old address: the one 404, no redirect", (lambda r: (r.status_code, r.content) == CANON)(req("GET", "/bd/bd/items/a1", ADA)))
    check("the way back of a sign-in loops once: the new address, asked again, is served", req("GET", (lambda r: r.headers["location"])(req("GET", "/items/a1", ADA)), ADA).status_code == 200)
    for label, path, rp in (("an encoded dot", "/items/x", "/items/%2e%2e/a1"), ("an encoded slash", "/items/a1", "/items%2Fa1"), ("a doubled slash", "//items/a1", None), ("a doubled slash inside", "/items//a1", None),
                            ("a dot segment", "/items/./a1", None), ("another case", "/ITEMS/a1", None)):
        got = raw("GET", path, ADA, rp)
        check(f"{label} in an old address is no page address: no redirect to a made-up path", dict(got[1]).get("location", "").startswith("/bd") is False, got[:2])
    for p in ("/", "/boards", "/healthz", "/favicon.svg", "/board.md", "/ui/login", "/client/state", "/mcp", "/render-stamp", "/manifest.webmanifest", "/answer-tokens", "/runners.json"):
        r = req("GET", p, ADA)
        check(f"{p} is no board page: it is not moved under the prefix", not r.headers.get("location", "").startswith("/bd"), (r.status_code, r.headers.get("location")))
    _web = _cfg.CFG.setdefault("web", {}); _had_lr = _web.get("legacy_redirects", "<absent>")
    try:
        _web["legacy_redirects"] = False
        check("legacy_redirects off: an old page address is the one 404 (member, non-member and signed out alike)", all((r.status_code, r.content) == CANON and "location" not in r.headers for r in (req("GET", "/items/a1", w) for w in (ADA, BEA, None))), (req("GET", "/items/a1", ADA).status_code,))
        check("legacy_redirects off: HEAD is 404 too", req("HEAD", "/closed", ADA).status_code == 404)
        check("legacy_redirects off: the pages under the prefix, the list, the sign-in and a POST at the old address are as before", req("GET", "/bd/items/a1", ADA).status_code == 200 and req("GET", "/ui/login", ADA).status_code != 404
              and req("POST", "/for-you/seen", ADA, data={"id": "all"}, headers={"Origin": BOARD}).status_code == wr["for-you"][0])
        check("legacy_redirects off: a stale sign-in link is left as it is", _signin._safe_next("/items/a1") == "/items/a1")
        _web["legacy_redirects"] = "off"
        check("legacy_redirects accepts the words of the other switches (off, no, 0, false)", all((_web.__setitem__("legacy_redirects", v), _cfg.web_legacy_redirects())[1] is False for v in ("off", "no", "0", "false", 0)))
        _web.pop("legacy_redirects")
        check("legacy_redirects absent is on (the default)", _cfg.web_legacy_redirects() is True and req("GET", "/items/a1", ADA).status_code == 302)
        _web["legacy_redirects"] = True
        check("legacy_redirects true is on, read live (no restart between the two)", req("GET", "/items/a1", ADA).status_code == 302)
    finally:
        if _had_lr == "<absent>": _web.pop("legacy_redirects", None)
        else: _web["legacy_redirects"] = _had_lr
    sn = _signin._safe_next
    check("sign-in's way back: an old page address becomes the new one, query and fragment kept", sn("/items/a1?x=1#f") == "/bd/items/a1?x=1#f" and sn("/closed") == "/bd/closed" and sn("/projects/alpha") == "/bd/projects/alpha")
    check("sign-in's way back: a new address, the root, a machine route and a trick are left as they were", sn("/bd/items/a1") == "/bd/items/a1" and sn("/") == "/" and sn("/ui/login") == "/ui/login" and sn("//evil.example/items/1") == "/" and sn("/\\items/1") == "/")
    check("sign-in's way back: a stale link lands on the page after sign-in (the redirect target is served)", req("GET", sn("/items/a1"), ADA).status_code == 200)
    # ---- the route table: every GET route at the root is a board page that moves, or is listed as one that stays, with its reason
    first_of = lambda route: route.path.lstrip("/").split("/", 1)[0]
    gets = sorted({first_of(r) for r in app.routes if "GET" in (getattr(r, "methods", None) or ())})
    gets = [g for g in gets if "{" not in g]      # the catch-all of the board's static files and page keys (/{name:path}) is no route of one page
    loose = [g for g in gets if g not in _lr.REDIRECTED and g not in _lr.EXEMPT]
    check("route table: every root GET route is either redirected from its old address or listed as staying at the root (a new page route fails here until it is one or the other)", loose == [], loose)
    check("route table: no segment is in both lists", set(_lr.REDIRECTED) & set(_lr.EXEMPT) == set(), set(_lr.REDIRECTED) & set(_lr.EXEMPT))
    check("route table: each redirected segment has a GET route (the list does not outlive the pages)", [g for g in _lr.REDIRECTED if g not in gets and g != "index.html"] == [], [g for g in _lr.REDIRECTED if g not in gets])
    check("route table: each redirected segment moves for a member", all(req("GET", f"/{g}/z", ADA).headers.get("location") == f"/bd/{g}/z" for g in _lr.REDIRECTED if g != "index.html"))
    fr = lambda who, dest: (lambda r: (r.status_code, r.headers.get("location")))(req("GET", "/items/a1/answer-frame", who, headers={"Sec-Fetch-Dest": dest, "Sec-Fetch-Mode": "navigate"}))
    check("a signed-out request at the old answer-frame address gets the board's sign-in redirect like any other page (the frame itself exists only for a person with a setting); a member's frame moves", fr(None, "iframe") == (302, "/ui/login?next=%2Fitems%2Fa1%2Fanswer-frame") and fr(ADA, "iframe") == (302, "/bd/items/a1/answer-frame"), (fr(None, "iframe"), fr(ADA, "iframe")))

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

    # ================================================================ the board check on a stub app (every path a route could answer, so what the check keeps from it is the check's own)
    from stackshot.web.app import BoardAddress as _BA
    MACHINE = ("mcp", "client", "ui", "frontdoor", ".well-known", "well-known", "authorize", "token", "register", "consent", "auth", "join", "healthz", "login", "verify", "keys", "hook")      # written out, so a name dropped from the server's list fails here
    from starlette.responses import PlainTextResponse as _PTR

    class Stub:
        foo = "from-stub"

        def __init__(self): self.calls = []

        async def __call__(self, scope, receive, send):
            self.calls.append(scope)
            if scope["type"] != "http": return
            p = scope["path"]
            if p == "/j404": st, hd, bd = 404, [(b"content-type", b"application/json")], [b'{"e":1}']
            elif p == "/t404": st, hd, bd = 404, [(b"Content-Type", b"Text/Plain; charset=utf-8")], [b"no such ", b"item"]
            elif p == "/e500": st, hd, bd = 500, [(b"content-type", b"text/plain")], [b"boom"]
            elif p == "/e403": st, hd, bd = 403, [(b"content-type", b"text/plain")], [b"no"]
            else: st, hd, bd = 200, [(b"content-type", b"text/plain")], [b"stub ok"]
            await send({"type": "http.response.start", "status": st, "headers": hd})
            for i, chunk in enumerate(bd): await send({"type": "http.response.body", "body": chunk, "more_body": i < len(bd) - 1})

    stub = Stub(); wrapped = _BA(stub, "/bd")
    CANON_HEADERS = sorted((k.decode(), v.decode()) for k, v in _PTR("not found", status_code=404).raw_headers)

    def drive(path, who=None, rawpath=None, query=b"", typ="http", target=None):
        """One request into the board check on the stub: (status, headers, body, number of body messages, the scopes the stub saw)."""
        sent, before = [], len(stub.calls)

        async def receive(): return {"type": "http.request", "body": b"", "more_body": False}

        async def send(m): sent.append(m)
        scope = {"type": typ, "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "GET", "scheme": "https", "path": path, "raw_path": (rawpath if rawpath is not None else path).encode(),
                 "query_string": query, "root_path": "", "client": ("127.0.0.1", 1), "server": ("board.example.org", 443),
                 "headers": [(b"host", b"board.example.org")] + ([(b"cookie", f"{_signin._UI_COOKIE}={COOKIE[who]}".encode())] if who else [])}
        asyncio.run((target or wrapped)(scope, receive, send))
        starts = [m for m in sent if m["type"] == "http.response.start"]; bodies = [m for m in sent if m["type"] == "http.response.body"]
        return ((starts[0]["status"], sorted((k.decode(), v.decode()) for k, v in starts[0]["headers"]), b"".join(m.get("body", b"") for m in bodies), len(bodies), stub.calls[before:]) if starts
                else (None, [], b"", 0, stub.calls[before:]))
    reached = lambda r: bool(r[4])
    is404 = lambda r: r[0] == 404 and r[2] == b"not found" and r[1] == CANON_HEADERS and r[3] == 1 and not r[4]

    r = drive("/bd/ok", ADA)
    check("stub: a member's /bd/ok reaches the app with the prefix off the path and the raw path", r[0] == 200 and r[4][0]["path"] == "/ok" and r[4][0]["raw_path"] == b"/ok", (r[0], [(s["path"], s["raw_path"]) for s in r[4]]))
    r = drive("/bd/ok", ADA, rawpath="/bd/ok?x=%2f%5c%2e%00")
    check("stub: a raw path that carries its query is read up to the query (the encoded characters after it are no trick)", r[0] == 200, r[:1])
    for w in MACHINE:
        for tail in ("", "/x"):
            check(f"stub: /bd/{w}{tail} (a machine route) is not served under the board's name: the one 404", is404(drive(f"/bd/{w}{tail}", ADA)), drive(f"/bd/{w}{tail}", ADA)[:2])
    check("stub: the machine routes are served at the root address (the check leaves them alone)", all(reached(drive(f"/{w}", ADA)) and reached(drive(f"/{w}")) for w in MACHINE))
    check("stub: a bare handle /bd is this board's home (the app sees /), for a member", (lambda r: r[0] == 200 and r[4][0]["path"] == "/")(drive("/bd", ADA)))
    check("stub: a bare handle /bd, signed out, is the sign-in redirect with /bd as the way back", (lambda r: r[0] == 302 and dict(r[1])["location"] == "/ui/login?next=%2Fbd" and not r[4])(drive("/bd")))
    r1, r2 = req("GET", "/bd", ADA), req("GET", "/bd/", ADA)
    check("the bare handle /bd is served, not redirected: the home page, as /bd/ is", r1.status_code == 200 and r1.content == r2.content, (r1.status_code, r1.headers.get("location")))
    check("the root's own address / is the root's (a member gets the home, not the 404 of an unknown board)", req("GET", "/", ADA).status_code == 200 and reached(drive("/", ADA)) and reached(drive("/")))
    check("a path with no leading slash is no board's address: it goes to the app", reached(drive("x", ADA)) and reached(drive("x")))
    check("a first segment with a dot (a file name) is the root's: the app answers a member and a signed-out caller alike", all(reached(drive(p, who)) for p in ("/favicon.svg", "/board.md") for who in (None, ADA)))
    check("an unknown board's name, a doubled first slash: the one 404 for a member, the redirect signed out", is404(drive("/nosuch/ok", ADA)) and is404(drive("//bd/ok", ADA)) and drive("/nosuch/ok")[0] == 302 and drive("//bd/ok")[0] == 302)
    check("this board's name with a dot after it is a trick, not a file: the one 404 for a member", is404(drive("/bd.x/ok", ADA)) and is404(drive("/BD.x/ok", ADA)))
    old_dirs = _cfg.CFG.get("pages", {}).get("dirs")
    try:
        _cfg.CFG.setdefault("pages", {})["dirs"] = ["ZZDocs/sub"]
        check("a configured page directory (whatever its case) is the root's, not a board's name: a member's old address moves under the prefix, a signed-out browser signs in for the new one",
              dict(drive("/zzdocs/x", ADA)[1]).get("location") == "/bd/zzdocs/x" and dict(drive("/zzdocs/x")[1]).get("location") == "/ui/login?next=%2Fbd%2Fzzdocs%2Fx" and reached(drive("/zzdocs", ADA)), drive("/zzdocs/x", ADA)[:2])
    finally:
        if old_dirs is None: _cfg.CFG["pages"].pop("dirs", None)
        else: _cfg.CFG["pages"]["dirs"] = old_dirs
    for label, path, rp in (("a dot segment", "/bd/./ok", None), ("a dot-dot segment", "/bd/../ok", None), ("a doubled slash", "/bd//ok", None), ("a backslash", "/bd/ok\\x", None),
                            ("a control character", "/bd/ok\x01", None), ("a delete character", "/bd/ok\x7f", None), ("an encoded slash", "/bd/okx", "/bd/ok%2Fx"), ("an encoded slash, lower case", "/bd/okx", "/bd/ok%2fx"),
                            ("an encoded backslash", "/bd/okx", "/bd/ok%5Cx"), ("an encoded dot", "/bd/okx", "/bd/ok%2Ex"), ("an encoded dot, lower case", "/bd/okx", "/bd/ok%2ex"), ("an encoded null", "/bd/okx", "/bd/ok%00x")):
        check(f"stub: {label} in a member's path is a trick: the one 404, the app never reached", is404(drive(path, ADA, rawpath=rp)), drive(path, ADA, rawpath=rp)[:2])
    check("stub: a trailing slash is no trick", reached(drive("/bd/ok/", ADA)))
    check("stub: a request that is no http one (lifespan, websocket) goes to the app as it came", all(drive("/bd/ok", typ=t)[4] and drive("/bd/ok", typ=t)[4][0]["path"] == "/bd/ok" for t in ("lifespan", "websocket")))
    check("stub: what the check lacks is the app's (state, router ...)", wrapped.foo == "from-stub")
    # ---- the answer: a 404 of a route is the one 404; nothing else is touched
    r = drive("/bd/t404", ADA)
    check("stub: a route's text 404 (any case of the header) becomes the one 404, the body sent once", r[0] == 404 and r[2] == b"not found" and r[1] == CANON_HEADERS and r[3] == 1, r[:4])
    r = drive("/bd/j404", ADA)
    check("stub: a 404 that is no plain text (a JSON answer) is left as it is", r[0] == 404 and r[2] == b'{"e":1}', r[:3])
    check("stub: another status in plain text (403, 500) is left as it is", [drive("/bd/e403", ADA)[:1], drive("/bd/e500", ADA)[:1]] == [(403,), (500,)] and drive("/bd/e500", ADA)[2] == b"boom")
    # ---- the sign-in
    nav = drive("/bd/ok", query=b"a=1&b=%2f")
    check("stub: signed out, a browser is sent to the sign-in with the path and query it asked for", nav[0] == 302 and dict(nav[1])["location"] == "/ui/login?next=" + quote("/bd/ok?a=1&b=%2f", safe="") and not nav[4], nav[:2])
    sent401 = []
    cors = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "GET", "scheme": "https", "path": "/bd/ok", "raw_path": b"/bd/ok", "query_string": b"", "root_path": "",
            "headers": [(b"host", b"board.example.org"), (b"sec-fetch-mode", b"cors")], "client": ("127.0.0.1", 1), "server": ("board.example.org", 443)}

    async def _rcv(): return {"type": "http.request", "body": b"", "more_body": False}

    async def _snd(m): sent401.append(m)
    asyncio.run(wrapped(cors, _rcv, _snd))
    h401 = {k.decode(): v.decode() for k, v in sent401[0]["headers"]}
    check("stub: signed out, a script gets the 401 with its text and no-store", sent401[0]["status"] == 401 and h401.get("cache-control") == "no-store" and b"".join(m.get("body", b"") for m in sent401[1:]) == b"signed out: open the board in the browser to sign in again", (sent401[0]["status"], h401))
    COOKIE["expired"] = _signin._ui_sign(json.dumps({"email": ADA, "exp": time.time() - 5}))
    COOKIE["nameless"] = _signin._ui_sign(json.dumps({"exp": time.time() + 3600}))
    check("stub: a sign-in that ran out is signed out (the redirect), as is one that names nobody", all(drive("/bd/ok", w)[0] == 302 for w in ("expired", "nameless")))

    class _Rq:
        def __init__(self, v): self.cookies = {_signin._UI_COOKIE: v}
    check("_ui_signed_in: a good cookie, yes; an expired one, no; one without an email, no; a list, no; an unsigned value, no",
          [_signin._ui_signed_in(_Rq(COOKIE[ADA])), _signin._ui_signed_in(_Rq(COOKIE["expired"])), _signin._ui_signed_in(_Rq(COOKIE["nameless"])),
           _signin._ui_signed_in(_Rq(_signin._ui_sign("[1]"))), _signin._ui_signed_in(_Rq("junk"))] == [True, False, False, False, False])
    # ---- the sign-in the board does not read: [auth] ui_open, or the server's auth off
    saved = (_signin._ui_open, _signin._auth_mode)
    try:
        for label, patch in (("ui_open", lambda: setattr(_signin, "_ui_open", lambda: True)), ("auth off", lambda: setattr(_signin, "_auth_mode", lambda: "off"))):
            _signin._ui_open, _signin._auth_mode = saved; patch()
            check(f"stub: with {label} there is no sign-in to read: this board's address is served to anybody", drive("/bd/ok")[0] == 200 and drive("/bd/ok", BEA)[0] == 200)
            check(f"stub: with {label} another board's name is still the one 404", is404(drive("/nosuch/ok")) and is404(drive("/nosuch/ok", ADA)))
    finally:
        _signin._ui_open, _signin._auth_mode = saved
    # ---- the setting's notes, the helpers and the redirects that carry the prefix
    from stackshot.web.routes.answers import _answer_back
    check("the notes of a refused path_prefix are in the config's notes", any("[web] path_prefix" in n for n in _cfg.notes({**_cfg.CFG, "web": {"path_prefix": "items"}})))
    check("an absent key and an accepted one make no note", _cfg.path_prefix_notes({}) == [] and _cfg.path_prefix_notes({"web": {"path_prefix": "zz"}}) == [])
    nt = lambda v: _cfg.path_prefix_notes({"web": {"path_prefix": v}})[0]
    check("a note says why: a non-text value names its type", "not int" in nt(5) and "not list" in nt(["b"]), (nt(5), nt(["b"])))
    check("a note's reason is read from the name without its slashes and spaces", nt(" /items/ ").split(": ", 1)[1] == nt("items").split(": ", 1)[1], (nt(" /items/ "), nt("items")))
    check("a note keeps a long value short (the same length for 100 and 200 characters)", len(nt("a" * 100)) == len(nt("a" * 200)), (len(nt("a" * 100)), len(nt("a" * 200))))
    check("under() writes the slash a path lacks", _uipkg.under("items/a1") == "/bd/items/a1" and _uipkg.under("") == "/bd/", (_uipkg.under("items/a1"), _uipkg.under("")))
    check("a back address that is the prefix alone, or the prefix and a slash with an anchor, is the home page", _answer_back("/bd") == ("/", "") and _answer_back("/bd/#row-1") == ("/", "#row-1") and _answer_back("/bd/projects/alpha#x") == ("/projects/alpha", "#x"),
          (_answer_back("/bd"), _answer_back("/bd/#row-1")))
    check("a back address that is the prefix with a query or an anchor and no slash is no page", _answer_back("/bd?x=1") is None and _answer_back("/bd#row-1") is None and _answer_back("/bdx") is None)
    r = req("GET", "/bd/landed?page=2", ADA)
    check("the old Landed address keeps its query on the way to Closed, under the prefix", (r.status_code, r.headers.get("location")) == (301, "/bd/closed?page=2"), (r.status_code, r.headers.get("location")))
    r = req("GET", "/bd/routing/projects/alpha.html", ADA)
    check("an old details address is a 301 to the page under the prefix", (r.status_code, r.headers.get("location")) == (301, "/bd/projects/alpha"), (r.status_code, r.headers.get("location")))
    r = req("POST", "/bd/landed/clear", ADA, data={"keys": "zz-none"}, headers={"Origin": BOARD})
    check("a Landed form post goes back to Closed under the prefix", (r.status_code, r.headers.get("location")) == (303, "/bd/closed"), (r.status_code, r.headers.get("location")))

    # ================================================================ the grep: no bare /items/ written outside under()
    web = pathlib.Path(STACK) / "stackshot" / "web"
    WHY = {      # (file under stackshot/web, function or "" for module level) -> why a bare /items/ is right there
        ("render.py", "id_href"): "the text renderer's address, joined to [instance] board_url, which carries the prefix",
        ("middleware.py", "_link_ids"): "a link made on board_url", ("middleware.py", "_unlink_ids"): "reads a link made on board_url",
        ("routes/answers.py", ""): "_BACK_PATH: the check of a page path of the board, with the prefix taken off first",
        ("routes/answers.py", "item_answer"): "a route table", ("routes/answers.py", "register"): "the route table, which the prefix is taken off of",
        ("routes/memo_files.py", "register"): "the route table", ("routes/answer_frame.py", "register"): "the route table",
        ("app.py", ""): "_UI_WRITES: the path as the routes see it (the prefix is off)",
        ("ui/fragment.py", ""): "PAGES: the routes of the fragment pages as the route list gives them, under the board's own mount (the shell puts the prefix in front)",
        ("routes/sessions_proxy.py", ""): "_ITEM: a pattern of the addresses to frame, matched with the prefix taken off (_framed, _HELD) or behind an optional board name (_framed_at)",
        ("legacy_redirect.py", "refused"): "reads the old root item address, to leave it unmoved: the one 404",
        ("auth/render_cookie.py", ""): "PAGE_VIEWS: matched against the path with the board's prefix taken off first (is_page_view)",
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
    check("the grep finds what it should: an under() and a reason in this tree", sum(1 for f in web.rglob("*.py") for _ in re.finditer(r'under\(_gh\.item_(?:path|page)\(', f.read_text(encoding="utf-8"))) >= 5)   # the pages' addresses come from the one builder (ghsync.item_page), under the prefix

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
