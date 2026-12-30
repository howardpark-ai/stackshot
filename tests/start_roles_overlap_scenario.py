"""Scenario test for the start's roles.json step (web/server.py `_start_background`): the slow read of roles.json and projects.json (`sala sessions --json`, over ssh when the agents live on another box) runs
beside the migration, hand-off and wake passes instead of before them, and is waited for before the runner starts.

Fixture data, no network, no real sala, no server socket. `_roles_sync_safe` is replaced by a function that takes a second; the passes after it note whether it was still running when they ran.

  1  overlap     the first pass after the roles step (the migrations) runs while the roles step is still running: the start does not wait for it there
  2  before_run  when the runner starts, the roles step has ended (its result is on disk before the runner, the publish timer and the first request), and the start returns normally
  3  total       the whole start takes less than the passes and the roles step added together (the step's second is spent beside the passes, not before them)
  4  failure     a roles step that raises does not end the start (the real `_roles_sync_safe` catches its own errors; the thread reports one it did not and goes on)
  5  order       the project-id stamp still runs before the roles step, and the roles step starts before the migrations
  6  late        the close marks and nested steps passes do not run in the start; they run, in that order, in a thread once the server's lifespan reports its startup complete
                 (and the hand-off repair still runs in the start, before the wake pass), and a pass that raises does not stop the other; the first draw is called there too

    tests/run-suite start_roles_overlap        → exit 0 / 1"""
import json, os, pathlib, re, socket, subprocess, sys, threading, time
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _env
tmp = _scratch.mkdtemp(prefix="startroles-"); T = pathlib.Path(tmp)
toml = _instance.apply(_instance.base_toml(), owner=True)
_env.write(tmp, toml)
for k in ("STACKSHOT_URL", "STACKSHOT_READ_ONLY"): os.environ.pop(k, None)
for d in ("store/a", "fleet/a", "state", "brain/projects"): (T / d).mkdir(parents=True)
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"})); (T / "fleet/a/sessions.json").write_text("{}")
(T / "store/next-id").write_text("10"); (T / "store/anchors.json").write_text("{}")
sys.path.insert(0, STACK)

fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))

from stackshot.web import server

SLOW = 1.0          # s: what the roles step takes
PASS = 0.2          # s: what each pass after it takes (five of them are held, so the passes together take about a second)
events: list = []   # (name, seconds since the start began)
state = {"roles": "idle", "t0": 0.0, "raise": False}
def now(): return round(time.monotonic() - state["t0"], 2)

def fake_roles(**_kw):       # the start passes the early sala read as rows_of=
    events.append(("roles begin", now())); state["roles"] = "running"
    time.sleep(SLOW)
    if state["raise"]:
        state["roles"] = "failed"; events.append(("roles failed", now())); raise RuntimeError("sala unreachable")
    state["roles"] = "done"; events.append(("roles end", now()))

class Stop(Exception): pass

drawn_first = []
def first_draw_stub():       # the start's other callback once the server answers (first_draw_scenario.py is its suite)
    drawn_first.append(1)

def make_pass(name, result=False):
    def f(*a, **k):
        events.append((name, now(), state["roles"])); time.sleep(PASS); return result
    return f

def patch_start():
    """Everything the start does that is not under test is a note and a short wait; the runner's start ends the run, as a start that went on would open threads."""
    saved = {}
    def put(obj, attr, val):
        saved[(obj, attr)] = getattr(obj, attr); setattr(obj, attr, val)
    put(server, "_roles_sync_safe", fake_roles)
    put(server._board_pages, "first_draw", first_draw_stub)
    put(server._wc, "record", lambda *_a, **_k: "")
    put(server._prj, "stamp_registry", make_pass("stamp"))
    put(server._stallsvc, "stall_pause_reload", lambda: None); put(server._stallsvc, "stall_pause_check", lambda: None)
    put(server._wait_fixes, "_wait_alias_check", lambda: None)
    for n in ("_session_ids_pass", "migrate_owner_mover", "_retire_rank_pass", "_close_marks_pass", "_nested_steps_pass"):
        put(server._migrations, n, make_pass(n))
    put(server._migrations, "_mover_backfill_pass", make_pass("_mover_backfill_pass", []))
    put(server._handoff, "handoff_repair_pass", make_pass("handoff_repair_pass"))
    put(server._wakes, "wake_pass", make_pass("wake_pass"))
    put(server._stamp_svc, "_phase_tick", make_pass("_phase_tick"))
    def record_start():
        events.append(("runner start", now(), state["roles"])); raise Stop()
    put(server._runner, "record_server_start", record_start)
    return saved

def unpatch(saved):
    for (obj, attr), v in saved.items(): setattr(obj, attr, v)

def run_start(raises=False):
    server._stopping.AFTER_START.clear(); events.clear(); state.update(roles="idle", raise_=None); state["raise"] = raises
    saved = patch_start(); state["t0"] = time.monotonic(); stopped = False
    try:
        server._start_background()
    except Stop:
        stopped = True
    finally:
        unpatch(saved)
    return stopped, time.monotonic() - state["t0"]

def at(name): return next((e for e in events if e[0] == name), None)

# ---- 1-3. a slow roles step runs beside the passes
stopped, took = run_start()
check("(setup) the start ran its passes and reached the runner", stopped and at("runner start") is not None and at("wake_pass") is not None, events)
m = at("_session_ids_pass")
check("1: the first start pass runs while the roles step is still running", m is not None and m[2] == "running", m)
check("1: …and so does the wake pass (the passes take about a second and the step a second: they are not queued behind it)", at("wake_pass") is not None and at("wake_pass")[2] in ("running", "done"), at("wake_pass"))
r = at("runner start")
check("2: when the runner starts, the roles step has ended", r is not None and r[2] == "done" and at("roles end") is not None and at("roles end")[1] <= r[1], events)
passes = [e for e in events if len(e) == 3 and e[0] not in ("runner start",)]
serial = SLOW + PASS * len(passes)
print(f"start took {took:.2f} s (roles step {SLOW} s, {len(passes)} passes of {PASS} s: {serial:.2f} s one after the other)")
check("3: the start takes less than the roles step and the passes one after the other", took < serial - 0.5, (round(took, 2), round(serial, 2)))

# ---- 6. close marks and nested steps run after the server answers
import asyncio
stopped, took = run_start()
names = [e[0] for e in events]
check("6: the start itself runs neither the close marks nor the nested steps pass", "_close_marks_pass" not in names and "_nested_steps_pass" not in names, names)
check("6: the hand-off repair still runs in the start, before the wake pass", "handoff_repair_pass" in names and names.index("handoff_repair_pass") < names.index("wake_pass"), names)
check("6: three callbacks wait for the server to answer: the late passes, the purge of the saved rows and the first draw", len(server._stopping.AFTER_START) == 3 and server._stopping.AFTER_START[1] is server._kept_rows.start and server._stopping.AFTER_START[-1] is first_draw_stub, server._stopping.AFTER_START)
late = []
def late_pass(name, boom=False):
    def f(*a, **k):
        late.append((name, threading.current_thread().name)); time.sleep(0.1)
        if boom: raise RuntimeError("boom")
        return False
    return f
def serve(startup_complete=True):
    async def app(scope, receive, send):
        if startup_complete: await send({"type": "lifespan.startup.complete"})
    sent = []
    async def send(m): sent.append(m)
    from stackshot.web import stopping
    asyncio.run(stopping.Watch(app)({"type": "lifespan"}, None, send))
    return sent
saved = patch_start()
server._migrations._close_marks_pass = late_pass("close marks", boom=True); server._migrations._nested_steps_pass = late_pass("nested steps")
try:
    server._stopping.AFTER_START.clear(); drawn_first.clear()
    try: server._start_background()
    except Stop: pass
    serve(False); time.sleep(0.3)
    check("6: nothing runs while the startup is not complete", not late, late)
    t = time.monotonic(); serve(); returned = time.monotonic() - t
    check("6: the lifespan's startup message is sent on, and the passes run in a thread, not on the loop", returned < 0.15 and not late or returned < 0.15, returned)
    for _ in range(50):
        if len(late) == 2: break
        time.sleep(0.1)
    check("6: both passes run after the startup, close marks first, in the late-passes thread, and a failure of the first does not stop the second",
          late == [("close marks", "late-passes"), ("nested steps", "late-passes")], late)
    serve()
    time.sleep(0.3)
    check("6: the callbacks run once", len(late) == 2 and drawn_first == [1], (late, drawn_first))
finally:
    unpatch(saved)

# ---- 4. a roles step that raises
stopped, took = run_start(raises=True)
check("4: a roles step that raised does not end the start: the runner is still reached", stopped and at("runner start") is not None and at("roles failed") is not None, events)

# ---- 5. the order of the start: here the roles step outlasts the passes, so the runner can only find it ended if the start waited for it
kept = SLOW, PASS
SLOW, PASS = 3.0, 0.0
try: stopped, took = run_start()
finally: SLOW, PASS = kept
names = [e[0] for e in events]
check("5: the project-id stamp has run before the roles step begins (check 1 holds the step to run beside the migrations)",
      "stamp" in names and "roles begin" in names and names.index("stamp") < names.index("roles begin"), events)
r = at("runner start")
check("5: a roles step that outlasts the passes has ended when the runner starts", stopped and r is not None and r[2] == "done", events)
# the sala read's place in a run of the file itself: the file runs as the program in a child, with the read and the app build swapped for notes of what had happened by then; the build ends the child
PROGRAM = """
import faulthandler, json, runpy, socket, sys
faulthandler.dump_traceback_later(60, exit=True)
stack = sys.argv[1]; sys.path.insert(0, stack)
from stackshot.anchors import anchors
from stackshot.core import config
from stackshot.web import wiring
seen = []
def port_held():
    s = config.CFG["server"]
    with socket.socket() as probe:
        try: probe.bind((s["host"], int(s["port"])))
        except OSError: return True
        return False
def sala_read(*a, **k):
    seen.append(["sala read", port_held()])
    return lambda: None
def app_build():
    seen.append(["app build", port_held()]); print("SEEN " + json.dumps(seen)); sys.exit(0)
anchors.sala_rows_later, wiring.build = sala_read, app_build
runpy.run_path(stack + "/stackshot/web/server.py", run_name="__main__")
"""
def run_program(**env):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]
    text, n = re.subn(r'(?m)^(\[server\]\n(?:(?!\[).*\n)*?port = )\d+', rf'\g<1>{port}', (T / "stackshot.toml").read_text(encoding="utf-8")); assert n == 1, "port"
    (T / "program.toml").write_text(text, encoding="utf-8")
    done = subprocess.run([sys.executable, "-c", PROGRAM, STACK], env={**os.environ, "STACKSHOT_CONFIG": f"{tmp}/program.toml", **env}, capture_output=True, text=True, timeout=300)
    line = next((l for l in done.stdout.splitlines() if l.startswith("SEEN ")), None)
    return json.loads(line[5:]) if line else (done.returncode, done.stderr[-600:])
got = run_program()
check("6: the sala read begins in the run of the file itself, after the port is taken and before the app build", got == [["sala read", True], ["app build", True]], got)
got = run_program(STACKSHOT_READ_ONLY="1")
check("6: …and not on a standby copy", got == [["app build", True]], got)

print(f"start_roles_overlap: {len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
