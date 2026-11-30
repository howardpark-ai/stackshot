"""Scenario test for the model-conflict line on an item parked by a wait on a time (stackshot/model/model.py derive, stackshot/service/update.py hold) -- a scratch store and config, no port, no
network, no model call.

The report: an item with a valid time park (wait_kind=time, an until, a wait_basis) beside a stored work state (doing, your-step) listed "model conflict: wait_kind=time on an item whose state is doing,
which is alive: the wait wins ...", and the advice it gave (a bare hold=true with wait_basis) left the line standing.

  1  valid park     a stored state doing, or your-step with a datetime until, beside a time wait with its basis
  2  bare hold      the same after a bare hold=true with wait_basis
  3  real conflict  a time wait with no valid park (no wait_basis, an until past the cap) on a stored alive state keeps its line

    tests/run-suite time_park_conflict    -> exit 0 / 1"""
import datetime as dt, json, logging, os, pathlib, re, sys, time
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
sys.path.insert(0, STACK); sys.path.insert(0, os.path.join(STACK, "tools"))
tmp = _scratch.mkdtemp(prefix="untilwrite-"); T = pathlib.Path(tmp)
toml = _instance.apply(pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8"))
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/no-such-root", "{tmp}/transcripts"]', toml); assert n == 1
toml, n = re.subn(r"(?m)^require_marks = true", "require_marks = false", toml); assert n == 1
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
(T / "home/.claude/sessions").mkdir(parents=True)
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", HOME=str(T / "home"), STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state", "brain/projects", "transcripts/-home-x"): (T / d).mkdir(parents=True)
NAMES = ("home-owner", "home-stew", "team-back", "home-front", "home-other")
U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate(NAMES, 1)}
now0 = time.time()
DAY, HOUR = 86400.0, 3600.0
ZONE_OFFSET = 4 * HOUR                       # the instance timezone (Asia/Dubai, "timezone" above): UTC+4, no DST
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a"} for n, u in U.items()}))
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project",
                                                                                "session": "home-stew", "status": "active", "board": [], "board_open": 0,
                                                                                "agents": {"home-front": "the front", "team-back": "the back", "home-other": "the other"},
                                                                                "back_agents": {"team-back": "the back", "home-other": "the other"}}}}))
(T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\ndisplay-name: home-stew\nagents:\n  home-front: the front\n  background:\n    team-back: the back\n    home-other: the other\n---\n\n# Alpha\n")
(T / "store/next-id").write_text("900"); (T / "store/anchors.json").write_text("{}")
DESC = "- A thing\n- It lives here\n- Done when done"
def item(i, status="open", su=None, desc=DESC, **meta):
    su = now0 - 10 * DAY if su is None else su
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item {i}", "description": desc, "status": status,
                                                       "updated": su, "state_updated": su, "confirmed": su,
                                                       "metadata": {"owner": U["home-front"], "project": "projects/alpha", "next": "do the thing", **meta}}))
def mof(g): return _service_store._load(g)["metadata"]
def rd(i): return json.loads((T / f"store/a/{i}.json").read_text())
mt = lambda i: rd(i)["metadata"]
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))
logging.disable(logging.INFO)
from stackshot.web import server; from stackshot.waits import waiting as W, until_write as UW, watchers as WK; from stackshot.model import model as MODEL; from stackshot.service import create as create_svc
from stackshot.anchors import anchors as _anc
from stackshot.service import store as _service_store
from stackshot.web import publish as _web_publish
from stackshot.web import page_debts as _web_page_debts
from stackshot.web.tools import update as _wt_update
_web_publish._publish = lambda: None
_web_page_debts._owing_note = lambda debtor: ""
BACK = "team-back"
def bupd(i, **kw):
    if kw.get("wake") or kw.get("until") or kw.get("ask_by") or kw.get("wait_kind"): kw.setdefault("wait_reason", "the vendor replies only after that date")
    return _wt_update.stackshot_update(f"a{i}", sender=BACK, **kw)
local_day = lambda ts: dt.datetime.fromtimestamp(ts + ZONE_OFFSET, dt.timezone.utc).strftime("%Y-%m-%d")
w = lambda n: local_day(now0 + n * DAY)
OLD = ("wake", "ask_by", "hold", "hold_set")
no_old = lambda m: not any(k in m for k in OLD)
def refused(name, f, *want):
    try:
        out = f(); check(name, False, out)
    except Exception as e:
        check(name, all(x in str(e) for x in want), str(e)[:600])



conflicts = lambda g: list(MODEL.derive(_service_store._load(g)).conflicts)
LINE = "which is alive: the wait wins"
has_line = lambda g: any(LINE in c for c in conflicts(g))
BASIS = lambda day: {"text": "the vendor answers", "wake": day}
BTXT = lambda day: "the vendor answers after " + day

# ================================================================ 1. a valid time park beside a stored state: the line stands until the stored state ends
item(1, state="doing", needs=[BACK], mover=BACK, until=w(5), wait_kind="time", wait_basis=BASIS(w(5)))
check("1 a stored doing state beside a time park lists the line (the wait wins; the stored state is what the line asks to end)", has_line("a1"), conflicts("a1"))
item(3, state="your-step", needs=["home-front"], until=w(5) + "T09:00", wait_kind="time", wait_basis=BASIS(w(5)))
check("1 a stored your-step state beside a time park with a datetime until lists it too", has_line("a3"), conflicts("a3"))

# ================================================================ 2. the advice works: a bare hold with wait_basis ends the stored state and the line goes
out = bupd(1, hold=True, wait_basis=BTXT(w(5)))
check("2 hold=true + wait_basis on a doing item with a time park: the stored state is gone", not mt(1).get("state") and "stored state doing dropped" in out, (mt(1), out[-400:]))
check("2 …the park stands (time kind, the day, its basis) and the model lists no conflict", mt(1).get("wait_kind") == "time" and W.stored_until(mt(1)) == w(5) and W.basis_of(mt(1)) and not conflicts("a1"), (mt(1), conflicts("a1")))
item(2, state="your-step", needs=["home-front"], until=w(5) + "T09:00", wait_kind="time")
try:
    out = bupd(2, hold=True, wait_basis=BTXT(w(5)))
except Exception as e:
    out = "ERR " + str(e)
check("2 the same on a your-step item with a datetime until: the stored state is gone and no conflict", not mt(2).get("state") and not conflicts("a2") and mt(2).get("wait_kind") == "time", (mt(2), conflicts("a2"), out[-400:]))
out = bupd(3, hold=True, wait_basis=BTXT(w(5)))
check("2 …and with the basis already stored: no conflict", not mt(3).get("state") and not conflicts("a3"), (mt(3), conflicts("a3"), out[-400:]))

# ================================================================ 3. a park with no stored state lists nothing, and a still-real conflict keeps its line
item(4, needs=[BACK], mover=BACK, until=w(5), wait_kind="time", wait_basis=BASIS(w(5)))
check("3 a time park on an item that stores no state (needs name an agent) lists no conflict", not conflicts("a4"), conflicts("a4"))
item(5, state="doing", needs=[BACK], mover=BACK, until=w(20), wait_kind="time")
check("3 a time wait with no basis, past the cap, on a stored doing state keeps its line", has_line("a5"), conflicts("a5"))
item(6, state="doing", needs=[BACK], mover=BACK, wait_kind="time", until=w(5), wait_basis=BASIS(w(5)))
check("3 a stored doing state with the time park still lists the line when no hold was sent", has_line("a6"), conflicts("a6"))

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
