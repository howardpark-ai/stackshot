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
import _scratch, _instance
sys.path.insert(0, STACK); sys.path.insert(0, os.path.join(STACK, "tools"))
tmp = _scratch.mkdtemp(prefix="freeze-"); T = pathlib.Path(tmp)       # locked while the suite runs, removed when it ends, pass or fail (tests/_scratch.py)
toml = _instance.apply(_instance.base_toml(), owner=True)
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Seoul")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/no-such-root", "{tmp}/transcripts"]', toml); assert n == 1
toml, n = re.subn(r"(?m)^require_marks = true", "require_marks = false", toml); assert n == 1
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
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
                                                                                "back_agents": {"team-back": "the back", "home-other": "the other"}}}}))
(T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\ndisplay-name: home-stew\nagents:\n  home-front: the front\n  background:\n    team-back: the back\n    home-other: the other\n---\n\n# Alpha\n")
(T / "store/next-id").write_text("900"); (T / "store/anchors.json").write_text("{}")
DESC = "- Goal: A thing\n- It lives here\n- Done when done"
BACK, FRONT = "team-back", "home-front"
ASK = "Decide: ship the thing now · Recommend: yes · Stakes: a week of delay · By: no date"
day = lambda n: time.strftime("%Y-%m-%d", time.gmtime(now0 + n * DAY + 9 * 3600))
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
from stackshot.service import wakes as _wakes_svc, watching as _watching_svc, telling, update as _update_svc
from stackshot.web import publish as _web_publish
import freeze as F
_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
telling.tell_woken = lambda gid, owner, note, tag="wake": None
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
item(15, state="doing"); item(16)                                                                # for the one-item and the after cases

# ================================================================ 3. unfit items are refused, nothing changes
BEFORE = {n: raw(n) for n in (1, 2, 3, 4, 10, 11, 12, 13, 14, 15)}; FILES = files()
for n, word in ((10, "owner's decision"), (11, "parked"), (12, "doing"), (13, "external wait (relay)"), (14, "not alive")):
    code, out = create([f"a{n}", "a1", "a2"])
    check(f"refused: a{n} among fit items is refused by id and state ({word}) and the run exits 1", code == 1 and f"unfit a{n}: " in out and word in out, (code, out))
    check(f"refused: ...nothing is written (no freeze item, every item file as it was)", files() == FILES and all(raw(k) == v for k, v in BEFORE.items()), (files(), out))
code, out = create(["a1", "a99"])
check("refused: an item the board does not hold is named and refused", code == 1 and "unfit a99: no such item" in out and files() == FILES, (code, out))
code, out = create(["a10", "a11", "a12", "a13", "a14"])
check("refused: every unfit state in one run is listed, one line each", code == 1 and all(f"unfit a{n}: " in out for n in (10, 11, 12, 13, 14)), out)

# ================================================================ 1. fit items freeze
code, out = create(["a1", "a2", "a3"])
FID = (re.search(r"freeze item ([a-z]\d+)", out) or [None, ""])[1]
check("create: three fit items freeze, exit 0, the freeze item is named", code == 0 and FID and out.count("frozen a") == 3, (code, out))
fz = rd(FID) if FID else {}
check("create: the freeze item is one open item, subject Freeze: and the reason, a session its mover", fz.get("status") == "open" and fz.get("subject") == "Freeze: the release" and FRONT in json.dumps(fz.get("metadata")), fz)
for n in (1, 2, 3):
    m = rd(n)["metadata"]
    check(f"create: a{n} waits after the freeze item, with the server's backstop end", m.get("after") == [FID] and m.get("until") and m.get("until_server") == m.get("until"), m)
    check(f"create: a{n}'s backstop is the 14 days the docs name", m.get("until") == day(14), m.get("until"))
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
check("thaw: ...and its mover is its session again", all(BACK in json.dumps(rd(n)["metadata"].get("needs")) for n in (1, 2, 3)))
check("thaw: the item the freeze did not name is as it was", raw(4) == BEFORE[4])
code, out = run("status", "--board", BOARD)
check("status: with the freeze closed there is none open", code == 0 and "no open freeze item" in out, out)

# ================================================================ 4. --skip-unfit
BEFORE = {n: raw(n) for n in (10, 11, 12, 13, 14, 15)}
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

print(("ok" if not fails else "FAILED") + f": freeze, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)
