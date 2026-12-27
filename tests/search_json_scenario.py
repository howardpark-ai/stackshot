"""Scenario test for `GET /search.json` (stackshot/web/search_json.py, routes/search_json.py): one search over every board a signed-in person is on. Made-up boards and people, a temp folder, the route
through Starlette's test client, the other board as a stand-in server on the loopback that answers the read a real board answers (`GET /frontdoor/search`, checked under the same two checks: the front door's
credential and the member's signed identity). No network beyond the loopback.

Covers: 401 (never a redirect) without a valid sign-in; a person gets results of their own boards only, and a board they are not on is never asked; every kind, newest first, links under the board's
address; the limit and its cap; a short or too wide query; a board that does not answer is named in `missing`; the sala app's cookie in place of a session, its refusals, and the 503 while sala cannot be reached; the route `/frontdoor/search` refuses a caller that is not the front door's.

    tests/run-suite search_json        -> exit 0 / 1"""
import json, logging, os, pathlib, re, socket, subprocess, sys, threading, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _env
sys.path.insert(0, STACK)
tmp = _scratch.mkdtemp(prefix="search-json-"); T = pathlib.Path(tmp)
BOARD = "https://board.example.invalid"
ADA, BEA, DEE, ZED = ("ada@example.invalid", "bea@example.invalid", "dee@example.invalid", "zed@example.invalid")
MEMBERS = T / "members.json"
SECRET = "identity-secret-" + "s" * 32
TOKENS = {n: f"token-{n}-" + "t" * 40 for n in ("main", "barn", "lag", "bad")}


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


PORTS = {n: free_port() for n in ("barn", "lag", "bad")}
MEMBERS.write_text(json.dumps({
    "ada": {"boards": ["main", "barn"], "emails": [ADA]},
    "bea": {"boards": ["barn"], "emails": [BEA]},
    "dee": {"boards": ["main"], "emails": [DEE]},
    "zed": {"boards": ["lag", "bad"], "emails": [ZED]}}), encoding="utf-8")
(T / "secrets").mkdir()
(T / "secrets/identity").write_text(SECRET)
for n, v in TOKENS.items():
    (T / f"secrets/{n}-token").write_text(v)
for f in (T / "secrets").iterdir():
    f.chmod(0o600)

toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1)
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml = _instance.set_person(toml, "ada")
for pat, rep in ((r'(?m)^prefixes = .*$', 'prefixes = ["[work] "]'), (r'(?m)^board_url = "[^"]*"', f'board_url = "{BOARD}"'), (r'(?m)^base_url = "[^"]*"', f'base_url = "{BOARD}"'),
                 (r'(?m)^emails = \[[^\]]*\]', f'emails = ["{ADA}"]'), (r'(?m)^ui_open = true', 'ui_open = false'), (r'(?m)^panel = true', 'panel = false')):
    toml, n = re.subn(pat, rep, toml); assert n == 1, pat
toml, n = re.subn(r'(?m)^\[web\]$', '[web]\npath_prefix = "/main"', toml)
if not n:
    toml += '\n[web]\npath_prefix = "/main"\n'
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
url = "http://127.0.0.1:8010/mcp"
token_file = "{tmp}/secrets/main-token"
'''
for n, p in PORTS.items():
    toml += f'\n[[frontdoor.backends]]\nname = "{n}"\nurl = "http://127.0.0.1:{p}/mcp"\ntoken_file = "{tmp}/secrets/{n}-token"\n'
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state/anchors", "brain/projects", "touch"): (T / d).mkdir(parents=True)
BUILD_S = "00000000-0000-4000-8000-000000000001"
now = time.time(); H = 3600; D = 86400
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "box-a", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({BUILD_S: {"name": "quokka-build", "machine": "a", "seen": now}}))
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/quokka": {"title": "Quokka", "name": "Quokka", "org": "work", "tags": [], "type": "project", "session": "quokka-build",
    "agents": {"quokka-build": "builds it"}, "back_agents": {"quokka-build": "builds it"}, "status": "active", "board": [], "board_open": 0}}}))
(T / "brain/projects/quokka.md").write_text("---\ntitle: Quokka\n---\n\n# Quokka\n\nThe quokka page.\n")


def item(i, subject, age, status="open", **meta):
    meta = {"owner": BUILD_S, "project": "projects/quokka", **meta}
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": subject, "description": "- A fixture item.", "status": status, "updated": now - age, "state_updated": now - age,
                                                    "confirmed": now - age, "metadata": meta}))


item(1, "[work] quokka feeding plan", 3 * H, next="quokka-build: build it")
item(2, "[work] quokka fence shipped", 20 * D, status="completed", outcome="done", reason="the fence is up", needs=[])      # older than the page's 7 days: the JSON search has no window
item(3, "[work] unrelated thing", 1 * H, next="quokka-build: build it")
for i in range(100, 205):
    item(i, f"[work] wombat number {i}", 2 * D + i, next="quokka-build: build it")
(T / "store/next-id").write_text("300"); (T / "store/anchors.json").write_text("{}")
git = lambda *a: subprocess.run(["git", "-C", f"{tmp}/store", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)
git("init", "-q"); git("add", "-A"); git("commit", "-q", "-m", "fixture")
logging.disable(logging.INFO)
fails, ran = [], []


def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""), flush=True)


from starlette.applications import Starlette
from starlette.responses import JSONResponse, PlainTextResponse
from starlette.routing import Route
from starlette.testclient import TestClient
import uvicorn

from stackshot.web import all_boards as _ab, server, publish as _web_publish, sala_owner as _sala, search as _s
from stackshot.core import frontdoor_identity as _ident, store as _store
from stackshot.service import store as _svcstore, writes as _writes
from stackshot.web.auth import signin as _signin
from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route
from stackshot.web.ui import render as _render

_env.no_publish()
_signin._ui_client_id = lambda: "test-client"
_env.sign_in("google")
with _writes.ITEM_LOCK:
    for k in ["1", "2", "3", *map(str, range(100, 205))]:
        _writes.save(f"a{k}", _svcstore._load(f"a{k}"))
_s.sync(_render.Board(str(_store.STORE)), history=True)

HITS = {n: [] for n in PORTS}      # per stand-in: one (member the identity names, whether the bearer is that board's token, the q asked)
# what the stand-in `barn` board holds: one item newer than anything on main, one older
BARN = {"total": 2, "building": False, "results": [
    {"kind": "item", "id": "7", "title": "quokka barn door", "line": "", "href": "/items/7", "state": "open", "updated": int(now - 60)},
    {"kind": "project", "id": "projects/shed", "title": "work/Shed", "line": "quokka shed", "href": "/projects/shed", "state": "", "updated": int(now - 40 * D)}]}


def stand_in(name):
    async def found(request):
        who = _ident.verify(SECRET.encode(), request.headers.get(_ident.HEADER))
        HITS[name].append((who, request.headers.get("authorization") == "Bearer " + TOKENS[name], request.query_params.get("q")))
        if name == "bad":
            return JSONResponse({"total": 1, "results": [{"kind": "item", "id": "1", "title": "quokka", "line": "", "href": "https://evil.example.invalid/", "state": "open", "updated": 1}]})
        if name == "lag":
            return PlainTextResponse("boom", status_code=500)
        return JSONResponse(BARN)
    return Starlette(routes=[Route("/frontdoor/search", found)])


class Stand:
    def __init__(self, name):
        self.server = uvicorn.Server(uvicorn.Config(stand_in(name), log_level="critical", lifespan="off"))
        self.sock = socket.socket(); self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1); self.sock.bind(("127.0.0.1", PORTS[name]))
        self.thread = threading.Thread(target=lambda: self.server.run(sockets=[self.sock]), daemon=True)

    def start(self):
        self.thread.start()
        for _ in range(100):
            if self.server.started:
                return
            time.sleep(0.05)
        raise SystemExit("a stand-in board did not start")

    def stop(self):
        self.server.should_exit = True; self.server.force_exit = True; self.thread.join(5); self.sock.close()


COOKIE = {e: _signin._ui_sign(json.dumps({"email": e, "exp": time.time() + 3600})) for e in (ADA, BEA, DEE, ZED, "eve@example.invalid")}
_ab.TIMEOUT_SECONDS = 60.0      # a cold connect on a loaded runner never outlasts it
app = server.mcp.http_app()
stands = [Stand(n) for n in PORTS]
try:
    for s in stands:
        s.start()
    with TestClient(app, base_url=BOARD, raise_server_exceptions=False) as c:
        def get(path, who=None, headers=None):
            c.cookies.clear()
            if who: c.cookies.set(_signin._UI_COOKIE, COOKIE[who])
            return c.request("GET", path, follow_redirects=False, headers=headers or {})

        def found(q, who, **kw):
            r = get("/search.json?q=" + q + "".join(f"&{k}={v}" for k, v in kw.items()), who)
            check(f"200 JSON for {who} q={q}", r.status_code == 200 and r.headers["content-type"].startswith("application/json") and r.headers.get("cache-control") == "no-store", (r.status_code, r.text[:200]))
            return r.json() if r.status_code == 200 else {"results": [], "total": -1, "missing": [], "building": [], "problem": "", "query": ""}

        def reset():
            for v in HITS.values():
                v.clear()

        nav = {"Sec-Fetch-Mode": "navigate", "Sec-Fetch-Dest": "document", "Accept": "text/html"}
        for label, who, h in (("no cookie", None, None), ("no cookie, opened as a page", None, nav), ("an address no board lists", "eve@example.invalid", None)):
            r = get("/search.json?q=quokka", who, h)
            check(f"{label}: 401, no redirect, nothing of a board", r.status_code == 401 and "location" not in r.headers and "quokka" not in r.text, (r.status_code, r.text[:200]))
        check("... and no board was asked for it", not any(HITS.values()), HITS)

        reset()
        got = found("quokka", ADA)
        rows = got["results"]
        check("ada: the answer names the query, and every row has the contract's fields", got.get("query") == "quokka" and rows and all(set(x) == {"kind", "board", "id", "title", "line", "href", "state", "updated"} and isinstance(x["updated"], int) for x in rows), rows[:2])
        check("ada: rows of both boards, newest first", {x["board"] for x in rows} == {"main", "barn"} and [x["updated"] for x in rows] == sorted((x["updated"] for x in rows), reverse=True), [(x["board"], x["updated"]) for x in rows])
        check("ada: items, history, projects and sessions", {x["kind"] for x in rows} == {"item", "history", "project", "session"}, {x["kind"] for x in rows})
        by = {(x["board"], x["kind"], x["id"]): x for x in rows}
        check("ada: an item links /<board>/items/<n> and says open", by.get(("main", "item", "a1"), {}).get("href") == "/main/items/a1" and by[("main", "item", "a1")]["state"] == "open" and by[("main", "item", "a1")]["title"] == "quokka feeding plan", list(by))
        check("ada: a close older than the page's 7 days is found, state closed", by.get(("main", "item", "a2"), {}).get("state") == "closed", list(by))
        check("ada: the other board's links carry its name", by.get(("barn", "item", "7"), {}).get("href") == "/barn/items/7" and by.get(("barn", "project", "projects/shed"), {}).get("href") == "/barn/projects/shed", [x["href"] for x in rows if x["board"] == "barn"])
        check("ada: a project links its page under its board", by.get(("main", "project", "projects/quokka"), {}).get("href") == "/main/projects/quokka", by.get(("main", "project", "projects/quokka")))
        mine_total = got["total"] - BARN["total"]
        check("ada: total adds the boards' totals; no board missing", got["total"] == len(rows) and got.get("missing") == [] and got["problem"] == "", (got["total"], len(rows), got.get("missing")))
        check("ada: the other board was asked once, with its own token, the member's identity and the query", HITS["barn"] == [("ada", True, "quokka")] and not HITS["lag"] and not HITS["bad"], HITS)

        reset()
        got = found("quokka", DEE)
        check("dee (main only): no row of barn, and barn is never asked or named", got["results"] and {x["board"] for x in got["results"]} == {"main"} and got["total"] == mine_total and not any(HITS.values()) and "barn" not in json.dumps(got), (got["total"], HITS))
        got = found("quokka", BEA)
        check("bea (barn only, not on this server's board): barn's rows only, none of main's", got["results"] and {x["board"] for x in got["results"]} == {"barn"} and got["total"] == 2 and "feeding" not in json.dumps(got) and "/main/" not in json.dumps(got), got)
        r = get("/main/search.json?q=quokka", BEA)
        check("bea: this board's own address gives her nothing of it", r.status_code == 404 and "feeding" not in r.text, (r.status_code, r.text[:100]))

        reset()
        got = found("quokka", ZED)
        check("zed: a board that fails and one whose answer points elsewhere give no rows and are named", got["results"] == [] and got["total"] == 0 and got.get("missing") == ["lag", "bad"], got)

        got = found("wombat", DEE)
        check("limit: 25 rows when none is asked, total counts every match", len(got["results"]) == 25 and got["total"] >= 105, (len(got["results"]), got["total"]))
        check("limit=1: one row, the newest; total as before", [x["id"] for x in found("wombat", DEE, limit=1)["results"]] == [got["results"][0]["id"]] and found("wombat", DEE, limit=1)["total"] == got["total"])
        check("limit: capped at 100, a word or 0 is the default or 1", len(found("wombat", DEE, limit=100000)["results"]) == 100 and len(found("wombat", DEE, limit="x")["results"]) == 25 and len(found("wombat", DEE, limit=0)["results"]) == 1)
        check("limit is over the merged list: its newest rows", found("quokka", ADA, limit=2)["results"] == found("quokka", ADA)["results"][:2])

        reset()
        for q, problem in (("", "short"), ("q", "short"), ("+".join(f"w{i}a" for i in range(9)), "wide")):
            got = found(q, ADA)
            check(f"a {problem} query ({q!r}): empty, said in `problem`, as /search finds nothing for it", got["results"] == [] and got["total"] == 0 and got["problem"] == problem and got.get("missing") == [], got)
        check("... and no board is asked for it", not any(HITS.values()), HITS)

        # ------------------------------------------------------------ the sala app's cookie, with no session
        def app_get(value):
            c.cookies.clear()
            c.cookies.set(_sala.COOKIE, value)
            return c.request("GET", "/search.json?q=quokka", follow_redirects=False)

        r = app_get("owner-cookie")
        check("the app's cookie while [sala_app] is off: 401", r.status_code == 401, (r.status_code, r.text[:200]))
        verdicts = {"owner-cookie": _sala.Verdict("ok", ADA, int(now + H)), "ended-cookie": _sala.Verdict("ok", ADA, int(now - 1)), "no-end-cookie": _sala.Verdict("ok", ADA, None),
                    "member-cookie": _sala.Verdict("ok", BEA, int(now + H)), "unreached-cookie": _sala.DOWN}
        asked = []

        async def verify(value, settings=None):
            asked.append(value)
            return verdicts.get(value, _sala.NO)
        _sala.enabled, _sala.verify = lambda settings=None: True, verify
        r = app_get("owner-cookie")
        check("the app's cookie of an owner: that owner's boards, and no session is set", r.status_code == 200 and {x["board"] for x in r.json()["results"]} == {"main", "barn"} and _signin._UI_COOKIE not in r.headers.get("set-cookie", ""), (r.status_code, r.text[:200], r.headers.get("set-cookie")))
        for value, why in (("made-up", "sala refuses it"), ("ended-cookie", "ended"), ("no-end-cookie", "no end told"), ("member-cookie", "not an owner"), ('bad"cookie', "no cookie a sign-in can be")):
            r = app_get(value)
            check(f"a bad app cookie ({why}): 401, nothing of a board", r.status_code == 401 and "quokka" not in r.text, (r.status_code, r.text[:200]))
        r = app_get("unreached-cookie")
        check("the app's cookie while sala cannot be reached: 503 with Retry-After, no-store, nothing of a board, no session", r.status_code == 503 and r.headers.get("retry-after") == str(_sala.RETRY_AFTER_SECONDS)
              and r.headers.get("cache-control") == "no-store" and r.headers.get(_sala.UNREACHABLE_HEADER[0]) == _sala.UNREACHABLE_HEADER[1] and "quokka" not in r.text and "set-cookie" not in r.headers, (r.status_code, dict(r.headers), r.text[:200]))
        c.cookies.clear()
        check("signed out, with the app sign-in on: 401", get("/search.json?q=quokka").status_code == 401)
        asked.clear()
        get("/search.json?q=quokka", BEA)
        check("a valid session wins: sala is not asked", not asked, asked)

        # ------------------------------------------------------------ the read another board makes of this one
        head = lambda who, token="main": {_ident.HEADER: _ident.sign(SECRET.encode(), who), "Authorization": "Bearer " + TOKENS[token]}
        r = get("/frontdoor/search?q=quokka")
        check("/frontdoor/search: no identity is 403", r.status_code == 403 and "feeding" not in r.text, (r.status_code, r.text[:100]))
        r = get("/frontdoor/search?q=quokka", headers=head("zed"))
        check("/frontdoor/search: a person this board does not list is 403", r.status_code == 403 and "feeding" not in r.text, (r.status_code, r.text[:100]))
        r = get("/frontdoor/search?q=quokka", ADA)
        check("/frontdoor/search: a browser's sign-in cookie alone is no way in", r.status_code == 403, r.status_code)
        r = get("/frontdoor/search?q=quokka&limit=3", headers=head("ada"))
        d = r.json() if r.status_code == 200 else {}
        check("/frontdoor/search: a member gets this board's rows, links without the board's address, limited", d.get("total") == mine_total and len(d.get("results", [])) == 3 and all(x["href"].startswith(("/items/", "/projects/")) for x in d["results"] if x["kind"] != "session") and "board" not in d["results"][0], (r.status_code, d))
        from stackshot.web import search_json as _sj
        check("... and its answer passes the asking server's own check", _sj.checked(d) is not None, d)

        # ------------------------------------------------------------ a session's machine is for who runs the instance
        def session_rows(data):
            return [(x["id"], x["line"]) for x in data.get("results", []) if x["kind"] == "session" and x.get("board", "main") == "main"]

        for label, ask, told in (("admin", lambda q: found(q, ADA), True), ("member", lambda q: found(q, DEE), False),
                                 ("admin through the front door", lambda q: get("/frontdoor/search?q=" + q, headers=head("ada")).json(), True),
                                 ("member through the front door", lambda q: get("/frontdoor/search?q=" + q, headers=head("dee")).json(), False)):
            by_name, by_machine = session_rows(ask("quokka-build")), session_rows(ask("box-a"))
            want = "box-a" if told else ""
            check(f"{label}: a session is found by its name{', with its machine' if told else ' and shows no machine'}", by_name == [("quokka-build", want)], by_name)
            check(f"{label}: a search by the machine's name {'finds' if told else 'does not find'} the session", bool(by_machine) == told, by_machine)
        for who, told in ((ADA, True), (DEE, False)):
            r = get("/main/search?q=quokka-build&f=1&when=all&kind=session", who)
            check(f"the /search page of {who}: the session row {'names' if told else 'does not name'} its machine", r.status_code == 200 and "quokka-build" in r.text and ("box-a" in r.text) == told, (r.status_code, "box-a" in r.text))
finally:
    for s in stands:
        s.stop()

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
