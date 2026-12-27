"""The test hosts' slots under the CI runners (web/slots.py, web/ui/slots.py), from a made-up record in a temp folder: only allowed words reach the cache and the
page, a run whose process is gone is not counted, and a record that cannot be read is told as such, never as no slot in use.

    tests/run-suite runners_slots     -> exit 0 / 1"""
import json, logging, os, pathlib, shutil, subprocess, sys, time
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="runnersslots-"); T = pathlib.Path(tmp)
(T / "stackshot.toml").write_text(_instance.apply(pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8")), encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off"); os.environ.pop("STACKSHOT_URL", None)
sys.path.insert(0, STACK); logging.disable(logging.INFO)

from stackshot.core import config as C
from stackshot.web import runners as R, slots as S
from stackshot.web.ui import runners as R2, slots as U

fails = []
def check(name, cond, got=None):
    print(("ok   " if cond else "FAIL ") + name + ("" if cond or got is None else f": {str(got)[:900]}"))
    if not cond: fails.append(name)

T0 = float(int(time.time())); CLOCK = [T0]
S.clock = lambda: CLOCK[0]
D = T / "state" / "slots"
conf = C.CFG.setdefault("runners", {})

def put(name, **d):
    (D / name).write_text(json.dumps(d) if d else "", encoding="utf-8")

def reread(after=S.EVERY_S):
    CLOCK[0] += after; S.tick()
    return U.panel_html()

def fresh():
    shutil.rmtree(D, ignore_errors=True); D.mkdir(parents=True); S.reset()

# ---- off by default -------------------------------------------------------------------------------------------------
S.tick()
check("no test_slots_dir: no panel and no reading", S.view() is None and U.panel_html() == "")

# ---- what a command is cut down to ----------------------------------------------------------------------------------
for said, kept in (
        ("tests/run-suite runners_slots", "run-suite runners_slots"),
        ("/srv/work/tests/run-suite board_404 --token ghp_abcdefghij0123456789", "run-suite board_404"),
        ("uv run --with pytest python -m pytest tests/test_login.py -q", "uv run pytest python pytest"),
        ("uv run pytest tests/test_login.py", "uv run pytest test_login.py"),
        ("bash -c 'curl -H Authorization:Bearer 0123abc https://x.example'", "bash"),
        ("TOKEN=s3cret make build", "make build"),
        ("deploy.sh hunter2", ""),
        ("run-suite AbC123xyz", "run-suite"),
        ("run-suite a1b2c3d4e5f6", "run-suite"),
        ("run.sh sk-proj-0000", "run.sh"),
        ("made-up-repo: run-suite", "made-up-repo: run-suite"),
        ("made-up-repo: command", "made-up-repo: command"),
        ("made-up-repo: hunter2", ""),
        ("Qz81kLm0PdX: pytest", "pytest"),
        (None, ""), (["pytest"], "")):
    check(f"label {said!r} -> {kept!r}", S.safe_label(said) == kept, S.safe_label(said))

# ---- a record with running and waiting runs -------------------------------------------------------------------------
conf["test_slots_dir"] = str(D); fresh()
check("before the first read the panel says so", "not read yet" in U.panel_html(), U.panel_html())
dead = subprocess.Popen(["true"]); dead.wait()
SECRET = "Zx9Qm4Tk7Lp2Vb8Nc5Rd1Wf6Hj3Gs0"
put("test-host-a.total", **{"total": 7, "host": "test-host-a"})
put("r1.json", session="made-up-builder", label=f"tests/run-suite board_demo --key {SECRET} {SECRET}", host="user@test-host-a", state="running", queued_at=T0 - 200, started_at=T0 - 125, pid=os.getpid(), extra={"argv": SECRET})
put("r2.json", session=SECRET.lower() + "-" + "x" * 40, label="pytest tests/test_demo.py", host="test-host-a", state="waiting", queued_at=T0 - 40, pid=os.getpid())
put("r3.json", session="gone-builder", label="make test", host="test-host-a", state="running", started_at=T0 - 10, pid=dead.pid)
put("r4.json", session="done-builder", host="test-host-a", state="done", started_at=T0 - 10, pid=os.getpid())
put("r5.json", host="test-host-a")                       # fields missing: no state, no start: it waits
put(".r6.json.tmp", session="half-written")
html = reread()
cache = repr(S._CACHE)
check("no argument value reaches the cache or the page", SECRET not in cache and SECRET not in html and SECRET.lower() not in cache and SECRET.lower() not in html, cache)
h = S.view()["hosts"].get("test-host-a", {})
check("one run holds a slot, two wait; the dead and the finished are left out", len(h.get("running", [])) == 1 and len(h.get("waiting", [])) == 2, h)
check("slots in use out of the total read from the record", "1 of 7 slots in use" in html and "2 waiting" in html, html)
check("the session, the cut-down command and its length are shown", "made-up-builder" in html and "run-suite board_demo" in html and f'data-since="{int(T0 - 125)}">2m' in html, html)
check("missing fields are said", "session not recorded" in html and "command not shown" in html, html)
check("the explanation opens on a click alone", 'data-xp="runners-slots" data-xp-click' in html, html)

# ---- a second host, and the total's shapes --------------------------------------------------------------------------
put("totals.json", **{"test-host-b": 3})
check("a host with a total and no run: 0 of it in use", "0 of 3 slots in use" in reread() and "no runs" in U.panel_html(), U.panel_html())
(D.parent / "test-host-c.total").write_text("12\n")
check("a bare number beside the folder is read, host from the name", "0 of 12 slots in use" in reread(), S.view()["hosts"])
(D.parent / "test-host-c.total").unlink()
put("totals.json", totals={"test-host-b": True})
check("a total that is no number is not a total", "test-host-b" not in reread(), S.view()["hosts"])

# ---- the test runner's own shapes: totals by host with the long runs' share, times in UTC with a Z, a label of repository and tool ----
fresh(); put("totals.json", **{"test-host-a": {"slots": 7, "long_slots": 5}, "test-host-b": {"slots": 2, "long_slots": 2}})
iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(T0 - 90))
put("20260101T000000Z-0a1b2c3d.json", session="made-up-builder", label="made-up-repo: pytest", host="test-host-a", state="running", queued_at=iso, started_at=iso, pid=os.getpid())
put("20260101T000001Z-0a1b2c3e.json", session="made-up-builder", label="made-up-repo: command", host="test-host-a", state="waiting", queued_at=iso, started_at=None, pid=os.getpid())
(D / "tmp1234.tmp").write_text("{")
html = reread()
check("totals per host and each run's repository and tool", "1 of 7 slots in use" in html and "0 of 2 slots in use" in html and "1 waiting" in html and "made-up-repo: pytest" in html and "made-up-repo: command" in html, html)
check("the times with a Z are read", [r["since"] for r in S.view()["hosts"]["test-host-a"]["running"]] == [T0 - 90], S.view())

# ---- never 0 when it cannot be read ---------------------------------------------------------------------------------
fresh(); put("test-host-a.total", total=7, host="test-host-a"); (D / "r1.json").write_text("{half", encoding="utf-8")
html = reread()
check("a record that does not parse: the count is not given as 0", "0 of 7" not in html and "not readable" in html and "could not be read: 1" in html, html)
fresh(); put("r1.json", host="test-host-a", state="running", started_at=T0, pid=os.getpid())
html = reread()
check("no total: said as not readable", "1 slots in use, total not readable" in html, html)
fresh(); html = reread()
check("an empty folder: not readable, no figure", "Test slots are not readable." in html and "slots in use" not in html, html)
put("test-host-a.total", total=7, host="test-host-a"); reread()
good = CLOCK[0]
shutil.rmtree(D); html = reread(120)
check("the folder gone: not readable, with the age of the last good read", "Test slots are not readable." in html and f'data-since="{int(good)}">2m' in html and "0 of" not in html, html)
fresh(); put("test-host-a.total", total=7, host="test-host-a"); reread()
read_at = CLOCK[0]; CLOCK[0] += S.STALE_S + 30; html = U.panel_html()
check("a reading no one renewed is told as old, with its age", "Old reading" in html and f'data-since="{int(read_at)}">2m' in html, html)

# ---- what a folder may hold -----------------------------------------------------------------------------------------
fresh(); os.mkfifo(D / "pipe.json"); (D / "big.json").write_text("x" * (S.MAX_BYTES + 1)); (D / "link.json").symlink_to(T / "elsewhere"); (D / "deep.json").write_text("[" * 9000)
(D / "nan.json").write_text('{"host": "test-host-a", "started_at": NaN, "state": "running", "pid": %d}' % os.getpid())
html = reread()
check("a pipe, an oversized file, a link and a too-deep one are counted bad, none holds the read", S.view()["bad"] == 4 and S.view()["ok"], S.view())
put("old.json", host="test-host-a", state="running"); os.utime(D / "old.json", (T0 - S.NO_PID_MAX_S - 600,) * 2)
reread()
check("a record with no pid is dropped once old", len(S.view()["hosts"]["test-host-a"]["running"]) == 1, S.view()["hosts"])

# ---- on the runners page, from the server's schedule only -----------------------------------------------------------
fresh(); put("test-host-a.total", total=7, host="test-host-a")
conf.update(repos=["example"], owner="example-owner", panel=True)
called = []
keep = (R.refresh_if_due, R._vars_if_due, R.HOSTED)
R.refresh_if_due = R._vars_if_due = lambda: None; R.HOSTED = None
CLOCK[0] += S.EVERY_S; S.reset(); R.tick()
R.refresh_if_due, R._vars_if_due, R.HOSTED = keep
check("the runners' schedule reads the record", "test-host-a" in (S.view() or {}).get("hosts", {}), S.view())
snap = {"ts": CLOCK[0], "runners": [{"box": "box-a", "repo": "example", "name": "box-a-example", "state": "idle", "reason": "", "kind": ""}], "errors": {}, "repos": ["example"], "switch": {}, "failed": []}
page = R2.table_html(snap, CLOCK[0])
check("the panel stands under the runners' table", page.find("Test slots") > page.find('<table class="rtab">') >= 0, page[-1500:])
v1 = R2.version(snap); CLOCK[0] += S.EVERY_S; S.tick(); v2 = R2.version(snap)
put("r1.json", session="made-up-builder", host="test-host-a", state="running", started_at=CLOCK[0], pid=os.getpid()); CLOCK[0] += S.EVERY_S; S.tick()
check("an open page is redrawn when a slot changes, not when only the clock moved", v1 == v2 != R2.version(snap), (v1, v2, R2.version(snap)))

sys.exit(1 if fails else 0)
