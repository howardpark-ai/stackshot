"""Scenario test for the one log line the answer frame (GET /items/<key>/answer-frame, web/routes/answer_frame.py) writes per request: when, which item, which state it answered and the app token of the
User-Agent, to find out why a frame sometimes shows as an empty box. Fixture data, the HTTP routes through Starlette's test client, no live store, no network. Covers:

  * one line per request, in each state the route answers: open, answered, changed, closed (an item that does not exist is closed too), signed_out (no board sign-in), not_set_up (signed in, no frame origin set) and
    bad_key (a key of no item's shape, whose text is not written);
  * the line is exactly `answer_frame ts=<UTC ISO> item=<key> state=<state> app=<token>`;
  * the app token is taken from a User-Agent: an app's own `name/version` token, else webview, browser or none; the whole User-Agent is never written;
  * the line holds none of the question's text, the cookie value, the query string or the User-Agent.

    tests/run-suite answer_frame_log  → exit 0 / 1"""
import io, json, logging, os, pathlib, re, subprocess, sys, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
sys.path.insert(0, STACK)
tmp = _scratch.mkdtemp(prefix="framelog-"); T = pathlib.Path(tmp)
BOARD = "https://board.example.org"
PARENT = "https://chat.example.com"
EMAIL, EMAIL2 = "oliver@example.org", "pat@example.org"
toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml = _instance.set_person(toml)
for pat, rep in ((r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]'), (r'(?m)^board_url = "[^"]*"', f'board_url = "{BOARD}"'),
                 (r'(?m)^base_url = "[^"]*"', f'base_url = "{BOARD}"'), (r'(?m)^ui_open = true', 'ui_open = false')):
    toml, n = re.subn(pat, rep, toml); assert n == 1, pat
toml = _instance.drop_members(toml) + f'\n[[members]]\nname = "Oliver"\nemails = ["{EMAIL}"]\n\n[[members]]\nname = "Pat"\nemails = ["{EMAIL2}"]\n'
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state", "brain/projects", "secrets", "locale"): (T / d).mkdir(parents=True)
OWNER = "00000000-0000-4000-8000-000000000001"
now = time.time()
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({OWNER: {"name": "home-here", "machine": "a", "seen": now}}))
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project",
                                                                                "session": "home-here", "agents": {}, "back_agents": {}, "status": "active", "board": [], "board_open": 0}}}))
ASK = "Decide: whether to ship zebraword · Recommend: yes · Stakes: stakesword either way · By: no date"
OPTS = [{"label": "Wait", "line": "Wait for the next release", "recommended": False}, {"label": "Ship", "line": "Ship it now as it is", "recommended": True}]


def item(i, status="open", **meta):
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] titleword of item a{i}", "description": "Background words.", "status": status,
                                                     "updated": now - 3600, "state_updated": now - 3600, "confirmed": now - 3600,
                                                     "metadata": {"owner": OWNER, "project": "projects/alpha", "next": "nextword step", **meta}}))


item(1, needs=["decision"], ask=ASK, options=OPTS)                                   # open: on his move with cards
item(2, status="completed", outcome="done", reason="r",
     answers=[{"ts": now - 7200, "kind": "decision", "choice": "Ship", "via": "board", "ask": ASK}])   # answered
item(3)                                                                              # closed: on an agent, never asked
(T / "store/next-id").write_text("10"); (T / "store/anchors.json").write_text("{}")
(T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")
git = lambda *a: subprocess.run(["git", "-C", f"{tmp}/store", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)
git("init", "-q"); git("add", "-A"); git("commit", "-q", "-m", "fixture")
fails = []; ran = []


def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))


from stackshot.web import server, uiprefs
from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route
from stackshot.service import telling
from stackshot.web import publish as _web_publish, page_debts as _web_page_debts
from stackshot.web.auth import signin as _signin
from starlette.testclient import TestClient
_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
_web_page_debts._owing_note = lambda debtor: ""
telling.tell_woken = lambda *a, **k: None

cookie_for = lambda email, ttl=3600: _signin._ui_sign(json.dumps({"email": email, "exp": time.time() + ttl}))
ME, SECOND = cookie_for(EMAIL), cookie_for(EMAIL2)
uiprefs.set_frame_origins(EMAIL, [PARENT])      # Oliver has set a parent site; Pat has not

SINK = io.StringIO()
LOG = logging.getLogger("stackshot.answer_frame")
LOG.handlers[:] = [logging.StreamHandler(SINK)]; LOG.handlers[0].setFormatter(logging.Formatter("%(message)s")); LOG.setLevel(logging.INFO); LOG.propagate = False
LINE = re.compile(r"^answer_frame ts=(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z) item=(\S+) state=(\S+) app=(\S+)$")
APP_UA = "Mozilla/5.0 (Linux; Android 14; Pixel 8 Build/UQ1A; wv) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/131.0.0.0 Mobile Safari/537.36 salaapp/1.2"
CHROME_UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
WV_UA = "Mozilla/5.0 (Linux; Android 14; Pixel 8; wv) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/131.0.0.0 Mobile Safari/537.36"
IOS_WV_UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148"
QUERY = "theme=querymarker&was=wasmarker&since=0&lang=en"
SECRET_COOKIE = ME


with TestClient(server.mcp.http_app(), base_url=BOARD) as c:
    def get(path, cookie=ME, ua=APP_UA):
        """(the response, the lines the request wrote)"""
        c.cookies.clear()
        if cookie: c.cookies.set(_signin._UI_COOKIE, cookie)
        SINK.seek(0); SINK.truncate()
        r = c.get(path, headers={"user-agent": ua}, follow_redirects=False)
        return r, [x for x in SINK.getvalue().splitlines() if x]

    def one(path, **kw):
        r, lines = get(path, **kw)
        m = LINE.match(lines[0]) if len(lines) == 1 else None
        return r, lines, (m.groups() if m else None)

    # ---- 1. each state, one line, the exact fields
    for what, path, cookie, want_item, want_state in (
            ("open", "/items/a1/answer-frame", ME, "a1", "open"),
            ("answered", "/items/a2/answer-frame", ME, "a2", "answered"),
            ("closed", "/items/a3/answer-frame", ME, "a3", "closed"),
            ("closed (no such item)", "/items/a999/answer-frame", ME, "a999", "closed"),
            ("changed", "/items/a1/answer-frame?was=notthequestion&since=0", ME, "a1", "changed"),
            ("signed_out", "/items/a1/answer-frame", None, "a1", "signed_out"),
            ("not_set_up", "/items/a1/answer-frame", SECOND, "a1", "not_set_up"),
            ("bad_key", "/items/zz!/answer-frame", ME, "-", "bad_key")):
        r, lines, f = one(path, cookie=cookie)
        check(f"{what}: one line, in the exact form, naming the state", f is not None and f[1:] == (want_item, want_state, "salaapp/1.2"), (r.status_code, lines))
        if f:
            check(f"{what}: the time is UTC ISO and now", re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", f[0]) is not None and abs(time.mktime(time.strptime(f[0], "%Y-%m-%dT%H:%M:%SZ")) - time.mktime(time.gmtime())) < 60, f[0])
    r, lines = get("/items/a1;x/answer-frame", cookie=None)
    check("a key of no item's shape is written as - and nothing of it", len(lines) == 1 and " item=- " in lines[0] and "a1;x" not in lines[0], lines)
    r, lines = get("/items/a1/answer-frame")
    check("a request answered one line, and the page still comes as before", r.status_code == 200 and len(lines) == 1 and 'data-state="open"' in r.text, (r.status_code, lines))

    # ---- 2. the app token
    for what, ua, want in (("an app's own token", APP_UA, "salaapp/1.2"), ("a desktop browser", CHROME_UA, "browser"), ("an Android web view", WV_UA, "webview"), ("an iOS web view", IOS_WV_UA, "webview"),
                           ("no User-Agent", "", "none"), ("a script's", "curl/8.5.0", "curl/8.5.0"), ("a text of no shape", "just some words", "none"),
                           ("a token with a person's address in it", "x/1 oliver@example.org", "x/1")):
        r, lines, f = one("/items/a1/answer-frame", ua=ua)
        check(f"app token: {what} is {want}", f is not None and f[3] == want, lines)

    # ---- 3. what a line never holds
    for what, path, cookie in (("open", "/items/a1/answer-frame?" + QUERY, ME), ("answered", "/items/a2/answer-frame?" + QUERY, ME), ("signed_out", "/items/a1/answer-frame?" + QUERY, None),
                               ("not_set_up", "/items/a1/answer-frame?" + QUERY, SECOND), ("closed", "/items/a3/answer-frame?" + QUERY, ME)):
        r, lines = get(path, cookie=cookie)
        text = "\n".join(lines)
        bad = [w for w in ("zebraword", "stakesword", "titleword", "nextword", "Ship", "querymarker", "wasmarker", "?", "theme=", cookie or "-no-cookie-", "Mozilla", "Android", "Pixel", "AppleWebKit", "Chrome",
                           APP_UA, EMAIL, EMAIL2, "Oliver", "Pat", "oliver", "cookie", "home-here") if w in text]
        check(f"{what}: the line holds no question text, cookie, query string, User-Agent or name", len(lines) == 1 and not bad, (bad, lines))

    print(("ok" if not fails else "FAILED") + f": answer frame log scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)
