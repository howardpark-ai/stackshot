"""The test hosts' slots under the CI runners, from a made-up record in a temp folder: the machine that wrote it reads it (fleet/testslots.py) and sends it with its poll
(fleet/puller.py), the server keeps the last reading of each machine (web/slots.py) and draws it (web/ui/slots.py). Only allowed words leave the machine and reach the page, a run whose
process is gone is not counted, and the counts of a reading that is old or missing are never drawn: a dash, with the reason on the machine's line, never no slot in use. A token held to its member's own is not listened to.
The server's own readings file ([runners] machine_readings_file) is read the same way. The line above the table that says why counts are unknown, the line under the recent jobs when all ran on GitHub's runners, the row under one repository when only its jobs did, and the one that says no machine records test runs, are here too.

    tests/run-suite runners_slots     -> exit 0 / 1"""
import hashlib, json, logging, os, pathlib, re, shutil, subprocess, sys, time
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _env
tmp = _scratch.mkdtemp(prefix="runnersslots-"); T = pathlib.Path(tmp)
OWNER, MEMBER = "owner@example.test", "second@example.test"
toml = _instance.apply(_instance.base_toml())
toml = (_instance.drop_members(toml) + f'\n[[members]]\nname = "Pat Example"\nadmin = true\nemails = ["{OWNER}"]\n'
        f'\n[[members]]\nname = "Sam Example"\nemails = ["{MEMBER}"]\n')
_env.write(tmp, toml, rulebook=False, home=True, timezone=None)
(T / "RULES.md").write_text("# rules\n", encoding="utf-8")
for d in ("store/a", "fleet/a", "state/anchor-hub", "brain/projects", "secrets", "touch", "home"): (T / d).mkdir(parents=True)
(T / "store/projects.json").write_text('{"pages": {}}'); (T / "store/next-id").write_text("10"); (T / "store/anchors.json").write_text("{}")
sys.path.insert(0, STACK); logging.disable(logging.WARNING)

from stackshot.core import config as C
from stackshot.fleet import puller as P, testslots as F
from stackshot.web import slots as S
from stackshot.web.ui import runners as R2
R2.enabled, R2.unused = lambda: True, lambda snap: False      # the table is drawn with no runner at all, so its rows here are the test hosts'
def panel():
    return R2.table_html({"ts": CLOCK[0], "errors": {}, "failed": [], "runners": [], "switch": {}}, CLOCK[0])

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
    return panel()

def view_hosts():
    return S.latest()["hosts"]

def fresh():
    shutil.rmtree(D, ignore_errors=True); D.mkdir(parents=True); S.reset()

def line(html, box):                       # the three cells of one machine's line
    return re.findall(r"<td>(.*?)</td>", re.search(rf'<span class="mname">{box}</span>(?:(?!</tr>).)*</tr>', html, re.S)[0], re.S)
def squares(cell): return re.findall(r'<i(?: class="(\w)")?></i>', cell)
def words(html, box):                      # what a machine's line says about its test runs when opened, as read
    lead = re.search(rf'<div class="rlead"><b>{box}</b>(.*?)</div></div>', html + "</div>", re.S)[1]
    return next((re.sub(r"<[^>]+>", "", x) for x in re.findall(r"<div>(Tests: .*?)(?:</div>|$)", lead)), None)
def one(box="box-a"):                      # the table with one machine that has a runner, so a line stands with no test run at all
    return R2.table_html({"ts": CLOCK[0], "errors": {}, "failed": [], "switch": {}, "runners": [{"box": box, "repo": "example", "name": f"{box}-example", "state": "idle", "reason": "", "kind": "", "job": None}]}, CLOCK[0])
def unread(html, box, said="Tests: not read"):
    return line(html, box)[2] == "–" and words(html, box) == said

# ---- off by default -------------------------------------------------------------------------------------------------
check("no test_slots_dir: no figure of test runs is drawn, and the poll carries nothing", S.latest() is None and "slots" not in panel() and P.slot_facts() == {})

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
conf["boxes"] = []                          # no machine is listed by config alone: the rows below are the ones the runners and the test runs name
check("before any reading arrives: a dash and \"not read\", no figure and no warning above the table", unread(one(), "box-a") and "slots in use" not in one() and 'class="rstale"' not in one(), one())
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
html = panel()
cache = wire + repr(S._READINGS)
check("the reading carries its time and only the fields the panel shows", set(json.loads(wire)) == {"at", "ok", "bad", "hosts"} and {k for h in json.loads(wire)["hosts"].values() for r in h["running"] + h["waiting"] for k in r} == {"session", "label", "since"}, wire)
check("no argument value leaves the machine or reaches the cache or the page", SECRET not in cache and SECRET not in html and SECRET.lower() not in cache and SECRET.lower() not in html, cache)
h = view_hosts().get("test-host-a", {})
check("one run holds a slot, two wait; the dead and the finished are left out", len(h.get("running", [])) == 1 and len(h.get("waiting", [])) == 2, h)
check("slots in use out of the total read from the record", "1 of 7 slots in use" in html and "2 waiting" in html, html)
check("the session, the cut-down command and its length are shown", "made-up-builder" in html and "run-suite board_demo" in html and f'data-since="{int(T0 - 125)}">2m' in html, html)
check("waiting runs are a count with the longest wait, not rows", html.count('<li class="rn running">') == 1 and f'longest <span class="since" data-since="{int(T0 - 40)}">' in html, html)
check("no \"?\" beside the legend, and every line's popup opens on a click alone", 'class="xp-b"' not in html and 'data-xp="rm-test-host-a" data-xp-click' in html, html)

# ---- a second host, and the total's shapes --------------------------------------------------------------------------
put("totals.json", **{"test-host-b": 3})
check("a host with a total and no run: 0 of it in use", "0 of 3 slots in use" in reread() and "no runs" in panel(), panel())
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
check("totals per host and each run's repository and tool", "1 of 7 slots in use" in html and "0 of 2 slots in use" in html and "1 waiting" in html and "made-up-repo: pytest" in html and "made-up-repo: command" not in html, html)
check("the times with a Z are read", [r["since"] for r in S.latest()["hosts"]["test-host-a"]["running"]] == [T0 - 90], S.latest())

# ---- never 0 when it cannot be read ---------------------------------------------------------------------------------
fresh(); put("test-host-a.total", total=7, host="test-host-a"); (D / "r1.json").write_text("{half", encoding="utf-8")
html = reread()
check("a record that does not parse: the count is not given as 0", "0 of 7" not in html and "not readable" in html and "could not be read: 1" in html, html)
fresh(); put("r1.json", host="test-host-a", state="running", started_at=T0, pid=os.getpid())
html = reread()
check("missing fields of a run are said", "session not recorded" in html and "command not shown" in html, html)
check("no total: said as not readable", "1 slots in use, total not readable" in html, html)
fresh(); html = reread()
check("an empty folder: not read, no figure", unread(one(), "box-a") and "slots in use" not in html and 'class="rstale"' not in html, html)
put("test-host-a.total", total=7, host="test-host-a"); reread()
good = CLOCK[0]
shutil.rmtree(D); CLOCK[0] += 120
check("the folder gone: the poll carries nothing", send(after=0) is None, P.slot_facts())
CLOCK[0] += S.STALE_S; html = panel()
check("...and the last reading is not read any more: a dash, and who stopped reporting how long ago, counted on in the open page",
      unread(html, "test-host-a", "Tests: not read since writer-box stopped reporting (5m ago)") and f'data-since="{int(good)}">5m' in html and "of 7" not in html and 'class="rstale"' not in html, html)
D.mkdir(); os.chmod(D, 0)
html = reread(after=0)
os.chmod(D, 0o700)
if os.geteuid():
    check("a folder that cannot be listed, still reported: a dash and \"not read\"", unread(one(), "box-a") and "0 of" not in html and 'class="rstale"' not in html, html)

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
check("two machines' runs on one host are added, the total is not", "2 of 7 slots in use" in panel(), panel())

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

# ---- every row is named by a real machine, under its current name ---------------------------------------------------
NAMES = T / "slot-names.tsv"
NAMES.write_text("".join("\t".join(r) + "\n" for r in (
    ("new-rig-b", "new-rig-b", "d", "active", "", "id-d", "old-rig-b"), ("new-rig-a", "new-rig-a", "g", "active", "", "id-g", "old-rig-a"),
    ("new-rig-c", "new-rig-c", "x", "active", "", "id-x", "old-rig-c"))))
names_before = C.CFG.setdefault("paths", {}).get("fleet_names")
C.CFG["paths"]["fleet_names"] = str(NAMES)
def hosts_shown(h): return re.findall(r'<span class="mname">([^<]*)</span>', h)
def run(n, host, **d): put(f"r{n}.json", session=f"made-up-builder-{n}", host=host, state="running", started_at=T0, pid=os.getpid(), **d)
BANNED = ("old-rig-b", "old-rig-a", "old-rig-c", "testrun")

fresh(); put("totals.json", **{"old-rig-b": {"slots": 7}, "old-rig-a": {"slots": 4}, "old-rig-c": {"slots": 1}}); run(1, "old-rig-b"); run(2, "user@old-rig-a")
html = reread()
check("a record's old host names are shown as the machines' current names", sorted(hosts_shown(html)) == ["new-rig-a", "new-rig-b", "new-rig-c"] and not [n for n in BANNED if n in html], html)
check("…each with the count the record holds", "1 of 7 slots in use" in html and "1 of 4 slots in use" in html and "0 of 1 slots in use" in html, html)

C.CFG["runners"]["test_vm_hosts"] = {"old-rig-a": "old-rig-b"}
html = reread()
check("a test VM host named by former names is counted on its machine's one row, which names it, under the current names",
      sorted(hosts_shown(html)) == ["new-rig-b", "new-rig-c"] and "new-rig-a: A virtual machine on new-rig-b, used only to run tests." in html and not [n for n in BANNED if n in html], html)
del C.CFG["runners"]["test_vm_hosts"]
fresh(); put("totals.json", **{"new-rig-b": {"slots": 3}, "new-rig-a": {"slots": 5}, "testrun": {"slots": 2}})
run(1, "testrun", machine="new-rig-b"); run(2, "testrun", machine="old-rig-a")
html = reread()
check("a run that names its machine is counted on that machine, not under the VM's name", sorted(hosts_shown(html)) == ["new-rig-a", "new-rig-b"] and "1 of 3 slots in use" in html and "1 of 5 slots in use" in html and "testrun" not in html, html)

fresh(); put("totals.json", testrun={"slots": 2}); run(1, "testrun")
html = reread()
check("a run that names no machine is shown, as one whose machine is not recorded", hosts_shown(html) == ["machine not recorded"] and "1 of 2 slots in use" in html and "made-up-builder-1" in html and "testrun" not in html, html)
fresh(); put("totals.json", testrun={"slots": 2})
check("…and with nothing else to show, its idle total stands under the same words", hosts_shown(reread()) == ["machine not recorded"] and "0 of 2 slots in use" in panel(), panel())
C.CFG["runners"]["test_vm_hosts"] = {"testrun": "old-rig-b"}
fresh(); put("totals.json", testrun={"slots": 2}); run(1, "testrun")
html = reread()
check("an entry keyed by the shared VM name puts the runs with no recorded machine on that machine's row", hosts_shown(html) == ["new-rig-b"] and "A virtual machine on new-rig-b, used only to run tests." in html and "made-up-builder-1" in html and "testrun" not in html, html)
del C.CFG["runners"]["test_vm_hosts"]
if names_before is None:
    C.CFG["paths"].pop("fleet_names")
else:
    C.CFG["paths"]["fleet_names"] = names_before

# ---- on the runners page -------------------------------------------------------------------------------------------
fresh(); put("test-host-a.total", total=7, host="test-host-a")
conf.update(repos=["example"], owner="example-owner", panel=True)
send()
snap = {"ts": CLOCK[0], "runners": [{"box": "box-a", "repo": "example", "name": "box-a-example", "state": "idle", "reason": "", "kind": ""}], "errors": {}, "repos": ["example"], "switch": {}, "failed": []}
page = R2.table_html(snap, CLOCK[0])
check("one table holds the runners and the test runs", page.count('<table class="rtab">') == 1 and hosts_shown(page) == ["box-a", "test-host-a"], page[-1500:])
v1 = R2.version(snap); send(); v2 = R2.version(snap)
put("r1.json", session="made-up-builder", host="test-host-a", state="running", started_at=CLOCK[0], pid=os.getpid()); send()
check("an open page is redrawn when a slot changes, not when only the clock moved", v1 == v2 != R2.version(snap), (v1, v2, R2.version(snap)))
# ---- places: squares for CI, tests and empty, from [runners] places; a dash where none is set ---------------------------
fresh(); put("test-host-a.total", total=7, host="test-host-a")
for i, state in enumerate(("running", "waiting")):
    put(f"r{i}.json", session="made-up-builder", host="test-host-a", state=state, queued_at=CLOCK[0], started_at=CLOCK[0], pid=os.getpid())
send()
busy = {"ts": CLOCK[0], "errors": {}, "failed": [], "switch": {}, "runners": [
    {"box": "test-host-a", "repo": "example", "name": "test-host-a-example", "state": "running", "reason": "", "kind": "", "job": {"repo": "example", "phase": "starting", "started": 0.0}},
    {"box": "box-b", "repo": "example", "name": "box-b-example", "state": "idle", "reason": "", "kind": "", "job": None}]}
page = R2.table_html(busy, CLOCK[0])
check("places unset: a dash and no square, no unit and no line under the table", line(page, "test-host-a")[0] == "–" and "<i></i>" not in page and "1 place" not in page and "rfoot" not in page, page)
check("the CI column counts the busy runners, the test column the runs and how many wait", line(page, "test-host-a")[1:] == ["1", "1 · 1 waiting"] and line(page, "box-b")[1:] == ["0", "–"], (line(page, "test-host-a"), line(page, "box-b")))
conf["places"] = {"test-host-a": 4, "box-b": {"n": 1, "planned": True}, "box-c": 0}
page = R2.table_html(busy, CLOCK[0])
a_cell, b_cell = line(page, "test-host-a")[0], line(page, "box-b")[0]
check("used of the places, one square each: CI, then tests, then empty", "2 / 4" in a_cell and squares(a_cell) == ["c", "t", "", ""] and 'aria-label="CI 1, tests 1, empty 2"' in a_cell, a_cell)
check("a planned number is marked as planned, a set one is not", "0 / 1" in b_cell and "planned" in b_cell and "planned" not in a_cell, (a_cell, b_cell))
check("with places set the unit is in the legend and the line stands under the table", "1 place = 4 CPUs + 8 GB" in page and page.index("rfoot") > page.index("</table>"), page)
other = dict(busy, runners=[dict(busy["runners"][1], box="zed-box", name="zed-box-example")])
page = R2.table_html(other, CLOCK[0])
check("a machine with test runs alone stands in the machines' order, not after the runners' machines", hosts_shown(page) == ["box-b", "test-host-a", "zed-box"] and line(page, "test-host-a")[1] == "–", hosts_shown(page))

# ---- a machine only [runners] places names; what a line's popup says first -----------------------------------------------
def mark(html, box):                       # the on / off dot before a machine's name: its classes, or None with none
    return re.search(rf'<button [^>]*>(?:<span class="(mdot(?: up)?)" aria-hidden="true"></span><span class="sr">[^<]*</span>)?<span class="mname">{box}</span>', html)[1]
def row_of(html, box): return re.search(rf'<tr class="([^"]*)"><th scope="row">(?:(?!</tr>).)*?<span class="mname">{box}</span>(?:(?!</tr>).)*</tr>', html, re.S)
conf["places"] = {"test-host-a": 4, "box-new": {"n": 2, "planned": True}}
page = R2.table_html(busy, CLOCK[0])
check("a machine that [runners] places alone names has its line, with no dot", "box-new" in hosts_shown(page) and "0 / 2" in line(page, "box-new")[0] and line(page, "box-new")[1:] == ["–", "–"] and mark(page, "box-new") is None, hosts_shown(page))
check("a popup starts with the name, then what runs for CI and for tests", '<b>test-host-a</b><div>CI: example</div><div>Tests: command not shown</div>' in page
      and '<b>box-b</b><div>CI: no job running</div><div>Tests: not run here</div>' in page, page)

# ---- the places are as uncertain as the test column ------------------------------------------------------------------
(D / "bad.json").write_text("{half", encoding="utf-8"); send()
page = R2.table_html(busy, CLOCK[0])
a_cell, new_cell = line(page, "test-host-a"), line(page, "box-new")
check("records short: the places say at least, with no square to call empty", "at least 2 / 4" in a_cell[0] and not squares(a_cell[0]) and a_cell[2].startswith("at least 1"), a_cell)
check("...and with nothing counted a ?, in both columns", "? / 2" in new_cell[0] and not squares(new_cell[0]) and new_cell[2] == "?", new_cell)
fresh(); S.reset(); send()
page = R2.table_html(busy, CLOCK[0])
a_cell, new_cell = line(page, "test-host-a"), line(page, "box-new")
check("the record not readable: no free place is claimed, a dash in the test column", "at least 1 / 4" in a_cell[0] and "? / 2" in new_cell[0]
      and "<i></i>" not in page and unread(page, "test-host-a") and unread(page, "box-new"), (a_cell, new_cell))
put("test-host-a.total", total=7, host="test-host-a"); send()
page = R2.table_html({**busy, "failed": ["example"]}, CLOCK[0])
check("a runner list not read: the CI column says ?, and the places claim no free one", line(page, "box-new")[1] == "?" and "? / 2" in line(page, "box-new")[0], line(page, "box-new"))
del conf["places"]

# ---- the dot: off for a machine switched off or not reached, none with nothing to tell by ----------------------------
boxes_before = conf.get("boxes")
conf["boxes"] = ["box-off", "box-gone", "box-unread", "box-noswitch", "box-on"]
on = {"ok": True, "mode": "on", "held": [], "gate": [], "since": 0.0}
idle = [{"box": b, "repo": "example", "name": f"{b}-example", "state": "idle", "reason": "", "kind": "", "job": None} for b in ("box-off", "box-gone")]
page = R2.table_html({"ts": CLOCK[0], "errors": {}, "failed": [], "runners": idle, "switch": {"box-off": {**on, "mode": "off"}, "box-gone": {"ok": False, "why": "unreachable"}, "box-noswitch": {**on, "none": True}, "box-on": on}}, CLOCK[0])
check("switched off, or not reached, with runners still online: no green dot", (mark(page, "box-off"), mark(page, "box-gone")) == ("mdot", "mdot"), (mark(page, "box-off"), mark(page, "box-gone")))
check("no runner and no switch reading (unread, or no switch set up): no dot, not the off one", (mark(page, "box-unread"), mark(page, "box-noswitch")) == (None, None), (mark(page, "box-unread"), mark(page, "box-noswitch")))
check("no runner and the switch on: the on dot", mark(page, "box-on") == "mdot up", mark(page, "box-on"))
check("a machine that runs neither is greyed and its popup says so", row_of(page, "box-on")[1] == "isnone" and "<b>box-on</b><div>Runs neither CI nor tests.</div>" in page and "isnone" not in row_of(page, "test-host-a")[1], page)
if boxes_before is None:
    conf.pop("boxes")
else:
    conf["boxes"] = boxes_before
conf.update(repos=[], panel=False)

# ---- fresh, old, dropped, unreadable; one old and one fresh sender -----------------------------------------------------
conf.update(boxes=[], repos=["example"], panel=True, places={"test-host-a": 4, "test-host-b": 4, "box-a": 2})
def sends(machine, *hosts, ok=True, bad=0):      # a machine's reading of those hosts, each with one run and one waiting
    r = [{"session": "made-up-builder", "label": "pytest", "since": CLOCK[0]}]
    S.receive(machine, {"at": CLOCK[0], "ok": ok, "bad": bad, "hosts": {h: {"total": 7, "running": r, "waiting": r} for h in hosts}})
def note(html):
    m = re.search(r'<p class="sub rwhyno" role="status">(.*?)</p>', html)
    return re.sub(r"<[^>]+>", "", m[1]) if m else None
def table():
    return R2.table_html({"ts": CLOCK[0], "errors": {}, "failed": [], "switch": {}, "runners": [{"box": "box-a", "repo": "example", "name": "box-a-example", "state": "idle", "reason": "", "kind": "", "job": None}]}, CLOCK[0])
snap = {"ts": CLOCK[0], "errors": {}, "failed": [], "switch": {}, "runners": []}
S.reset(); sends("old-sender", "test-host-a")
page = table()
check("fresh: the counts, a square per place", line(page, "test-host-a")[2] == "1 · 1 waiting" and squares(line(page, "test-host-a")[0]) == ["t", "", "", ""] and words(page, "test-host-a") == "Tests: pytest" and words(page, "box-a") == "Tests: not run here", page)
before = R2.version(snap); CLOCK[0] += S.STALE_S
check("a reading at the age limit is still drawn", line(table(), "test-host-a")[2] == "1 · 1 waiting" and R2.version(snap) == before)
CLOCK[0] += 1; page = table()
check("an open page is redrawn when the reading goes old, with nothing sent", R2.version(snap) != before)
check("old: a dash on every line, no old count, waiting count or run", unread(page, "test-host-a", "Tests: not read since old-sender stopped reporting (3m ago)")
      and line(page, "box-a")[2] == "–" and words(page, "box-a") == "Tests: not run here" and "waiting" not in page and "pytest" not in page and "slots in use" not in page and "?</td>" not in page, page)
check("...and the places claim no test run and no empty place on the unread machine", "? / 4" in line(page, "test-host-a")[0] and not squares(line(page, "test-host-a")[0]), line(page, "test-host-a"))
check("...while a machine that runs no tests keeps its own count", "0 / 2" in line(page, "box-a")[0] and squares(line(page, "box-a")[0]) == ["", ""], line(page, "box-a"))
check("...and one line in sight says why: who stopped reporting, how long ago", note(page) == "old-sender stopped reporting test runs 3m ago, so a cell with – or ? is not known now.", note(page))
check("...and no warning stands above the table", 'class="rstale"' not in page, page)
sends("new-sender", "test-host-b"); page = table()
check("one old and one fresh sender: only the old one's host is dashed", unread(page, "test-host-a", "Tests: not read since old-sender stopped reporting (3m ago)") and "? / 4" in line(page, "test-host-a")[0]
      and line(page, "test-host-b")[2] == "1 · 1 waiting" and squares(line(page, "test-host-b")[0]) == ["t", "", "", ""] and squares(line(page, "box-a")[0]) == ["", ""] and words(page, "box-a") == "Tests: not run here"
      and page.count("slots in use") == 1, page)
sends("new-sender", "test-host-a", "test-host-b"); page = table()
check("a host that an old reading and a fresh one both list is not counted in part", unread(page, "test-host-a", "Tests: not read since old-sender stopped reporting (3m ago)") and line(page, "test-host-b")[2] == "1 · 1 waiting", page)
NAMES.write_text("\t".join(("new-sender", "new-sender", "s", "active", "", "id-s", "old-sender")) + "\n")
names_before = C.CFG["paths"].get("fleet_names"); C.CFG["paths"]["fleet_names"] = str(NAMES)
page = table()
check("a sender renamed is one sender: its reading under the former name is not a second, old one", line(page, "test-host-a")[2] == "1 · 1 waiting", page)
if names_before is None:
    C.CFG["paths"].pop("fleet_names")
else:
    C.CFG["paths"]["fleet_names"] = names_before
S.reset(); sends("old-sender", "test-host-a", bad=1); page = table()
check("fresh and short of records: the line above the table stays", "could not be read: 1" in page and "at least 1" in line(page, "test-host-a")[2], page)
CLOCK[0] += S.STALE_S + 1
check("...and goes with the reading", "could not be read" not in table())
S.reset(); sends("old-sender", "test-host-a")
check("every host read: no line about unknown counts", note(table()) is None, note(table()))
S.reset(); sends("old-sender", ok=False); page = table()
check("unreadable: a dash and \"not read\"", unread(page, "box-a") and "? / 2" in line(page, "box-a")[0] and note(page) == "Test runs could not be read, so a cell with – or ? is not known now.", page)
sends("old-sender", "test-host-a"); CLOCK[0] += S.FORGET_S + 1; page = table()
check("dropped after a day: a dash and \"not read\", no machine named", unread(page, "box-a") and "old-sender" not in page and "stopped reporting" not in page and unread(page, "test-host-a"), page)
del conf["places"]; conf.update(boxes=[], repos=[], panel=False)

# ---- the server's own readings file ----------------------------------------------------------------------------------
conf.update(boxes=[], repos=["example"], panel=True, places={"test-host-a": 4, "box-a": 2}, test_slots_dir="")
FILE = T / "state" / "machine-readings.json"
conf["machine_readings_file"] = str(FILE)
def rows(at=None, running=(), waiting=(), total=7, host="test-host-a", ok=True):
    return {"at": CLOCK[0] if at is None else at, "ok": ok, "bad": 0, "hosts": {host: {"total": total, "running": list(running), "waiting": list(waiting)}}}
def write(data):
    """As the collector does: a new file renamed over the old one."""
    tmpf = FILE.with_suffix(".tmp")
    tmpf.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
    os.replace(tmpf, FILE)
def filed(slots, **more):
    write({"schema": 1, "written": CLOCK[0], "machines": {"made-up-box": {"secret": SECRET}}, "test_slots": slots, **more})
    return table()
RUN = {"session": "made-up-builder", "label": "pytest", "since": 0}

S.reset(); FILE.unlink(missing_ok=True); page = table()
check("no file yet: the feature is on, a dash and \"not read\", no 0 and no square for the tests", S.latest() is not None and unread(page, "box-a") and "? / 2" in line(page, "box-a")[0] and "slots in use" not in page
      and note(page) == "Test runs could not be read, so a cell with – or ? is not known now.", page)
page = filed(rows(running=[RUN]))
check("a fresh file: the counts, a square per place, no line about unknown counts", line(page, "test-host-a")[2] == "1" and squares(line(page, "test-host-a")[0]) == ["t", "", "", ""] and words(page, "test-host-a") == "Tests: pytest"
      and "1 of 7 slots in use" in page and note(page) is None and SECRET not in page and "made-up-box" not in page, page)
check("...and a machine it does not list keeps its CI count, with no test run", "0 / 2" in line(page, "box-a")[0] and line(page, "box-a")[2] == "–" and words(page, "box-a") == "Tests: not run here", line(page, "box-a"))
page = filed(rows())
check("idle hosts: a true 0", line(page, "test-host-a")[2] == "0" and "0 / 4" in line(page, "test-host-a")[0] and squares(line(page, "test-host-a")[0]) == ["", "", "", ""] and "0 of 7 slots in use" in page, line(page, "test-host-a"))
page = filed({"at": CLOCK[0], "ok": True, "bad": 0, "hosts": {"test-host-a": {"total": 7, "argv": SECRET, "running": [{"session": "a b " + SECRET, "label": f"pytest --key {SECRET}", "since": CLOCK[0], "argv": SECRET}], "waiting": []}, "<script>bad host": {}}})
check("every word of the file is cut as a polled one is", SECRET not in page and "<script>bad" not in page and view_hosts()["test-host-a"]["running"] == [{"session": "", "label": "pytest", "since": CLOCK[0]}] and S.latest()["bad"] == 1, S.latest())

parses, real_parse = [], S._parse
S._parse = lambda data, now: parses.append(1) or real_parse(data, now)
filed(rows()); table(); table()
check("the file is parsed once while it does not change", len(parses) == 1, len(parses))
write("{half"); table(); table()
check("...a broken one too", len(parses) == 2, len(parses))
S._parse = real_parse

good_at = CLOCK[0]
def lost(page):
    """The counts of the last good reading are not shown as current, and the reason names its time and no machine."""
    return (unread(page, "test-host-a", "Tests: not read, last read 30s ago") and "? / 4" in line(page, "test-host-a")[0] and not squares(line(page, "test-host-a")[0]) and "slots in use" not in page
            and "pytest" not in page and note(page) == "Test runs were last read 30s ago, so a cell with – or ? is not known now." and "stopped reporting" not in page and "0 / 2" in line(page, "box-a")[0])
def doc(**change):
    return json.dumps({"schema": 1, "test_slots": rows(running=[RUN]), **change})
for said, break_it in (
        ("missing", lambda: FILE.unlink()),
        ("broken JSON", lambda: write("{half")),
        ("not an object", lambda: write("[1]")),
        ("too deep", lambda: write("[" * 100000)),
        ("another schema", lambda: write(doc(schema=2))),
        ("a schema that is no number", lambda: write(doc(schema=True))),
        ("no test_slots", lambda: write('{"schema": 1}')),
        ("says it did not read", lambda: write(doc(test_slots=rows(running=[RUN], ok=False)))),
        ("oversized", lambda: write(doc() + " " * S.MAX_FILE_BYTES)),      # still JSON when cut: only the size says no
        ("a pipe", lambda: (FILE.unlink(), os.mkfifo(FILE))),
        ("a folder", lambda: (FILE.unlink(), FILE.mkdir()))):
    S.reset(); CLOCK[0] = good_at; page = filed(rows(running=[RUN]))
    assert line(page, "test-host-a")[2] == "1", page
    CLOCK[0] += 30; break_it(); page = table()
    check(f"the file {said}: no count shown as current, the time of the last good reading", lost(page), (line(page, "test-host-a"), words(page, "test-host-a"), note(page)))
    FILE.rmdir() if FILE.is_dir() else FILE.unlink(missing_ok=True)

S.reset(); page = filed(rows(running=[RUN])); CLOCK[0] += S.STALE_S
check("the file at the age limit is still drawn", line(table(), "test-host-a")[2] == "1", table())
CLOCK[0] += 1; page = table()
check("an old file: a dash, no old count, and when it was last read", unread(page, "test-host-a", "Tests: not read, last read 3m ago") and "? / 4" in line(page, "test-host-a")[0] and "pytest" not in page, page)
S.reset()
check("...also for a server just started, which has only the old file", unread(table(), "test-host-a", "Tests: not read, last read 3m ago"), table())
CLOCK[0] += S.FORGET_S; page = table()
check("...and after a day no host is taken from it", S.latest()["hosts"] == {} and unread(page, "test-host-a") and "? / 2" in line(page, "box-a")[0], (S.latest(), page))

S.reset(); FILE.unlink(missing_ok=True); sends("old-sender", "test-host-a", "test-host-b"); CLOCK[0] += S.STALE_S + 1
page = table()
check("an old polled reading and no file: the reason names no machine", unread(page, "test-host-a", "Tests: not read, last read 3m ago") and "old-sender" not in page, page)
page = filed(rows(running=[RUN, RUN]))
check("an old polled reading beside a fresh file keeps no host at a dash", line(page, "test-host-a")[2] == "2" and "2 / 4" in line(page, "test-host-a")[0] and "test-host-b" not in page and "old-sender" not in page and note(page) is None, page)
sends("writer-box", "test-host-a"); page = table()
check("a host that the fresh file and a fresh poll both list is counted once, as the file says", line(page, "test-host-a")[2] == "2", line(page, "test-host-a"))
S.reset(); filed(rows(running=[RUN, RUN])); sends("writer-box", "test-host-a"); CLOCK[0] += 30; write("{half"); page = table()
check("a broken file beside a fresh poll: the poll's counts stand", line(page, "test-host-a")[2] == "1 · 1 waiting" and note(page) is None, (line(page, "test-host-a"), note(page)))
conf["machine_readings_file"] = "~/no-such-made-up-file.json"
check("a path under ~ that is not there is only unread", line(table(), "test-host-a")[2] == "1 · 1 waiting", table())
del conf["machine_readings_file"], conf["places"]; conf.update(boxes=[], repos=[], panel=False); S.reset()

# ---- all recent jobs on GitHub's runners --------------------------------------------------------------------------------
def side(jobs):
    return {"jobs": jobs, "median": 1.0, "longest": 2.0, "started": jobs, "waiting": 0, "waiting_longest": 0.0}
def var(value):
    return {"ok": True, "set": True, "value": value, "changed": 0.0} if value else {"ok": True, "set": False}
def told(local=0, hosted=3, heavy="ubuntu-latest", light="ubuntu-24.04-arm", other=None, **rec):
    s = {"ts": CLOCK[0], "recent": {"example": {"ok": True, "runs": 2, "at": CLOCK[0], "skipped": 0, "local": side(local), "hosted": side(hosted), **rec}},
         "vars": {"example": {"HEAVY_RUNNER": var(heavy), "LIGHT_RUNNER": var(light), "QUEUE_RUNNER": other or var(None)}}}
    return "None of these jobs ran on our own runners" in R2.recent_html(s, CLOCK[0])
check("no local job and the variables name GitHub's runners: said", told())
for said, shown in (("a job ran locally", told(local=1)), ("a variable names local runners", told(heavy="self-hosted, heavy")), ("a label that is not GitHub's", told(light="heavy")),
                    ("a variable that was not read", told(other={"ok": False, "error": "HTTP 403"})), ("a kept answer whose latest read failed", told(other={**var("ubuntu-latest"), "failed": "HTTP 500"})),
                    ("no variable set", told(heavy="", light="")), ("no job at all", told(hosted=0)), ("a run left out", told(skipped=1)), ("a table kept from earlier", told(late=True))):
    check(f"...not said with {said}", shown is False)
two = {"ts": CLOCK[0], "recent": {"example": {"ok": True, "runs": 2, "at": CLOCK[0], "local": side(0), "hosted": side(3)}, "second": {"ok": False, "soft": True}},
       "vars": {"example": {"HEAVY_RUNNER": var("ubuntu-latest")}}}
check("...nor with a repository whose recent jobs were not read", "None of these jobs ran" not in R2.recent_html(two, CLOCK[0]))
two["recent"]["second"] = dict(two["recent"]["example"])
check("...nor with a repository whose variables were not read yet", "None of these jobs ran" not in R2.recent_html(two, CLOCK[0]))
two["vars"]["second"] = {v: var(None) for v in ("HEAVY_RUNNER", "LIGHT_RUNNER", "QUEUE_RUNNER", "WEB_RUNNER")}
check("said when another repository has all four variables unset: its jobs run on GitHub's runners", "None of these jobs ran" in R2.recent_html(two, CLOCK[0]))

# ---- neither source set: one line says why the Tests column is empty -----------------------------------------------------
conf.pop("test_slots_dir", None); conf.pop("machine_readings_file", None); S.reset()
conf.update(boxes=[], repos=["example"], panel=True, places={"box-a": 17})
PLAIN, AT_GITHUB = "No machine records test runs now.", "No machine records test runs now. Tests run at GitHub."
ALL_HOSTED = "None of these jobs ran on our own runners"
def lines(html):
    return re.findall(r'<p class="sub rrecnote" role="status">(No machine records[^<]*)</p>', html)
def drawn(**recent):
    idle = {"box": "box-a", "repo": "example", "name": "box-a-example", "state": "idle", "reason": "", "kind": "", "job": None}
    return R2.table_html({"ts": CLOCK[0], "errors": {}, "failed": [], "switch": {}, "runners": [idle], **recent}, CLOCK[0])
def jobs(local):
    return {"recent": {"example": {"ok": True, "runs": 2, "at": CLOCK[0], "skipped": 0, "local": side(local), "hosted": side(3)}},
            "vars": {"example": {"HEAVY_RUNNER": var("ubuntu-latest")}}}
page = drawn()
check("no source, no recent jobs: the plain line stands once, directly under the machines' table", lines(page) == [PLAIN] and f'</table><p class="sub rrecnote" role="status">{PLAIN}</p>' in page, page)
check("...while the column keeps its dash, the places count CI jobs only and the opened row says nothing of tests", lines(page) == [PLAIN] and line(page, "box-a")[2] == "–" and "0 / 17" in line(page, "box-a")[0]
      and "?" not in line(page, "box-a")[0] and words(page, "box-a") is None, page)
page = drawn(**jobs(0))
check("all recent jobs on GitHub: the line says tests run there, once, directly after the recent jobs' line", lines(page) == [AT_GITHUB] and re.search(ALL_HOSTED + r'[^<]*</p><p class="sub rrecnote" role="status">' + AT_GITHUB, page)
      and page.index(AT_GITHUB) < page.index('<table class="rtab">'), page)
page = drawn(**jobs(1))
check("a recent job ran locally: the plain line alone, under the recent jobs", lines(page) == [PLAIN] and ALL_HOSTED not in page and page.index(PLAIN) < page.index('<table class="rtab">'), page)
for key, value in (("test_slots_dir", str(D)), ("machine_readings_file", str(T / "state" / "no-such-file.json"))):
    conf[key] = value; S.reset()
    with_source = [drawn(), drawn(**jobs(0))]
    del conf[key]; S.reset()
    check(f"the line goes when {key} is set", [lines(x) for x in with_source] == [[], []] and lines(drawn()) == [PLAIN], with_source)
# ---- one repository's 0 local jobs has its reason when another had a local job ------------------------------------------
EACH = "None ran on our own runners: these jobs go to GitHub&#x27;s runners for now."
conf.update(places={"box-a": 1, "box-b": 6, "box-c": 3})
def unset():
    return {v: var(None) for v in ("HEAVY_RUNNER", "LIGHT_RUNNER", "QUEUE_RUNNER", "WEB_RUNNER")}
def recent(local, hosted, runs=2, **more):
    return {"ok": True, "runs": runs, "at": CLOCK[0], "skipped": 0, "local": side(local), "hosted": side(hosted), **more}
def rows_of(page):                        # the recent jobs' rows, each as its cells' text
    body = re.search(r'<table class="rrec"><thead>.*?<tbody>(.*?)</tbody>', page, re.S)[1]
    return [re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", r, re.S) for r in re.findall(r"<tr[^>]*>(.*?)</tr>", body, re.S)]
live = {"recent": {"first": recent(0, 40), "second": recent(1, 30), "third": recent(0, 0, runs=0), "fourth": recent(0, 0, runs=0)},
        "vars": {"first": {**unset(), "HEAVY_RUNNER": var("ubuntu-latest")}, "second": {**unset(), "HEAVY_RUNNER": var("ubuntu-latest")}, "third": unset(), "fourth": unset()}}
page = drawn(**live)
rows = rows_of(page)
check("only the repository with no local job says why, once, directly under its local row, across the table", page.count(EACH) == 1 and [r[0] for r in rows] == ["first · Local", EACH, "first · Hosted", "second · Local", "second · Hosted"]
      and f'<td class="rnote" colspan="5">{EACH}</td>' in page, rows)
check("...and the line for the whole page is not there", ALL_HOSTED not in page, page)
check("...while the line that no machine records test runs stands once, with nothing of GitHub", lines(page) == [PLAIN] and page.count("No machine records") == 1, lines(page))
check("...the places are counted, with no red error line", ["0 / 1" in line(page, "box-a")[0], "0 / 6" in line(page, "box-b")[0], "0 / 3" in line(page, "box-c")[0]] == [True, True, True]
      and 'class="rerr"' not in page and 'class="rstale"' not in page, page)
def each(local=0, hosted=3, heavy="ubuntu-latest", other=None, **more):     # the first repository as given, beside one with a local job
    return drawn(recent={"first": recent(local, hosted, **more), "second": recent(1, 3)},
                 vars={"first": {**unset(), "HEAVY_RUNNER": var(heavy), "QUEUE_RUNNER": other or var(None)}, "second": unset()}).count(EACH)
check("a repository with every variable unset says it too", each(heavy="") == 1)
for said, n in (("a local job", each(local=1)), ("no hosted job", each(hosted=0)), ("a variable naming local runners", each(heavy="self-hosted")), ("a variable not read", each(other={"ok": False, "error": "HTTP 403"})),
                ("a kept variable whose latest read failed", each(other={**var("ubuntu-latest"), "failed": "HTTP 500"})), ("a run left out", each(skipped=1)), ("a table kept from earlier", each(late=True))):
    check(f"...not said of a repository with {said}", n == 0, n)
page = drawn(recent={"first": recent(0, 3), "second": recent(0, 3)}, vars={"first": {**unset(), "HEAVY_RUNNER": var("ubuntu-latest")}, "second": unset()})
check("every repository so: the one line, and no row per repository", page.count(ALL_HOSTED) == 1 and EACH not in page and lines(page) == [AT_GITHUB], page)
page = drawn(recent={"first": recent(0, 3), "second": recent(0, 3)}, vars={"first": unset(), "second": unset()})
check("no variable set anywhere: no whole-page line, so each repository says it", page.count(EACH) == 2 and ALL_HOSTED not in page and lines(page) == [PLAIN], page)
del conf["places"]; conf.update(boxes=[], repos=[], panel=False)

# ---- over the server's routes: the poll brings it, a held token's is not taken, and only who opens the page reads it -----
from stackshot.web import server
from stackshot.web.auth import signin as _signin
from starlette.testclient import TestClient
TOKENS = {"writer-box": "fixture-" + "w" * 40, "member-box": "fixture-" + "m" * 40}
(T / "secrets/clients.json").write_text(json.dumps({m: {"sha256": hashlib.sha256(t.encode()).hexdigest(), **({"member": "Sam Example"} if m == "member-box" else {})} for m, t in TOKENS.items()}))
conf["test_slots_dir"] = str(D); S.reset(); CLOCK[0] = time.time()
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
