"""Scenario test for the check on a wait a session sets on its own item (self_wait.py) — fixture data, the tools called in-process, the model call stubbed (`self_wait._run`;
router.run_call raises, so a test that reached the real model would fail), no live store, no network, no claude.

Covers, through stackshot_update and stackshot_create (a session's write):
  the replay    an agent sets a wake and writes "apply the step at Monday's scheduled run" with a reason that names no blocker, and the fake model says the step can be done now: refused,
                the model's reason quoted, nothing written
  a blocker     the reason names a real blocker and the model says no: accepted and written
  no reason     a wake, or a dated own step, with no wait_reason (or a short one) is refused, naming wait_reason, and no call is made
  failure       a model that raises, answers with an error status, or answers unreadably lets the write through (fail open)
  a deadline    "ship the fix by <date>" and "due <date>" are no wait: no refusal, no call
  the cap       past [wait_guard] max_calls the write goes through unjudged; max_calls = 0 makes no call and the missing-reason refusal stays
  the switch    [wait_guard] enabled = false: no refusal, no call
  out of scope  a wait on another item, on his decision, a stored wait_kind, a hold with its wait_basis, a hand-off, a wake the item already carries, a step it already carried,
                a sender that is not the mover, and a create with no mover= of its own make no call
  a create      mover=<the sender> with a dated step is judged like an update
  park line     a park writes its line once; a later write that leaves the wait as it was writes none and does not park the item again
  units         dated_wait, parse_answer and the call's message

    uv run tests/self_wait_scenario.py        → exit 0 / 1"""
import contextlib, datetime as dt, json, logging, os, pathlib, re, subprocess, sys, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _env
tmp = _scratch.mkdtemp(prefix="selfwaittest-"); T = pathlib.Path(tmp)
BOARD = "https://board.example.org"


def write_toml():
    toml = _instance.apply(_instance.base_toml())
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml   # never the host's sala store (session links off)
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml = _instance.set_person(toml)
    for pat, rep in ((r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]'), (r'(?m)^board_url = "[^"]*"', f'board_url = "{BOARD}"'),
                     (r'(?m)^base_url = "[^"]*"', f'base_url = "{BOARD}"'),
                     (r'(?m)^ui_open = true', 'ui_open = false'), (r'(?m)^sync = false', 'sync = true'), (r'(?m)^issues_repo = ""', 'issues_repo = "o/r"'),
                     (r'(?m)^api_url = "[^"]*"', 'api_url = "http://127.0.0.1:9"'), (r'(?m)^token_file = ""', f'token_file = "{tmp}/github.token"')):
        toml, n = re.subn(pat, rep, toml); assert n == 1, pat
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")


write_toml()
(T / "github.token").write_text("test-token\n")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state/anchor-hub", "brain/projects", "secrets"): (T / d).mkdir(parents=True)
OWNER = "00000000-0000-4000-8000-000000000001"
AGENT = "00000000-0000-4000-8000-000000000002"
now = time.time()
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({OWNER: {"name": "home-here", "machine": "a", "seen": now}, AGENT: {"name": "home-agent", "machine": "a", "seen": now}}))
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project",
                                                                                "session": "home-agent", "status": "active", "board": [], "board_open": 0}}}))
DESC = "- Goal: A thing, finished when it works"
ASK = "Decide: whether to ship it now · Recommend: ship · Stakes: a day either way · By: no date"
OPTS = [{"label": "Wait", "line": "Wait for the next release", "recommended": False}, {"label": "Ship", "line": "Ship it now as it is", "recommended": True}]
def item(i, status="open", **meta):
    base = {"owner": OWNER, "project": "projects/alpha", "needs": ["home-agent"], "next": "home-agent: build it"}
    base.update(meta)
    for k in [k for k, v in base.items() if v is None]: base.pop(k)
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item a{i}", "description": DESC, "status": status,
                                                     "updated": now - 3600, "state_updated": now - 3600, "confirmed": now - 3600, "metadata": base}))
for i in range(1, 40):
    item(i)                                                       # items in the agent's hands, one open step each
(T / "store/next-id").write_text("200"); (T / "store/anchors.json").write_text("{}")
(T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\n---\n\n# Alpha\n")
git = lambda *a: subprocess.run(["git", "-C", f"{tmp}/store", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)
git("init", "-q"); git("add", "-A"); git("commit", "-q", "-m", "fixture")
sys.path.insert(0, STACK); logging.disable(logging.INFO)
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))
def rd(i): return json.loads((T / f"store/a/{i}.json").read_text())
def mt(i): return rd(i)["metadata"]
def files(): return sorted(p.name for p in (T / "store/a").glob("*.json"))

from stackshot.web import server; from stackshot.web.tools import anchors as _wt_anchors; from stackshot.web.tools import route as _wt_route; from stackshot.waits import self_wait as SW; from stackshot.router import router as R
from stackshot.core import config as _cfg
from fastmcp.exceptions import ToolError
from stackshot.web import publish as _web_publish
from stackshot.web import page_debts as _web_page_debts
from stackshot.web.tools import complete as _wt_complete
from stackshot.web.tools import create as _wt_create
from stackshot.web.tools import update as _wt_update
from stackshot.service import gates as _G
from stackshot.waits import waiting as _WT  # the wait is stored as one date, until: these read it as the old fields were read
hd_ = lambda m: bool(m.get("hold") or _WT.stored_until(m))
wk_ = lambda m: _WT.wake_value(m)
ab_ = lambda m: _WT.stored_until(m) or m.get("ask_by")
_env.no_publish()
_web_page_debts._owing_note = lambda debtor: ""        # the page rule is not under test here
def _no_claude(*a, **k): raise AssertionError("the real model was called")
R.run_call = _no_claude
CALLS = []
ANSWER = None
def fake_run(message):
    CALLS.append(message)
    if isinstance(ANSWER, Exception): raise ANSWER
    return ANSWER
SW._run = fake_run
def answer(can, why="nothing blocks it"): return {"status": "ok", "text": json.dumps({"can_do_now": can, "reason": why})}
def reset(ans=None):
    global ANSWER
    CALLS.clear(); SW._CALLS.clear(); ANSWER = ans if ans is not None else answer(False, "the build is still running")
@contextlib.contextmanager
def cfg(**kw):
    g = _cfg.CFG.setdefault("wait_guard", {}); was = dict(g); g.update(kw)
    try: yield
    finally: g.clear(); g.update(was)
ZONE_OFFSET = dt.timedelta(hours=4)      # the instance zone is Asia/Dubai: UTC+4, no daylight saving
TODAY = dt.datetime.now(dt.timezone(ZONE_OFFSET)).date()
D = lambda n: (TODAY + dt.timedelta(days=n)).isoformat()
REASON = "the vendor's build has to finish before the part can be applied"
def upd(i, **kw): return _wt_update.stackshot_update(f"a{i}", sender="home-agent", **kw)
def mk(**kw):
    kw = {"subject": "[home] a new thing", "description": DESC, "project": "projects/alpha", "next": "home-agent: build it", "sender": "home-agent", "mover": "home-agent", **kw}
    return _wt_create.stackshot_create(**kw)
def refused(name, f, *want, i=None, calls=None):
    was = rd(i) if i is not None else None
    try:
        out = f(); check(name, False, out)
    except ToolError as e:
        check(name, all(w in str(e) for w in want) and (was is None or rd(i) == was) and (calls is None or len(CALLS) == calls), (str(e), len(CALLS)))
def passes(name, f, calls):
    try:
        out = f(); check(name, len(CALLS) == calls, (out, len(CALLS)))
        return out
    except ToolError as e:
        check(name, False, str(e))
def quiet(name, f):
    try: f()
    except ToolError: pass
    check(name, len(CALLS) == 0, len(CALLS))

# ---- the replay
reset(answer(True, "the machines the step needs are online, so it can be applied now"))
refused("replay: a wake and a step at Monday's scheduled run, no blocker, the model says do it now: refused", lambda: upd(1, wake=D(7) + "T10:00", next="home-agent: apply the step at Monday's scheduled run", wait_reason="the scheduled run is when it is applied"),
        "can be done now", "the machines the step needs are online", "Do the step now", i=1, calls=1)
check("replay: the model got the step, the wait and the reason", all(w in CALLS[0] for w in ("<step>", "apply the step", "<reason>the scheduled run is when it is applied", D(7))), CALLS[0] if CALLS else None)
check("replay: nothing was written (no wake)", not wk_(mt(1)), mt(1))

# ---- a real blocker, the model says no
reset(answer(False, "the build is still running"))
passes("blocker: the reason names a real blocker and the model says no: accepted", lambda: upd(2, wake=D(3), next="home-agent: apply the step once the build is done", wait_reason=REASON), 1)
check("blocker: the wake is written and wait_reason is kept as the wait's own record, bound to that date", wk_(mt(2)) and (mt(2).get("wait_reason") or {}).get("text") == REASON, mt(2))

# ---- no reason
reset()
refused("no reason: a wake without wait_reason is refused, naming the parameter", lambda: upd(3, wake=D(2)), "wait_reason", "a wait on your own item needs its reason", i=3, calls=0)
try:
    upd(3, wake=D(2)); no_reason_msg = ""
except ToolError as e_:
    no_reason_msg = str(e_)
check("no reason: the refusal shows the call again with wait_reason added, and the park for a date outside the work", f'To wait, send the same call again: until="{D(2)}", wait_reason="<what the step waits on that is not available now>".' in no_reason_msg
      and 'until="YYYY-MM-DD", wait_kind="time" and wait_basis="<what happens> YYYY-MM-DD"' in no_reason_msg, no_reason_msg[-400:])
reset(); item(41)
passes("no reason: the shown call, sent again with a reason in place of the placeholder, goes through", lambda: upd(41, wake=D(2), wait_reason=REASON), 1)
check("no reason: …and the wake is stored", wk_(mt(41)) == D(2), mt(41))
reset()
refused("no reason: a dated own step without wait_reason is refused", lambda: upd(3, next=f"home-agent: apply the step on {D(4)}"), "wait_reason", i=3, calls=0)
refused("no reason: a reason that is too short is refused", lambda: upd(3, wake=D(2), wait_reason="later"), "wait_reason", i=3, calls=0)
refused("no reason: tomorrow reads as a wait", lambda: upd(3, next="home-agent: apply the step tomorrow"), "wait_reason", i=3, calls=0)

# ---- the call fails: fail open
for name, ans in (("raises", RuntimeError("boom")), ("answers an error status", {"status": "timeout", "text": "", "note": "killed"}), ("answers something unreadable", {"status": "ok", "text": "I think so"})):
    reset(ans)
    passes(f"failure: a model that {name} lets the write through", lambda: upd(4, wake=D(5), wait_reason=REASON), 1)
    check(f"failure: …and the wake is written ({name})", wk_(mt(4)) == D(5), wk_(mt(4)))
    upd(4, clear_wake=True)

# ---- a deadline is no wait
reset(answer(True, "should never be asked"))
for n, line in ((5, f"home-agent: ship the fix by {D(3)}"), (20, f"home-agent: ship the fix, due {D(3)}"), (21, f"home-agent: finish before {D(3)}")):
    passes(f"deadline: {line!r} is no wait: no refusal, no call", lambda: upd(n, next=line), 0)
    check(f"deadline: the line is written ({n})", line in mt(n)["next"], mt(n))

# ---- more deadline spellings are no wait (a false refusal is the costly error)
reset(answer(True, "should never be asked"))
for n, line in ((22, "home-agent: ship it, due: 2026-11-20"), (23, "home-agent: Deadline: Nov 20"), (24, "home-agent: ship it by the end of the day on Nov 20th"),
                (25, "home-agent: ship it Nov 20 at the latest"), (26, "home-agent: target Nov 20th"), (27, "home-agent: ETA Nov 20"), (28, "home-agent: run ./tomorrow.sh to rebuild the index")):
    passes(f"deadline: {line!r} is no wait: no refusal, no call", lambda: upd(n, next=line), 0)

# ---- a wake re-sent is no new wait; a bad wake gets its own refusal and no call
reset(answer(True, "should never be asked"))
item(30, wake=D(4) + "T10:00")
passes("wake: the stored wake re-sent with a space for the T sets nothing: no reason, no call", lambda: upd(30, wake=D(4) + " 10:00"), 0)
item(31, wake=D(4))
passes("wake: a stored date-only wake re-sent sets nothing", lambda: upd(31, wake=D(4)), 0)
refused("wake: a wake that is no date is refused by the wake check, with no model call", lambda: upd(32, wake="next tuesday", wait_reason=REASON), "metadata.wake must be", i=32, calls=0)
refused("wake: a wake in the past is refused by the wake check, with no model call", lambda: upd(33, wake="2020-01-01", wait_reason=REASON), "wake must be in the future", i=33, calls=0)
refused("wake: a bad wake with no reason is refused for the wake, not for the reason", lambda: upd(34, wake="2020-01-01"), "wake must be in the future", i=34, calls=0)
refused("wake: a new, different wake still needs its reason", lambda: upd(30, wake=D(5) + "T10:00"), "wait_reason", i=30, calls=0)

# ---- ordinary lines that name a weekday or a run write with no reason and no call; a plain wait still needs its reason
reset(answer(True, "should never be asked"))
for n, line in ((35, "home-agent: read Monday's update from the vendor and apply it"), (36, "home-agent: Rae said on Monday that the plan holds; implement it"),
                (37, "home-agent: document how the next nightly run works")):
    passes(f"ordinary: {line!r} is no wait: no refusal, no call", lambda: upd(n, next=line), 0)
refused("ordinary: a plain wait (after the weekend) still needs its reason", lambda: upd(38, next="home-agent: check after the weekend"), "wait_reason", i=38, calls=0)

# ---- the cap and the switch
reset(answer(True, "nothing blocks it"))
with cfg(max_calls=1):
    refused("cap: the first call in the hour is judged", lambda: upd(6, wake=D(2), wait_reason=REASON), "can be done now", calls=1)
    passes("cap: the next one past max_calls goes through unjudged", lambda: upd(6, wake=D(2), wait_reason=REASON), 1)
reset(answer(True))
with cfg(max_calls=0):
    refused("cap: max_calls = 0 makes no call and the missing-reason refusal stays", lambda: upd(7, wake=D(2)), "wait_reason", calls=0)
    passes("cap: max_calls = 0 with a reason goes through, no call", lambda: upd(7, wake=D(2), wait_reason=REASON), 0)
reset(answer(True))
with cfg(enabled=False):
    passes("switch: enabled = false, no reason: accepted, no call", lambda: upd(8, wake=D(2), next=f"home-agent: apply on {D(3)}"), 0)

# ---- out of scope: no call
reset(answer(True))
quiet("scope: a wait on another open item (after) makes no call", lambda: upd(9, after=["a2"], wake=D(3), next=f"home-agent: apply on {D(3)}"))
quiet("scope: a wait on his decision (needs=decision) makes no call", lambda: upd(10, needs="decision", ask=ASK, options=OPTS, wake=D(3)))
quiet("scope: a stored wait kind makes no call", lambda: upd(11, wait_kind="relay", wake=D(3)))
quiet("scope: a park (hold with its wait_basis) makes no call", lambda: upd(12, hold=True, wake=D(3), wait_basis=f"the vendor ships the part {D(3)}"))
quiet("scope: a hand-off to another session makes no call", lambda: upd(13, next=f"home-here: take it on {D(3)}"))
j = rd(14); j["metadata"]["wake"] = D(3); (T / "store/a/14.json").write_text(json.dumps(j))
quiet("scope: a wake the item already carries is no new wait", lambda: upd(14, wake=D(3)))
j = rd(15); j["metadata"]["next"] = f"home-agent: apply on {D(3)}"; (T / "store/a/15.json").write_text(json.dumps(j))
quiet("scope: a dated step the item already carried is no new wait", lambda: upd(15, next=f"home-agent: apply on {D(3)}"))
quiet("scope: a sender that is not the mover makes no call", lambda: _wt_update.stackshot_update("a16", sender="home-here", wake=D(3)))
quiet("scope: a close makes no call", lambda: _wt_complete.stackshot_complete("a17", sender="home-agent", outcome="done", reason="finished by " + D(1)))
quiet("scope: an undated write makes no call", lambda: upd(18, next="home-agent: build it, then test it"))
quiet("scope: a past date is no wait", lambda: upd(19, next=f"home-agent: the build of {D(-3)} failed, fix it"))

# ---- a wait_basis the update tool drops (a wake within the cap needs none) is no reason: the wake is judged as if it were not sent; one it keeps (a wake past the cap) names its own reason
CAP = int(_WT.cap_days())
for n in (41, 42, 43, 44, 45): item(n)
reset(answer(True))
refused("basis dropped: a wake within the cap with a basis and no reason, on the sender's own item, is refused as without the basis", lambda: upd(41, wake=D(3), wait_basis=f"the vendor visits {D(3)}"), "wait_reason", i=41, calls=0)
refused("basis dropped: …a basis of any words is no way round it", lambda: upd(41, wake=D(3), wait_basis=f"x {D(3)}"), "wait_reason", i=41, calls=0)
refused("basis dropped: …with a reason, the model judges the step (yes refuses) as for a wake sent alone", lambda: upd(42, wake=D(3), wait_basis=f"the vendor visits {D(3)}", wait_reason=REASON), "can be done now", i=42, calls=1)
reset(answer(False, "the vendor has not replied"))
passes("basis dropped: …no: the wake is accepted, one call", lambda: upd(43, wake=D(3), wait_basis=f"the vendor visits {D(3)}", wait_reason=REASON), 1)
check("basis dropped: …the basis is not stored and the wake is", "wait_basis" not in mt(43) and bool(wk_(mt(43)) or _WT.stored_until(mt(43))), mt(43))
reset(answer(True))
passes("basis kept: a wake just past the cap with its basis is no wait of the sender's without a reason: accepted, no call", lambda: upd(44, wake=D(CAP + 1), wait_basis=f"the vendor visits {D(CAP + 1)}"), 0)
check("basis kept: …and the basis is stored", bool(_WT.basis_of(mt(44))), mt(44))
passes("basis kept: a wake far past the cap with its basis: accepted, no call", lambda: upd(45, wake=D(40), wait_basis=f"the vendor visits {D(40)}"), 0)

# a basis word that clears (none, clear, -) is no basis, clear_wait does not excuse a dropped one, and a basis beside clear_wake or clear_hold is the update tool's refusal (no model call is spent on it)
for n in range(46, 62): item(n)
for k, w in enumerate(("none", "clear", "-", "NONE")):
    reset(answer(True))
    refused(f"basis word {w!r}: an in-window wake on the sender's own item with no reason is refused as without a basis, no call", lambda w=w, n=46 + k: upd(n, wake=D(3), wait_basis=w), "wait_reason", i=46 + k, calls=0)
reset(answer(True))
refused("basis word: …with a reason, the model judges the step (yes refuses)", lambda: upd(50, wake=D(3), wait_basis="none", wait_reason=REASON), "can be done now", i=50, calls=1)
reset(answer(False, "the vendor has not replied"))
passes("basis word: …no: the wake is accepted, one call", lambda: upd(51, wake=D(3), wait_basis="clear", wait_reason=REASON), 1)
check("basis word: …and no basis is stored", "wait_basis" not in mt(51) and bool(wk_(mt(51)) or _WT.stored_until(mt(51))), mt(51))
reset(answer(True))
refused("clear_wait: an in-window wake with a basis the tool drops and no reason is refused, no call", lambda: upd(52, wake=D(3), wait_basis=f"the vendor visits {D(3)}", clear_wait=True), "wait_reason", i=52, calls=0)
refused("clear_wait: …a basis of junk words is no way round it", lambda: upd(52, wake=D(3), wait_basis="x", clear_wait=True), "wait_reason", i=52, calls=0)
refused("clear_wait: …with a reason, the model judges the step (yes refuses)", lambda: upd(53, wake=D(3), wait_basis=f"the vendor visits {D(3)}", clear_wait=True, wait_reason=REASON), "can be done now", i=53, calls=1)
reset(answer(True))
refused("clear_wake with a basis and a reason: refused by the write itself, no model call (the early return holds it: the dated step would be judged without it)", lambda: upd(54, next=f"home-agent: apply on {D(3)}", clear_wake=True, wait_basis=f"the vendor visits {D(3)}", wait_reason=REASON), i=54, calls=0)
refused("clear_hold with a basis and a reason: refused by the write itself, no model call", lambda: upd(55, wake=D(3), clear_hold=True, wait_basis=f"the vendor visits {D(3)}", wait_reason=REASON), i=55, calls=0)
reset(answer(True))
passes("basis kept: a wake past the cap with its basis still passes with no call", lambda: upd(56, wake=D(CAP + 5), wait_basis=f"the vendor visits {D(CAP + 5)}"), 0)

# a wait_kind of none, clear or - is a clear of the wait, never a kind: the wake is judged as sent without it
for n in range(62, 80): item(n)
for k, w in enumerate(("none", "clear", "-", "NONE")):
    reset(answer(True))
    refused(f"wait_kind {w!r}: an in-window wake on the sender's own item with no reason is refused, no call", lambda w=w, n=62 + k: upd(n, wake=D(3), wait_kind=w), "wait_reason", i=62 + k, calls=0)
reset(answer(True))
refused("wait_kind: …until= as the date is judged the same", lambda: upd(66, until=D(3), wait_kind="none"), "wait_reason", i=66, calls=0)
refused("wait_kind: …with a reason, the model judges the step (yes refuses), one call", lambda: upd(67, wake=D(3), wait_kind="clear", wait_reason=REASON), "can be done now", i=67, calls=1)
reset(answer(False, "the vendor has not replied"))
passes("wait_kind: …no: the wake is accepted, one call", lambda: upd(68, wake=D(3), wait_kind="-", wait_reason=REASON), 1)
check("wait_kind: …and no kind is stored", not mt(68).get("wait_kind") and bool(wk_(mt(68)) or _WT.stored_until(mt(68))), mt(68))
reset(answer(True))
refused("wait_kind: …with a basis the tool drops too and no reason: refused, no call", lambda: upd(69, wake=D(3), wait_kind="none", wait_basis=f"the vendor visits {D(3)}"), "wait_reason", i=69, calls=0)
refused("wait_kind: …with that basis and a reason, the model judges the step, one call", lambda: upd(70, wake=D(3), wait_kind="none", wait_basis=f"the vendor visits {D(3)}", wait_reason=REASON), "can be done now", i=70, calls=1)
# a clearing basis word is no basis whatever its case: judged beside a wake past the cap and beside a dated step
reset(answer(False, "the vendor has not replied"))
refused("basis word: NONE beside a wake past the cap is judged (one call), then refused by the cap itself", lambda: upd(71, wake=D(CAP + 5), wait_basis="NONE", wait_reason=REASON), "a wait runs at most", i=71, calls=1)
reset(answer(False, "the vendor has not replied"))
passes("basis word: NONE beside clear_wake and a dated step is judged, one call", lambda: upd(72, next=f"home-agent: apply on {D(3)}", clear_wake=True, wait_basis="NONE", wait_reason=REASON), 1)
reset(answer(False, "the vendor has not replied"))
passes("basis word: NONE beside clear_hold and a dated step is judged, one call", lambda: upd(73, next=f"home-agent: apply on {D(3)}", clear_hold=True, wait_basis="NONE", wait_reason=REASON), 1)
# an item that holds a time wait keeps a basis for its wake: the check and the tool agree, with clear_wait too
reset(answer(True))
item(74, wait_kind="time", wake=D(2)); item(75, hold=True, wake=D(2), wait_basis={"text": f"the vendor visits {D(2)}", "by": "home-agent", "at": now})
for n in (74, 75):
    out = passes(f"stored time wait a{n}: clear_wait with an in-window wake and a window basis: the check judges nothing (no call), as the tool keeps the basis", lambda n=n: upd(n, clear_wait=True, wake=D(3), wait_basis=f"the soak ends {D(3)}"), 0)
    check(f"stored time wait a{n}: …and the tool stores the basis it kept", bool(_WT.basis_of(mt(n))), (out, mt(n)))

# the check reads `held` as the update tool does: a stored until stands as the old working fields first (until_write.unfold_item), so the two cannot differ
HELD_LOG = []
_real_bu = _G.basis_unneeded
def _bu_logged(it, wake, held=False):
    HELD_LOG.append((sys._getframe(1).f_code.co_name, bool(held))); return _real_bu(it, wake, held)
_G.basis_unneeded = _bu_logged
@contextlib.contextmanager
def guards(on):
    m = _cfg.CFG.setdefault("model", {}); was = m.get("guards", "unset"); m["guards"] = on
    try: yield
    finally:
        if was == "unset": m.pop("guards", None)
        else: m["guards"] = was
STEP = lambda: f"home-agent: apply on {D(3)}"
for n in range(80, 120): item(n)
for n, kw in ((80, {"until": D(2)}), (81, {"until": D(2)}), (82, {"until": f"{D(2)} 10:00"}), (83, {"until": f"{D(2)} 10:00"})): item(n, **kw)
for k, (n, kw) in enumerate(((80, {"clear_wait": True}), (81, {"wait_kind": "none"}), (82, {"clear_wait": True}), (83, {"wait_kind": "none"}))):
    reset(answer(True))
    form = "date-only" if n < 82 else "timed"
    refused(f"until form ({form}) {tuple(kw)[0]}: a dated step with a basis the tool drops and no reason is refused as without the basis, no call", lambda n=n, kw=kw: upd(n, next=STEP(), wait_basis="x", **kw), "wait_reason", i=n, calls=0)
    refused(f"until form ({form}) {tuple(kw)[0]}: …with a reason, the model judges the step (yes refuses), one call", lambda n=n, kw=kw: upd(n, next=STEP(), wait_basis="x", wait_reason=REASON, **kw), "can be done now", i=n, calls=1)
# gate and tool agree on `held` for every way a wait is stored (the until form included): each call that reaches both logs the same value from both
STATES = (("until date-only", dict(until=D(2))), ("until timed", dict(until=f"{D(2)} 10:00")), ("until with a kind time", dict(until=D(2), wait_kind="time")),
          ("until with a basis", dict(until=D(2), wait_basis={"text": f"the vendor visits {D(2)}", "by": "home-agent", "at": now})), ("wake with a hold", dict(hold=True, wake=D(2))),
          ("wake with a kind time", dict(wait_kind="time", wake=D(2))), ("no wait", {}))
for k, (name, kw) in enumerate(STATES):
    n = 90 + k; item(n, **kw)
    for j, extra in enumerate(({"clear_wait": True}, {"wait_kind": "none"})):
        if j: n = 100 + k; item(n, **kw)
        reset(answer(False, "the vendor has not replied")); HELD_LOG.clear()
        try: upd(n, next=STEP(), wait_basis=f"the soak ends {D(2)}", wait_reason=REASON, **extra)
        except ToolError: pass
        g = [h for who, h in HELD_LOG if who == "gate_self_wait"]; t = [h for who, h in HELD_LOG if who == "update_unlocked"]
        if "hold" in name: check(f"agreement: {name}, {tuple(extra)[0]}: a stored hold is no wait the check judges (it returns before it reads held), the tool reads it held", not g and t == [True], (g, t))
        else: check(f"agreement: {name}, {tuple(extra)[0]}: the gate and the tool both read held, and read the same", bool(g) and bool(t) and g == t, (g, t))
# a padded wait_kind is the same clear
for n in (84, 85): item(n)
reset(answer(True))
refused("wait_kind ' none ': padded, still a clear of the wait: an in-window wake with no reason is refused, no call", lambda: upd(84, wake=D(3), wait_kind=" none "), "wait_reason", i=84, calls=0)
refused("wait_kind ' Clear ': …in any case", lambda: upd(85, wake=D(3), wait_kind=" Clear "), "wait_reason", i=85, calls=0)
# a wait_kind of none (or clear_wait) on an item that stores a wait clears it for the check too: the dated step is judged as the step of an item in work
for n, kw in ((86, dict(wait_kind="time", until=D(2))), (87, dict(wait_kind="time", until=D(2)))):
    item(n, **kw)
reset(answer(True))
refused("stored wait: wait_kind none clears it for the check: a dated step with a reason is judged (yes refuses), one call", lambda: upd(86, next=STEP(), wait_kind="none", wait_reason=REASON), "can be done now", i=86, calls=1)
reset(answer(True))
refused("stored wait: clear_wait clears it for the check: a dated step with a reason is judged (yes refuses), one call", lambda: upd(87, next=STEP(), clear_wait=True, wait_reason=REASON), "can be done now", i=87, calls=1)
reset(answer(True))
refused("stored wait: wait_kind none and a dated step with no reason is refused, no call", lambda: upd(86, next=STEP(), wait_kind="none"), "wait_reason", i=86, calls=0)
# with the model guards off nothing is held: the same call as the stored time wait above (a basis the tool drops) is judged as without a basis
item(88, wait_kind="time", until=D(2))
for n in (88,):
    with guards(False):
        reset(answer(True))
        refused(f"guards off a{n}: clear_wait with an in-window wake and a basis and no reason is refused as without the basis, no call", lambda n=n: upd(n, clear_wait=True, wake=D(3), wait_basis=f"the soak ends {D(3)}"), "wait_reason", i=n, calls=0)

# the check reads the item's wait for `held` only when the call carries a basis: a call with none derives nothing extra
READS = []
_real_rtw = _G.reads_time_wait
_G.reads_time_wait = lambda it: (READS.append(1), _real_rtw(it))[1]
item(107, until=D(2))
reset(answer(False, "the vendor has not replied")); READS.clear()
passes("no basis: a dated step with a reason is judged (one call) and the wait is not read for held", lambda: upd(107, next=STEP(), clear_wait=True, wait_reason=REASON), 1)
check("no basis: …reads_time_wait ran for nobody", not READS, READS)
item(108, until=D(2)); reset(answer(False, "the vendor has not replied")); READS.clear()
passes("basis: …the same step with a basis the tool drops reads the wait for held", lambda: upd(108, next=STEP(), clear_wait=True, wait_basis="x", wait_reason=REASON), 1)
check("basis: …reads_time_wait ran", bool(READS), READS)
_G.reads_time_wait = _real_rtw

# ---- a create
reset(answer(True, "it can start now"))
before = files()
refused("create: mover=<the sender> with a dated step and no reason is refused", lambda: mk(next=f"home-agent: apply on {D(3)}"), "wait_reason", calls=0)
refused("create: with a reason the model judges it: yes refuses", lambda: mk(next=f"home-agent: apply on {D(3)}", wait_reason=REASON), "can be done now", calls=1)
check("create: nothing was created by the refusals", files() == before, files())
reset(answer(False, "the vendor has not replied"))
passes("create: the model says no: created", lambda: mk(next=f"home-agent: apply on {D(3)}", wait_reason=REASON), 1)
reset(answer(True))
passes("create: no mover= (the builder moves it) makes no call", lambda: mk(mover="", next=f"home-agent: apply on {D(3)}"), 0)

# ---- units
today = dt.date(2026, 11, 4)         # a Wednesday
for line, want in (("home-agent: apply it at Monday's scheduled run", "Monday"), ("home-agent: ship it tomorrow", "tomorrow"), ("home-agent: apply on 2026-11-20", "2026-11-20"),
                   ("home-agent: apply Nov 20th", "Nov 20th"), ("home-agent: revisit next week", "next week"), ("home-agent: ship by Nov 20th", ""), ("home-agent: due 2026-11-20", ""),
                   ("home-agent: build it on Wednesday", ""), ("home-agent: the build of 2026-11-01 failed", ""), ("home-agent: build it, then test it", ""),
                   ("home-agent: ship it no later than Nov 20th", ""), ("home-agent: use `Nov 20th` in the config", "")):
    got = SW.dated_wait(line, today)
    check(f"unit: dated_wait({line!r}) -> {want!r}", (got != "") == (want != "") and (not want or want.lower() in got.lower()), got)
# deadlines in the spellings the first version missed: none is a wait
for line in ("home-agent: ship it, due: 2026-11-20", "home-agent: Deadline: Nov 20", "home-agent: ship it by the end of the day on Nov 20th", "home-agent: ship it Nov 20 at the latest",
             "home-agent: target Nov 20th", "home-agent: ETA Nov 20", "home-agent: ship it by tomorrow", "home-agent: finish by next Monday", "home-agent: ship it Nov 20 or earlier",
             "home-agent: run ./tomorrow.sh now", "home-agent: fix tomorrow.sh", "home-agent: done within 2 days"):
    check(f"unit: deadline {line!r} is no wait", SW.dated_wait(line, today) == "", SW.dated_wait(line, today))
# waits the first version missed, and "tomorrow" as a word
for line, want in (("home-agent: apply it at the next nightly run", "next nightly run"), ("home-agent: apply it at the next scheduled run", "next scheduled run"), ("home-agent: apply it on the next daily run", "next daily run"),
                   ("home-agent: check after the weekend", "after the weekend"), ("home-agent: re-check in 3 days", "in 3 days"), ("home-agent: re-check in two weeks", "in two weeks"),
                   ("home-agent: apply at Monday's run", "Monday"), ("home-agent: apply at Monday's scheduled run", "Monday"), ("home-agent: wait until Friday", "Friday"),
                   ("home-agent: re-run on Fri", "Fri"), ("home-agent: re-run next Wednesday", "next Wednesday"), ("home-agent: retry tomorrow.", "tomorrow"), ("home-agent: ship by Friday, then apply after Nov 20", "Nov 20"),
                   ("home-agent: to be applied on Monday", "Monday")):
    got = SW.dated_wait(line, today)
    check(f"unit: wait {line!r} -> {want!r}", want.lower() in got.lower() and got != "", got)
# ordinary text with a weekday or a date word that is no plan stays uncaught
for line in ("home-agent: read Monday's incident log", "home-agent: the Monday standup notes say it works", "home-agent: it failed on Monday", "home-agent: the fix merged on Monday",
             "home-agent: the job has been red since Monday", "home-agent: compare with last Friday's numbers", "home-agent: the build of 2026-11-01 failed", "home-agent: read the in-3-days report"):
    check(f"unit: {line!r} is no wait", SW.dated_wait(line, today) == "", SW.dated_wait(line, today))
# ordinary work that names a weekday, a day word or a run is no wait (a false refusal is the costly error)
for line in ("home-agent: re-run Monday's build and compare", "home-agent: read Monday's update from the vendor and apply it", "home-agent: review Tuesday's release notes",
             "home-agent: check Monday's deploy log for errors", "home-agent: look at Monday's sync result",
             "home-agent: Rae said on Monday that the plan holds; implement it", "home-agent: Rae told me on Monday to ship it", "home-agent: write down what Sam found on Tuesday",
             "home-agent: look into the issue seen on Monday", "home-agent: use the answer Sam gave on Thursday", "home-agent: the call on Friday went well; write it up",
             "home-agent: the check on Monday failed", "home-agent: write up the next Monday standup", "home-agent: compare with the numbers from Tuesday",
             "home-agent: the build finished in 2 days; compare timings", "home-agent: add a test for the retry in 3 days case", "home-agent: fix the retry-in-3-days config",
             "home-agent: document how the next nightly run works", "home-agent: add the next scheduled run to the docs", "home-agent: test the tomorrow parser", "home-agent: review tomorrow's agenda"):
    check(f"unit: ordinary line {line!r} is no wait", SW.dated_wait(line, today) == "", SW.dated_wait(line, today))
# a noun phrase around the day, a possessive "next week's", and verbs that only look like plans
for line in ("home-agent: write the plan for next week's planning doc", "home-agent: fix the cron so it runs next week's batch correctly",
             "home-agent: release notes for next month's version are drafted; check them", "home-agent: check why the release on Monday failed",
             "home-agent: run the test suite for the Tuesday fixture", "home-agent: schedule the review on Friday with the vendor", "home-agent: plan the demo on Thursday",
             "home-agent: queue the report for Monday's digest"):
    check(f"unit: ordinary line {line!r} is no wait", SW.dated_wait(line, today) == "", SW.dated_wait(line, today))
# a day or "next week" as a modifier of a noun, and "look" as a word of its own: no wait
for line in ("home-agent: look at the Monday failures", "home-agent: look for the Monday entry", "home-agent: look at logs on Monday night", "home-agent: look at it again after the weekend deploy failed",
             "home-agent: run tests on Monday data", "home-agent: apply patch for Tuesday build", "home-agent: retry job on Monday cluster", "home-agent: check results on Tuesday host",
             "home-agent: merge PR on Monday branch", "home-agent: deploy build on Wednesday server", "home-agent: check logs for Tuesday outage", "home-agent: ask what next week looks like",
             "home-agent: ship the release next week plan doc", "home-agent: ping the vendor regarding Monday", "home-agent: apply the policy effective Monday", "home-agent: retry the weekend job fix",
             "home-agent: wait for Monday morning's report", "home-agent: apply on Friday by noon", "home-agent: ship on Monday by 5pm"):
    check(f"unit: ordinary line {line!r} is no wait", SW.dated_wait(line, today) == "", SW.dated_wait(line, today))
# the waits that are still caught
for line, want in (("home-agent: apply at Monday's scheduled run", "Monday"), ("home-agent: after the weekend", "after the weekend"), ("home-agent: in 3 days check the build", "in 3 days"),
                   ("home-agent: re-run next Monday", "next Monday"), ("home-agent: tomorrow", "tomorrow"), ("home-agent: apply it on Monday", "on Monday"), ("home-agent: Monday: apply the step", "Monday"),
                   ("home-agent: the fix will land on Friday", "on Friday"), ("home-agent: retry in 2 weeks", "in 2 weeks"), ("home-agent: ship it tomorrow morning", "tomorrow"),
                   ("home-agent: apply on Monday", "on Monday"), ("home-agent: will ship on Friday", "on Friday"), ("home-agent: then apply on Friday", "on Friday"),
                   ("home-agent: retry on Friday", "on Friday"), ("home-agent: ship it next week", "next week"), ("home-agent: wait until next week", "next week"), ("home-agent: next week: check the build", "next week"),
                   ("home-agent: wait until Friday for the vendor build", "Friday"), ("home-agent: apply on Monday once the build is done", "on Monday"), ("home-agent: retry next week while the vendor is away", "next week"),
                   ("home-agent: wait until Monday per the vendor", "Monday"), ("home-agent: apply it on Monday during the window", "on Monday"), ("home-agent: ship tomorrow as planned", "tomorrow"),
                   ("home-agent: apply it on Monday via the cron", "on Monday")):
    got = SW.dated_wait(line, today)
    check(f"unit: still a wait {line!r} -> {want!r}", got != "" and want.lower() in got.lower(), got)
check("unit: parse_answer reads a bare object", SW.parse_answer('{"can_do_now": true, "reason": "x"}') == (True, "x"))
check("unit: parse_answer reads a fenced object with prose around it", SW.parse_answer('Sure:\n```json\n{"can_do_now": false, "reason": "y"}\n```') == (False, "y"))
check("unit: parse_answer refuses a missing boolean", SW.parse_answer('{"can_do_now": "yes"}') is None and SW.parse_answer("") is None)
q = SW.question("S", "do it", ["a wake 2026-11-20"], "because", dt.datetime(2026, 11, 4, 9, 0))
check("unit: the call's message carries the clock, the step, the wait and the reason", all(t in q for t in ("Wednesday 2026-11-04", "<step>do it</step>", "<wait>a wake 2026-11-20</wait>", "<reason>because</reason>")), q)

# ---- no wait on a browser being connected (waits/browser_wait.py): a wait, park or hold whose reason or step names Chrome is refused unless the same write says `headless try: <what was run and its error>`
from stackshot.waits import browser_wait as BW
reset()
for i in range(70, 82): item(i)
item(82, hold=True, wake=D(3) + "T04:00", wait_basis=f"waiting for a Chrome pick of the layout {D(3)}")
CHROME = "the layout waits until a Chrome is connected to look at it"
TRY = "headless try: render-page the board at 390 px failed at the click on Save, timed out"
refused("browser: a wait whose reason names Chrome is refused, with the form and the pointer", lambda: upd(70, wake=D(3), wait_reason=CHROME), "headless try: render-page <what you ran> failed at <its failing step text>", BW.RECIPE_POINTER, "390 and 1280 px", i=70, calls=0)
refused("browser: …a bare until, as the connector sends it", lambda: upd(71, until=D(3) + "T04:00", wait_reason=CHROME), "headless try:", i=71, calls=0)
refused("browser: …in capitals", lambda: upd(72, wake=D(3), wait_reason="WAITS FOR A CHROME CHECK OF THE PAGE"), "headless try:", i=72, calls=0)
refused("browser: Korean Chrome is refused", lambda: upd(73, wake=D(3), wait_reason=BW.KO_CHROME + " is to be connected before the page check"), "headless try:", i=73, calls=0)
refused("browser: 'browser is not connected' is refused", lambda: upd(74, wake=D(3), wait_reason="the browser is not connected, so the page cannot be seen"), "headless try:", i=74, calls=0)
refused("browser: 'browser check' is refused", lambda: upd(74, wake=D(3), wait_reason="a browser check of the page is still to do"), "headless try:", i=74, calls=0)
refused("browser: a park (a hold with its wait_basis) naming Chrome is refused", lambda: upd(75, hold=True, wake=D(3), wait_basis=f"Chrome pick of the layout {D(3)}"), "headless try:", i=75)
refused("browser: a hold with a reason naming Chrome is refused", lambda: upd(76, hold=True, wake=D(3), wait_reason=CHROME), "headless try:", i=76)
refused("browser: a step text naming Chrome on a write that sets a wait is refused", lambda: upd(77, wake=D(3), wait_reason=REASON, step="Chrome not connected, so the check waits"), "headless try:", i=77)
refused("browser: the marker with fewer than 12 characters after it is no try", lambda: upd(78, wake=D(3), wait_reason=CHROME + "; headless try: nope"), "headless try:", i=78, calls=0)
refused("browser: a create with a wait whose reason names Chrome is refused", lambda: mk(until=D(3) + "T04:00", wait_reason=CHROME), "headless try:", calls=0)
reset()
out = passes("browser: the same reason with a `headless try:` of 12+ characters is accepted and written", lambda: upd(79, wake=D(3), wait_reason=CHROME + "; " + TRY), 1)
check("browser: …and the wait is stored", bool(wk_(mt(79))) or bool(hd_(mt(79))) or bool(ab_(mt(79))), mt(79))
reset()
passes("browser: a write that sets no wait and names Chrome in next passes", lambda: upd(80, next="home-agent: confirm the Chrome layout after the build"), 0)
check("browser: …and the line is stored", "Chrome" in str(mt(80).get("next")), mt(80).get("next"))
passes("browser: a write that sets no wait and names Chrome in step passes", lambda: upd(81, step="check the Chrome rendering of the page"), 0)
passes("browser: an item already parked on a reason naming Chrome takes an unrelated update", lambda: upd(82, next="home-agent: build it again"), 0)
check("browser: …the stored basis is unchanged", "Chrome" in str(mt(82).get("wait_basis")), mt(82))
from stackshot.service import update as _US
def _direct(i, **kw):
    try: return _US._update(f"a{i}", sender="home-agent", **kw)
    except ToolError as e: return "ERR " + str(e)
reset()
check("browser: the service itself refuses a wait naming Chrome (a route that skips the tool)", "headless try:" in _direct(70, wake=D(3), wait_reason=CHROME) and rd(70) == rd(70) and not wk_(mt(70)), mt(70))
check("browser: …a hold with a basis naming Chrome", "headless try:" in _direct(70, hold=True, wake=D(3), wait_basis=f"Chrome pick {D(3)}") and not wk_(mt(70)), mt(70))
check("browser: …and with a headless try it is not refused for Chrome", "a stated try lifts this refusal" not in _direct(70, wake=D(3), wait_reason=CHROME + "; " + TRY))
check("browser: …no wait set, a Chrome step passes the service", "a stated try lifts this refusal" not in _direct(80, step="check the Chrome rendering again"))
LIFT = "a stated try lifts this refusal"
def _tool_msg(i, **kw):
    try: return upd(i, **kw)
    except ToolError as e: return "ERR " + str(e)
for i in (83, 84): item(i)
item(83, hold=True, wake=D(3) + "T04:00", wait_basis=f"waiting for a Chrome pick of the layout {D(3)}")
item(84, step="check the Chrome rendering of the page")
STORED = f"waiting for a Chrome pick of the layout {D(3)}"
reset()
check("browser: a tool re-send of the stored Chrome wait_basis with a new wake is no new reason", LIFT not in _tool_msg(83, wake=D(4) + "T04:00", wait_basis=STORED, wait_reason=REASON), None)
check("browser: …a changed Chrome wait_basis is refused at the tool", LIFT in _tool_msg(83, wake=D(4) + "T04:00", wait_basis=f"waiting for a Chrome look at the footer {D(4)}", wait_reason=REASON))
check("browser: …the service route re-sending the stored reason passes", LIFT not in _direct(83, wake=D(4) + "T04:00", wait_basis=STORED, wait_reason=REASON))
check("browser: …the service route with a changed Chrome basis is refused", LIFT in _direct(83, wake=D(4) + "T04:00", wait_basis=f"waiting for a Chrome look at the footer {D(4)}", wait_reason=REASON))
check("browser: …a stored Chrome step sent again with a wait set passes the service", LIFT not in _direct(84, wake=D(4) + "T04:00", step="check the Chrome rendering of the page", wait_reason=REASON))
check("browser: …a changed Chrome step with a wait set is refused at the service", LIFT in _direct(84, wake=D(4) + "T04:00", step="the Chrome is not connected, so the check waits", wait_reason=REASON))
check("browser: unit: more forms", all(BW.names_browser(t) for t in ("the browser isn't connected", "there is no browser connection", "Browser Is Not Connected")) and not BW.names_browser("the build is connected to the queue"))
check("browser: unit: stored_texts reads the basis and the step", BW.stored_texts({"wait_basis": "a", "step": "b"}) == ["a", "b"] and BW.stored_texts(None) == ["", ""])
check("browser: unit: no wait set, nothing refused", BW.refusal([CHROME], sets_wait=False) == "" and BW.refusal([CHROME], sets_wait=True) == BW.REFUSAL)
check("browser: unit: a re-sent stored reason is no new reason", BW.refusal([CHROME], sets_wait=True, skip=[CHROME]) == "")
check("browser: unit: the words that are no browser wait", all(BW.refusal([t], sets_wait=True) == "" for t in ("the vendor build finishes at 03:00", "chromium fixtures are rebuilt overnight", "the build is connected to the queue")))

# ---- a park never hides a step its mover could start: it is accepted and the wait lands on a step of its own (the build steps stay live), and every park leaves a timeline line the server wrote
def tl(i): return [e["text"] for e in mt(i).get("timeline", [])]
def nx(i): return str(mt(i).get("next") or "")
def waits_stored(i): return any(mt(i).get(k) for k in ("hold", "wait_kind", "wait_basis", "wait_event", "ask_by"))
BUILD = "home-agent: build the export\nhome-agent: write the docs"
for i in range(85, 100): item(i)
for i in (85, 86, 87): item(i, next=BUILD)
item(91, next="home-agent: release PR #4"); item(92, next=f"home-agent: read the error log on {D(12)}"); item(93, next="the owner: pick the colour")
item(95, next="home-agent: build it", needs=["decision"]); item(98, next="home-agent: build it", needs=["home-other"]); item(99, next="home-agent: build it")
reset(answer(True, "should never be asked"))
r = passes("park line: a time park (no named basis) of an item whose mover has build steps to start is accepted", lambda: upd(85, wait_kind="time", until=D(12), wait_reason="the soak runs"), 0)
check("park line: …the reply says in one line what it did, and that no retry is needed", "parked the proof step" in str(r) and "stay live" in str(r) and "no retry needed" in str(r), r)
check("park line: …the build steps stay open and the wait is a step of its own that names the day", "build the export" in nx(85) and "write the docs" in nx(85) and f"check back on {D(12)}" in nx(85), nx(85))
check("park line: …no wait is stored on the item, so it stays alive", not waits_stored(85) and mt(85).get("phase") != "waiting", {k: mt(85).get(k) for k in ("hold", "wait_kind", "phase", "wake")})
check("park line: …the server wrote the timeline line: who, when, why", len(tl(85)) == 1 and "home-agent" in tl(85)[0] and D(12) in tl(85)[0] and "soak runs" in tl(85)[0], tl(85))
passes("park line: a relay park (no event named) of an item with build steps is accepted too", lambda: upd(86, wait_kind="relay", until=D(13), wait_reason="the owner's answer on the colour"), 0)
check("park line: …the same: build steps live, wait on its own step, a line naming the relay", "build the export" in nx(86) and f"check back on {D(13)}" in nx(86) and not waits_stored(86) and len(tl(86)) == 1 and "owner relays" in tl(86)[0], (nx(86), tl(86)))
passes("park line: a hold with a wake and a time kind is accepted the same way", lambda: upd(87, hold=True, wake=D(12), wait_kind="time", wait_reason="the soak runs"), 0)
check("park line: …nothing is held: the wait is the step", not mt(87).get("hold") and f"check back on {D(12)}" in nx(87) and len(tl(87)) == 1, (mt(87).get("hold"), nx(87), tl(87)))
passes("park line: parking again for the same day adds no second step", lambda: upd(85, wait_kind="time", until=D(12), wait_reason="the soak runs"), 0)
check("park line: …one wait step", nx(85).count("check back on") == 1, nx(85))
passes("park line: a park of a proof-only step (release PR #4) passes, and leaves a server line with no happened", lambda: upd(91, wait_kind="time", until=D(12), wait_basis=f"error-log soak ends {D(12)}"), 0)
check("park line: …the server wrote it: who parked, until when, why", len(tl(91)) == 1 and "home-agent" in tl(91)[0] and D(12) in tl(91)[0] and "soak ends" in tl(91)[0], tl(91))
check("park line: …by the sender, and the wait is the item's", mt(91)["timeline"][0]["by"] == "home-agent" and mt(91).get("wait_kind") == "time", mt(91))
passes("park line: a relay park of a proof-only step passes too, and writes its own line", lambda: upd(91, wait_kind="relay", until=D(13), wait_event="the owner says the soak is clean"), 0)
check("park line: …naming what it waits on", len(tl(91)) == 2 and "the owner says the soak is clean" in tl(91)[1] and D(13) in tl(91)[1], tl(91))
passes("park line: a park that names its blocker (an outside date) stands as a wait of the item, with the server line", lambda: upd(99, wait_kind="time", until=D(12), wait_basis=f"the vendor visits {D(12)}"), 0)
check("park line: …stored as sent, and the line names the day", mt(99).get("wait_kind") == "time" and len(tl(99)) == 1 and "vendor visits" in tl(99)[0], (mt(99).get("wait_kind"), tl(99)))
passes("park line: a park with the writer's own happened sentence keeps it and gets the server's line too", lambda: upd(92, wait_kind="time", until=D(12), wait_basis=f"the error log is read {D(12)}", happened="parked until the log day"), 0)
check("park line: …both lines", len(tl(92)) == 2 and tl(92)[0] == "parked until the log day" and "parked this item" in tl(92)[1], tl(92))
passes("park line: an item whose only open step is the owner's passes", lambda: upd(93, wait_kind="time", until=D(12), wait_basis=f"the vendor visit {D(12)}"), 0)
check("park line: …and has its server line", len(tl(93)) == 1 and "home-agent" in tl(93)[0], tl(93))
passes("park line: an item on his decision passes", lambda: upd(95, wait_kind="time", until=D(12), wait_basis=f"the vendor visit {D(12)}"), 0)
check("park line: …its steps are as they were", nx(95) == "home-agent: build it", nx(95))
passes("park line: a wait on an event the item names is no time park", lambda: upd(96, wait_kind="event", wait_event="pr_merged o/r#7", until=D(8)), 0)
passes("park line: a plain edit adds no line", lambda: upd(98, description=DESC + " (edited)"), 0)
check("park line: …none", not tl(98), tl(98))
passes("park line: a later write of a parked item adds no second park line", lambda: upd(91, work="soak still running"), 0)
check("park line: …still two", len(tl(91)) == 2, tl(91))

# a write to an item that already waits on a bare until: the wait did not change, so the History gets no park line
def waiting_item(i, day=None, **meta):
    day = day or D(5)
    item(i, until=day, mover="home-agent", **{"wait_reason": {"text": REASON, "wake": day}, **meta})
for i, (field, kw) in enumerate((("subject", {"subject": "[home] a clearer title"}), ("description", {"description": DESC + " (edited)"}), ("priority", {"priority": "p1"}),
                                 ("due", {"due": D(30)}), ("work", {"work": "soak still running"}), ("next", {"next": "home-agent: read the log once the soak ends"}),
                                 ("needs", {"needs": ["home-agent"]}), ("observers", {"observers": ["home-here"]}), ("until, the same date", {"until": D(5)}),
                                 ("wait_kind, the same wait", {"wait_kind": "time"}), ("wait_reason", {"wait_reason": "the vendor moved the build back a little"})), 300):
    waiting_item(i)
    passes(f"park line: {field} alone on a parked item is accepted", lambda i=i, kw=kw: upd(i, **kw), 0)
    check(f"park line: {field} alone on a parked item adds no park line", not tl(i) and mt(i).get("until") == D(5), (tl(i), mt(i).get("until")))
waiting_item(320)
_wt_update.stackshot_update("a320", sender="home-here", subject="[home] a clearer title")
check("park line: a title edit by a session that is not the mover adds no park line", not tl(320), tl(320))
soon = D(2) + "T08:00"
timed = "home-agent: at 08:00 run the nightly check and report"
for i, (case, nxt) in enumerate((("the same timed step", timed), ("another timed step", timed + " and file the result")), 330):
    waiting_item(i, day=soon, next=timed)
    out = upd(i, next=nxt)
    check(f"park line: next with {case} on a parked item does not park it again", not tl(i) and "(parked: until" not in out and "wait_basis" not in mt(i) and mt(i).get("until") == soon, (tl(i), mt(i).get("wait_basis"), out[-300:]))
waiting_item(340)
upd(340, until=D(6), description=DESC + " (the vendor slipped a day)")
check("park line: moving the date of a parked item still writes one line, with the new date", len(tl(340)) == 1 and D(6) in tl(340)[0], tl(340))

from stackshot.waits import park_step as _PS
_m = {"next": f"home-agent: check back on {D(12)} (soak)\nhome-agent: write the docs"}
check("park line: the stall notice names the step to start, not the wait step in front of it", _PS.first_startable(_m, lambda n: n == "home-agent", TODAY) == "home-agent: write the docs", _PS.first_startable(_m, lambda n: n == "home-agent", TODAY))
check("park line: …and nothing when every step waits", _PS.first_startable({"next": f"home-agent: check back on {D(12)} (soak)"}, lambda n: n == "home-agent", TODAY) == "")

print(("ok" if not fails else "FAILED") + f": self_wait scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)
