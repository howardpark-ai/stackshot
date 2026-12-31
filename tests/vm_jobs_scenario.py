"""Scenario test for the model jobs a VM runs (core/vm_jobs.py, `POST /client/jobs`, `POST /client/job-result`, client/vm_jobs.py) — a real server on a loopback port, a fake `claude`; no network,
no real login. The VM's address is given as the loopback proxy gives it, in X-Forwarded-For.

Covers: no token is 401 and another machine or another address is 403; with the switch off run_call starts the command here as before; on, a call is queued, handed out once, answered once
(410 for a second, unknown or late answer); a call with no answer fails as a failed `claude -p`; a call on an event loop fails at once; an unfetched job raises the `vm-jobs` alert until a job is taken;
the worker starts `claude` from an argv list with no tool, in an empty directory, and answers; no log line or state file keeps a system prompt, text or result.

    tests/run-suite vm_jobs       -> exit 0 / 1"""
import asyncio, contextlib, importlib.util, io, json, os, pathlib, sys, threading, time, urllib.error, urllib.request

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
import _scratch, _instance, _env
tmp = _scratch.mkdtemp(prefix="vmjobs-"); T = pathlib.Path(tmp)
fails = []; ran = []


def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:500]}" if got is not None else ""))


_env.write(tmp, _instance.apply(_instance.base_toml(), owner=True), rulebook=False, rules=False, timezone=None)
HOME = T / "home"; HOME.mkdir()
os.environ.update(HOME=str(HOME))
for k in ("STACKSHOT_URL", "STACKSHOT_CLIENT_PASS", "BOARD_MCP_CONFIG"): os.environ.pop(k, None)
for d in ("store", "state", "secrets", "fleet", "bin"): (T / d).mkdir(exist_ok=True)

SYSTEM, TEXT, RESULT = "system-mark-7f3a", "text-mark-9c1b @/etc/hostname", "result-mark-4d2e"
SEEN = T / "claude-seen.json"
FAKE = T / "bin/claude"
FAKE.write_text(f"""#!{sys.executable}
import json, os, sys
json.dump({{"argv": sys.argv[1:], "env": sorted(os.environ), "cwd": os.getcwd(), "files": os.listdir(), "stdin": sys.stdin.read()}}, open({str(SEEN)!r}, "w"))
print(json.dumps({{"result": {RESULT!r}, "usage": {{"input_tokens": 3, "note": "x"}}}}))
""")
FAKE.chmod(0o755)
os.environ["PATH"] = f"{T / 'bin'}{os.pathsep}{os.environ['PATH']}"

import uvicorn
from stackshot.core import config as _cfg
from stackshot.core import vm_jobs as _vmjobs
from stackshot.web import server
from stackshot.router import router
from stackshot.service import job_alert as _jobalert, vm_jobs as _svc
from stackshot.fleet import client

sock = uvicorn.Server(uvicorn.Config(server.mcp.http_app(), host="127.0.0.1", port=0, log_level="critical"))
thread = threading.Thread(target=sock.run, daemon=True); thread.start()
for _ in range(400):
    if sock.started: break
    time.sleep(0.05)
assert sock.started
URL = f"http://127.0.0.1:{sock.servers[0].sockets[0].getsockname()[1]}"
client.mint("job-box"); client.mint("other-box")
VM, OTHER = ((T / "secrets/client-tokens" / f"{n}.token").read_text().strip() for n in ("job-box", "other-box"))
ADDR = "192.0.2.10"


def call(path, body, token=VM, peer=ADDR):
    h = {"Content-Type": "application/json", **({"Authorization": "Bearer " + token} if token else {}), **({"X-Forwarded-For": peer} if peer else {})}
    req = urllib.request.Request(f"{URL}/client/{path}", data=json.dumps(body).encode(), method="POST", headers=h)
    try:
        with urllib.request.urlopen(req, timeout=60) as r: return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        try: return e.code, json.loads(e.read())
        except ValueError: return e.code, None


def jobs(wait=10, **kw):
    st, d = call("jobs", {"wait": wait}, **kw)
    return d["jobs"] if st == 200 else st


def asking(timeout=20.0, message=TEXT, **kw):
    """run_call in a thread -> (thread, the list its answer lands in)."""
    got = []
    t = threading.Thread(target=lambda: got.append(router.run_call(message, SYSTEM, model_name="haiku", timeout=timeout, **kw)), daemon=True)
    t.start()
    return t, got


def files():
    d = T / "state/vm_jobs"
    return sorted(p.relative_to(d).as_posix() for p in d.glob("*/*")) if d.is_dir() else []


LOG = io.StringIO()
with contextlib.redirect_stderr(LOG):
    # ---- the switch off: the command is started here, as before
    check("the shipped example leaves the switch off", _vmjobs.enabled() is False and _cfg.get("vm_jobs", "machine") == "")
    _cfg.CFG.setdefault("router", {}).update(command=str(FAKE), login_shell=False)
    res = router.run_call(TEXT, SYSTEM, model_name="haiku")
    check("off: run_call runs the command here", res["status"] == "ok" and res["text"] == RESULT and json.loads(SEEN.read_text())["stdin"] == TEXT, res)
    check("off: nothing is queued", files() == [], files())
    check("off: a machine no config names is refused", jobs(0) == 403)

    # ---- who is refused
    _cfg.CFG["vm_jobs"] = {"model": True, "machine": "job-box", "addresses": [ADDR]}
    t, got = asking()
    for path, body in (("jobs", {"wait": 0}), ("job-result", {"id": "0" * 32, "ok": False, "error": "failed"})):
        check(f"{path}: no token is 401", call(path, body, token=None)[0] == 401)
        check(f"{path}: another machine is 403", call(path, body, token=OTHER)[0] == 403)
        check(f"{path}: another address is 403", call(path, body, peer="192.0.2.11")[0] == 403)
        check(f"{path}: loopback is 403", call(path, body, peer=None)[0] == 403)
    _cfg.CFG["vm_jobs"]["addresses"] = ["127.0.0.1"]
    check("a loopback address in the config admits nobody", jobs(0, peer=None) == 403)
    _cfg.CFG["vm_jobs"]["addresses"] = [ADDR]

    # ---- handed out once, answered once
    handed = []
    polls = [threading.Thread(target=lambda: handed.extend(jobs(3)), daemon=True) for _ in range(2)]
    for p in polls: p.start()
    for p in polls: p.join(30)
    check("once: two polls get the one job once", len(handed) == 1, handed)
    job = handed[0]
    check("the job is the model verb with its args", job["verb"] == "model" and job["args"] == {"system": SYSTEM, "text": TEXT, "model": "haiku"} and 0 < job["expires"] - time.time() <= 20, job)
    check("a bad answer body is 400", call("job-result", {"id": job["id"], "ok": False, "error": "no-such-word"})[0] == 400)
    st, d = call("job-result", {"id": job["id"], "ok": True, "result": {"text": RESULT, "usage": {"output_tokens": 5}}})
    t.join(30)
    check("answered: the caller gets the text and usage", st == 200 and d == {"ok": True} and got and got[0]["status"] == "ok" and got[0]["text"] == RESULT and got[0]["usage"] == {"output_tokens": 5}, (st, got))
    check("a second answer is 410", call("job-result", {"id": job["id"], "ok": True, "result": {"text": "x"}})[0] == 410)
    check("an unknown id is 410", call("job-result", {"id": "../../x", "ok": False, "error": "failed"})[0] == 410)
    check("answered: no file is left", files() == [], files())
    for word, status in (("failed", "error"), ("unavailable", "spawn"), ("timeout", "timeout")):
        t, got = asking()
        call("job-result", {"id": jobs()[0]["id"], "ok": False, "error": word})
        t.join(30)
        check(f"the VM's {word} is run_call's {status}", got and got[0]["status"] == status, got)
    t, got = asking(timeout=600)
    held = jobs()[0]
    check("a caller waits at most 120 s", held["expires"] - time.time() <= 120, held["expires"] - time.time())
    call("job-result", {"id": held["id"], "ok": False, "error": "failed"}); t.join(30)
    res = router.run_call("x" * (_vmjobs.TEXT_MAX + 1), SYSTEM)
    check("a text over the cap is not queued", res["status"] == "error" and files() == [], res)

    # ---- no answer, the event loop
    t, got = asking(timeout=1.5)
    late = jobs()[0]
    t.join(30)
    check("taken and not answered: a timed-out call", got and got[0]["status"] == "timeout" and got[0]["text"] == "", got)
    check("a late answer is 410", call("job-result", {"id": late["id"], "ok": True, "result": {"text": RESULT}})[0] == 410)

    async def on_loop():
        t0 = time.monotonic()
        return router.run_call(TEXT, SYSTEM, timeout=20), time.monotonic() - t0
    res, took = asyncio.run(on_loop())
    check("on an event loop: fails at once, nothing queued", res["status"] == "spawn" and took < 1 and files() == [], (res, took))

    # ---- the alert
    told = []
    _jobalert._jobalert_failed_post = lambda m, b: (told.append(("failed", b["unit"])), (200, {}))[1]
    _jobalert._jobalert_ok_post = lambda m, b: (told.append(("ok", b["unit"])), (200, {}))[1]
    _svc.queue_tick()
    check("alert: a job the VM took raises none", ("failed", "vm-jobs") not in told, told)
    told.clear()
    res = router.run_call(TEXT, SYSTEM, timeout=1)
    check("unfetched: the call fails as one that never started", res["status"] == "spawn" and files() == [], res)
    _svc.queue_tick(); _svc.queue_tick()
    check("alert: an unfetched job raises it once", told == [("failed", "vm-jobs")], told)
    told.clear()
    t, got = asking()
    call("job-result", {"id": jobs()[0]["id"], "ok": False, "error": "failed"}); t.join(30)
    _svc.queue_tick()
    check("alert: a taken job closes it", told == [("ok", "vm-jobs")], told)

    # ---- the worker
    spec = importlib.util.spec_from_file_location("vm_worker", os.path.join(STACK, "client/vm_jobs.py"))
    worker = importlib.util.module_from_spec(spec); spec.loader.exec_module(worker)
    worker._client.post = lambda what, body, timeout=20.0: call(what, body)
    os.environ["ANTHROPIC_API_KEY"] = "not-a-key"
    SEEN.unlink()
    t, got = asking()
    for _ in range(200):
        if any(f.startswith("queue/") for f in files()): break
        time.sleep(0.05)
    rc = worker.main(["--once"])
    t.join(30)
    check("worker: the caller gets claude's answer", rc == 0 and got and got[0]["status"] == "ok" and got[0]["text"] == RESULT and got[0]["usage"] == {"input_tokens": 3}, (rc, got))
    seen = json.loads(SEEN.read_text()) if SEEN.exists() else {"argv": [], "env": [], "cwd": "", "files": None, "stdin": ""}
    a = seen["argv"]
    check("worker: claude gets no tool and no MCP server", "--tools" in a and a[a.index("--tools") + 1] == "" and "--strict-mcp-config" in a and "--safe-mode" in a and "--mcp-config" not in a, a)
    check("worker: the text goes on stdin, the system prompt as one argument", seen["stdin"] == TEXT and a[a.index("--system-prompt") + 1:] == [SYSTEM] if a else False, seen)
    check("worker: an empty directory, no key, no attachments", seen["files"] == [] and "ANTHROPIC_API_KEY" not in seen["env"] and "CLAUDE_CODE_DISABLE_ATTACHMENTS" in seen["env"] and not os.path.exists(seen["cwd"]), seen)
    check("worker: bad arguments start nothing", worker.run_model({"system": "s", "text": "t", "model": "A B"}, 5) == ("bad_args", {}))

    # ---- a failed model call says why, never with the job's text
    FAKE.write_text(f"""#!{sys.executable}
import sys
text = sys.stdin.read()
sys.stderr.write("Not logged in\\n" if "QUOTE" not in text else "cannot read " + text + "\\n")
sys.exit(1)
""")
    for label, message, want in (("the CLI's words reach the caller", TEXT, "Not logged in"), ("a reason that quotes the job is withheld", "QUOTE " + TEXT, "withheld")):
        t, got = asking(message=message)
        for _ in range(200):
            if any(f.startswith("queue/") for f in files()): break
            time.sleep(0.05)
        worker.main(["--once"]); t.join(30)
        check(label, got and got[0]["status"] == "error" and want in got[0]["note"] and "text-mark" not in got[0]["note"], got)

    # ---- half-written files hold text: the sweep removes them
    left = [T / "state/vm_jobs" / d / n for d, n in (("queue", ".a.json.1.tmp"), ("out", ".b.json.1.tmp"), ("out", "c.claim"), ("done", ".d.staged.1.tmp"))]
    for p in left:
        p.write_text("{}"); os.utime(p, (time.time() - 300,) * 2)
    _vmjobs.sweep()
    check("sweep: no half-written file is left", not [p for p in left if p.exists()], [p.name for p in left if p.exists()])

    # ---- an answer is accepted exactly when it is read
    real_put = _vmjobs._put
    def slow_put(path, doc):
        if path.parent.name != "queue": time.sleep(2.0)
        real_put(path, doc)
    t, got = asking(timeout=1.5)
    job = jobs()[0]
    _vmjobs._put = slow_put
    st, _ = call("job-result", {"id": job["id"], "ok": True, "result": {"text": RESULT}})
    _vmjobs._put = real_put
    t.join(30)
    check("an answer the caller no longer reads is 410", got and (st, got[0]["status"]) in ((410, "timeout"), (200, "ok")), (st, got))

    # ---- the VM's clock is not asked: a job's time is its ttl
    ran_jobs, sent = [], []
    real_run, real_post = worker.run_model, worker._client.post
    worker.run_model = lambda args, limit: (ran_jobs.append(limit), ("", {"text": "", "usage": {}}))[1]
    worker._client.post = lambda what, body, timeout=20.0: (sent.append(body), (200, {}))[1]
    worker.run_job({"id": "1" * 32, "verb": "model", "args": {}, "expires": time.time() - 3600, "ttl": 30})
    check("a VM clock ahead does not drop a fresh job", len(ran_jobs) == 1 and 25 < ran_jobs[0] <= 30, (ran_jobs, sent))
    before = len(ran_jobs)
    worker.run_job({"id": "2" * 32, "verb": "model", "args": {}, "expires": time.time() + 3600, "ttl": 0})
    check("a VM clock behind does not run a stale job", len(ran_jobs) == before, ran_jobs)
    worker.run_model, worker._client.post = real_run, real_post

sock.should_exit = True; thread.join(10)

# ---- no text in a log line or a file of the server
log = LOG.getvalue()
ours = [ln for ln in log.splitlines() if ln.startswith("vm-jobs: id=")]
check("log: a line with id, verb, VM, duration, outcome and bytes", any("verb=model" in ln and "vm=job-box" in ln and "duration=" in ln and "outcome=ok" in ln and "bytes_in=" in ln for ln in ours), ours[:3])
kept = log + "".join(p.read_text(errors="replace") for p in (T / "state").rglob("*") if p.is_file())
check("log: no system prompt, text or result", not [m for m in ("system-mark", "text-mark", "result-mark") if m in kept])

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
