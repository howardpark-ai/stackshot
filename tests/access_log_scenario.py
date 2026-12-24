"""Scenario test for the access log (core/access_log.py, wired into web/auth/signin.py, core/invites.py, core/board_create.py): every event that changes who can see or do what
leaves one line a later reader can answer from. Offline, hermetic: fixture files in a scratch folder, example.com addresses, no Google, no network.

Covers:
  * a browser sign-in writes one `signin` line with the account and the board; a refused one (not a member, a barred account, a flow that does not match) writes one with its reason,
    the address where the code path knows it; logout writes one; a renewal writes one an hour and a failed renewal writes an error line;
  * the members file: a registration, the first sign-in that pins the account (only a short tag of the account id is written), a refusal for another account (once an hour, not at every call),
    a board joined and a removal each write one line with the field names and before/after;
  * no line holds a token, a cookie, a code, a state value or a raw account id (fake ones are fed through the paths);
  * a log folder that cannot be written does not break the sign-in, and the line still reaches the journal (the logger's standard error);
  * the monthly file is `<state>/access/YYYY-MM.jsonl`, one JSON object per line.
(The board_created line is checked in tests/board_create_scenario.py.)

    tests/run-suite access_log         -> exit 0 / 1"""
import datetime as dt, io, json, logging, os, pathlib, re, shutil, sys

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
import _scratch, _instance

tmp = _scratch.mkdtemp(prefix="accesslogtest-"); T = pathlib.Path(tmp)
for k in ("STACKSHOT_FLEET_DIR", "STACKSHOT_URL", "STACKSHOT_AUTH", "BOARD_MCP_AUTH"): os.environ.pop(k, None)
os.environ.update(STACKSHOT_GOOGLE_CLIENT_ID="test-client-id.apps.googleusercontent.com", STACKSHOT_GOOGLE_CLIENT_SECRET="test-secret")

VERIFY = T / "verify.key"; VERIFY.write_text("verify-secret-for-this-test-0002\n"); VERIFY.chmod(0o600)
IDENT = T / "identity.key"; IDENT.write_text("identity-secret-for-this-test-01\n"); IDENT.chmod(0o600)
MEMBERS = T / "members.json"
BASE = {"alice": {"boards": ["main"], "emails": ["alice@example.com"], "aliases": ["Al"]}, "bob": {"boards": ["main"], "emails": ["bob@example.com"]}}
MEMBERS.write_text(json.dumps(BASE)); MEMBERS.chmod(0o640)
toml = _instance.apply(_instance.base_toml())
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"), ("fleet_names", f"{tmp}/names.tsv"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("session_links", f"{tmp}/sala"), ("project_touch", f"{tmp}/touch"), ("timezone", "Asia/Dubai"), ("base_url", "https://stackshot.test")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
toml, n = re.subn(r"(?m)^ui_open = (true|false)", "ui_open = false", toml); assert n == 1
toml, n = re.subn(r'(?m)^mode = "google"', 'mode = "google"', toml); assert n == 1
toml += (f'\n[behind_frontdoor]\nidentity_secret_file = "{IDENT}"\nverify_secret_file = "{VERIFY}"\nmembers_file = "{MEMBERS}"\nboard_name = "main"\n'
         '\n[invites]\nadmins = ["alice"]\n')
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
os.environ["STACKSHOT_CONFIG"] = str(T / "stackshot.toml")
for d in ("store/a", "state/site", "secrets", "brain/projects"): (T / d).mkdir(parents=True)
(T / "names.tsv").write_text("# hostname\tfleet\tletter\n")
(T / "store/projects.json").write_text(json.dumps({"pages": {}}))
(T / "store/next-id").write_text("10"); (T / "store/anchors.json").write_text("{}")
(T / "state/site/favicon.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"/>')
logging.disable(logging.WARNING)

fails, ran = [], []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:600]}" if got is not None else ""), flush=True)

from stackshot.core import access_log, invites
from stackshot.core import config as _cfg
from stackshot.web import server
from stackshot.web import publish as _web_publish
from stackshot.web.tools import anchors as _wt_anchors
from stackshot.web.tools import route as _wt_route
from stackshot.web.auth import signin as _signin
from starlette.testclient import TestClient
_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None

CLOCK = [1_800_000_000.0]
_signin._ui_now = lambda: CLOCK[0]
access_log._now = lambda: CLOCK[0]
access_log._mono = lambda: CLOCK[0]
DIR = _cfg.state("access")
FILE = DIR / (dt.datetime.fromtimestamp(CLOCK[0], dt.timezone.utc).strftime("%Y-%m") + ".jsonl")
JOURNAL = io.StringIO()
jh = logging.StreamHandler(JOURNAL); jh.setFormatter(logging.Formatter("%(message)s"))
logging.disable(logging.NOTSET)               # the setup above muted everything up to WARNING; the access log speaks at INFO
logging.getLogger().setLevel(logging.ERROR)
access_log._handler_ready = True; access_log.LOG.addHandler(jh); access_log.LOG.setLevel(logging.INFO); access_log.LOG.propagate = False


def lines():
    return [json.loads(ln) for ln in FILE.read_text().splitlines()] if FILE.exists() else []
def new(since):
    return lines()[since:]
def members():
    return json.loads(MEMBERS.read_text())

FAKE_CODE, FAKE_STATE, FAKE_VERIFIER, RAW_SUB = "FAKECODE-9f3a1c77", "FAKESTATE-2b6d", "FAKEVERIFIER-" + "v" * 30, "RAWSUB-1234567890"
S = invites.settings()
check("the board is set up to register people", S.on and S.board == "main", S)

# ============================================================ members file
n = len(lines())
invites.register("new@example.com", "alice", S)
got = new(n)
check("a registration writes the invite_created line, then the personal_board_due line", [g.get("event") for g in got] == ["invite_created", "personal_board_due"], got)
r = got[0] if got else {}
check("... with the event, outcome, actor, account and board", (r.get("event"), r.get("outcome"), r.get("actor"), r.get("account"), r.get("board")) == ("invite_created", "ok", "alice", "new@example.com", "main"), r)
check("... and a timestamp in UTC ISO form", re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", r.get("ts", "")) is not None, r.get("ts"))
ch = {(c["field"]): c for c in r.get("changes", [])}
check("... and what changed, field by field, the boards before and after", ch.get("boards", {}).get("before") is None and ch.get("boards", {}).get("after") == ["main"] and ch.get("emails", {}).get("after") == ["new@example.com"], r.get("changes"))
check("invite_created: the list of fields includes the invitor", ch.get("invited.by", {}).get("after") == "alice", r.get("changes"))
n = len(lines())
invites.register("new@example.com", "alice", S)
got = new(n)
check("registering again before a first sign-in sends the invitation again: one invite_created line, nothing changed but the day it was sent",
      [g.get("event") for g in got] == ["invite_created"] and {c["field"] for c in got[0].get("changes", [])} <= {"invited.at"}, got)

n = len(lines())
check("the first verified sign-in is let in", invites.admit("new@example.com", RAW_SUB, True) == "")
got = new(n)
check("... and writes the invite_accepted line, then the personal_board_due line", [g.get("event") for g in got] == ["invite_accepted", "personal_board_due"] and got[0]["account"] == "new@example.com", got)
sub_change = [c for c in (got[0]["changes"] if got else []) if c["field"] == "invited.google_sub"]
check("... which holds a short tag of the account id, never the id", sub_change and re.fullmatch(r"sub:[0-9a-f]{8}", sub_change[0]["after"] or "") and RAW_SUB not in FILE.read_text(), sub_change)
n = len(lines())
check("a later sign-in of the same account writes nothing", invites.admit("new@example.com", RAW_SUB, True) == "" and len(new(n)) == 0)

n = len(lines())
check("another account is refused", invites.admit("new@example.com", "OTHER-SUB-999", True) == "other_account")
got = new(n)
check("... and the refusal is one line with its reason", len(got) == 1 and (got[0]["event"], got[0]["outcome"], got[0]["reason"], got[0]["account"]) == ("invite_refused", "refused", "other_account", "new@example.com"), got)
invites.admit("new@example.com", "OTHER-SUB-999", True)
check("... written once an hour, not at every call", len(new(n)) == 1)
CLOCK[0] += 3700
invites.admit("new@example.com", "OTHER-SUB-999", True)
check("... and again in the next hour", len([g for g in new(n) if g["event"] != "suppressed"]) == 2)

n = len(lines())
invites.join("bob", ("side",), str(MEMBERS), "alice")
got = new(n)
check("a board joined writes one member_boards line with the boards before and after", len(got) == 1 and got[0]["event"] == "member_boards" and got[0]["actor"] == "alice" and got[0]["account"] == "bob"
      and got[0]["changes"] == [{"member": "bob", "field": "boards", "before": ["main"], "after": ["main", "side"]}], got)
n = len(lines())
invites.remove("new@example.com", S, "alice")
got = new(n)
check("a removal writes one invite_removed line", len(got) == 1 and got[0]["event"] == "invite_removed" and got[0]["actor"] == "alice" and got[0]["account"] == "new@example.com", got)
check("... with the account id in a tag only, and the boards after", got and any(c["field"] == "boards" and c["after"] == [] for c in got[0]["changes"]) and RAW_SUB not in FILE.read_text(), got)

# ============================================================ the browser sign-in
invites.register("new@example.com", "alice", S)
state_of = {"email": "new@example.com", "sub": RAW_SUB, "why": ""}
_signin._ui_http = lambda *a, **k: (200, {})
_signin._ui_client_id = lambda: "board-client"
_signin._ui_exchange = lambda code, verifier: (state_of["email"], state_of["sub"], state_of["why"])


def flow(state=FAKE_STATE, exp=None):
    return _signin._ui_sign(json.dumps({"state": state, "verifier": FAKE_VERIFIER, "next": "/", "exp": CLOCK[0] + 600 if exp is None else exp}))


COOKIES_SEEN = []
NAV = {"Sec-Fetch-Mode": "navigate"}
with TestClient(server.mcp.http_app()) as c:
    def callback(email="alice@example.com", sub="", why="", state=FAKE_STATE, flow_cookie=None):
        state_of.update(email=email, sub=sub, why=why)
        c.cookies.clear()
        r = c.get(f"/ui/callback?code={FAKE_CODE}&state={state}", cookies={"stackshot_ui_flow": flow_cookie if flow_cookie is not None else flow()}, follow_redirects=False)
        COOKIES_SEEN.extend(v for k, v in r.headers.multi_items() if k == "set-cookie")
        c.cookies.clear()
        return r

    n = len(lines())
    r = callback()
    got = new(n)
    check("a sign-in is let in", r.status_code == 302, r.status_code)
    check("... and writes one line: the account and the board", len(got) == 1 and (got[0]["event"], got[0]["outcome"], got[0]["account"], got[0]["board"], got[0]["reason"]) == ("signin", "ok", "alice@example.com", "main", ""), got)
    sess = next((v.split(";")[0].split("=", 1)[1].strip('"') for v in COOKIES_SEEN if v.startswith("stackshot_ui=")), "")

    n = len(lines())
    r = callback(email="stranger@example.com")
    got = new(n)
    check("a stranger is refused (403)", r.status_code == 403, r.status_code)
    check("... with one line: the address and the reason not_member", len(got) == 1 and (got[0]["outcome"], got[0]["account"], got[0]["reason"]) == ("refused", "stranger@example.com", "not_member"), got)

    n = len(lines())
    r = callback(email="new@example.com", sub="OTHER-SUB-777", why="other_account")
    got = new(n)
    check("a barred account is refused with the board's words", r.status_code == 403 and "is not let in" in r.text, (r.status_code, r.text))
    check("... and one line with the address and the reason key", len(got) == 1 and (got[0]["outcome"], got[0]["account"], got[0]["reason"]) == ("refused", "new@example.com", "other_account"), got)

    n = len(lines())
    r = callback(state="a-different-state")
    got = new(n)
    check("a callback whose state does not match is refused (400)", r.status_code == 400, r.status_code)
    check("... with one line, reason bad_state and no address", len(got) == 1 and (got[0]["outcome"], got[0]["reason"], got[0]["account"]) == ("refused", "bad_state", ""), got)
    n = len(lines())
    callback(flow_cookie="")
    check("a callback with no flow cookie is a line with reason no_flow", [g["reason"] for g in new(n)] == ["no_flow"], new(n))
    n = len(lines())
    callback(flow_cookie=flow(exp=CLOCK[0] - 5))
    check("an expired flow is a line with reason flow_expired", [g["reason"] for g in new(n)] == ["flow_expired"], new(n))

    # renewal: a session ten days old
    old = _signin._ui_sign(json.dumps({"email": "alice@example.com", "exp": CLOCK[0] + 20 * 86400}))
    n = len(lines())
    c.get("/", cookies={"stackshot_ui": old}, headers=NAV, follow_redirects=False)
    got = new(n)
    check("a renewal writes one session_renew line", len(got) == 1 and (got[0]["event"], got[0]["outcome"], got[0]["account"]) == ("session_renew", "ok", "alice@example.com"), got)
    c.get("/", cookies={"stackshot_ui": old}, headers=NAV, follow_redirects=False)
    c.get("/", cookies={"stackshot_ui": old}, headers=NAV, follow_redirects=False)
    check("... and the next visits of the same hour write none", len(new(n)) == 1, new(n))
    CLOCK[0] += 3700
    old = _signin._ui_sign(json.dumps({"email": "alice@example.com", "exp": CLOCK[0] + 20 * 86400}))
    c.get("/", cookies={"stackshot_ui": old}, headers=NAV, follow_redirects=False)
    check("... one more an hour later", len(new(n)) == 2, new(n))
    real_set = _signin._ui_set_session
    def boom(*a, **k): raise RuntimeError("cookie not signed")
    _signin._ui_set_session = boom
    n = len(lines())
    r = c.get("/", cookies={"stackshot_ui": old}, headers=NAV, follow_redirects=False)
    _signin._ui_set_session = real_set
    got = new(n)
    check("a renewal that fails writes an error line and the page still answers", r.status_code == 200 and len(got) == 1 and (got[0]["event"], got[0]["outcome"], got[0]["reason"]) == ("session_renew", "error", "RuntimeError"), (r.status_code, got))

    # logout
    n = len(lines())
    good = _signin._ui_sign(json.dumps({"email": "alice@example.com", "exp": CLOCK[0] + 20 * 86400}))
    r = c.get("/ui/logout", cookies={"stackshot_ui": good}, headers=NAV, follow_redirects=False)
    got = new(n)
    check("signing out writes one signout line with the account", r.status_code == 200 and len(got) == 1 and (got[0]["event"], got[0]["account"], got[0]["board"]) == ("signout", "alice@example.com", "main"), (r.status_code, got))

    n = len(lines())
    for _ in range(4): c.get("/ui/logout", cookies={"stackshot_ui": good}, headers=NAV, follow_redirects=False)
    check("a cookie that is still valid signs out once an hour per account, not at every visit", len(new(n)) == 0, new(n))
    bob = _signin._ui_sign(json.dumps({"email": "bob@example.com", "exp": CLOCK[0] + 20 * 86400}))
    c.get("/ui/logout", cookies={"stackshot_ui": bob}, headers=NAV, follow_redirects=False)
    check("another account's sign-out is a line of its own", [x["account"] for x in new(n) if x["event"] == "signout"] == ["bob@example.com"], new(n))
    CLOCK[0] += 3601
    n = len(lines())
    c.get("/ui/logout", cookies={"stackshot_ui": good}, headers=NAV, follow_redirects=False)
    check("... and the same account's sign-out is written again an hour later", [x["account"] for x in new(n) if x["event"] == "signout"] == ["alice@example.com"], new(n))

    n = len(lines())
    r = c.get("/ui/logout", headers=NAV, follow_redirects=False)
    check("a logout visit with no session of ours writes no line (no actor to name)", r.status_code == 200 and len(new(n)) == 0, new(n))

    # what a caller who is not signed in can repeat is bounded
    CLOCK[0] += 7200
    n = len(lines())
    for _ in range(5): callback(email="repeat@example.com")
    got = new(n)
    check("the same not_member address repeated 5 times writes one line", len(got) == 1 and got[0]["reason"] == "not_member" and got[0]["account"] == "repeat@example.com", got)
    CLOCK[0] += 3700
    callback(email="repeat@example.com")
    check("... and one more an hour later", len([g for g in new(n) if g["event"] != "suppressed"]) == 2 and any(g["event"] == "suppressed" and g["changes"][0]["after"] == 4 for g in new(n)), new(n))
    n = len(lines())
    for i in range(500): callback(state=f"random-state-{i}")
    got = new(n)
    check("500 callbacks with a state that does not match write one line, not 500", len(got) == 1 and got[0]["reason"] == "bad_state", len(got))
    n = len(lines())
    for i in range(500): callback(email=f"nobody{i}@example.com")
    got = new(n)
    check("500 different addresses that are no member write at most the capped number of lines", 1 <= len(got) <= access_log.CAP and all(g["reason"] == "not_member" for g in got), len(got))
    check("... the journal is held to the same count", JOURNAL.getvalue().count('"reason":"not_member"') <= access_log.CAP + 8, JOURNAL.getvalue().count('"reason":"not_member"'))
    n = len(lines())
    for _ in range(3): r = callback()
    got = new(n)
    check("a real sign-in is written every time, whatever was held back", r.status_code == 302 and [g["event"] for g in got] == ["signin"] * 3 and all(g["outcome"] == "ok" for g in got), got)
    CLOCK[0] += 3700
    n = len(lines())
    callback(email="after-the-hour@example.com")
    got = new(n)
    check("the next window starts with one suppressed line that counts what was held back", len(got) == 2 and got[0]["event"] == "suppressed" and got[0]["reason"] == "not_member"
          and got[0]["changes"][0]["after"] >= 400 and got[1]["account"] == "after-the-hour@example.com", got)
    real_exchange = _signin._ui_exchange
    def broken(code, verifier): raise RuntimeError("boom " + FAKE_CODE)
    _signin._ui_exchange = broken
    n = len(lines())
    try:
        c.get(f"/ui/callback?code={FAKE_CODE}&state={FAKE_STATE}", cookies={"stackshot_ui_flow": flow()}, follow_redirects=False)
    except Exception:  # noqa: BLE001  — the test client raises what the server would answer with a 500
        pass
    _signin._ui_exchange = real_exchange
    got = new(n)
    check("a callback that fails with a 500 leaves one error line with the exception's class name and no text of it", len(got) == 1 and (got[0]["outcome"], got[0]["reason"]) == ("error", "RuntimeError") and FAKE_CODE not in json.dumps(got), got)
    check("a malformed entry makes the diff name the failure instead of raising", access_log.diff(5, {})[0]["field"] == "(diff failed)")
    check("the log folder is the owner's only (0700) and a file 0600", (DIR.stat().st_mode & 0o777) == 0o700 and (FILE.stat().st_mode & 0o777) == 0o600, (oct(DIR.stat().st_mode), oct(FILE.stat().st_mode)))

    # a log folder that cannot be written
    KEPT = FILE.read_text()
    shutil.rmtree(DIR)
    DIR.write_text("not a folder")               # a file where the folder should be: no mkdir, no open, whoever runs the test
    JOURNAL.truncate(0); JOURNAL.seek(0)
    r = callback()
    check("a log folder that cannot be written does not break the sign-in", r.status_code == 302, (r.status_code, r.text[:200]))
    check("... and the journal still has the line, and says the file was not written", '"event":"signin"' in JOURNAL.getvalue() and "file not written" in JOURNAL.getvalue(), JOURNAL.getvalue()[:400])
    DIR.unlink(); DIR.mkdir(); FILE.write_text(KEPT)

# ============================================================ a tool name, an existing folder's mode, a folder that cannot be written
n = len(lines())
access_log.event("call", "ok", actor="alice", board="main", tool="get_page-2.x_y", count=1)
access_log.event("call", "refused", reason="not_offered", tool="dave@example.com_" + "x" * 200)
access_log.event("call", "refused", reason="not_offered", tool="two words")
access_log.event("call", "ok", actor="alice", board="main", tool="a" * 100)
got = [x.get("tool") for x in new(n)]
check("a tool name is written when it is name-shaped (cut at 64) and as ? when it is not", got == ["get_page-2.x_y", "?", "?", "a" * 64], got)
check("... and an address typed as a tool name is in neither the file nor the journal", "dave@example.com" not in FILE.read_text() + JOURNAL.getvalue())

real_file = access_log._file
LOOSE = T / "loose-access"; LOOSE.mkdir(); LOOSE.chmod(0o777)
LF = LOOSE / "x.jsonl"; LF.write_text(""); LF.chmod(0o666)
access_log._file = lambda ts: LF
access_log.event("probe", "ok", actor="x")
check("an access folder and file that already exist looser are tightened to 0700 and 0600", (LOOSE.stat().st_mode & 0o777) == 0o700 and (LF.stat().st_mode & 0o777) == 0o600 and '"event":"probe"' in LF.read_text(), (oct(LOOSE.stat().st_mode), oct(LF.stat().st_mode)))
LOOSE.chmod(0o755)
access_log.event("probe", "ok", actor="x")
check("... again for a folder that was made looser later", (LOOSE.stat().st_mode & 0o777) == 0o700, oct(LOOSE.stat().st_mode))

BLOCK = T / "a-file"; BLOCK.write_text("x")
RO = T / "read-only"; RO.mkdir(); RO.chmod(0o500)
bad = {"a path under a file": BLOCK / "sub" / "x.jsonl"}
if os.geteuid() != 0:
    bad["a folder with mode 0500"] = RO / "x.jsonl"
else:
    print("note: running as root, so the mode 0500 case is skipped (root writes anywhere); the path-under-a-file case runs")
for what, path in bad.items():
    access_log._file = lambda ts, p=path: p
    JOURNAL.truncate(0); JOURNAL.seek(0)
    try:
        access_log.event("probe", "ok", actor="x")
        access_log.refusal("probe", reason="unwritable-" + what, actor="x")
        access_log.call("alice", "main", "get_page", "ok")
        raised = ""
    except BaseException as e:  # noqa: BLE001
        raised = e.__class__.__name__
    check(f"event, refusal and call return without raising when the access folder is unwritable ({what})", raised == "" and "file not written" in JOURNAL.getvalue(), (raised, JOURNAL.getvalue()[:300]))
access_log._file = real_file
RO.chmod(0o700)

# ============================================================ the files
allfiles = sorted(DIR.glob("*.jsonl"))
check("the monthly file is <state>/access/YYYY-MM.jsonl with one JSON object per line", allfiles == [FILE] and all(isinstance(json.loads(ln), dict) for ln in FILE.read_text().splitlines()), allfiles)
text = FILE.read_text() + JOURNAL.getvalue()
check("the journal line is the same JSON, after the word access", all(ln.startswith("access ") or ln.startswith("access log:") for ln in JOURNAL.getvalue().splitlines() if ln.strip()), JOURNAL.getvalue()[:200])
secrets_fed = [FAKE_CODE, FAKE_STATE, FAKE_VERIFIER, RAW_SUB, "OTHER-SUB-999", "OTHER-SUB-777", "verify-secret-for-this-test-0002", "identity-secret-for-this-test-01", "test-secret"]
cookie_values = [v.split(";")[0].split("=", 1)[1].strip('"') for v in COOKIES_SEEN if "=" in v.split(";")[0] and v.split(";")[0].split("=", 1)[1].strip('"')]
check("no line holds a code, a state value, a verifier, a raw account id or a secret", not [s for s in secrets_fed if s in text], [s for s in secrets_fed if s in text])
check("... nor a cookie's value (a session or a flow cookie the test saw set)", cookie_values and not [v for v in cookie_values if v in text], len(cookie_values))
direct = FILE.read_text()
access_log.event("probe", "ok", actor="x", account="x@example.com", changes=[{"member": "m", "field": "f", "before": "a", "after": {"token": "TOKENVALUE-1", "cookie": "COOKIEVALUE-1", "ok": "fine"}}])
check("a key named like a secret is dropped before anything is written", "TOKENVALUE-1" not in FILE.read_text() and "COOKIEVALUE-1" not in FILE.read_text() and "fine" in FILE.read_text())

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
if fails:
    print("FAILED:", *fails, sep="\n  "); sys.exit(1)
