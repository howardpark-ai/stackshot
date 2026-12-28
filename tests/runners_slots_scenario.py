"""The test hosts' slots under the CI runners, from a made-up record in a temp folder: the machine that wrote it reads it (fleet/testslots.py) and sends it with its poll
(fleet/puller.py), the server keeps the last reading of each machine (web/slots.py) and draws it (web/ui/slots.py). Only allowed words leave the machine and reach the page, a run whose
process is gone is not counted, and a reading that is old or missing is told as such, never as no slot in use. A token held to its member's own is not listened to.

    tests/run-suite runners_slots     -> exit 0 / 1"""
import hashlib, json, logging, os, pathlib, re, shutil, subprocess, sys, time
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="runnersslots-"); T = pathlib.Path(tmp)
OWNER, MEMBER = "owner@example.test", "second@example.test"
toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1)
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml = (_instance.drop_members(toml) + f'\n[[members]]\nname = "Pat Example"\nadmin = true\nemails = ["{OWNER}"]\n'
        f'\n[[members]]\nname = "Sam Example"\nemails = ["{MEMBER}"]\n')
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n", encoding="utf-8")
os.environ.update(HOME=f"{tmp}/home", STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state/anchor-hub", "brain/projects", "secrets", "touch", "home"): (T / d).mkdir(parents=True)
(T / "store/projects.json").write_text('{"pages": {}}'); (T / "store/next-id").write_text("10"); (T / "store/anchors.json").write_text("{}")
sys.path.insert(0, STACK); logging.disable(logging.WARNING)

from stackshot.core import config as C
from stackshot.fleet import puller as P, testslots as F
from stackshot.web import slots as S
from stackshot.web.ui import runners as R2, slots as U

fails = []
def check(name, cond, got=None):
    print(("ok   " if cond else "FAIL ") + name + ("" if cond or got is None else f": {str(got)[:900]}"))
    if not cond: fails.append(name)

T0 = float(int(time.time())); CLOCK = [T0]
S.clock = lambda: CLOCK[0]
P.time = type("Clock", (), {"time": staticmethod(lambda: CLOCK[0]), "sleep": staticmethod(time.sleep)})
D = T / "state" / "slots"
conf = C.CFG.setdefault("runners", {})

def put(name, **d):
    (D / name).write_text(json.dumps(d) if d else "", encoding="utf-8")

def send(machine="writer-box", after=15.0):
    """The writing machine's poll: what the puller would send, through the server's intake."""
    CLOCK[0] += after
    facts = json.loads(json.dumps(P.slot_facts()))
    if "test_slots" in facts:
        S.receive(machine, facts["test_slots"])
    return facts.get("test_slots")

def reread(after=15.0):
    send(after=after)
    return U.panel_html()

def view_hosts():
    return S.latest()["hosts"]

def fresh():
    shutil.rmtree(D, ignore_errors=True); D.mkdir(parents=True); S.reset()

# ---- off by default -------------------------------------------------------------------------------------------------
check("no test_slots_dir: no panel, and the poll carries nothing", S.latest() is None and U.panel_html() == "" and P.slot_facts() == {})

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
        ("Qz81kLm0PdX: command", ""),
        (None, ""), (["pytest"], "")):
    check(f"label {said!r} -> {kept!r}", F.safe_label(said) == kept, F.safe_label(said))
    check(f"label {said!r}: cut again by the server, it stays", F.safe_label(kept) == kept, F.safe_label(kept))

# ---- a record with running and waiting runs -------------------------------------------------------------------------
conf["test_slots_dir"] = str(D); fresh()
check("before any reading arrives the slots are not readable, with no figure", "Test slots are not readable." in U.panel_html() and "slots in use" not in U.panel_html(), U.panel_html())
dead = subprocess.Popen(["true"]); dead.wait()
SECRET = "Zx9Qm4Tk7Lp2Vb8Nc5Rd1Wf6Hj3Gs0"
put("test-host-a.total", **{"total": 7, "host": "test-host-a"})
put("r1.json", session="made-up-builder", label=f"tests/run-suite board_demo --key {SECRET} {SECRET}", host="user@test-host-a", state="running", queued_at=T0 - 200, started_at=T0 - 125, pid=os.getpid(), extra={"argv": SECRET})
put("r2.json", session=SECRET.lower() + "-" + "x" * 40, label="pytest tests/test_demo.py", host="test-host-a", state="waiting", queued_at=T0 - 40, pid=os.getpid())
put("r3.json", session="gone-builder", label="make test", host="test-host-a", state="running", started_at=T0 - 10, pid=dead.pid)
put("r4.json", session="done-builder", host="test-host-a", state="done", started_at=T0 - 10, pid=os.getpid())
put("r5.json", host="test-host-a")                       # fields missing: no state, no start: it waits
put(".r6.json.tmp", session="half-written")
wire = json.dumps(send())
html = U.panel_html()
cache = wire + repr(S._READINGS)
check("the reading carries its time and only the fields the panel shows", set(json.loads(wire)) == {"at", "ok", "bad", "hosts"} and {k for h in json.loads(wire)["hosts"].values() for r in h["running"] + h["waiting"] for k in r} == {"session", "label", "since"}, wire)
check("no argument value leaves the machine or reaches the cache or the page", SECRET not in cache and SECRET not in html and SECRET.lower() not in cache and SECRET.lower() not in html, cache)
h = view_hosts().get("test-host-a", {})
check("one run holds a slot, two wait; the dead and the finished are left out", len(h.get("running", [])) == 1 and len(h.get("waiting", [])) == 2, h)
plain = re.sub(r'<span class="since" data-since="\d+">([^<]*)</span>', r"\1", html)
check("slots in use out of the total read from the record; the waiting runs are a count with the longest wait", "1 of 7 slots in use" in html and "2 waiting (longest 55s)" in plain, html)
check("only the running run has a row: no waiting run is listed", html.count('<li class="rn ') == 1 and '<li class="rn running">' in html and "uv run pytest" not in html and "test_demo" not in html, html)
check("a host the record says nothing about has no \"?\"", 'data-xp="runners-slots-host-' not in html, html)
check("the session, the cut-down command and its length are shown", "made-up-builder" in html and "run-suite board_demo" in html and f'data-since="{int(T0 - 125)}">2m' in html, html)
put("r7.json", host="test-host-a", state="running", pid=os.getpid()); html = reread()
check("missing fields are said", "session not recorded" in html and "command not shown" in html, html)
check("the explanation opens on a click alone", 'data-xp="runners-slots" data-xp-click' in html, html)

# ---- a second host, and the total's shapes --------------------------------------------------------------------------
put("totals.json", **{"test-host-b": 3})
check("a host with a total and no run: 0 of it in use", "0 of 3 slots in use" in reread() and "no runs" in U.panel_html(), U.panel_html())
(D.parent / "test-host-c.total").write_text("12\n")
check("a bare number beside the folder is read, host from the name", "0 of 12 slots in use" in reread(), S.latest()["hosts"])
(D.parent / "test-host-c.total").unlink()
put("totals.json", totals={"test-host-b": True})
check("a total that is no number is not a total", "test-host-b" not in reread(), S.latest()["hosts"])

# ---- the test runner's own shapes: totals by host with the long runs' share, times in UTC with a Z, a label of repository and tool ----
fresh(); put("totals.json", **{"test-host-a": {"slots": 7, "long_slots": 5}, "test-host-b": {"slots": 2, "long_slots": 2}})
iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(T0 - 90))
put("20260101T000000Z-0a1b2c3d.json", session="made-up-builder", label="made-up-repo: pytest", host="test-host-a", state="running", queued_at=iso, started_at=iso, pid=os.getpid())
put("20260101T000001Z-0a1b2c3e.json", session="made-up-builder", label="made-up-repo: command", host="test-host-a", state="waiting", queued_at=iso, started_at=None, pid=os.getpid())
(D / "tmp1234.tmp").write_text("{")
html = reread()
check("totals per host and each run's repository and tool", "1 of 7 slots in use" in html and "0 of 2 slots in use" in html and "1 waiting (longest" in html and "made-up-repo: pytest" in html and "made-up-repo: command" not in html, html)
check("the times with a Z are read", [r["since"] for r in S.latest()["hosts"]["test-host-a"]["running"]] == [T0 - 90], S.latest())

# ---- what a host is, from the totals record --------------------------------------------------------------------------
fresh(); put("totals.json", **{"test-host-a": {"slots": 7}, "test-host-b": {"slots": 2, "kind": "test_vm", "on": "test-host-a"}, "test-host-c": {"slots": 1, "kind": "test_vm"},
                              "test-host-d": {"slots": 1, "kind": SECRET, "on": SECRET}, "test-host-e": {"slots": 1, "kind": "test_vm", "on": "bad host!"}})
html = reread()
tips = dict(re.findall(r'id="xp-runners-slots-host-([a-z-]+)" role="tooltip" tabindex="-1" hidden>([^<]*)<', html))
check("a host's \"?\" says what the record says it is, and on which host", tips == {"test-host-b": "A virtual machine used only for test runs, on test-host-a.",
      "test-host-c": "A virtual machine used only for test runs.", "test-host-e": "A virtual machine used only for test runs."}, tips)
check("...opening on a click alone", 'data-xp="runners-slots-host-test-host-b" data-xp-click' in html, html)
check("an unknown kind and its words are dropped on the machine", SECRET not in repr(S._READINGS) and view_hosts()["test-host-d"] == {"total": 1, "running": [], "waiting": []}, S._READINGS)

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
shutil.rmtree(D); CLOCK[0] += 120
check("the folder gone: the poll carries nothing", send(after=0) is None, P.slot_facts())
CLOCK[0] += S.STALE_S; html = U.panel_html()
check("...and the last reading is told as old, with its age", "Old reading" in html and f'data-since="{int(good)}">5m' in html, html)
D.mkdir(); os.chmod(D, 0)
html = reread(after=0)
os.chmod(D, 0o700)
if os.geteuid():
    check("a folder that cannot be listed: not readable, with the age of the last good read", "Test slots are not readable." in html and f'data-since="{int(good)}">5m' in html and "0 of" not in html, html)
fresh(); put("test-host-a.total", total=7, host="test-host-a"); reread()
read_at = CLOCK[0]; CLOCK[0] += S.STALE_S + 30; html = U.panel_html()
check("a reading no one renewed is told as old, with its age", "Old reading" in html and f'data-since="{int(read_at)}">3m' in html, html)
CLOCK[0] += S.FORGET_S; html = U.panel_html()
check("...and after a day it is dropped: not readable, no figure", "Test slots are not readable." in html and "0 of" not in html, html)

# ---- more records than are read: the newest, the totals, and a word about the rest -----------------------------------
fresh(); put("totals.json", **{"test-host-a": {"slots": 7}})
keep_max = F.MAX_FILES, F.MAX_ROWS
F.MAX_FILES = 3
for i in range(5):
    put(f"2026010{i}T000000Z-aaaa.json", session=f"made-up-builder-{i}", host="test-host-a", state="running", started_at=T0, pid=os.getpid())
html = reread()
check("past the cap the newest records and the total are still read, and the rest are counted", sorted(r["session"] for r in view_hosts()["test-host-a"]["running"]) == ["made-up-builder-2", "made-up-builder-3", "made-up-builder-4"] and S.latest()["bad"] == 2 and "at least 3 of 7" in html and "could not be read: 2" in html, (S.latest(), html))
F.MAX_FILES, F.MAX_ROWS = keep_max[0], 2
html = reread()
check("past the rows of one list the figure says at least", len(view_hosts()["test-host-a"]["running"]) == 2 and "at least 2 of 7" in html, (S.latest(), html))
F.MAX_ROWS = keep_max[1]

# ---- two machines ----------------------------------------------------------------------------------------------------
fresh(); put("totals.json", **{"test-host-a": {"slots": 7}}); put("r1.json", session="made-up-builder", host="test-host-a", state="running", started_at=T0, pid=os.getpid())
send("writer-box"); send("other-box")
check("two machines' runs on one host are added, the total is not", "2 of 7 slots in use" in U.panel_html(), U.panel_html())

# ---- what arrives is cut down again -----------------------------------------------------------------------------------
S.reset()
S.receive("writer-box", {"at": CLOCK[0], "ok": True, "bad": "x", "secret": SECRET, "hosts": {"test-host-a": {"total": 7, "argv": SECRET, "running": [{"session": "a b " + SECRET, "label": f"pytest --key {SECRET}", "since": CLOCK[0], "argv": SECRET}, SECRET], "waiting": SECRET}, "bad host!": {}}})
check("the server keeps the panel's fields only, cut down", SECRET not in repr(S._READINGS) and view_hosts()["test-host-a"]["running"] == [{"session": "", "label": "pytest", "since": CLOCK[0]}] and S.latest()["bad"] == 2, S._READINGS)
S.reset()
for junk in (None, "x", {}, {"at": "soon", "ok": True}, {"at": CLOCK[0] + 3600, "ok": True}, {"at": float("nan"), "ok": True}):
    S.receive("writer-box", junk)
check("a payload with no reading time that reads is dropped", not S._READINGS, S._READINGS)

# ---- what a folder may hold -----------------------------------------------------------------------------------------
fresh(); os.mkfifo(D / "pipe.json"); (D / "big.json").write_text("x" * (F.MAX_BYTES + 1)); (D / "link.json").symlink_to(T / "elsewhere"); (D / "deep.json").write_text("[" * 9000)
(D / "nan.json").write_text('{"host": "test-host-a", "started_at": NaN, "state": "running", "pid": %d}' % os.getpid())
html = reread()
check("a pipe, an oversized file, a link and a too-deep one are counted bad, none holds the read", S.latest()["bad"] == 4 and S.latest()["ok"], S.latest())
put("old.json", host="test-host-a", state="running"); os.utime(D / "old.json", (T0 - F.NO_PID_MAX_S - 600,) * 2)
reread()
check("a record with no pid is dropped once old", len(view_hosts()["test-host-a"]["running"]) == 1, view_hosts())

# ---- on the runners page -------------------------------------------------------------------------------------------
fresh(); put("test-host-a.total", total=7, host="test-host-a")
conf.update(repos=["example"], owner="example-owner", panel=True)
send()
snap = {"ts": CLOCK[0], "runners": [{"box": "box-a", "repo": "example", "name": "box-a-example", "state": "idle", "reason": "", "kind": ""}], "errors": {}, "repos": ["example"], "switch": {}, "failed": []}
page = R2.table_html(snap, CLOCK[0])
check("the panel stands under the runners' table", page.find("Test slots") > page.find('<table class="rtab">') >= 0, page[-1500:])
v1 = R2.version(snap); send(); v2 = R2.version(snap)
put("r1.json", session="made-up-builder", host="test-host-a", state="running", started_at=CLOCK[0], pid=os.getpid()); send()
check("an open page is redrawn when a slot changes, not when only the clock moved", v1 == v2 != R2.version(snap), (v1, v2, R2.version(snap)))
conf.update(repos=[], panel=False)

# ---- over the server's routes: the poll brings it, a held token's is not taken, and only who opens the page reads it -----
from stackshot.web import server
from stackshot.web.auth import signin as _signin
from starlette.testclient import TestClient
TOKENS = {"writer-box": "fixture-" + "w" * 40, "member-box": "fixture-" + "m" * 40}
(T / "secrets/clients.json").write_text(json.dumps({m: {"sha256": hashlib.sha256(t.encode()).hexdigest(), **({"member": "Sam Example"} if m == "member-box" else {})} for m, t in TOKENS.items()}))
S.reset(); CLOCK[0] = time.time()
signed = [""]
_signin._ui_email = lambda request: signed[0]
with TestClient(server.mcp.http_app()) as web:
    def poll(machine):
        return web.post("/client/poll", headers={"Authorization": "Bearer " + TOKENS[machine]}, json={"sessions": [], "facts": {"platform": "linux", **P.slot_facts()}, "wait": 0})
    got = poll("member-box")
    check("a token held to its member's own: its slots are not taken", not S._READINGS, (got.status_code, S._READINGS))
    got = poll("writer-box")
    check("a machine's poll brings its reading", got.status_code == 200 and list(S._READINGS) == ["writer-box"] and "test-host-a" in view_hosts(), (got.status_code, got.text, S._READINGS))
    for path in ("/runners", "/runners.json"):
        signed[0] = MEMBER; refused = web.get(path)
        check(f"{path}: a member who does not run the instance is refused", refused.status_code == 403 and "made-up-builder" not in refused.text, (refused.status_code, refused.text[:200]))
    signed[0] = OWNER; got = web.get("/runners.json")
    check("/runners.json: the admin reads it", got.status_code == 200, (got.status_code, got.text[:300]))

sys.exit(1 if fails else 0)
