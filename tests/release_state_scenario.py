"""Scenario test for the release state record (service/release_state.py): a real server on a loopback port; no network.

Covers: only the token [release_state] key names writes the record, with {state, pr} and nothing else, and that token is refused everywhere else; no token over the API mints a deployer's name; only a
VM's delivery key reads, and it cannot write; paused while the record is missing, unreadable, cut short, unclear or running; a `running` older than a deploy can take raises the job alert and the
next state closes it.

    tests/run-suite release_state       -> exit 0 / 1"""
import contextlib, io, json, os, pathlib, sys, threading, time, urllib.error, urllib.request

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
import _scratch, _instance, _form_pass, _env
tmp = _scratch.mkdtemp(prefix="releasestate-"); T = pathlib.Path(tmp)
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
from stackshot.web import server
from stackshot.service import release_state as rs, outside_reads, job_alert
from stackshot.fleet import client

check("the shipped example names no deployer", rs.key_name() == "")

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


MACHINE, DELIVERY = mint("builder-vm"), mint("sample-deliver")
DEPLOYER, SPARE = mint("sample-deployer"), mint("spare-deployer")
PASS, _ = _form_pass.issue("sala")
LOG = io.StringIO()


def call(path, token=None, body=None, method="POST", raw=None):
    data = raw if raw is not None else None if body is None else json.dumps(body).encode()
    h = {"Content-Type": "application/json", **({"Authorization": "Bearer " + token} if token else {})}
    req = urllib.request.Request(URL + path, data=data, method=method, headers=h)
    with contextlib.redirect_stderr(LOG):
        try:
            with urllib.request.urlopen(req, timeout=60) as r: return r.status, r.read().decode()
        except urllib.error.HTTPError as e: return e.code, e.read().decode()


def write(state, pr=7, token=DEPLOYER, body=None):
    return call("/client/release-state", token, body if body is not None else {"state": state, "pr": pr})[0]


def read(token=DELIVERY):
    st, text = call("/client/vm-release-state", token, {})
    return st, json.loads(text)


def rows():
    p = rs.record_file()
    return p.read_text().splitlines() if p.exists() else []


# ---- off until configured
check("no key configured: the write is 404", write("good") == 404)
check("no VM configured: the read is 404", read()[0] == 404)
_cfg.CFG["release_state"] = {"key": "sample-deployer"}
_cfg.CFG["vm_github"] = {"machine": "builder-vm", "token_machines": ["builder-vm"], "delivery": {"builder-vm": "sample-deliver"}, "group": {"g": {}}}

check("no record: paused, no last result", read() == (200, {"paused": True, "last": None}), read())

# ---- who writes
for name, tok in (("nobody", None), ("a machine token", MACHINE), ("the VM's delivery key", DELIVERY), ("a deployer name the config does not name", SPARE), ("a caller pass", PASS), ("the portal token", PORTAL)):
    check(f"write: {name} is refused", write("good", token=tok) in (401, 403))
for name, body in (("an extra field", {"state": "good", "pr": 7, "by": "x"}), ("no pr", {"state": "good"}), ("another state", {"state": "fine", "pr": 7}), ("a pr that is a string", {"state": "good", "pr": "7"}), ("a list", [1])):
    check(f"fields: {name} is 400", write("", body=body) == 400)
check("write: nothing was stored by any of them", rows() == [], rows())
for path, method in (("/client/whoami", "GET"), ("/client/vm-release-state", "POST"), ("/client/message", "POST"), ("/client/vm-github-tokens", "POST"), ("/mcp", "POST"), ("/", "GET")):
    st, _t = call(path, DEPLOYER, {} if method == "POST" else None, method=method)
    check(f"the deployer's key is refused on {method} {path}", st == 403, st)
for name, tok in (("nobody", None), ("a machine token", MACHINE), ("the deployer's key", DEPLOYER), ("a caller pass", PASS)):
    check(f"read: {name} is refused", read(tok)[0] in (401, 403))
outside_reads._admin_member = lambda machine: "admin"      # past the gate of who may mint at all: the name is what is judged here
try:
    outside_reads._client_mint("ops-box", {"name": "new-deployer"}); refused = ""
except Exception as e:  # noqa: BLE001
    refused = str(e)
check("client-mint refuses a deployer's name", "server box" in refused and "new-deployer" not in (T / "secrets/clients.json").read_text(), refused)

# ---- what reads as paused
check("unclear is stored", write("unclear") == 200)
row = json.loads(rows()[-1])
check("a line holds the state, the PR, the time and who wrote it", set(row) == {"state", "pr", "at", "by"} and row["by"] == "sample-deployer" and abs(row["at"] - time.time()) < 60, row)
check("unclear: paused", read() == (200, {"paused": True, "last": None}), read())
write("running")
check("running: paused", read()[1]["paused"] is True)
write("good")
check("good: not paused", read() == (200, {"paused": False, "last": {"result": "good", "pr": 7}}), read())
write("unclear", 8)
check("unclear after a result: paused, the result kept", read() == (200, {"paused": True, "last": {"result": "good", "pr": 7}}), read())
write("failed", 8)
check("failed: the result says so", read() == (200, {"paused": False, "last": {"result": "failed", "pr": 8}}), read())
with open(rs.record_file(), "a") as f: f.write('{"state":"good","pr":9')
check("a cut last line: paused", read() == (200, {"paused": True, "last": {"result": "failed", "pr": 8}}), read())
write("good", 9)
check("the next write closes the cut line", read() == (200, {"paused": False, "last": {"result": "good", "pr": 9}}), read())
kept = rs.record_file().read_bytes()
rs.record_file().unlink(); rs.record_file().mkdir()
check("an unreadable record: paused", read() == (200, {"paused": True, "last": None}), read())
check("an unwritable record: the write is not taken", write("good") == 503)
rs.record_file().rmdir(); rs.record_file().write_bytes(kept)

# ---- the alarm
posted = []
job_alert._jobalert_failed_post = lambda who, body: (posted.append(("failed", body["unit"])), (200, {}))[1]
job_alert._jobalert_ok_post = lambda who, body: (posted.append(("ok", body["unit"])), (200, {}))[1]
write("running", 10); rs.stale_tick()
check("a fresh running raises nothing", posted == [("ok", "release-state")], posted)
posted.clear()
rs.record_file().write_text(json.dumps({"state": "running", "pr": 10, "at": int(time.time()) - rs.LIMIT_S - 60, "by": "sample-deployer"}) + "\n")
rs.stale_tick(); rs.stale_tick()
check("an old running raises the job alert once", posted == [("failed", "release-state")], posted)
check("an old running: paused", read()[1]["paused"] is True)
posted.clear(); write("good", 10); rs.stale_tick()
check("the next state closes it", posted == [("ok", "release-state")], posted)

sock_server.should_exit = True; thread.join(10)
print(f"{len(ran) - len(fails)}/{len(ran)} ok")
sys.exit(1 if fails else 0)
