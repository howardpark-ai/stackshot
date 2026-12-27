"""Scenario test for the freeze recipe (tools/freeze.py): items wait behind ONE freeze item (`after`) and the close of that item wakes them all in one pass (service/wakes.py release_after).
Fixture items in a temporary board (its own config, store and state; nothing of a live board is read or written), no network, no message sent. The tool runs in this process, through its own
`main` for the exit codes and the printed text.

  1  fit items (alive, a session as the mover, no stored state, no wait) freeze: each stores `after` the freeze item and reads as waiting; the freeze item is one open item the status lists them under;
     the printed thaw instruction carries the outcome_text the close needs; the server's 14-day backstop is on each frozen item
  2  closing the freeze item with that instruction wakes every frozen item in the one close: no `after`, no wait, alive again with its session as the mover; an unrelated item is not touched
  3  each unfit state is refused by name and state, the run exits 1 and writes nothing (no freeze item made, every item file byte for byte as it was): the owner's decision, already parked,
     stored state doing, an external relay wait (and a missing item, a completed one and one already waiting after another)
  4  --skip-unfit freezes the fit items, leaves the unfit ones byte for byte as they were, prints each one skipped and why, and exits 0
  5  a board or an argument that cannot be used exits 2 and writes nothing

    tests/run-suite freeze        → exit 0 / 1"""
import contextlib, io, json, os, re, sys, pathlib, time, logging
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _env
sys.path.insert(0, STACK); sys.path.insert(0, os.path.join(STACK, "tools"))
tmp = _scratch.mkdtemp(prefix="freeze-"); T = pathlib.Path(tmp)       # locked while the suite runs, removed when it ends, pass or fail (tests/_scratch.py)
def mk_toml(root):
    """A board config whose every path is under `root`."""
    toml = _instance.apply(_instance.base_toml(), owner=True)
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
    for key, val in (("repo", root), ("store", f"{root}/store"), ("markdown", f"{root}/board.md"), ("brain", f"{root}/brain"),
                     ("state", f"{root}/state"), ("secrets", f"{root}/secrets"), ("project_touch", f"{root}/touch"), ("rules", f"{root}/RULES.md"), ("timezone", "Asia/Seoul")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
    toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{root}/no-such-root", "{root}/transcripts"]', toml); assert n == 1
    toml, n = re.subn(r"(?m)^require_marks = true", "require_marks = false", toml); assert n == 1
    return toml
(T / "stackshot.toml").write_text(mk_toml(tmp), encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "state", "fleet/a", "brain/projects", "transcripts/-home-x"): (T / d).mkdir(parents=True)
NAMES = ("home-owner", "home-stew", "team-back", "home-front", "home-other")
U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate(NAMES, 1)}
now0 = time.time(); DAY = 86400.0
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a"} for n, u in U.items()}))
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project",
                                                                                "session": "home-stew", "status": "active", "board": [], "board_open": 0,
                                                                                "agents": {"home-front": "the front", "team-back": "the back", "home-other": "the other"},
                                                                                "back_agents": {"team-back": "the back", "home-other": "the other"}},
                                                         "projects/beta": {"title": "Beta", "name": "Beta", "org": "home", "tags": [], "type": "project",
                                                                           "session": "home-stew", "status": "active", "board": [], "board_open": 0,
                                                                           "agents": {"home-front": "the front", "team-back": "the back", "home-other": "the other"},
                                                                           "back_agents": {"team-back": "the back", "home-other": "the other"}}}}))
(T / "brain/projects/beta.md").write_text("---\ntitle: Beta\ndisplay-name: home-stew\nagents:\n  home-front: the front\n  background:\n    team-back: the back\n    home-other: the other\n---\n\n# Beta\n")
(T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\ndisplay-name: home-stew\nagents:\n  home-front: the front\n  background:\n    team-back: the back\n    home-other: the other\n---\n\n# Alpha\n")
(T / "store/next-id").write_text("900"); (T / "store/anchors.json").write_text("{}")
DESC = "- Goal: A thing\n- It lives here\n- Done when done"
BACK, FRONT = "team-back", "home-front"
ASK = "Decide: ship the thing now · Recommend: yes · Stakes: a week of delay · By: no date"
day_at = lambda t, n: time.strftime("%Y-%m-%d", time.gmtime(t + n * DAY + 9 * 3600))          # the KST day n days after the instant t
day = lambda n: day_at(now0, n)
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))
def item(i, status="open", **meta):
    su = now0 - 10 * DAY
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item {i}", "description": DESC, "status": status, "updated": su, "state_updated": su, "confirmed": su,
                                                      "metadata": {"owner": U[FRONT], "project": "projects/alpha", "next": f"{BACK}: do the thing", "needs": [BACK], **meta}}))
def rd(i):
    g = i if isinstance(i, str) else f"a{i}"
    return json.loads((T / f"store/{g[0]}/{g[1:]}.json").read_text())
def raw(i): return (T / f"store/a/{i}.json").read_bytes()
def files(): return sorted(str(p.relative_to(T / "store")) for p in (T / "store").glob("*/*.json"))
logging.disable(logging.INFO)
from stackshot.web import server                                         # noqa: F401  (installs the hooks)
from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route
from stackshot.service import wakes as _wakes_svc, watching as _watching_svc, update as _update_svc
from stackshot.web import publish as _web_publish
from stackshot.web.tools import create as _wt_create
from stackshot.model import model as MODEL
import freeze as F
_env.no_publish()
_env.notices()
_wakes_svc.wake_notify = lambda *a, **k: []
_watching_svc.watch_tell = lambda *a, **k: None
BOARD = str(T / "stackshot.toml")

def run(*argv):
    """freeze.main under the suite: (exit code, printed text)."""
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
        code = F.main(list(argv))
    return code, buf.getvalue()
def create(items, *more): return run("create", "--board", BOARD, "--reason", "the release", "--items", *items, "--sender", FRONT, *more)

# fixtures: a1-a3 fit, a4 an unrelated fit item the freeze never names; the unfit ones one state each
for i in (1, 2, 3, 4): item(i)
item(10, needs=["decision"], ask=ASK, next="the owner: decide")                                  # awaiting the owner's decision
item(11, hold=True, wake=day(5), until=day(5), wait_kind="time", wait_basis="the vendor ships on that day", cap_ok=True)    # already parked
item(12, state="doing")                                                                          # stored state doing
item(13, wait_kind="relay", wait_event="the vendor replies", mover=BACK, until=day(5), next=f"{BACK}: wait for the vendor")   # an external relay wait
item(14, status="completed", outcome="done")                                                     # not alive
item(16)                                                                                         # a fit item the second freeze meets
item(17, wake=day(5))                                                                            # alive, with a hand-off wake: the server leaves its end to that date
item(18, ask_by=day(5))                                                                          # alive, no wait, but an end held in ask_by on no relay: the server makes no 14-day end for it
item(15, end=day(5)); item(19, chase=day(5))                                                     # an old stored end or chase is no end: these fit (section 8)

# ================================================================ 3. unfit items are refused, nothing changes
BEFORE = {n: raw(n) for n in (1, 2, 3, 4, 10, 11, 12, 13, 14, 17, 18)}; FILES = files()
for n, word in ((10, "owner's decision"), (11, "parked"), (12, "doing"), (13, "external wait (relay)"), (14, "not alive"), (17, "hand-off wake"), (18, "end of its own")):
    code, out = create([f"a{n}", "a1", "a2"])
    check(f"refused: a{n} among fit items is refused by id and state ({word}) and the run exits 1", code == 1 and f"unfit a{n}: " in out and word in out, (code, out))
    check(f"refused: ...nothing is written (no freeze item, every item file as it was)", files() == FILES and all(raw(k) == v for k, v in BEFORE.items()), (files(), out))
code, out = create(["a1", "a99"])
check("refused: an item the board does not hold is named and refused", code == 1 and "unfit a99: no such item" in out and files() == FILES, (code, out))
code, out = create(["a10", "a11", "a12", "a13", "a14", "a18"])
check("refused: every unfit state in one run is listed, one line each", code == 1 and all(f"unfit a{n}: " in out for n in (10, 11, 12, 13, 14, 18)), out)

# ================================================================ 1. fit items freeze
t_before = time.time()
code, out = create(["a1", "a2", "a3"])
t_after = time.time()
FID = (re.search(r"freeze item ([a-z]\d+)", out) or [None, ""])[1]
check("create: three fit items freeze, exit 0, the freeze item is named", code == 0 and FID and out.count("frozen a") == 3, (code, out))
fz = rd(FID) if FID else {}
check("create: the freeze item is one open item, subject Freeze: and the reason, a session its mover", fz.get("status") == "open" and fz.get("subject") == "Freeze: the release" and FRONT in json.dumps(fz.get("metadata")), fz)
for n in (1, 2, 3):
    m = rd(n)["metadata"]
    check(f"create: a{n} waits after the freeze item, with the server's backstop end", m.get("after") == [FID] and m.get("until") and m.get("until_server") == m.get("until"), m)
    check(f"create: a{n}'s backstop is the 14 days the docs name", m.get("until") in (day_at(t_before, 14), day_at(t_after, 14)), (m.get("until"), t_before, t_after))      # the server reads its own clock: both readings that bracket the write, so a run across midnight KST holds
check("create: the one item the freeze did not name is as it was", raw(4) == BEFORE[4])
check("create: the printed thaw instruction closes the freeze item with an outcome_text", f"item_id={FID}" in out and "outcome_text=" in out and "outcome=done" in out, out)
code, out = run("status", "--board", BOARD)
check("status: lists the freeze item and the three items behind it", code == 0 and FID in out and all(f"a{n}:" in out for n in (1, 2, 3)) and "a4:" not in out and "(3 waiting)" in out, (code, out))

# ================================================================ 2. the close wakes them in one pass
_update_svc.complete_item(FID, outcome="done", reason="thawed", sender=FRONT, outcome_text="- thawed: the release is over")
check("thaw: the freeze item is closed", rd(FID)["status"] == "completed", rd(FID))
for n in (1, 2, 3):
    m = rd(n)["metadata"]
    check(f"thaw: a{n} is released in the same close (no after, no end, no hold)", rd(n)["status"] == "open" and not m.get("after") and not m.get("until") and not m.get("hold") and not m.get("wait_kind"), m)
check("thaw: ...and the model reads each as alive again, its session the mover (what the thaw changed)", all((lambda md: md.state == MODEL.ALIVE and md.mover == BACK)(MODEL.derive(rd(n), time.time(), lambda it: [])) for n in (1, 2, 3)),
      [(n, MODEL.derive(rd(n), time.time(), lambda it: [])) for n in (1, 2, 3)])
check("thaw: ...and the stored phase no longer says waiting", all(rd(n)["metadata"].get("phase") != "waiting" for n in (1, 2, 3)), [rd(n)["metadata"] for n in (1, 2, 3)])
check("thaw: the item the freeze did not name is as it was", raw(4) == BEFORE[4])
code, out = run("status", "--board", BOARD)
check("status: with the freeze closed there is none open", code == 0 and "no open freeze item" in out, out)

# ================================================================ 4. --skip-unfit
BEFORE = {n: raw(n) for n in (10, 11, 12, 13, 14, 17)}
code, out = create(["a1", "a2", "a10", "a11", "a12", "a13", "a14"], "--skip-unfit")
FID2 = (re.search(r"freeze item ([a-z]\d+)", out) or [None, ""])[1]
check("skip-unfit: the fit items freeze, exit 0", code == 0 and FID2 and out.count("frozen a") == 2 and rd(1)["metadata"].get("after") == [FID2] and rd(2)["metadata"].get("after") == [FID2], (code, out))
check("skip-unfit: each item left out is printed with its state", all(f"unfit a{n}: " in out for n in (10, 11, 12, 13, 14)) and "2 frozen, 5 skipped" in out, out)
check("skip-unfit: the unfit items are byte for byte as they were", all(raw(k) == v for k, v in BEFORE.items()), {k: rd(k) for k in BEFORE if raw(k) != BEFORE[k]})
code, out = create(["a1", "a16"])
check("already: an item already waiting after the freeze item is refused by state", code == 1 and "unfit a1: already waiting after " + FID2 in out, (code, out))
FILES = files()
code, out = create(["a10", "a11"], "--skip-unfit")
check("skip-unfit: with no fit item left nothing is frozen and the run exits 1", code == 1 and "no fit item" in out and files() == FILES, (code, out))
_update_svc.complete_item(FID2, outcome="done", reason="thawed", sender=FRONT, outcome_text="- thawed: the release is over")
check("skip-unfit: closing the second freeze wakes its two items", all(not rd(n)["metadata"].get("after") for n in (1, 2)), (rd(1)["metadata"], rd(2)["metadata"]))

# ================================================================ 5. an argument that cannot be used
FILES = files()
code, out = run("create", "--board", str(T / "no-such-board" / "stackshot.toml"), "--reason", "x", "--items", "a1", "--sender", FRONT)
check("usage: a board that does not exist exits 2", code == 2 and "no board" in out, (code, out))
code, out = create(["not-an-item"])
check("usage: an id that is no item id exits 2", code == 2 and "not an item id" in out, (code, out))
check("usage: ...and neither wrote anything", files() == FILES)

def thaw(fid): _update_svc.complete_item(fid, outcome="done", reason="thawed", sender=FRONT, outcome_text="- thawed: the release is over")

# ================================================================ 6. --project, --mover, items of more than one project
item(20); item(21, project="projects/beta"); FILES = files(); B20, B21 = raw(20), raw(21)
code, out = create(["a20", "a21"])
check("project: items in two projects with no --project exit 2, and nothing is written", code == 2 and "--project" in out and files() == FILES and raw(20) == B20 and raw(21) == B21, (code, out))
code, out = create(["a20", "a21"], "--project", "projects/beta", "--mover", "home-other")
FID3 = (re.search(r"freeze item ([a-z]\d+)", out) or [None, ""])[1]
fz = rd(FID3) if FID3 else {}
check("project: --project names the freeze item's project and --mover its mover; both items freeze", code == 0 and fz.get("metadata", {}).get("project") == "projects/beta" and fz["metadata"].get("needs") == ["home-other"]
      and rd(20)["metadata"].get("after") == [FID3] and rd(21)["metadata"].get("after") == [FID3], (code, out, fz))
thaw(FID3)
check("project: the thaw releases both", not rd(20)["metadata"].get("after") and not rd(21)["metadata"].get("after"))
code, out = create(["a20"])
FID4 = (re.search(r"freeze item ([a-z]\d+)", out) or [None, ""])[1]
check("project: with one project and no --project the freeze item sits in the items' project, its mover the sender", code == 0 and rd(FID4)["metadata"].get("project") == "projects/alpha" and rd(FID4)["metadata"].get("needs") == [FRONT], (code, out))
thaw(FID4)

code, out = create(["a15", "a19"])
FID15 = (re.search(r"freeze item ([a-z]\d+)", out) or [None, ""])[1]
check("old keys: an item holding only an old stored end or chase freezes, with the server's backstop end",
      code == 0 and FID15 and all(rd(n)["metadata"].get("after") == [FID15] and rd(n)["metadata"].get("until") and rd(n)["metadata"].get("until_server") == rd(n)["metadata"].get("until") for n in (15, 19)),
      (code, out, rd(15)["metadata"], rd(19)["metadata"]))
thaw(FID15)

# ================================================================ 7. a write that fails part way, and one the server does not hold
for i in range(40, 45): item(i)
orig_update, calls = _update_svc._update, [0]
def flaky(*a, **k):
    calls[0] += 1
    if calls[0] == 3: raise RuntimeError("disk full")
    return orig_update(*a, **k)
_update_svc._update = flaky
try:
    code, out = create([f"a{i}" for i in range(40, 45)])
finally:
    _update_svc._update = orig_update
FID5 = (re.search(r"freeze item ([a-z]\d+)", out) or [None, ""])[1]
check("partial: the third write fails: exit 1, the failure is named as a refusal with its reason", code == 1 and "refused a42: disk full" in out, (code, out))
check("partial: ...the other four stay frozen, no rollback", [bool(rd(i)["metadata"].get("after")) for i in range(40, 45)] == [True, True, False, True, True], [rd(i)["metadata"].get("after") for i in range(40, 45)])
check("partial: ...and the recovery line names the freeze item, the frozen items, the failed one, and that its close thaws the frozen ones",
      f"partly frozen: freeze item {FID5} holds a40, a41, a43, a44; failed: a42" in out and f"completing {FID5} thaws the frozen ones" in out, out)
thaw(FID5)
check("partial: completing the freeze item thaws the four", all(not rd(i)["metadata"].get("after") for i in range(40, 45)))

item(50); FILES = files()
orig_create = _wt_create._create
def broken(*a, **k): raise RuntimeError("store is read-only")
_wt_create._create = broken
try:
    code, out = create(["a50"])
finally:
    _wt_create._create = orig_create
check("partial: a freeze item that cannot be created is a refusal: exit 1, nothing frozen, nothing written", code == 1 and "refused: the freeze item was not created" in out and "store is read-only" in out and files() == FILES and not rd(50)["metadata"].get("after"), (code, out))

def strip_wait(*a, **k):
    r = orig_update(*a, **k)
    p = T / f"store/{a[0][0]}/{a[0][1:]}.json"; d = json.loads(p.read_text())
    for key in ("wait_kind", "until", "until_server", "phase", "waits_on"): d["metadata"].pop(key, None)
    p.write_text(json.dumps(d)); return r
_update_svc._update = strip_wait
try:
    code, out = create(["a50"])
finally:
    _update_svc._update = orig_update
FID6 = (re.search(r"freeze item ([a-z]\d+)", out) or [None, ""])[1]
check("held: an item the server stored `after` for but does not hold (no wait stored) is reported not held, exit 1", code == 1 and "not held a50" in out and "partly frozen" in out and FID6 in out, (code, out))
thaw(FID6)

# ================================================================ 8. the tool started on another config never writes to it
import hashlib, subprocess
LIVE = T / "live"; HOME = T / "home"
for d in ("store/a", "state", "brain/projects", "secrets", "touch"): (LIVE / d).mkdir(parents=True)
(HOME / ".config/stackshot").mkdir(parents=True)
(LIVE / "stackshot.toml").write_text(mk_toml(str(LIVE)), encoding="utf-8"); (LIVE / "RULES.md").write_text((T / "RULES.md").read_text())
for n in ("projects.json", "next-id", "anchors.json"): (LIVE / "store" / n).write_text((T / "store" / n).read_text())
(HOME / ".config/stackshot/stackshot.toml").write_text((LIVE / "stackshot.toml").read_text(), encoding="utf-8")       # the default config of this HOME: the decoy "live" board
shutil_ = __import__("shutil")
for i in (30, 31):
    item(i); shutil_.copy(T / f"store/a/{i}.json", LIVE / f"store/a/{i}.json")                                          # the same ids on both boards: which one was written shows
def snap(root):
    return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(pathlib.Path(root).rglob("*")) if p.is_file()}
def sub(*argv, config=None, home=None, **extra):
    """The tool as a command: `config` is STACKSHOT_CONFIG, `home` the HOME whose default config it finds, `extra` more environment (BOARD_MCP_CONFIG, FREEZE_REEXEC)."""
    env = {k: v for k, v in os.environ.items() if k not in ("STACKSHOT_CONFIG", "BOARD_MCP_CONFIG", "FREEZE_REEXEC")}
    env.update(HOME=str(home or HOME), STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet", PYTHONDONTWRITEBYTECODE="1", **extra)
    if config: env["STACKSHOT_CONFIG"] = config
    r = subprocess.run([sys.executable, os.path.join(STACK, "tools/freeze.py"), *argv], env=env, capture_output=True, text=True, timeout=600, cwd=str(home or HOME))
    return r.returncode, r.stdout + r.stderr
LIVE_BEFORE, HOME_BEFORE = snap(LIVE), snap(HOME)
code, out = sub("create", "--board", BOARD, "--reason", "the release", "--items", "a30", "--sender", FRONT)
FID7 = (re.search(r"freeze item ([a-z]\d+)", out) or [None, ""])[1]
check("config: with STACKSHOT_CONFIG unset and another board as the default, --board names the temp board: it is the one written", code == 0 and FID7 and rd(30)["metadata"].get("after") == [FID7], (code, out))
check("config: ...the default (live) board and its files are byte for byte as they were, its a30 untouched", snap(LIVE) == LIVE_BEFORE and snap(HOME) == HOME_BEFORE, (out, {k for k in snap(LIVE) if snap(LIVE)[k] != LIVE_BEFORE.get(k)}))
check("config: ...the freeze item is in the temp board's store only", any(p.name == FID7[1:] + ".json" for p in (T / "store").rglob("*.json")) and not any(p.name == FID7[1:] + ".json" for p in (LIVE / "store").rglob("*.json")), out)
code, out = sub("status", "--board", BOARD)
check("config: status through the same route reads the temp board", code == 0 and FID7 in out and "a30:" in out, (code, out))
thaw(FID7)
item(62, after=[FID7], wait_kind="item", until=day(5))
code, out = run("status", "--board", BOARD)
check("status: a closed freeze item that still has a waiter is listed with it and the run exits 1", code == 1 and f"{FID7}:" in out and "is closed, but 1 item(s) still wait" in out and "a62:" in out, (code, out))
(T / "store/a/62.json").unlink()
code, out = sub("create", "--board", BOARD, "--reason", "the release", "--items", "a31", "--sender", FRONT, config=str(LIVE / "stackshot.toml"))
FID8 = (re.search(r"freeze item ([a-z]\d+)", out) or [None, ""])[1]
check("config: with STACKSHOT_CONFIG set to the other board, the tool starts again under the named board and writes only that one", code == 0 and FID8 and rd(31)["metadata"].get("after") == [FID8] and snap(LIVE) == LIVE_BEFORE, (code, out))
thaw(FID8)
code, out = run("create", "--board", str(LIVE / "stackshot.toml"), "--reason", "x", "--items", "a30", "--sender", FRONT)
check("config: a run whose server modules loaded another config refuses (exit 2) and writes nothing to either board", code == 2 and "nothing was written" in out and snap(LIVE) == LIVE_BEFORE, (code, out))

# ================================================================ 9. a board by name, the other ways to point at a config, the loop guard, a reason with quotes
import shlex
BD = T / "boards"; NB = BD / "named"; DECOY = T / "decoy"; HOME2 = T / "home2"
for root in (NB, DECOY):
    for d in ("store/a", "state", "brain/projects", "secrets", "touch"): (root / d).mkdir(parents=True)
    for n in ("projects.json", "next-id", "anchors.json"): (root / "store" / n).write_text((T / "store" / n).read_text())
    (root / "RULES.md").write_text((T / "RULES.md").read_text())
(NB / "stackshot.toml").write_text(mk_toml(str(NB)), encoding="utf-8")
decoy_toml = mk_toml(str(DECOY)); assert not re.search(r"(?m)^\[board_create\]", decoy_toml)
(DECOY / "stackshot.toml").write_text(decoy_toml + f'\n[board_create]\nboards_dir = "{BD}"\n', encoding="utf-8")          # a default config that knows where the named boards live
(HOME2 / ".config/stackshot").mkdir(parents=True)
(HOME2 / ".config/stackshot/stackshot.toml").write_text((DECOY / "stackshot.toml").read_text(), encoding="utf-8")
for i in (70, 71, 72, 73, 74, 75, 76, 77):
    item(i); shutil_.copy(T / f"store/a/{i}.json", NB / f"store/a/{i}.json"); shutil_.copy(T / f"store/a/{i}.json", DECOY / f"store/a/{i}.json")
def rdn(i): return json.loads((NB / f"store/a/{i}.json").read_text())
def args(items, board, reason="the release"): return ["create", "--board", board, "--reason", reason, "--items", *items, "--sender", FRONT]
def untouched(*snaps): return all(snap(r) == b for r, b in snaps)
DECOY_BEFORE, HOME_BEFORE, HOME2_BEFORE = snap(DECOY), snap(HOME), snap(HOME2)
guard = lambda: untouched((DECOY, DECOY_BEFORE), (HOME, HOME_BEFORE), (HOME2, HOME2_BEFORE))

code, out = sub(*args(["a70"], "named"), "--boards-dir", str(BD))
f = (re.search(r"freeze item ([a-z]\d+)", out) or [None, ""])[1]
check("name: a board named (not a path) with --boards-dir is written, the default board is not", code == 0 and f and rdn(70)["metadata"].get("after") == [f] and guard(), (code, out))
code, out = sub("status", "--board", "named", "--boards-dir", str(BD))
check("name: ...status by name with --boards-dir reads the same board (the folder survives the start again)", code == 0 and f in out and "a70:" in out, (code, out))
check("name: ...and the freeze item is in that board's store only", any(p.name == f[1:] + ".json" for p in (NB / "store").rglob("*.json")) and not any(p.name == f[1:] + ".json" for p in (DECOY / "store").rglob("*.json")))
code, out = sub(*args(["a71"], "named"), home=HOME2)
f2 = (re.search(r"freeze item ([a-z]\d+)", out) or [None, ""])[1]
check("name: a board named with no --boards-dir, found through the default config's boards_dir, is written (the name is looked up once, not again under the board's own config)", code == 0 and f2 and rdn(71)["metadata"].get("after") == [f2] and untouched((DECOY, DECOY_BEFORE), (HOME, HOME_BEFORE)), (code, out))
NB_BEFORE = snap(NB)
code, out = sub(*args(["a72"], "named"))
check("name: a name no folder holds (no --boards-dir, the default config names none) exits 2 and writes nothing", code == 2 and "no board" in out and snap(NB) == NB_BEFORE and guard(), (code, out))

NBT = str(NB / "stackshot.toml")
code, out = sub(*args(["a72"], NBT), BOARD_MCP_CONFIG=NBT)
f3 = (re.search(r"freeze item ([a-z]\d+)", out) or [None, ""])[1]
check("env: with only BOARD_MCP_CONFIG set (the board's own config) the tool writes that board", code == 0 and f3 and rdn(72)["metadata"].get("after") == [f3] and guard(), (code, out))
code, out = sub(*args(["a73"], NBT), BOARD_MCP_CONFIG=str(DECOY / "stackshot.toml"))
f4 = (re.search(r"freeze item ([a-z]\d+)", out) or [None, ""])[1]
check("env: with only BOARD_MCP_CONFIG set to another board, the tool starts again under the named board and writes only it", code == 0 and f4 and rdn(73)["metadata"].get("after") == [f4] and guard(), (code, out))

NB_BEFORE = snap(NB)
code, out = sub(*args(["a74"], NBT), config=str(DECOY / "stackshot.toml"), FREEZE_REEXEC="1")
check("guard: a stale FREEZE_REEXEC=1 on another config makes the tool refuse (exit 2, nothing was written, no new start)", code == 2 and "nothing was written" in out and snap(NB) == NB_BEFORE and guard(), (code, out))

real_execv = F.os.execv
def no_exec(*a, **k): raise OSError(8, "Exec format error")
F.os.execv = no_exec
buf = io.StringIO()
try:
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
        code = F.main(args(["a74"], NBT), reexec=True)
except Exception as e:  # noqa: BLE001
    code = f"raised {e.__class__.__name__}: {e}"
finally:
    F.os.execv = real_execv
check("exec: an execv that fails is one error line and exit 2, no traceback, nothing written", code == 2 and "Traceback" not in buf.getvalue() and buf.getvalue().strip().count("\n") == 0 and "freeze:" in buf.getvalue() and snap(NB) == NB_BEFORE, (code, buf.getvalue()))
check("exec: ...and the loop guard is not left set in this process", not os.environ.get("FREEZE_REEXEC") and os.environ.get("STACKSHOT_CONFIG") == f"{tmp}/stackshot.toml", os.environ.get("FREEZE_REEXEC"))
os.environ.pop("FREEZE_REEXEC", None); os.environ["STACKSHOT_CONFIG"] = f"{tmp}/stackshot.toml"

# a reason with a double quote or a newline
REASON = 'the "big" release, it\'s $HOME `now`'
code, out = run(*args(["a1"], BOARD, REASON))
FIDQ = (re.search(r"freeze item ([a-z]\d+)", out) or [None, ""])[1]
line = next((l for l in out.splitlines() if l.startswith("thaw: ")), "")
try: words = shlex.split(line[len("thaw: "):]) if line else []
except ValueError: words = []                                                          # a line a shell cannot read back
check("quote: a reason with quotes, an apostrophe, $ and a backtick freezes and prints a thaw line a shell reads back as the same call", code == 0 and FIDQ and words[:1] == ["stackshot_complete"] and f"item_id={FIDQ}" in words
      and f"outcome_text=- thawed: {REASON} is over" in words and "reason=thawed" in words, (code, out, words))
thaw(FIDQ)
FILES = files(); B1 = raw(1)
code, out = run(*args(["a1"], BOARD, "two\nlines"))
check("quote: a reason with a newline is refused (exit 2) with a message, and nothing is written", code == 2 and "newline" in out and files() == FILES and raw(1) == B1, (code, out))

print(("ok" if not fails else "FAILED") + f": freeze, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)
