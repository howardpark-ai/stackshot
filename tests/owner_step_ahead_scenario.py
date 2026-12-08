"""Scenario test for: a step for the board's owner that opens with a time still ahead is refused on his move, and the park form is accepted - fixture data, no live store, no network.

A step for the owner that opens with a date and a clock time ("Thu Dec 10th 17:00 ...") put on his move with no wait sat there although he could not act before the time. The create and update tools
refuse it (service/gates.py gate_owner_step, step_ahead); the refusal names the form that parks it without his words.

  1  update: the call shape that was missed (step= for him, mover= him, then= the session, no until, no wait kind) is refused with the park form, nothing is stored
  2  the same call parked on the session (mover= the session, until= the day, wait_reason) is accepted and the item shows the session as mover
  3  the step reworded without the time is accepted; a deadline inside the step ("by <day> 17:00") is accepted; an opening time already past is accepted
  4  an unrelated write (the description) to an item already holding such a step is not refused
  5  create: the same step on his move is refused, the park form is accepted
  6  mutant: with the new check removed the replayed call is accepted (the refusal of 1 is the check's)
  7  update that changes only the mover to him, over a stored dated step: refused; the same with no future moment, a session as mover or a kept wait is accepted
  8  update that removes the park (clear_wait, until none) over a stored dated step: refused; with no future moment, a session as mover or the park left standing it is accepted
  9  update that asks a decision whose Decide part opens with a future time: refused; without the time or on a kept wait it is accepted
 10  mutant: with the check removed the writes of 7 to 9 are accepted

    tests/run-suite owner_step_ahead        -> exit 0 / 1"""
import contextlib, datetime, io, json, os, re, sys, pathlib, time, logging
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="ownerahead-"); T = pathlib.Path(tmp)
toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml   # never the host's fleet store
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/transcripts"]', toml); assert n == 1   # never the host's transcripts
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state/anchor-hub", "brain/projects"): (T / d).mkdir(parents=True)
MAIN, SIDE, BUILD, REVIEW = "home-delta-main", "home-delta-desk", "home-delta-builder", "home-delta-review"
ECHO, PEER, OTHER = "home-echo-main", "home-echo-desk", "home-golf-main"      # echo: a front-only project of two front agents; golf: another front-only project
U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate((MAIN, SIDE, BUILD, REVIEW, ECHO, PEER, OTHER), 1)}
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a", "url": "", "seen": "x"} for n, u in U.items()}))
page = lambda **kw: {"title": "T", "name": "T", "org": "home", "tags": [], "type": "project", "session": "", "status": "active", "board": [], "board_open": 0, **kw}
(T / "store/projects.json").write_text(json.dumps({"pages": {
    "projects/delta": page(title="Delta", name="Delta", agents={MAIN: "front", SIDE: "answers questions", BUILD: "builds it", REVIEW: "reviews it"},
                           back_agents={BUILD: "builds it", REVIEW: "reviews it"}),
    "projects/echo": page(title="Echo", name="Echo", agents={ECHO: "front", PEER: "answers questions"}),
    "projects/golf": page(title="Golf", name="Golf", agents={OTHER: "front"}),
    "projects/solo": page(title="Solo", name="Solo")}}))
(T / "store/next-id").write_text("40"); (T / "store/anchors.json").write_text("{}")
sys.path.insert(0, STACK); sys.path.insert(0, os.path.join(STACK, "tools")); logging.disable(logging.INFO)
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))
def rd(g):
    g = str(g); g = g if not g[:1].isdigit() else "a" + g
    return json.loads((T / f"store/{g[0]}/{g[1:]}.json").read_text())
def raw(i): return (T / f"store/a/{i}.json").read_bytes()
now0 = time.time()
def put(i, **meta):
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item {i}", "description": "- A thing\n- It lives here\n- Done when done", "status": "open",
        "updated": now0 - 60, "state_updated": now0 - 60, "confirmed": now0 - 60, "metadata": {"owner": BUILD, "project": "projects/delta", **meta}}))

from stackshot.web import server; from stackshot.web.tools import anchors as _wt_anchors; from stackshot.web.tools import route as _wt_route; from stackshot.audit import front_step as FS; from stackshot.model import steps as ST; from stackshot.audit import audit_run as AR
from stackshot.service import client_reads as client_reads_svc
from stackshot.service import update as _update_svc
from stackshot.core import instance as _core_instance
from stackshot.core import members as _own_members
from stackshot.anchors import anchors as _anc
from stackshot.core import config as _cfg
from stackshot.web import publish as _web_publish
from stackshot.web import page_debts as _web_page_debts
from stackshot.web.tools import create as _wt_create
from stackshot.web.tools import update as _wt_update
from stackshot.service import telling
_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
_web_page_debts._owing_note = lambda debtor: ""
telling.tell_woken = lambda *a, **k: None
OWNER = _own_members.first_name()
DESC = "- Goal: A thing\n- It lives here\n- Done when done"
def refusal(fn):
    try:
        fn(); return ""
    except Exception as e:  # noqa: BLE001
        return str(e)
def ordinal(n): return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"
tz = _cfg.tz(); today = datetime.datetime.now(tz).date()
def stamp(days, clock="17:00"):
    d = today + datetime.timedelta(days=days)
    return f"{d:%a} {d:%b} {ordinal(d.day)} {clock}", d
AHEAD, AHEAD_DAY = stamp(3)
PAST, _ = stamp(-3)
TAIL = "\uCCAB \uC5F0\uB77D\uC744 \uBC1B\uC73C\uBA74 \uC601\uC0C1 \uC778\uC99D\uC744 \uD55C\uB2E4"
STEP = f"{AHEAD} {TAIL}"
ASK = "Decide: a or b · Recommend: yes · Stakes: none · By: no date"
def stored_next(i): return rd(i)["metadata"].get("next") or ""
def mover_of(i): return rd(i)["metadata"].get("mover") or ""
def fresh(i, **meta): put(i, mover=BUILD, needs=[BUILD], next=f"{BUILD}: work on it", **meta)
def replay(i, **kw): return refusal(lambda: _wt_update.stackshot_update(item_id=f"a{i}", sender=BUILD, step=kw.pop("step", STEP), mover=kw.pop("mover", OWNER), then=BUILD, **kw))
def is_ahead_refusal(msg): return msg.startswith("Refused:") and AHEAD in msg and "Nothing was written." in msg

# ---- 1. the replayed call is refused with the park form
fresh(1); was = raw(1)
msg = replay(1)
check("1 update: step for him opening with a future time, mover = him, no wait: refused", is_ahead_refusal(msg), msg)
check("1 …the refusal names the park form: the session as mover, until with wait_reason, a next line of its own, the step raised at the wake, or the step without the time",
      all(w in msg for w in ("mover=", "until=", "wait_reason", "wait_kind=\"time\"", "wait_basis", "next", "step=", "without the time")), msg)
check("1 …and nothing is stored", raw(1) == was)

# ---- 2. the park form is accepted
fresh(2)
r = refusal(lambda: _wt_update.stackshot_update(item_id="a2", sender=BUILD, mover=BUILD, next=f"{BUILD}: raise his step shortly before {AHEAD}", until=AHEAD_DAY.isoformat(),
                                            wait_reason="the owner is called at that time, nothing to do before"))
check("2 update: mover = the session with until and wait_reason is accepted", r == "", r)
check("2 …and the item shows the session as its mover", mover_of(2) == BUILD, rd(2)["metadata"])

# ---- 3. what is not refused
fresh(3)
r = replay(3, step=f"{TAIL}")
check("3 update: the step reworded without the time is accepted", r == "" and TAIL in stored_next(3), (r, stored_next(3)))
fresh(4)
r = replay(4, step=f"\uC601\uC0C1 \uC778\uC99D\uC744 \uD55C\uB2E4, by {AHEAD} \uC774\uC804\uC5D0")
check("3 update: a deadline inside the step, not opening it, is accepted", r == "", r)
fresh(5)
r = replay(5, step=f"{PAST} {TAIL}")
check("3 update: an opening time already past is accepted", r == "", r)

# ---- 4. an unrelated write to an item already in that shape
put(6, mover=OWNER, needs=[OWNER], next=f"{OWNER}: {STEP}")
r = refusal(lambda: _wt_update.stackshot_update(item_id="a6", sender=BUILD, description=DESC + "\n- one more line"))
check("4 update: a write that only changes the description of an item already holding such a step is not refused", r == "" and "one more line" in rd(6)["description"], r)

# ---- 5. create
n0 = set(os.listdir(T / "store/a"))
msg = refusal(lambda: _wt_create.stackshot_create(subject="[home] the owner's dated step", description=DESC, project="projects/delta", sender=BUILD, mover=OWNER, then=BUILD, needs=["decision"], ask=ASK, next=f"{OWNER}: {STEP}"))
check("5 create: the same step on his move is refused with the park form and nothing is filed", is_ahead_refusal(msg) and "until=" in msg and set(os.listdir(T / "store/a")) == n0, msg)
r = refusal(lambda: _wt_create.stackshot_create(subject="[home] the owner's dated step parked", description=DESC, project="projects/delta", sender=BUILD, mover=BUILD, needs=[BUILD],
                                            next=f"{BUILD}: raise his step shortly before {AHEAD}", until=AHEAD_DAY.isoformat(), wait_reason="the owner is called at that time, nothing to do before"))
check("5 create: the park form is accepted", r == "", r)
r = refusal(lambda: _wt_create.stackshot_create(subject="[home] the owner's step without the time", description=DESC, project="projects/delta", sender=BUILD, mover=OWNER, then=BUILD, needs=["decision"], ask=ASK, next=f"{OWNER}: {TAIL}"))
check("5 create: the step without the time is accepted", r == "", r)

# ---- 6. mutant: the check removed
from stackshot.service import gates as _G
real = getattr(_G, "gate_step_ahead", None)
check("6 the new check is a function of service/gates.py (gate_step_ahead)", callable(real))
if real:
    _G.gate_step_ahead = lambda *a, **k: None
    try:
        fresh(7); r = replay(7)
    finally:
        _G.gate_step_ahead = real
    check("6 mutant: with the new check removed the replayed call is accepted (so 1's refusal is the check's)", r == "", r)

# ---- 7. a write that changes only the mover: the stored dated step reaches his move
def dated(i, **meta): put(i, mover=BUILD, needs=[BUILD], state="your-step", step=STEP, next=f"{BUILD}: work on it\n{OWNER}: {STEP}", **meta)
def plain(i, **meta): put(i, mover=BUILD, needs=[BUILD], state="your-step", step=TAIL, next=f"{BUILD}: work on it\n{OWNER}: {TAIL}", **meta)
def mover_write(i, **kw): return refusal(lambda: _wt_update.stackshot_update(item_id=f"a{i}", sender=BUILD, **kw))
dated(10); was = raw(10)
msg = mover_write(10, mover=OWNER, then=BUILD)
check("7 update: mover = him only, on an item whose stored step opens with a future time: refused with the park form", is_ahead_refusal(msg) and "until=" in msg, msg)
check("7 …and nothing is stored", raw(10) == was)
plain(11)
r = mover_write(11, mover=OWNER, then=BUILD)
check("7 update: the same mover write when the step has no future moment is accepted", r == "", r)
put(12, mover=BUILD, needs=[BUILD], step=STEP, next=f"{BUILD}: work on it\n{OWNER}: {STEP}")
r = mover_write(12, mover=BUILD, description=DESC + "\n- one more line")
check("7 update: the mover kept as a session (the step is not on his move) is accepted", r == "" and "one more line" in rd(12)["description"], r)
dated(13, until=AHEAD_DAY.isoformat(), wait_kind="time")
r = mover_write(13, mover=OWNER, then=BUILD)
check("7 update: mover = him while the item keeps its wait is accepted", r == "", r)

# ---- 8. a write that removes the park: the item lands on his move with the stored dated step
def parked(i, step=STEP, **meta): put(i, mover=OWNER, needs=[OWNER], then=BUILD, state="your-step", step=step, next=f"{BUILD}: raise it\n{OWNER}: {step}", until=AHEAD_DAY.isoformat(), wait_kind="time", **meta)
for n, (label, kw) in enumerate((("clear_wait", {"clear_wait": True}), ("until = none", {"until": "none"})), 20):
    parked(n); was = raw(n)
    msg = mover_write(n, **kw)
    check(f"8 update: {label} on a parked item whose stored step opens with a future time: refused with the park form", is_ahead_refusal(msg) and "until=" in msg, msg)
    check(f"8 …{label}: nothing is stored", raw(n) == was)
parked(22, step=TAIL)
r = mover_write(22, clear_wait=True)
check("8 update: clear_wait when the step has no future moment is accepted", r == "", r)
parked(23)
r = mover_write(23, description=DESC + "\n- one more line")
check("8 update: a write that leaves the park standing is accepted", r == "" and "one more line" in rd(23)["description"], r)
put(24, mover=BUILD, needs=[BUILD], step=STEP, next=f"{BUILD}: work on it\n{OWNER}: {STEP}", until=AHEAD_DAY.isoformat(), wait_kind="time")
r = mover_write(24, clear_wait=True)
check("8 update: clear_wait when the mover is a session (not his move) is accepted", r == "", r)

# ---- 9. a decision ask whose Decide part opens with the time: the server copies it into his step
ASK_AHEAD = f"Decide: {AHEAD} {TAIL} · Recommend: yes · Stakes: none · By: no date"
ASK_PLAIN = f"Decide: {TAIL} · Recommend: yes · Stakes: none · By: no date"
fresh(30); was = raw(30)
msg = mover_write(30, needs=["decision"], ask=ASK_AHEAD)
check("9 update: a decision ask whose Decide part opens with a future time, no wait: refused with the park form", is_ahead_refusal(msg) and "until=" in msg, msg)
check("9 …and nothing is stored", raw(30) == was)
fresh(31)
r = mover_write(31, needs=["decision"], ask=ASK_PLAIN)
check("9 update: the same ask without the time is accepted", r == "", r)
fresh(32, until=AHEAD_DAY.isoformat(), wait_kind="time")
r = mover_write(32, needs=["decision"], ask=ASK_AHEAD)
check("9 update: the dated ask on an item that keeps its wait is accepted (or refused for the wait, never for the time)", AHEAD not in r or "Refused: his step opens" not in r, r)

# ---- 10. mutant: with gate_step_ahead removed the new writes pass
if real:
    _G.gate_step_ahead = lambda *a, **k: None
    try:
        dated(40); r1 = mover_write(40, mover=OWNER, then=BUILD)
        parked(41); r2 = mover_write(41, clear_wait=True)
        fresh(42); r3 = mover_write(42, needs=["decision"], ask=ASK_AHEAD)
    finally:
        _G.gate_step_ahead = real
    check("10 mutant: with the check removed the mover write is accepted", r1 == "", r1)
    check("10 mutant: with the check removed the park removal is accepted", r2 == "", r2)
    check("10 mutant: with the check removed the dated ask is accepted", r3 == "", r3)

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.stdout.flush()
os._exit(1 if fails else 0)
