"""Scenario test for the second review's verdicts (core/review_verdicts.py, service/review_verdicts.py, web/routes/review_allow.py): a real server on a loopback port and a throwaway git repository;
no network.

Covers: only the token [review_verdicts] key names writes a verdict (a machine token, a delivery key, a member's token, a caller pass, the portal token, the owner's cookie and no header do not) and that
token is refused everywhere else; the fields are fixed; no token over the API mints a reviewer's name; only a delivery key reads over HTTP, by head or by patch id, and `reasons` never comes back; a FAIL
and an UNCLEAR stick to their patch id until the board owner's own sign-in allows a rerun; the per-repository switch (off by default, green_tick and the command honour it); the record is an append-only
file; the caps, and the one message for a hit cap and for verdicts that do not arrive.

    tests/run-suite review_verdicts       -> exit 0 / 1"""
import contextlib, io, json, os, pathlib, subprocess, sys, threading, time, urllib.error, urllib.parse, urllib.request

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
import _scratch, _instance, _form_pass, _env
tmp = _scratch.mkdtemp(prefix="reviewverdicts-"); T = pathlib.Path(tmp)
fails = []; ran = []


def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:500]}" if got is not None else ""))


_env.write(tmp, _instance.set_emails(_instance.apply(_instance.base_toml(), owner=True), ["pat@example.org"]), rulebook=False, rules=False, timezone=None)
HOME = T / "home"; HOME.mkdir()
PORTAL = "portal-token-" + "p" * 40
os.environ.update(HOME=str(HOME), STACKSHOT_PORTAL_TOKEN=PORTAL)
for k in ("STACKSHOT_URL", "STACKSHOT_CLIENT_PASS", "BOARD_MCP_CONFIG"): os.environ.pop(k, None)
for d in ("store", "state", "secrets", "fleet"): (T / d).mkdir()

import uvicorn
from stackshot.core import config as _cfg
from stackshot.core import review_verdicts as rv
from stackshot.web import server
from stackshot.web.auth import signin
from stackshot.service import review_verdicts as svc, green_tick
from stackshot.fleet import client

check("the shipped example names no reviewer and switches no repository", rv.key_name() == "" and rv.repos() == frozenset())

sock_server = uvicorn.Server(uvicorn.Config(server.mcp.http_app(), host="127.0.0.1", port=0, log_level="critical"))
thread = threading.Thread(target=sock_server.run, daemon=True); thread.start()
for _ in range(400):
    if sock_server.started: break
    time.sleep(0.05)
assert sock_server.started
URL = f"http://127.0.0.1:{sock_server.servers[0].sockets[0].getsockname()[1]}"


def mint(name, member=""):
    client.mint(name, member=member) if member else client.mint(name)
    return (T / "secrets/client-tokens" / f"{name}.token").read_text().strip()


MACHINE, MEMBER = mint("builder-vm"), mint("member-vm", member="Someone Else")
DELIVERY, REVIEWER, SPARE = mint("sample-deliver"), mint("sample-verdict"), mint("spare-verdict")
PASS, _ = _form_pass.issue("sala")
LOG = io.StringIO()


def call(path, token=None, body=None, headers=None, method="POST", raw=None):
    data = raw if raw is not None else None if body is None else json.dumps(body).encode()
    h = {"Content-Type": "application/json", **({"Authorization": "Bearer " + token} if token else {}), **(headers or {})}
    req = urllib.request.Request(URL + path, data=data, method=method, headers=h)
    with contextlib.redirect_stderr(LOG):
        try:
            with urllib.request.urlopen(req, timeout=60) as r: return r.status, r.read().decode()
        except urllib.error.HTTPError as e: return e.code, e.read().decode()


REPO = "acme/thing"
HEAD, BASE, PID = "a" * 40, "b" * 40, "c" * 40
SECRET = "reason-text-that-must-stay"


def verdict(result="PASS", head=HEAD, patch_id=PID, pr=7, run=1, **more):
    return {"repo": REPO, "pr": pr, "head": head, "base": BASE, "patch_id": patch_id, "result": result, "reasons": SECRET, "run": run, **more}


def write(body, token=REVIEWER):
    st, text = call("/client/review-verdict", token, body)
    return st, text


def read(body=None, token=DELIVERY):
    st, text = call("/client/review-verdicts", token, body or {"repo": REPO, "patch_id": PID})
    check("no answer holds the reasons", SECRET not in text, text)
    return st, json.loads(text)


def rows():
    p = rv.record_file()
    return p.read_text().splitlines() if p.exists() else []


# ---- off until configured
check("no key configured: the reviewer's write is 404", write(verdict())[0] == 404)
_cfg.CFG["review_verdicts"] = {"key": "sample-verdict", "repos": []}
_cfg.CFG["vm_github"] = {"machine": "builder-vm", "delivery": {"builder-vm": "sample-deliver"}}

# ---- who writes
for name, tok in (("nobody", None), ("a machine token", MACHINE), ("a member's token", MEMBER), ("a caller pass", PASS), ("the portal token", PORTAL), ("a reviewer name the config does not name", SPARE),
                  ("a delivery key", DELIVERY), ("a session's key shape", "sk-agent-" + "x" * 40)):
    st, text = write(verdict(), tok)
    check(f"write: {name} is refused", st in (401, 403), (st, text))
check("write: nothing was stored by any of them", rows() == [], rows())
for path, method in (("/client/whoami", "GET"), ("/client/review-verdicts", "POST"), ("/client/message", "POST"), ("/client/vm-github-tokens", "POST"), ("/mcp", "POST"), ("/", "GET")):
    st, _t = call(path, REVIEWER, {} if method == "POST" else None, method=method)
    check(f"the reviewer's key is refused on {method} {path}", st == 403, st)

# ---- fixed fields
for name, body in (("an extra field", {**verdict(), "note": "x"}), ("a field missing", {k: v for k, v in verdict().items() if k != "run"}), ("run 3", verdict(run=3)), ("a short head", verdict(head="a" * 39)),
                   ("another result", verdict("MAYBE")), ("a pr that is a string", {**verdict(), "pr": "7"}), ("reasons too long", {**verdict(), "reasons": "x" * 601}),
                   ("too many reason lines", {**verdict(), "reasons": "\n" * 5}), ("a repo with a path", {**verdict(), "repo": "a/b/c"}), ("a list", [1])):
    st, text = write(body)
    check(f"fields: {name} is 400", st == 400 and SECRET not in text, (st, text))
check("fields: an oversized body is 413", call("/client/review-verdict", REVIEWER, raw=b"x" * 5000)[0] == 413)
check("fields: nothing was stored", rows() == [])

# ---- store, and who reads
check("write: the reviewer's key stores a PASS", write(verdict())[0] == 200)
check("write: the same verdict again is answered and stored once", write(verdict())[0] == 200 and len(rows()) == 1, rows())
check("the record is 0600", rv.record_file().stat().st_mode & 0o777 == 0o600)
st, got = read()
check("read by patch id", st == 200 and got["on"] is False and got["verdict"] == "PASS" and set(got["verdicts"][0]) == {"pr", "head", "base", "result", "run", "at"}, got)
st, got = read({"repo": REPO, "pr": 7, "head": HEAD})
check("read by repo, pr and head", st == 200 and got["verdict"] == "PASS", got)
for name, tok in (("nobody", None), ("a machine token", MACHINE), ("a member's token", MEMBER), ("a caller pass", PASS), ("the portal token", PORTAL), ("the reviewer's key", REVIEWER)):
    st, _t = call("/client/review-verdicts", tok, {"repo": REPO, "patch_id": PID})
    check(f"read: {name} is refused", st in (401, 403), st)
check("read: other fields are 400", read({"repo": REPO})[0] == 400)

# ---- stickiness by patch id, and the owner's allow
NEW_HEAD = "d" * 40
check("a FAIL is stored", write(verdict("FAIL", run=2))[0] == 200)
check("a later PASS is stored", write(verdict(head=NEW_HEAD, pr=8))[0] == 200)
check("...and the FAIL still beats it, by patch id and under the new head", read()[1]["verdict"] == "FAIL" and read({"repo": REPO, "pr": 8, "head": NEW_HEAD})[1]["verdict"] == "FAIL")
got = read()[1]
check("a patch-id read shows the pull request and head of each row", [(r["pr"], r["head"], r["result"]) for r in got["verdicts"]] == [(7, HEAD, "PASS"), (7, HEAD, "FAIL"), (8, NEW_HEAD, "PASS")], got)
P2 = "e" * 40
write(verdict("UNCLEAR", head="f" * 40, patch_id=P2, pr=9)); write(verdict(head="f" * 40, patch_id=P2, pr=9, run=2))
check("an UNCLEAR sticks too", read({"repo": REPO, "patch_id": P2})[1]["verdict"] == "UNCLEAR")

OWNER = "pat@example.org"
BASE_URL = _cfg.get("auth", "base_url")


def cookie(email, **more):
    return "stackshot_ui=" + signin._ui_sign(json.dumps({"email": email, "exp": signin._ui_now() + 600, "iat": signin._ui_now(), **more}))


def allow(headers, token=None, origin=True, patch_id=PID):
    h = {"Content-Type": "application/x-www-form-urlencoded", **({"Origin": BASE_URL} if origin else {"Origin": "https://elsewhere.example.invalid"}), **headers}
    return call("/review-verdicts/allow", token, headers=h, raw=urllib.parse.urlencode({"repo": REPO, "patch_id": patch_id}).encode())


before = rows()
for name, got in (("nobody", allow({})), ("the reviewer's key", allow({}, REVIEWER)), ("a delivery key", allow({"Cookie": cookie(OWNER)}, DELIVERY)), ("a machine token beside the owner's cookie", allow({"Cookie": cookie(OWNER)}, MACHINE)),
                  ("another address", allow({"Cookie": cookie("other@example.invalid")})), ("the app's fixed session", allow({"Cookie": cookie(OWNER, fix=1)})), ("another origin", allow({"Cookie": cookie(OWNER)}, origin=False))):
    check(f"allow: {name} is refused", got[0] in (401, 403), got)
check("allow: none of them wrote", rows() == before)
st, page = call("/review-verdicts/allow?" + urllib.parse.urlencode({"repo": REPO, "patch_id": PID}), headers={"Cookie": cookie(OWNER)}, method="GET")
check("allow: the owner is shown the button", st == 200 and "<button>" in page, (st, page))
st, text = allow({"Cookie": cookie(OWNER)})
check("allow: the owner's own sign-in writes it", st == 200 and len(rows()) == len(before) + 1, (st, text))
check("allow: the record only grew", rows()[:len(before)] == before)
check("after the allow nothing stands until a new verdict", read()[1]["verdict"] == "")
check("a new PASS then counts", write(verdict())[0] == 200 and read()[1]["verdict"] == "PASS")
check("allow: nothing to allow is 409", allow({"Cookie": cookie(OWNER)})[0] == 409)

# ---- the switch, and the readers on the server box
_scratch_repo = T / "repo"; _scratch_repo.mkdir()


def git(*args):
    return subprocess.run(["git", "-C", str(_scratch_repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args], check=True, capture_output=True, text=True).stdout.strip()


git("init", "-q", "-b", "main"); (_scratch_repo / "f").write_text("one\n"); git("add", "f"); git("commit", "-qm", "a")
(_scratch_repo / "f").write_text("two\n"); git("commit", "-qam", "b")
COMMIT = git("rev-parse", "HEAD")
CPID = rv.patch_id_of(str(_scratch_repo), COMMIT + "^1", COMMIT)


def cli(*argv):
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        return rv.main(list(argv))


commit_args = ("commit", REPO, COMMIT, "--checkout", str(_scratch_repo))
check("switch off: a commit with no verdict passes", cli(*commit_args) == 0)
check("switch off: no git or diff work can fail it", cli("commit", REPO, "0" * 40, "--checkout", str(T / "nowhere")) == 0 and cli("check", REPO, "--patch-id", "no-patch-id") == 0)
_cfg.CFG["review_verdicts"]["repos"] = ["Acme/Thing"]
check("switch on: the read says so", read()[1]["on"] is True)
check("switch on: a commit with no verdict is refused", cli(*commit_args) == 1)
write(verdict(patch_id=CPID, head=COMMIT, pr=11))
check("switch on: a PASS for its patch id lets it through", cli(*commit_args) == 0 and cli("check", REPO, "--patch-id", CPID) == 0)
write(verdict("FAIL", patch_id=CPID, head=COMMIT, pr=11, run=2))
check("switch on: a FAIL for it refuses", cli(*commit_args) == 1)
check("switch on: green_tick takes the server's FAIL, asking GitHub for no comment", green_tick._verdict_failed(REPO, 11, COMMIT) is True)
_cfg.CFG["review_verdicts"]["repos"] = "acme/thing"
check("a switch that cannot be read refuses", cli(*commit_args) == 1)
_cfg.CFG["review_verdicts"]["repos"] = [REPO]

# ---- no token over the API mints a reviewer's key
from stackshot.service import outside_reads
outside_reads._admin_member = lambda machine: "admin"      # past the gate of who may mint at all: the name is what is judged here
try:
    with contextlib.redirect_stderr(LOG):
        outside_reads._client_mint("ops-box", {"name": "new-verdict"})
    refused = ""
except outside_reads._No as e:
    refused = str(e)
check("client-mint refuses a reviewer's name", "server box" in refused and "new-verdict" not in (T / "secrets/clients.json").read_text(), refused)

# ---- caps and messages
OUTBOX = []
svc._send = lambda who, body: OUTBOX.append((who, body)) or True
_cfg.CFG["review_verdicts"]["alert_to"] = "alerts-session"
HP, H = "1" * 40, "2" * 40
for i in range(rv.HEAD_CAP):
    write(verdict(patch_id=HP, head=H, pr=20, run=1 + i % 2) | {"base": str(i) * 40})
st, text = write(verdict(patch_id=HP, head=H, pr=20) | {"base": "9" * 40})
check("cap: one head takes no more", st == 429, (st, text))
check("cap: a FAIL that takes the PASS back is still stored", write(verdict("FAIL", patch_id=HP, head=H, pr=20))[0] == 200)
n = len(rows())
check("an extra unclear verdict is kept",
      write(verdict("UNCLEAR", patch_id=HP, head=H, pr=20))[0] == 200 and len(rows()) == n + 1)
check("cap: its exact repeat answers ok and is not written again", write(verdict("UNCLEAR", patch_id=HP, head=H, pr=20))[0] == 200 and len(rows()) == n + 1)
day_cap, rv.DAY_CAP = rv.DAY_CAP, 0
check("cap: the day cap turns away a PASS", write(verdict(patch_id="4" * 40, head="5" * 40, pr=21))[0] == 429)
check("cap: the day cap keeps a first FAIL", write(verdict("FAIL", patch_id="4" * 40, head="5" * 40, pr=21))[0] == 200 and len(rows()) == n + 2)
rv.DAY_CAP = day_cap
with contextlib.redirect_stderr(LOG):
    svc.tick(); svc.tick()
check("cap: one message", [t for _to, t in OUTBOX if "cap" in t] and len([t for _to, t in OUTBOX if "cap" in t]) == 1 and OUTBOX[0][0] == "alerts-session", OUTBOX)
OUTBOX.clear()
read({"repo": REPO, "patch_id": "3" * 40})
with contextlib.redirect_stderr(LOG):
    svc.tick()
check("outage: nothing is said at once", OUTBOX == [], OUTBOX)
with contextlib.redirect_stderr(LOG):
    svc.tick(time.time() + rv.OUTAGE_S + 5); svc.tick(time.time() + rv.OUTAGE_S + 10)
check("outage: one message after the wait, with no reason in it", len(OUTBOX) == 1 and "not arriving" in OUTBOX[0][1] and SECRET not in OUTBOX[0][1], OUTBOX)
# ---- a full missing list drops its oldest note
rv.marks_file().unlink(missing_ok=True)
missing_max, rv.MISSING_MAX = rv.MISSING_MAX, 2
for i, pid in enumerate(("6" * 40, "7" * 40, "8" * 40)):
    rv.lookup(REPO, patch_id=pid, required=True, now=1000.0 + i)
noted = sorted(m["patch_id"] for m in json.loads(rv.marks_file().read_text())["missing"].values())
check("missing list: the oldest is dropped and the new one kept", noted == ["7" * 40, "8" * 40], noted)
rv.MISSING_MAX = missing_max

# ---- a malformed table: green_tick reads the comments, as with the switch off
_cfg.CFG["review_verdicts"] = "no table"
green_tick._client_get = lambda repo, rest, params=None: [{"body": f"verify: FAIL patch-id={PID} head={HEAD}", "author_association": "OWNER", "user": {"login": "someone"}}]
with contextlib.redirect_stderr(LOG):
    failed = green_tick._verdict_failed(REPO, 7, HEAD)
check("malformed table: the comment's FAIL is read", failed is True)
check("no log line holds the reasons or a token", SECRET not in LOG.getvalue() and REVIEWER not in LOG.getvalue())

sock_server.should_exit = True; thread.join(10)
print(f"{len(ran) - len(fails)}/{len(ran)} ok")
sys.exit(1 if fails else 0)
