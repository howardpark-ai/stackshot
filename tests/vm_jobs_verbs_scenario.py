"""Scenario test for the fleet tool's calls as VM jobs ([vm_jobs] sala: delivered, spawn-lead, sessions): the server side (anchors.sala_rows, sala_delivered, the `said` refusal) and client/vm_jobs.py, through
a real server on a loopback port, with a fake `sala` and `claude`. No network. The server sends no spawn-lead: autospawn_scenario, section 9.

    tests/run-suite vm_jobs_verbs       -> exit 0 / 1"""
import contextlib, io, json, os, pathlib, sys, threading, time, urllib.error, urllib.request

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK); sys.path.insert(0, os.path.join(STACK, "client"))
import _scratch, _instance, _env
tmp = _scratch.mkdtemp(prefix="vmverbs-"); T = pathlib.Path(tmp)
fails = []; ran = []


def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:500]}" if got is not None else ""))


_env.write(tmp, _instance.apply(_instance.base_toml(), owner=True), rulebook=False, rules=False, timezone=None)
HOME = T / "home"; HOME.mkdir()
os.environ.update(HOME=str(HOME))
for k in ("STACKSHOT_URL", "STACKSHOT_CLIENT_PASS", "BOARD_MCP_CONFIG", "XDG_STATE_HOME"): os.environ.pop(k, None)
for d in ("store", "state", "secrets", "fleet", "links", "sal/bin", "sal/.git/objects", "sal/.git/refs"): (T / d).mkdir(parents=True, exist_ok=True)
HEAD = "a1" * 20
(T / "sal/.git/HEAD").write_text(HEAD + "\n")
CALLS = T / "calls.jsonl"
SALA = T / "sal/bin/sala"
SALA.write_text(f"""#!{sys.executable}
import json, sys, time
a = sys.argv[1:]
open({str(CALLS)!r}, "a").write(json.dumps(a) + "\\n")
if a[:1] == ["sessions"]:
    print(json.dumps({{"schema": 1, "sessions": [{{"name": "one", "id": "0a1b2c3d-0000-4000-8000-000000000001", "aliases": ["old"], "state": "live", "role": "back", "cwd": "/SECRET-CWD"}}, {{"name": "two", "state": "left"}}, {{"name": "three", "state": "live", "id": "--not an id"}}]}}))
elif a[:2] == ["chat", "delivered"]:
    if a[3] == "slow": time.sleep(30)
    print(json.dumps({{a[-1]: {{"state": "drawn", "reply": "SECRET-REPLY"}}}}))
elif "refused" in a:
    sys.exit(10)
else:
    print("queued op 7: salamander spawn lead-2 --project p")
""")
CLAUDE = T / "sal/bin/claude"
CLAUDE.write_text(f"""#!{sys.executable}
import json, sys
sys.stdin.read(); print(json.dumps({{"result": "ok", "usage": {{}}}}))
""")
SALA.chmod(0o700); CLAUDE.chmod(0o700)
os.environ.update(STACKSHOT_SALA=str(SALA), PATH=f"{T / 'sal/bin'}{os.pathsep}{os.environ['PATH']}")

import uvicorn
from stackshot.core import config as _cfg, vm_jobs as _vmjobs
from stackshot.web import server
from stackshot.anchors import anchors as _anc
from stackshot.service import gates as _gates, released_live as _rlive
from stackshot.fleet import client
import vm_jobs as worker

sock = uvicorn.Server(uvicorn.Config(server.mcp.http_app(), host="127.0.0.1", port=0, log_level="critical"))
thread = threading.Thread(target=sock.run, daemon=True); thread.start()
for _ in range(400):
    if sock.started: break
    time.sleep(0.05)
assert sock.started
URL = f"http://127.0.0.1:{sock.servers[0].sockets[0].getsockname()[1]}"
client.mint("job-box")
TOKEN = (T / "secrets/client-tokens/job-box.token").read_text().strip()
POSTS = []


def post(what, body, timeout=20.0):
    POSTS.append((what, body))
    h = {"Content-Type": "application/json", "Authorization": "Bearer " + TOKEN, "X-Forwarded-For": "192.0.2.10"}
    req = urllib.request.Request(f"{URL}/client/{what}", data=json.dumps(body).encode(), method="POST", headers=h)
    try:
        with urllib.request.urlopen(req, timeout=60) as r: return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e: return e.code, None


worker._client.post = post
_cfg.CFG["vm_jobs"] = {"sala": True, "machine": "job-box", "addresses": ["192.0.2.10"]}
_cfg.CFG.setdefault("client", {})["session_links"] = str(T / "links")
VM_ON = threading.Event(); VM_ON.set()
STOP = threading.Event()


def vm():
    while not STOP.is_set():
        if not VM_ON.wait(0.1): continue
        for job in worker.poll(1) or []:
            threading.Thread(target=worker.run_job, args=(job, time.monotonic()), daemon=True).start()


def calls():
    return [json.loads(ln) for ln in CALLS.read_text().splitlines()] if CALLS.exists() else []


LOG = io.StringIO()
loop = threading.Thread(target=vm, daemon=True)
with contextlib.redirect_stderr(LOG):
    loop.start()
    # ---- sessions
    rows = _anc.sala_rows()
    check("sessions: the live rows, the id kept when it is one",
          rows == [{"name": "one", "aliases": ["old"], "role": "back", "state": "live", "id": "0a1b2c3d-0000-4000-8000-000000000001"}, {"name": "three", "aliases": [], "role": None, "state": "live"}], rows)
    check("sessions: the server's reading of them", _anc.sala_live() == {"one", "old", "three"} and _anc.ids_of(rows)["old"] == "0a1b2c3d-0000-4000-8000-000000000001")
    check("the poll names salamander's commit", any(b.get("salamander_commit") == HEAD for w, b in POSTS if w == "jobs"), POSTS[:2])
    n = len(calls())
    check("sessions: a fresh copy asks nothing", _anc.sala_rows() == rows and len(calls()) == n)
    # ---- delivered
    got = _anc.sala_delivered("one", ["m-0123abcd"])
    check("delivered: the state alone", got == ({"m-0123abcd": {"state": "drawn", "reply": None, "drawn_at": None}}, ""), got)
    check("delivered: the server's argv", calls()[-1] == ["chat", "delivered", "--session", "one", "--json", "m-0123abcd"], calls()[-1])
    # ---- hostile args, unknown verbs, the spawn run once
    before = len(calls())
    spawn = {"item": "sample#12", "project": "projects/p", "lead": "lead"}
    hostile = [("delivered", {"session": "--all", "id": "m-0123abcd"}), ("delivered", {"session": "a;touch x", "id": "m-0123abcd"}), ("delivered", {"session": "a", "id": "m-0123abcd\n--x"}),
               ("delivered", {"session": "a", "id": "m-0123abcd", "more": "x"}), ("delivered", {"session": ["a"], "id": "m-0123abcd"}), ("delivered", {}),
               ("spawn-lead", {**spawn, "item": "sample#1 --words"}), ("spawn-lead", {**spawn, "project": "--words"}), ("spawn-lead", {**spawn, "lead": "$(id)"}), ("sessions", {"all": True})]
    for i, (verb, args) in enumerate(hostile):
        status, _result, note = _vmjobs.ask(verb, args, 10)
        check(f"hostile {i}: bad_args, nothing run", status == "error" and "bad_args" in note and len(calls()) == before, (status, note))
    for verb in ("said", "sh"):
        status, _result, note = _vmjobs.ask(verb, {}, 10)
        check(f"unknown verb {verb}: refused", status == "spawn" and "unavailable" in note and len(calls()) == before, (status, note))
    status, result, note = _vmjobs.ask("spawn-lead", spawn, 10)
    check("spawn: code and name", result == {"code": 0, "name": "lead-2"}, (status, result, note))
    status, result, note = _vmjobs.ask("spawn-lead", {**spawn, "lead": "refused"}, 10)
    check("spawn: a refusal is its code", result == {"code": 10, "name": ""}, (status, result, note))
    before = len(calls())
    job = {"id": "3" * 32, "verb": "spawn-lead", "args": spawn, "ttl": 30}
    worker.run_job(job); worker.run_job(job)      # the id is on disk, as after a restart
    check("spawn: a job id runs once", len(calls()) == before + 1, calls()[before:])
    # ---- a slow verb does not hold a model call
    slow = [threading.Thread(target=_vmjobs.ask, args=("delivered", {"session": "slow", "id": "m-0123abcd"}, 4), daemon=True) for _ in range(6)]
    for t in slow: t.start()
    time.sleep(1.0)
    t0 = time.monotonic()
    out = _vmjobs.call({}, "text", "system", "haiku", 10)
    check("a model call does not wait for slow verbs", out["status"] == "ok" and time.monotonic() - t0 < 3, (out, time.monotonic() - t0))
    for t in slow: t.join(10)
    got = _anc.sala_delivered("slow", ["m-0123abcd"], 4.0)
    check("a slow session: the VM's timeout is read in time", got == (None, "sala chat delivered: vm job: timeout"), got)
    got = _anc.sala_delivered("one", ["m-0123abcd"], 5.0)
    check("a slow session does not stop the next delivered", got[0] is not None, got)
    # ---- no answer
    VM_ON.clear(); time.sleep(1.5)
    (T / "state/vm_jobs/sessions.json").write_text(json.dumps({"at": time.time() - 60, "rows": rows}))
    check("no answer: the last copy stands", _anc.sala_rows(1.0) == rows)
    time.sleep(1.5)
    (T / "state/vm_jobs/sessions.json").write_text(json.dumps({"at": time.time() - 600, "rows": rows}))
    check("no answer and an old copy: unknown, not an empty list", _anc.sala_rows(1.0) is None and _anc.sala_live(1.0) is None)
    got = _anc.sala_delivered("one", ["m-0123abcd"], 1.0)
    check("no answer: delivered is unreadable, so the item stays open", got[0] is None and "vm job" in got[1], got)
    t0 = time.monotonic()
    got = _anc.sala_delivered("one", ["m-0123abcd"], 5.0)
    check("no answer: delivered is not waited for again at once", got[0] is None and "not asked" in got[1] and time.monotonic() - t0 < 1, (got, time.monotonic() - t0))
    # ---- said
    for label, said in (("plain text", "please ship the thing today"), ("a list", [{"tag": "Acked-by", "quote": "please ship the thing today", "msg": "0" * 8 + "-0000-4000-8000-" + "0" * 12}])):
        try:
            _gates.gate_said(said, "one", "one")
            refusal = ""
        except Exception as e:  # noqa: BLE001
            refusal = str(e)
        check(f"said as {label}: refused, naming the way that works", "is gone" in refusal and "answers on the item" in refusal, refusal)
    STOP.set(); VM_ON.set(); loop.join(10)
    # ---- released-live: with the switch on, a checkout on another machine is not asked over ssh
    SSH = T / "sal/bin/ssh"
    SSH.write_text(f"#!/bin/sh\ntouch {T / 'ssh-ran'}\nexit 255\n"); SSH.chmod(0o700)
    _cfg.CFG["released"] = {"repos": {"example-owner/salamander": {"checkout": "/srv/x", "ssh": "agents-host"}}}
    said_live = _rlive.foreign_live("example-owner/salamander", "a" * 40)
    check("released: no ssh, and not read as live", "cannot be read" in said_live and _rlive.foreign_prs("example-owner/salamander") == ("", {}) and not (T / "ssh-ran").exists(), said_live)
    # ---- the switch off: sala here, as before
    _cfg.CFG["vm_jobs"] = {}
    n, m = len(calls()), len(POSTS)
    check("off: sala is run here", [r["name"] for r in _anc.sala_rows()] == ["one", "two", "three"] and len(calls()) == n + 1 and len(POSTS) == m)

sock.should_exit = True; thread.join(10)
said = LOG.getvalue()
check("no args or results in the log", not [w for w in ("SECRET", "m-0123abcd", "projects/p", "sample#12", "lead-2", "touch x") if w in said], said[-1500:])
if fails: print(said[-2000:])
print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
