"""Scenario test for GitHub's webhook on the CI runners page (POST /hook/github, web/routes/github_hook.py): the route is absent without a secret and refuses a bad signature, a
delivery changes the runners and hosted sections with no read, the run and job lists are read again for what deliveries cannot explain, once per webhook_reconcile_s and after a
silence, and a delivery's log line holds no body and no secret. The route on a bare Starlette app, a fake GitHub behind runners._get, a fixed clock (and once the real app, for the sign-in); no network, no ssh, no live store.

    tests/run-suite runners_webhook         -> exit 0 / 1"""
import contextlib, datetime as dt, hashlib, hmac, io, json, os, re, subprocess, sys, pathlib, logging, time
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="runnerswebhook-"); T = pathlib.Path(tmp)
toml = _instance.apply(pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8"))
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai"),
                 ("fleet_names", f"{tmp}/session-names.tsv"), ("mode_file", f"{tmp}/ci/mode"), ("hold_file", f"{tmp}/ci/hold"), ("gate_file", f"{tmp}/ci/halted")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml, n = re.subn(r'(?m)^repos = \[\]', 'repos = ["app"]', toml); assert n == 1
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "brain/projects", "ci", "secrets"): (T / d).mkdir(parents=True, exist_ok=True)
(T / "fleet/a/sessions.json").write_text("{}"); (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "store/projects.json").write_text(json.dumps({"pages": {}})); (T / "store/anchors.json").write_text("{}"); (T / "store/next-id").write_text("1")
sys.path.insert(0, STACK); logging.disable(logging.INFO)
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name); print(("ok   " if cond else "FAIL ") + name + ("" if cond or got is None else f": {str(got)[:900]}"))
    if not cond: fails.append(name)

from starlette.applications import Starlette
from starlette.routing import Route
from starlette.testclient import TestClient
from stackshot.web import runners as R, hosted as H, ghfeed as F
from stackshot.web.routes import github_hook as G

T0 = float(int(time.time())); CLOCK = [T0]
R._now = lambda: CLOCK[0]
def iso(t): return dt.datetime.fromtimestamp(t, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
CFG = R._cfg.CFG.setdefault("runners", {})
CFG.update(switch=False, owner="example-owner", recent_runs=0, route_var="")

BUSY: set[str] = set()                      # the runners GitHub's runner list calls busy
RUNS: dict[str, list] = {"in_progress": [], "queued": []}
JOBS: dict[int, list] = {}
CALLS: list[str] = []
def run_obj(rid, pr): return {"id": rid, "name": "CI", "display_title": f"change {pr}", "event": "pull_request", "head_branch": f"b{pr}", "pull_requests": [{"number": pr}],
                              "repository": {"full_name": "example-owner/app"}, "html_url": f"https://github.com/example-owner/app/actions/runs/{rid}"}
def job_obj(jid, rid, runner, status, labels=("self-hosted",), name="test"):
    return {"id": jid, "run_id": rid, "name": name, "status": status, "runner_name": runner, "labels": list(labels), "workflow_name": "CI", "head_branch": "b",
            "created_at": iso(CLOCK[0] - 60), "started_at": iso(CLOCK[0] - 30), "completed_at": iso(CLOCK[0]) if status == "completed" else None,
            "html_url": f"https://github.com/example-owner/app/actions/runs/{rid}/job/{jid}"}
def fake_get(path, timeout=8):
    CALLS.append(path)
    if path == "/repos/example-owner/app": return {"name": "app", "private": False, "owner": {"login": "example-owner", "type": "User"}}
    if "/actions/runners?" in path:
        return {"total_count": 2, "runners": [{"id": i, "name": n, "status": "online", "busy": n in BUSY, "labels": [{"name": "self-hosted"}]} for i, n in ((1, "box-a-1"), (2, "box-a-2"))]}
    m = re.search(r"/actions/runs\?status=(\w+)&", path)
    if m: return {"workflow_runs": RUNS[m[1]]}
    m = re.search(r"/actions/runs/(\d+)/jobs", path)
    if m: return {"jobs": JOBS.get(int(m[1]), [])}
    m = re.search(r"/actions/runs/(\d+)$", path)
    if m: return run_obj(int(m[1]), int(m[1]) + 1000)
    return {"usageItems": []}
R._get = fake_get
def lists(): return [p for p in CALLS if "/actions/runs" in p]

SECRET = "scenario-secret-value"
sf = T / "secrets/hook"; sf.write_text(SECRET + "\n"); sf.chmod(0o600)
web = TestClient(Starlette(routes=[Route("/hook/github", G.hook, methods=["POST"])]))
LOG: list[str] = []
def post(payload, event="workflow_job", sig=None, delivery="d-1"):
    body = json.dumps(payload).encode()
    sig = "sha256=" + hmac.new(SECRET.encode(), body, hashlib.sha256).hexdigest() if sig is None else sig
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        r = web.post("/hook/github", content=body, headers={"X-GitHub-Event": event, "X-GitHub-Delivery": delivery, "X-Hub-Signature-256": sig, "Content-Type": "application/json"})
    LOG.extend(err.getvalue().splitlines())
    return r
REPO = {"id": 1, "name": "app", "full_name": "example-owner/app"}
def job_event(job, repo=REPO): return post({"action": job["status"], "workflow_job": job, "repository": repo})
def build():
    CALLS.clear()
    return R.snapshot(force=True)
def row(name="box-a-1"): return next(x for x in R._CACHE["snap"]["runners"] if x["name"] == name)

# ---- 1. no secret configured: the route is absent and the lists are polled as before
CFG["webhook_secret_file"] = ""
job = job_obj(11, 1, "box-a-1", "in_progress")
check("no secret: 404", job_event(job).status_code == 404)
check("no secret: nothing is kept", not F.jobs() and not R._fed())
BUSY.add("box-a-1"); RUNS["in_progress"] = [run_obj(1, 7)]; JOBS[1] = [job]
build(); build()
check("no secret: every build reads the run and job lists", len(lists()) == 2, CALLS)

# ---- 2. the secret's file and the signature
CFG["webhook_secret_file"] = str(sf)
sf.chmod(0o644)
check("a secret file others can read is not used: 404", job_event(job).status_code == 404)
sf.chmod(0o600)
del LOG[:]
for name, sig in (("none", ""), ("wrong", "sha256=" + "0" * 64), ("not ascii", "sha256=caf\xe9")):
    r = post({"workflow_job": job, "repository": REPO}, sig=sig.encode("latin-1"))
    check(f"signature {name}: 401", r.status_code == 401, r.status_code)
check("a refused delivery is logged, by event and delivery id", any("refused workflow_job delivery d-1: 401 bad signature" in x for x in LOG), LOG)
check("a ping is answered", post({"zen": "x"}, event="ping").status_code == 200)
check("a ping is no job delivery", not R._fed())
check("another event is ignored", post({"repository": REPO}, event="push").status_code == 200 and not R._fed())
check("a body that is not JSON is refused", post([1]).status_code == 400)
check("another repo's job is not kept", job_event(job, {"id": 2, "name": "other"}).status_code == 200 and not F.jobs() and not R._fed())

# ---- 3. deliveries change the snapshot at once, with no read
BUSY.clear(); CLOCK[0] += 10; build()
del LOG[:]; CALLS.clear()
post({"action": "in_progress", "workflow_run": run_obj(2, 8), "repository": REPO}, event="workflow_run")
job = job_obj(12, 2, "box-a-1", "in_progress")
check("a delivery is answered 200", job_event(job).status_code == 200)
x = row()
check("in_progress: the runner is running that job, with the run's pull request", x["state"] == "running" and x["job"]["pr"] == 8 and x["job"]["job"] == "test", x)
check("a delivery reads nothing", CALLS == [], CALLS)
check("a received delivery is logged, with no body and no secret", any(re.search(r"received workflow_job in_progress delivery d-1: kept", x) for x in LOG)
      and not any(SECRET in x or "box-a-1" in x or "sha256=" in x for x in LOG), LOG)
BUSY.add("box-a-1"); CLOCK[0] += 120
s = build()
check("the next build reads the runner list and no run or job list", any("/actions/runners?" in p for p in CALLS) and lists() == [] and row()["job"]["pr"] == 8, CALLS)
done = job_obj(12, 2, "box-a-1", "completed")
job_event(done)
check("completed: the runner is idle at once", row()["state"] == "idle" and row()["job"] is None, row())
job_event(job)
check("a late in_progress of a completed job changes nothing", row()["state"] == "idle" and not F.latest("box-a-1", "in_progress"))
build()
check("still listed busy after its job ended: it is finishing, and nothing is read", row()["job"]["phase"] == "finishing" and lists() == [], (row(), CALLS))
CALLS.clear()
job_event(job_obj(13, 3, "box-a-2", "in_progress"))
check("a job whose run was not delivered: the row says what the job says", row("box-a-2")["job"]["workflow"] == "CI" and row("box-a-2")["job"]["pr"] == 0 and CALLS == [], row("box-a-2"))
BUSY.clear(); BUSY.add("box-a-2"); CLOCK[0] += 120; build()
check("the next build reads that one run, once", lists() == ["/repos/example-owner/app/actions/runs/3"] and row("box-a-2")["job"]["pr"] == 1003, CALLS)
build()
check("...and not again", lists() == [], CALLS)

# ---- 4. a delivery that was missed
BUSY.add("box-a-1"); RUNS["in_progress"] = [run_obj(4, 9)]; JOBS[4] = [job_obj(14, 4, "box-a-1", "in_progress")]; CLOCK[0] += 200; build()
check("a busy runner no delivery explains is looked for in the lists", row()["job"]["pr"] == 9 and len(lists()) == 2, (row(), CALLS))

# ---- 5. the full read every webhook_reconcile_s corrects what deliveries got wrong
BUSY.clear(); BUSY.add("box-a-2"); RUNS["in_progress"] = [run_obj(5, 10)]; JOBS[5] = [job_obj(15, 5, "box-a-2", "in_progress")]; CLOCK[0] += 100; build()
check("within the reconcile time the delivered job stands", row("box-a-2")["job"]["pr"] == 1003 and lists() == [], (row("box-a-2"), CALLS))
CLOCK[0] += 200; job_event(job_obj(16, 6, None, "queued")); build()
check("after it the lists are read in full", row("box-a-2")["job"]["pr"] == 10 and len(lists()) == 2, (row("box-a-2"), CALLS))
CLOCK[0] += 100; build()
check("the job whose completion was missed is gone from the feed", row("box-a-2")["job"]["pr"] == 10 and lists() == [] and F.latest("box-a-2", "in_progress")["job"]["id"] == 15, (row("box-a-2"), CALLS))

# ---- 6. a silence: every build reads the lists again, until a delivery comes
CLOCK[0] += 900; build(); build()
check("no delivery for webhook_quiet_s: polled as before", len(lists()) == 2, CALLS)
BUSY.add("box-a-1"); RUNS["queued"] = [run_obj(n, n) for n in range(20, 28)]; build()
check("only the first MAX_QUEUED queued runs have their jobs read", sum(bool(re.search(r"/runs/2\d/jobs", p)) for p in CALLS) == R.MAX_QUEUED, CALLS)
RUNS["queued"] = []

# ---- 7. the hosted section
H.reset(); H.LIVE = True; BUSY.clear(); RUNS["in_progress"] = [run_obj(7, 11)]; JOBS[7] = [job_obj(17, 7, "GitHub Actions 1", "in_progress", labels=("ubuntu-latest",), name="lint")]
CALLS.clear(); H._TH["view"] = (CLOCK[0], H.refresh())
check("the hosted section reads the run list by the runners page's path", "/repos/example-owner/app/actions/runs?status=in_progress&per_page=30" in CALLS, CALLS)
def hosted(): v = H.view()["app"]; return [j["job"] for j in v["jobs"]["running"]], [j["job"] for j in v["jobs"]["queued"]], v["limit"]["running"]
check("hosted: as read", hosted() == (["lint"], [], 1), hosted())
CALLS.clear(); CLOCK[0] += 5
job_event(job_obj(18, 7, None, "queued", labels=("ubuntu-latest",), name="build"))
check("hosted: a queued job shows at once", hosted() == (["lint"], ["build"], 1), hosted())
job_event(job_obj(18, 7, "GitHub Actions 2", "in_progress", labels=("ubuntu-latest",), name="build"))
job_event(job_obj(17, 7, "GitHub Actions 1", "completed", labels=("ubuntu-latest",), name="lint"))
check("hosted: started and ended jobs show, the running count with them", hosted() == (["build"], [], 1), hosted())
check("hosted: with no read", CALLS == [], CALLS)

# ---- 8. on the real app, with the sign-in on and the board's own path prefix set: GitHub, which signs in nowhere, reaches the route; a page does not open
APP = f'''
import sys, hmac, hashlib; sys.path.insert(0, {STACK!r})
from starlette.testclient import TestClient
from stackshot.web import server
web = TestClient(server.mcp.http_app(), base_url="https://board.example.com", follow_redirects=False)
sig = "sha256=" + hmac.new({SECRET!r}.encode(), b"{{}}", hashlib.sha256).hexdigest()
print("HOOK", web.post("/hook/github", content=b"{{}}", headers={{"X-GitHub-Event": "ping", "X-Hub-Signature-256": sig}}).status_code, web.get("/runners", headers={{"Accept": "text/html"}}).status_code)
'''
on, n = re.subn(r'(?m)^base_url = "[^"]*"', 'base_url = "https://board.example.com"', toml); assert n == 1
on, n = re.subn(r'(?m)^webhook_secret_file = ""', f'webhook_secret_file = "{sf}"', on); assert n == 1
assert "[web]" not in on; on += '\n[web]\npath_prefix = "main"\n'
(T / "stackshot-on.toml").write_text(on, encoding="utf-8")
env = dict(os.environ, STACKSHOT_CONFIG=f"{tmp}/stackshot-on.toml", STACKSHOT_AUTH="google", STACKSHOT_GOOGLE_CLIENT_ID="client.example.com", STACKSHOT_GOOGLE_CLIENT_SECRET="made-up")
r = subprocess.run([sys.executable, "-c", APP], env=env, capture_output=True, text=True, timeout=120)
got = next((x.split()[1:] for x in r.stdout.splitlines() if x.startswith("HOOK ")), None)
check("the real app, signed in as no one: the hook answers 200 and the runners page does not", got and got[0] == "200" and got[1] != "200", (got, r.returncode, r.stderr[-700:]))

print(f"\n{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
