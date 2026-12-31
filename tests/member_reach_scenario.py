"""Scenario: what a member who is no admin of the instance reaches (web/member_reach.py) is a closed list, and their message reaches no session. Made-up data, a temp folder, no live store, no network.

  * every tool, every HTTP route, every write and every read of /client/{what} the server has is either listed as open to such a member or closed to them; a new one is refused until it is listed;
  * a tool or route not listed is refused for the member, with one log line, and answered for the admin;
  * the member's `message` is refused whatever it is addressed to;
  * a member's machine token is held on a custom route as their sign-in is, and its refusals there leave one log line each;
  * an agent's name is plain text on the member's pages.

    tests/run-suite member_reach        -> exit 0 / 1"""
import asyncio, contextlib, hashlib, io, json, logging, os, pathlib, re, sys

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _env
from _import_graph import compared, parse
sys.path.insert(0, STACK)
tmp = _scratch.mkdtemp(prefix="member-reach-"); T = pathlib.Path(tmp)
toml = _instance.set_person(_instance.base_toml(), "Alder")
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "UTC")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml += '\n[[members]]\nname = "Birch"\nemails = ["birch@example.org"]\n'
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n", encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state/anchor-hub", "brain/projects", "secrets", "touch"): (T / d).mkdir(parents=True)
(T / "store/projects.json").write_text('{"pages": {}}'); (T / "store/next-id").write_text("10"); (T / "store/anchors.json").write_text("{}")
logging.disable(logging.WARNING)
fails, ran = [], []


def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""), flush=True)


from stackshot.core import members as _members
from stackshot.web import app_root_session as _app_root, board_home as _board_home, server, member_reach as _reach, sala_owner as _sala
from stackshot.web.auth import admin as _admin, oauth as _oauth, signin as _signin
from stackshot.web.routes import client_api as _client
from stackshot.web.ui import render_lookup as _lookup
from stackshot.service import caller_pass as _caller_pass, client_reads as _client_reads, member_scope as _scope, outside_reads as _outside

emails = {p.name: sorted(p.emails)[0] for p in _members.members()}
ADMIN, MEMBER = emails["Alder"], emails["Birch"]
check("the fixture: the first member runs the instance and the second is held", not _scope.restricted(ADMIN) and _scope.restricted(MEMBER), (ADMIN, MEMBER))

# ---------------------------------------------------------------- the lists cover what the server has
mcp = server.mcp
tools = {t.name for t in asyncio.run(mcp.list_tools())}
check("every tool is listed in member_reach.TOOLS, or closed to members here", not tools - _reach.TOOLS - {"sessions"}, sorted(tools - _reach.TOOLS))
check("member_reach.TOOLS names no tool the server lacks", not _reach.TOOLS - tools - {"start", "invite", "sessions", "slack_post"}, sorted(_reach.TOOLS - tools))
paths = {r.path for r in mcp._additional_http_routes}
# routes closed to such a member on purpose. /client/vm-github-tokens: the GitHub App is the instance's, not one board's, so a token that names such a member is refused even when [vm_github] token_machines names it
CLOSED_ROUTES = {"/audit/now", "/client/vm-github-tokens", "/client/vm-release-autonomy", "/client/jobs", "/client/job-result", "/client/release-state", "/client/vm-release-state", "/client/review-verdict", "/client/review-verdicts"}
check("every HTTP route is listed in member_reach.ROUTES", not paths - _reach.ROUTES - CLOSED_ROUTES, " ".join(sorted(paths - _reach.ROUTES - CLOSED_ROUTES)))
writes = {n for n, v in _client._VERBS.items() if not v.fleet_wide}
CLOSED_WRITES = {"handover", "repoint"}      # both put something before a session
check("every write of /client/{what} is fleet-wide, listed in member_reach.CLIENT_WRITES, or closed here", not writes - _reach.CLIENT_WRITES - CLOSED_WRITES, sorted(writes - _reach.CLIENT_WRITES))
reads = set()      # a read is answered by a branch of the route's dispatcher, or else by the function it hands every other name to
for path, fn in (("stackshot/web/routes/client_api.py", _client._client_api_read), ("stackshot/service/client_reads.py", _client_reads._client_get)):
    reads |= compared(next(n for n in parse(path).body if getattr(n, "name", "") == fn.__name__), "what")
CLOSED_READS = set()      # reads closed to such a member on purpose
check("the reads of /client/{what} were found in the dispatcher", len(reads) > 15, sorted(reads))
check("every read of /client/{what} is listed in member_reach.CLIENT_READS, or closed here", not reads - _reach.CLIENT_READS - CLOSED_READS - set(_outside.READS), sorted(reads - _reach.CLIENT_READS))

# ---------------------------------------------------------------- what is not listed is refused
from starlette.responses import PlainTextResponse


@mcp.custom_route("/zz-new-page", methods=["GET"])
async def zz_new_page(request):
    return PlainTextResponse("reached")


mcp._additional_http_routes.insert(0, mcp._additional_http_routes.pop())      # ahead of the board's catch-all page route


@mcp.tool
def zz_new_tool() -> str:
    """A tool nobody listed."""
    return "reached"


signed = [""]
_signin._ui_email = lambda request: signed[0]
from starlette.testclient import TestClient
with TestClient(mcp.http_app()) as web:
    for who, want in ((MEMBER, 403), (ADMIN, 200)):
        signed[0] = who
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            got = web.get("/zz-new-page")
        check(f"a route not listed: {who} gets {want}", got.status_code == want, (got.status_code, got.text))
        check(f"a route not listed: {who}: one log line for a refusal, none otherwise", err.getvalue().count("member refused: GET /zz-new-page") == (want == 403), err.getvalue())
    err = io.StringIO()
    signed[0] = MEMBER
    with contextlib.redirect_stderr(err):
        got = web.post("/audit/now")
    check("member: the audit cannot be started by hand", got.status_code == 403 and "member refused: POST /audit/now" in err.getvalue(), (got.status_code, err.getvalue()))
    signed[0] = ""

# ---------------------------------------------------------------- a client write that puts something before a session
TOKEN = "fixture-" + "t" * 40
(T / "secrets/clients.json").write_text(json.dumps({"birchbox": {"member": "Birch", "sha256": hashlib.sha256(TOKEN.encode()).hexdigest()}}))
with TestClient(mcp.http_app()) as web:
    for method, path, line in (("GET", "/zz-new-page", "GET /zz-new-page"), ("POST", "/audit/now", "POST /audit/now"), ("POST", "/client/for-you/seen", "POST /client/for-you/seen")):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            got = web.request(method, path, headers={"Authorization": "Bearer " + TOKEN}, json={"id": "all", "sender": "Birch"} if method == "POST" else None)
        check(f"member's token: {line} is refused, with one log line", got.status_code == 403 and err.getvalue().count("member refused:") == 1 and line in err.getvalue(), (got.status_code, got.text, err.getvalue()))
for verb in ("handover", "repoint"):
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        status, out = _client._client_post("birchbox", verb, {"to": "some-pane", "text": "a1", "sender": "Birch"})
    check(f"member's machine: {verb} is refused, with one log line", status == 403 and err.getvalue().count("member refused:") == 1, (status, out, err.getvalue()))

err = io.StringIO()
with contextlib.redirect_stderr(err):
    status, out = _client._client_post("birchbox", "message", {"to": "some-pane", "text": "the fixture build is green", "sender": "Birch"})
check("member's machine: message is refused, with one log line", status == 400 and "reaches no session" in out["error"] and err.getvalue().count("member refused:") == 1, (status, out, err.getvalue()))

# a member's key pass on a verb no pass opens, and the sala app's cookie on a route not listed: each refusal leaves its line
real = _caller_pass.pass_machine, _caller_pass.held, _sala.enabled, _sala.verify


async def _says_member(_cookie):
    return _sala.Verdict("ok", MEMBER)


_caller_pass.pass_machine = lambda auth: "pass:fixture" if auth == "Bearer fixture-pass" else ""
_caller_pass.held = lambda machine: machine == "pass:fixture"
_sala.enabled, _sala.verify = lambda *a: True, _says_member
assert "poll" not in _client._PASS_VERBS
with TestClient(mcp.http_app()) as web:
    for method, path, headers, line in (("POST", "/client/poll", {"Authorization": "Bearer fixture-pass"}, "post /client/'poll'"),
                                        ("GET", "/zz-new-page", {"Cookie": f"{_sala.COOKIE}=fixture"}, "GET /zz-new-page")):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            got = web.request(method, path, headers=headers)
        check(f"member: {method} {path} by key pass or app cookie is refused, with one log line", got.status_code == 403 and err.getvalue().count("member refused:") == 1 and line in err.getvalue(), (got.status_code, got.text, err.getvalue()))
    for path, line in (("/client/search?q=x", "GET /client/{what}"), ("/client/items/1/files/1/a", "GET /client/items/{key}/files/{id}/{name}")):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            got = web.get(path, headers={"Authorization": "Bearer fixture-pass"})
        check(f"member: GET {path} by key pass is refused, with one log line", got.status_code == 401 and err.getvalue().count("member refused:") == 1 and line in err.getvalue(), (got.status_code, got.text, err.getvalue()))
_caller_pass.pass_machine, _caller_pass.held, _sala.enabled, _sala.verify = real

caller = [""]
_oauth._who = lambda: caller[0]


def call(who, name, /, **args):
    caller[0] = who
    try:
        return True, asyncio.run(mcp.call_tool(name, args)).content[0].text
    except Exception as e:      # noqa: BLE001  (the refusal is what is checked)
        return False, str(e)
    finally:
        caller[0] = ""


ok, text = call(MEMBER, "zz_new_tool")
check("a tool not listed is refused for the member", not ok and "not open to a member" in text, text)
ok, text = call(ADMIN, "zz_new_tool")
check("a tool not listed answers the admin", ok and text == "reached", text)

# ---------------------------------------------------------------- a member's message
NO_MESSAGE = "a member's message reaches no session"
for to in ("some-pane", "projects/alpha", "cse_" + "0a" * 12, "00000000-0000-4000-8000-000000000001", ""):
    ok, text = call(MEMBER, "message", to=to, text="the fixture build is green", sender="Birch")
    check(f"member: a message to {to[:16]!r} is refused", not ok and NO_MESSAGE in text and "board item" in text, text)
ok, text = call(MEMBER, "message", to="some-pane", text="x", sender="Birch", reply_to="m1")
check("member: a reply is refused", not ok and NO_MESSAGE in text, text)
ok, text = call(ADMIN, "message", to="some-pane", text="the fixture build is green", sender="builder")
check("admin: a message is not refused as a member's", NO_MESSAGE not in text, text)

# ---------------------------------------------------------------- names are plain text for the member


real_pane_href = _lookup.LookupMixin._pane_href
_lookup.LookupMixin._pane_href = lambda self, name: "/s/somewhere"
_Page = _lookup.LookupMixin
real_viewer = _lookup._board_home.viewer
for viewer, want in (("Birch", ""), ("Alder", "/s/somewhere"), ("", "")):
    _lookup._board_home.viewer = lambda v=viewer: v
    check(f"a page for {viewer or 'no one'!r} links a session: {bool(want)}", _Page().sess_href("some-pane") == want, _Page().sess_href("some-pane"))
# a reader no viewer names: the admin keeps the links, a member gets none
_lookup._board_home.viewer = lambda: ""
with _board_home.use_links_open(True):
    check("a draw opened for the instance's admin links a session with no viewer", _Page().sess_href("some-pane") == "/s/somewhere", _Page().sess_href("some-pane"))
    check("…and is kept apart from the page every member shares", _board_home._board_home_slot("en", "") is not _board_home._BOARD_HOME)
_lookup.LookupMixin._pane_href = real_pane_href
_lookup._board_home.viewer = real_viewer
from starlette.requests import Request

from stackshot.web import app as _app


def _asked_by(email, method="GET"):
    signed[0] = email
    try:
        return _app._links_for(Request({"type": "http", "method": method, "path": "/", "headers": [], "query_string": b""}))
    finally:
        signed[0] = ""


check("the admin's write keeps the links though a write has no viewer", _asked_by(ADMIN, "POST"))
check("a member's request opens none, on a read or a write", not _asked_by(MEMBER) and not _asked_by(MEMBER, "POST") and not _asked_by(""))

# the search by the sala app's cookie, which makes no session: its reader alone says whether names are links
drawn = []
from stackshot.web.routes import search_json as _search_route

real = _app_root.owner_of, _signin._ui_open, _search_route._own, _search_route._members.listed
_signin._ui_open = lambda: False
signin_back = _env.sign_in("google")
_search_route._own = lambda q, limit, viewer="": drawn.append(_board_home.links_open()) or {"total": 0, "results": [], "building": False}
_search_route._members.listed = lambda who: True
for who, want in ((ADMIN, True), (MEMBER, False)):
    async def _owner(_request, v=who):
        return v
    _app_root.owner_of = _owner
    drawn.clear()
    signed[0] = ""
    asyncio.run(_search_route.search_json(Request({"type": "http", "method": "GET", "path": "/search.json", "headers": [], "query_string": b"q=build"})))
    check(f"/search.json by the app's cookie for {who}: links {want}", drawn == [want], drawn)
_app_root.owner_of, _signin._ui_open, _search_route._own, _search_route._members.listed = real
signin_back()

# the front door's home rows: the admin's are drawn with links, a member's without
from stackshot.web import home_rows as _rows
from stackshot.web.routes import door_home as _door_route

drawn.clear()
real_rows = _door_route.member_of, _rows.read
_rows.read = lambda *a, **k: drawn.append(_board_home.links_open()) or {}
for name, want in (("Alder", True), ("Birch", False)):
    async def _asked(_mcp, _request, v=name):
        return v, None
    _door_route.member_of = _asked
    drawn.clear()
    asyncio.run(_door_route.make(mcp)(Request({"type": "http", "method": "GET", "path": "/frontdoor/home-rows", "headers": [], "query_string": b""})))
    check(f"the front door's home rows for {name}: links {want}", drawn == [want], drawn)
_door_route.member_of, _rows.read = real_rows

# rows kept for a reader with links are never another reader's
real_draw, _rows._draw = _rows._draw, lambda *a: {"links": _board_home.links_open()}
_rows.clear()
got = []
for on in (True, False, True):
    with _board_home.use_links_open(on):
        got.append(_rows.read("")["links"])
check("the home rows drawn with links are kept apart from the rows without", got == [True, False, True], got)
_rows._draw = real_draw
_rows.clear()

# the web's board.md: a member reads each agent's name with no link
(T / "board.md").write_text("# Board\n\n## Your move\n\n- some-pane · [open](<https://example.org/s/x>) · busy\n", encoding="utf-8")
with TestClient(mcp.http_app()) as web:
    for who, want in ((ADMIN, True), (MEMBER, False)):
        signed[0] = who
        got = web.get("/board.md")
        check(f"the web's board.md for {who}: session link {want}", got.status_code == 200 and "some-pane" in got.text and ("https://example.org/s/x" in got.text) == want, (got.status_code, got.text))
    signed[0] = ""

# ---------------------------------------------------------------- a held connection of the instance's admin is no member
_own_only, _oauth._own_only = _oauth._own_only, lambda: True
for tool, args in (("message", {"to": "some-pane", "text": "the fixture build is green", "sender": "Alder"}), ("route", {"notice": "m1", "ruling": "passed", "to": "some-pane", "sender": "Alder"})):
    ok, text = call(ADMIN, tool, **args)
    check(f"admin on a held connection: {tool} is not refused as a member's", NO_MESSAGE not in text and "a member passes no notice" not in text, text)
    ok, text = call(MEMBER, tool, **{**args, "sender": "Birch"})
    check(f"member on a held connection: {tool} is refused as a member's", not ok and (NO_MESSAGE in text or "a member passes no notice" in text), text)
ok, text = call(ADMIN, "message", to="some-pane", text="the fixture build is green", sender="Alder")
check("admin on a held connection: a message stays with this board's own sessions", not ok and "not a session of this board" in text, text)
_oauth._own_only = _own_only
line = "- some-pane · [open](<https://example.org/s/x>) · busy"
check("the text of board.md for a member keeps the name and drops the link", _admin.without_session_links(line) == "- some-pane · busy", _admin.without_session_links(line))

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
print(f"FAIL member_reach: {len(fails)}" if fails else "ok member_reach")
sys.exit(1 if fails else 0)
