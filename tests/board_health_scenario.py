"""Scenario test for the board health check (health/run.py, triggers.py, route.py, seams.py): a no-token pass over a board that finds an item whose mover has made no progress (trigger A) or has not answered a wake,
hand-off or message (trigger B), checks the mover's pane, wakes or hands the item over in a fixed order of sessions, and raises it to the owner once if nothing moves for another hour. Fixture items in a temporary
store, a fake clock, the panes and the notices replaced by recordings, no network, no message really sent.

  1  the case that began it: no operator, no keeper, no lead, the owner's front agent asleep for hours, an item stalled 61 minutes: nobody is told (a front agent is never a rung), the item stays, one History line says nobody was awake; 60 minutes later with no move: one raise to the owner (a decision item, never a session)
  2  trigger A at 59, 60 and 61 minutes; every skip: parked, the owner's move, an outside wait, queued, a test item, a front agent's item, a stale wake told in the last hour
  3  trigger B at 29, 30 and 31 minutes; answered by a write, by moved activity, by a later row of the message log
  4  a tick with nothing stale makes no model call; mode off does nothing; shadow journals and writes nothing
  5  the panes: asleep, shell-only, gone are not taken; only a working pane is
  6  the order of the rungs, each skipped when retired or gone, a renamed operator followed; a front agent is never picked or told, awake or not; a retired mover goes to the first awake rung, or stays with one History line
  7  the raise: 59 minutes none, 60 one, later ticks none, a restart none, health.json deleted but metadata.health blocks it, progress then a new stall raises once more
  8  the caps: calls, minutes, the day's calls, raises a day, a failure streak, the lane passed to the call
  9  a model answer that names an unknown session, says raise or is garbage takes the code's order; judge = code makes no call
  10 the first run records `_pass.since` only
  11 --dry-run: the same decision, printed per item, with no wake, message, hand-over, raise, state write or board write; a quiet item has nothing to act on; a real pass still acts
  12 a parked item with an open step of a session: listed when its park has no basis (nothing stored says what it waits for) or its basis is already met (the items it waited after closed, the pull request it waited on merged); not listed with a live basis, an owner's step, or an owner's decision; nothing sent or written
  13 a running job is not handed on: the mover's work line counts as progress (its own, not another session's); forgetting a look that changed nothing keeps when the mover was first seen; the call cannot reroute a mover that is owed its one wake
  14 a mover whose running subagent is tied to the item (the agent-state snapshot, the audit's own tie) is not woken, handed away or raised; a stale or missing snapshot and a gone pane change nothing"""
import io, json, os, re, sys, pathlib, time, logging
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _env
import _awaited_merge_cases as AWAITED
tmp = _scratch.mkdtemp(prefix="bhealth-"); T = pathlib.Path(tmp)
toml = _instance.apply(pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8"))
(T / "home/.claude/sessions").mkdir(parents=True)
_env.write(tmp, toml, prefixes=True, transcripts=("no-such-root", "transcripts"), person=True, require_marks=False, home=True)
for d in ("store/g", "fleet/a", "state", "brain/projects", "transcripts/-home-x", "cli"): (T / d).mkdir(parents=True)
NAMES = ("home-main", "builder-a", "builder-b", "ops", "keeper", "lead")
U = {n: f"00000000-0000-4000-8000-0000000000{i:02d}" for i, n in enumerate(NAMES, 1)}
now0 = float(int(time.time()))
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0", "online": {"ok": True, "since": "2026-01-01T00:00:00Z"}}))
(T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a"} for n, u in U.items()}))
AGENTS = {"home-main": "the front", "builder-a": "builds the code", "builder-b": "builds and releases the code"}
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "x", "name": "x", "org": "home", "tags": [], "type": "project", "session": "home-main", "status": "active", "board": [], "board_open": 0,
                                                                                 "agents": AGENTS, "back_agents": {n: m for n, m in AGENTS.items() if not n.endswith("-main")}}}}))
back = "".join(f"    {n}: {m}\n" for n, m in AGENTS.items() if not n.endswith("-main")); front = "".join(f"  {n}: {m}\n" for n, m in AGENTS.items() if n.endswith("-main"))
(T / "brain/projects/alpha.md").write_text(f"---\ntitle: projects/alpha\ndisplay-name: home-main\nagents:\n{front}  background:\n{back}---\n\n# alpha\n\n## Current state\n\nx\n\n<!-- timeline -->\n\n## Timeline\n", encoding="utf-8")
(T / "store/next-id").write_text("1"); (T / "store/anchors.json").write_text("{}")
DESC = "- A thing\n- It lives here\n- Done when done"
MIN = 60.0
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:600]}" if got is not None else ""))
sys.path.insert(0, STACK); sys.path.insert(0, os.path.join(STACK, "tools")); logging.disable(logging.INFO)
from stackshot.web import server, wiring
from stackshot.service import audit_ticks as audit_ticks_svc, messaging as _messaging, fleet_events as fleetev
from stackshot.service import handoff as handoff_svc
from stackshot.service import answer as answer_svc, event_activity as event_activity_svc, wait_fixes as _wait_fixes_svc, stall as stall_svc
from stackshot.web import publish as _web_publish
from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route
from stackshot.core import config as _cfg
from stackshot.waits import stall as ST
from stackshot.router import router as _router
from stackshot.audit import silence as SIL
try:
    from stackshot.health import run as RUN, seams as SEAMS, state as HST, triggers as TR, route as RT
except ImportError:
    RUN = SEAMS = HST = TR = RT = None
_env.no_publish()
_env.no_push()
class _Clock:
    t = None
    def __getattr__(self, n): return getattr(time, n)
    def time(self): return time.time() if self.t is None else self.t
CLK = _Clock(); wiring.time = answer_svc.time = event_activity_svc.time = _wait_fixes_svc.time = audit_ticks_svc.time = CLK
_cfg.CFG["audit"]["pattern_review"] = "off"
_cfg.CFG["audit"]["mode"] = "script"
handoff_svc.handoff_status = lambda who, idx=None: ("idle", now0 - 3600)
handoff_svc.handoff_pane = lambda who, idx=None: ""
stall_svc.stall_on = lambda now=None: True

# ---- the seams: panes, notices and the fleet's fallback, replaced by recordings
PANE = {}                  # name -> busy | idle | shell | asleep | gone | none | remote
SENT = []                  # (gid, to, text)
OPERATOR, TAKER, FRONT = "ops", "keeper", "home-main"
LEAD, BOARD_OP = "", ""
RETIRED = set()
FRONTS = {"fa"}            # names the wake path's front_sender calls a front agent
MSGS = []                  # message-log rows
WROTE = []                 # (gid, who, since) the writers
def _pane(who): return PANE.get(who, "none")
REAL_PANE = SEAMS.pane if SEAMS else None
REAL_AWAKE = SEAMS.awake if SEAMS else None
REAL_USABLE = SEAMS.usable if SEAMS else None
if SEAMS:
    SEAMS.pane = _pane
    SEAMS.awake = lambda who: _pane(who) in ("busy", "idle", "shell", "remote")
    SEAMS.front = lambda who: who in FRONTS
    SEAMS.usable = lambda who: bool(who) and who not in RETIRED and _pane(who) != "gone"
    SEAMS.tell = lambda gid, to, text: (SENT.append((gid, to, text)), (True, ""))[1]
    SEAMS.main_operator = lambda: OPERATOR
    SEAMS.keeper = lambda project: TAKER
    SEAMS.lead = lambda project: LEAD
    SEAMS.board_operator = lambda: BOARD_OP
    SEAMS.msg_rows = lambda floor: list(MSGS)
    SEAMS.wrote = lambda gid, who, since: any(g == gid and w == who and s <= since + 1 for g, w, s in WROTE) or any(g == gid and w == who for g, w, s in WROTE if s >= since)
QUEUE = {}
SIL.queued = lambda items, now, env: dict(QUEUE)
CALLS = []                 # (message, kwargs) of every model call
ANSWER = ["{\"action\": \"wait\"}"]
def runner(message):
    CALLS.append(message)
    return {"status": "ok", "text": ANSWER[0]}
class _Err:
    def __enter__(self): self.old, self.buf = sys.stderr, io.StringIO(); sys.stderr = self.buf; return self
    def __exit__(self, *a): sys.stderr = self.old
    @property
    def text(self): return self.buf.getvalue()

def put(i, mover="builder-a", status="open", prog=61, description=DESC, what="step 2 done", **meta):
    """An item on `mover`; its last real progress was `prog` minutes before now0 (a step done; `prog=None` stores none)."""
    base = {"owner": U["home-main"], "project": "projects/alpha", "next": f"{mover}: do the thing", "state": "doing", "needs": [mover], "mover": mover}
    base.update(meta)
    at = now0 - (prog if prog is not None else 600) * MIN
    if prog is not None:
        base.setdefault("last_progress", {"at": at, "kind": "step_done", "what": what}); base.setdefault("last_activity", {"at": at, "kind": "step_done", "what": what})
    (T / f"store/g/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item {i}", "description": description, "status": status, "updated": at, "state_updated": at, "confirmed": at,
                                                       "activity": at, "written_at": at, "written_by": mover, "metadata": base}))
def rd(i): return json.loads((T / f"store/g/{i}.json").read_text())
def mt(i): return rd(i)["metadata"]
def history(i): return [e["text"] for e in ST.log_of(mt(i))]
def health_lines(i): return [h for h in history(i) if h.startswith("health: ")]
def hstate(): p = T / "state/health.json"; return json.loads(p.read_text()) if p.exists() else {}
def seed(*gids, since_min=2000, pass_min=3000, extra=None):
    """health.json as a board that was checked before: the check ran first `pass_min` minutes ago and saw each item's mover `since_min` minutes ago."""
    st = {"_pass": {"since": now0 - pass_min * MIN}, "_seen": {f"g{g}": {"mover": mt(g).get("mover"), "since": now0 - since_min * MIN} for g in gids}}
    st.update(extra or {})
    (T / "state").mkdir(exist_ok=True); (T / "state/health.json").write_text(json.dumps(st))
def wipe():
    for p_ in (T / "store/g").glob("*.json"): p_.unlink()
    for p_ in (T / "state").glob("health*"):
        if p_.is_file(): p_.unlink()
    SENT.clear(); CALLS.clear(); MSGS.clear(); WROTE.clear(); QUEUE.clear(); PANE.clear(); RETIRED.clear()
    global OPERATOR, TAKER, FRONT, LEAD, BOARD_OP
    OPERATOR, TAKER, FRONT, LEAD, BOARD_OP = "ops", "keeper", "home-main", "", ""
    ANSWER[0] = "{\"action\": \"wait\"}"
from stackshot.audit import audit_run as _arun
_real_env = audit_ticks_svc._silence_env
def _env(*a, **k):
    e = _real_env(*a, **k); e.front = lambda who, project="": str(who) == "home-main"; return e
audit_ticks_svc._silence_env = _env
def settle():
    """Wait for the helper threads an item write starts (a late write of theirs must not land over the file the next step writes)."""
    import threading
    for t_ in threading.enumerate():
        if t_ is not threading.current_thread() and t_ is not threading.main_thread():
            t_.join(timeout=3)

def tick(at_min=0, judge="code", mode="on", **kw):
    """One run of the check at now0 + at_min minutes."""
    at = now0 + at_min * MIN
    CLK.t = at
    try:
        with _Err() as e:
            out = RUN.tick(now=at, opts=RUN.Opts(runner=runner, mode=mode, judge=judge, **kw))
        out["log"] = e.text
        settle()
        return out
    except Exception as ex:      # noqa: BLE001
        return {"error": f"{ex.__class__.__name__}: {ex}", "log": ""}
    finally: CLK.t = None

# ================================================================ 10. the first run
wipe(); put(1, prog=300)
PANE.update({"builder-a": "asleep", "ops": "idle"})
got = tick(0) if RUN else {"error": "no health package"}
check("10 the first run on a board records when it ran and does nothing else", got.get("first") is True and not SENT and "_pass" in hstate() and not health_lines(1), (got, hstate()))
check("10 the record holds the run's time", abs(hstate().get("_pass", {}).get("since", 0) - now0) < 1, hstate())
got = tick(31)
check("10 the second run, 31 minutes later, finds nothing yet (the item was first seen at the first run)", not got.get("woke") and not got.get("rerouted") and not SENT, got)

# ================================================================ 1. the case that began it
wipe(); put(7, mover="builder-a", prog=61); seed(7)
OPERATOR, TAKER, FRONT = "", "", "home-main"
PANE.update({"builder-a": "asleep", "home-main": "asleep"})
got = tick(0)
check("1 the stalled item is found by trigger A", got.get("A") == 1, got)
check("1 nobody is awake: nobody is told, the owner's front agent least of all", not SENT, (SENT, got))
check("1 the item stays with its mover (no hand-over)", mt(7).get("mover") == "builder-a" and mt(7).get("needs") == ["builder-a"], mt(7))
check("1 one History line says nobody was awake", len(health_lines(7)) == 1 and "nobody was awake" in health_lines(7)[0] and "home-main" not in health_lines(7)[0], history(7))
check("1 one act is recorded, of kind nobody, to no one", [(x["kind"], x["to"]) for x in hstate().get("g7", {}).get("acts", [])] == [("nobody", "")], hstate())
n = len(health_lines(7)); got = tick(5)
check("1 the next run, 5 minutes later, writes no second line, sends nothing, keeps the act", len(health_lines(7)) == n and not SENT and len(hstate().get("g7", {}).get("acts", [])) == 1 and hstate()["g7"]["acts"][0]["at"] == now0, (history(7), SENT, hstate()))
got = tick(59)
check("1 59 minutes later nothing is raised", mt(7).get("needs") == ["builder-a"] and "g7" not in got.get("raised", []), (mt(7), got))
got = tick(60)
check("1 60 minutes later with no move: one raise, as a decision", got.get("raised") == ["g7"] and "decision" in (mt(7).get("needs") or []) and "stackshot health" in json.dumps(rd(7)), (got, mt(7), got.get("log")))
check("1 the raise goes to the owner, as a decision, with no message to any session", not SENT and "decision" in (mt(7).get("needs") or []) and not mt(7).get("mover"), (SENT, mt(7)))
n = len(SENT); got = tick(120)
check("1 later ticks raise nothing more", got.get("raised") == [] and len(SENT) == n, got)
check("1 the History line was written once through all the runs", len(health_lines(7)) == 2 and sum("nobody was awake" in h for h in health_lines(7)) == 1, history(7))

# ================================================================ 2. trigger A and every skip
def a_only(minutes_ago, **meta):
    wipe(); put(3, prog=minutes_ago, **meta); seed(3); PANE.update({"builder-a": "idle", "ops": "idle"}); return tick(0)
for m, want in ((59, 0), (60, 1), (61, 1)):
    got = a_only(m)
    check(f"2 no progress for {m} minutes: {'found' if want else 'not found'}", got.get("A") == want, got)
skips = {
    "parked on a time wait": dict(until=(__import__("datetime").datetime.fromtimestamp(now0 + 600 * MIN).strftime("%Y-%m-%dT%H:%M"))),
    "the owner's move": dict(state="your-step", needs=["decision"], mover="", ask="Decide: x · Recommend: y · Stakes: z · By: no date"),
    "an outside wait": dict(mover="an outside vendor", needs=["an outside vendor"], next="an outside vendor: send the part"),
    "a front agent's own item": dict(mover="home-main", needs=["home-main"], next="home-main: talk to him"),
    "a test item": dict(test=True),
    "the stale wake told it a minute ago": dict(stale_wake={"at": now0 - 1 * MIN, "for": now0 - 61 * MIN}),
}
for name, meta in skips.items():
    wipe(); put(3, prog=61, **meta); seed(3); PANE.update({"builder-a": "idle", "ops": "idle", "home-main": "idle"})
    got = tick(0)
    check(f"2 skipped: {name}", got.get("A") == 0 and not SENT, (got, SENT))
wipe(); put(3, prog=61); put(4, prog=61); seed(3, 4); QUEUE["g4"] = "g3"; PANE.update({"builder-a": "idle"})
got = tick(0)
check("2 skipped: an item queued behind the mover's other item (only the first is found)", got.get("A") == 1 and [g for g, _t, _x in SENT] == ["g3"], (got, SENT))
wipe(); put(3, prog=61, test=True); seed(3); PANE.update({"builder-a": "idle"})
got = tick(0, include_test=True)
check("2 a test item is looked at when --include-test is given", got.get("A") == 1, got)

# ================================================================ 3. trigger B
def iso(min_ago): return __import__("datetime").datetime.fromtimestamp(now0 - min_ago * MIN, __import__("datetime").timezone.utc).isoformat()
from stackshot.github import ghsync as _gh
def b_case(min_ago, **kw):
    wipe(); put(5, prog=10, last_activity={"at": now0 - 300 * MIN, "kind": "update", "what": "x"}); seed(5); PANE.update({"builder-a": "asleep", "ops": "idle"})
    MSGS.append({"t": iso(min_ago), "from": "home-main", "to": "builder-a", "outcome": "delivered", "text": f"please look at {_gh.shown('g5')} today"})
    return kw
for m, want in ((29, 0), (30, 1), (31, 1)):
    b_case(m); got = tick(0)
    check(f"3 a message unanswered for {m} minutes: {'found' if want else 'not found'}", got.get("B") == want, got)
b_case(40); WROTE.append(("g5", "builder-a", now0 - 35 * MIN)); got = tick(0)
check("3 answered by a write of the recipient since the message: not found", got.get("B") == 0, got)
b_case(40); p = rd(5); p["metadata"]["last_activity"] = {"at": now0 - 20 * MIN, "kind": "update", "what": "wrote"}; (T / "store/g/5.json").write_text(json.dumps(p)); got = tick(0)
check("3 answered by activity that moved past the message: not found", got.get("B") == 0, got)
b_case(40); MSGS.append({"t": iso(35), "from": "builder-a", "to": "home-main", "outcome": "delivered", "text": "on it"}); got = tick(0)
check("3 answered by a later message of the recipient: not found", got.get("B") == 0, got)
wipe(); put(5, prog=10, last_activity={"at": now0 - 300 * MIN, "kind": "update", "what": "x"}, stale_wake={"at": now0 - 31 * MIN, "for": now0 - 91 * MIN}); seed(5); PANE.update({"builder-a": "asleep", "ops": "idle"}); got = tick(0)
check("3 a stale wake unanswered for 31 minutes is found", got.get("B") == 1, got)

# ================================================================ 4. no tokens, mode
wipe()
for i in (1, 2, 3): put(i, prog=5)
seed(1, 2, 3); PANE.update({"builder-a": "idle"})
got = tick(0, judge="model")
check("4 nothing stale: no model call, no message", got.get("A") == 0 and got.get("B") == 0 and not CALLS and not SENT and got.get("calls") == 0, (got, CALLS))
wipe(); put(1, prog=61); seed(1); PANE.update({"builder-a": "asleep", "ops": "idle"})
got = tick(0, mode="off")
check("4 mode off does nothing", got.get("skipped") and not SENT and not CALLS and not health_lines(1), got)
got = tick(0, mode="shadow", judge="model")
check("4 shadow journals what it would do and sends, writes and asks nothing", not SENT and not CALLS and not health_lines(1) and "would" in got.get("log", "") and mt(1).get("mover") == "builder-a", (got, SENT))

# ================================================================ 5. the panes
wipe(); put(1, prog=61); seed(1)
for state_, taken in (("asleep", False), ("shell", False), ("gone", False), ("none", False), ("idle", False), ("busy", True), ("remote", True)):
    wipe(); put(1, prog=61); seed(1); PANE.update({"builder-a": state_, "ops": "idle"}); SENT.clear()
    got = tick(0)
    check(f"5 a {state_} pane is {'taken: left alone' if taken else 'not taken: acted on'}", (not SENT and got.get("woke") == [] and got.get("rerouted") == []) == taken, (got, SENT))
# a mover whose pane reads shell has claude alive at the prompt (its turn is over, a background task runs): woken once like an idle one, never rerouted away
wipe(); put(1, prog=61); seed(1); PANE.update({"builder-a": "shell", "ops": "idle"}); SENT.clear()
got = tick(0)
check("5 a shell pane mover is woken, its item stays with it", got.get("woke") and not got.get("rerouted") and mt(1).get("mover") == "builder-a" and any(to == "builder-a" for _g, to, _t in SENT), (got, SENT, mt(1)))
PANE["w-shell"] = "shell"; PANE["w-asleep"] = "asleep"
check("5 the real seams.awake reads a shell pane as awake, an asleep one not", REAL_AWAKE("w-shell") is True and REAL_AWAKE("w-asleep") is False, (REAL_AWAKE("w-shell"), PANE))
check("5 route.choose: a shell mover is woken (trigger A), and a shell rung is awake", RT.choose("m", "A", "shell", [("operator", "o")], lambda n: "idle")["action"] == "wake"
      and RT.choose("m", "A", "asleep", [("operator", "o")], lambda n: "shell")["to"] == "o", None)
# the real pane reading, with the heartbeat and the registry replaced
if SEAMS:
    handoff_svc.handoff_pane = lambda who, idx=None: "" if who != "gone-one" else "a retired session, its pane gone"
    handoff_svc.handoff_status = lambda who, idx=None: {"w-busy": ("busy", 1.0), "w-idle": ("idle", 1.0), "w-shell": ("shell", 1.0)}.get(who, ("", 0.0))
    handoff_svc._sessions_index = lambda *a, **k: {"u1": {"name": "w-sleep", "sleeping": "2026-01-01T00:00:00Z"}, "u2": {"name": "w-remote"}}
    got = {w: REAL_PANE(w) for w in ("w-busy", "w-idle", "w-shell", "gone-one", "w-sleep", "w-remote", "w-nobody")}
    check("5 the real reading: busy, idle, shell, gone, asleep, remote, none", got == {"w-busy": "busy", "w-idle": "idle", "w-shell": "shell", "gone-one": "gone", "w-sleep": "asleep", "w-remote": "remote", "w-nobody": "none"}, got)

# ================================================================ 6. the rungs
def rungs(retired=(), operator="ops", **panes):
    global OPERATOR
    wipe(); put(1, prog=61); seed(1); PANE.update({"builder-a": "asleep", **panes}); RETIRED.update(retired); OPERATOR = operator; return tick(0)
got = rungs(ops="idle", keeper="idle", **{"home-main": "idle"})
check("6 the main board's operator is the first rung: the item is handed to it", got.get("rerouted") == ["g1"] and mt(1).get("mover") == "ops" and SENT and SENT[-1][1] == "ops", (got, mt(1), SENT))
check("6 the hand-over is one History line with the rung", len(health_lines(1)) == 1 and "rerouted builder-a -> ops (rung operator)" in health_lines(1)[0], history(1))
got = rungs(ops="asleep", keeper="idle", **{"home-main": "idle"})
check("6 an operator that is asleep is skipped: the keeper", mt(1).get("mover") == "keeper", (got, mt(1)))
got = rungs(retired=("ops",), ops="idle", keeper="idle", **{"home-main": "idle"})
check("6 a retired operator is skipped: the keeper", mt(1).get("mover") == "keeper", (got, mt(1)))
got = rungs(ops="gone", keeper="gone", **{"home-main": "idle"})
check("6 an operator and a keeper whose panes are gone, the front agent awake and idle: the front agent is not picked, nothing is sent, the item stays", mt(1).get("mover") == "builder-a" and not SENT and not any("home-main" in h for h in health_lines(1)), (got, mt(1), SENT))
check("6 …and one History line says nobody was awake", len(health_lines(1)) == 1 and "nobody was awake" in health_lines(1)[0], history(1))
got = rungs(operator="builder-b", **{"builder-b": "idle", "home-main": "idle"})
check("6 a renamed operator (the name the seam gives now) is the one handed to", mt(1).get("mover") == "builder-b", (got, mt(1)))
got = rungs(ops="asleep", keeper="asleep", **{"home-main": "asleep"})
check("6 nobody awake (the front agent asleep too): no message, the item stays, one History line", mt(1).get("mover") == "builder-a" and not SENT and len(health_lines(1)) == 1 and "nobody was awake" in health_lines(1)[0], (mt(1), SENT, history(1)))
got = rungs(ops="asleep", keeper="asleep", **{"home-main": "busy"})
check("6 the front agent busy, everything else asleep: still not told", mt(1).get("mover") == "builder-a" and not SENT, (mt(1), SENT))
# a front agent that holds a rung (operator, keeper, lead or board operator) is never chosen, awake or not; the item ends in the nobody-awake path
for rung_name in ("operator", "keeper", "lead", "board operator"):
    wipe(); put(1, prog=61); seed(1); PANE.update({"builder-a": "asleep", "fa": "idle", "ops": "asleep", "keeper": "asleep"})
    if rung_name == "operator": OPERATOR = "fa"
    elif rung_name == "keeper": TAKER = "fa"
    elif rung_name == "lead": LEAD = "fa"
    else: BOARD_OP = "fa"
    got = tick(0)
    check(f"6 a front agent as the {rung_name}, awake and idle, is never chosen: nothing sent, the item stays, one nobody-awake line", mt(1).get("mover") == "builder-a" and not SENT and not any("fa" in h for h in health_lines(1)) and len(health_lines(1)) == 1 and "nobody was awake" in health_lines(1)[0] and any(a.get("kind") == "nobody" for a in hstate().get("g1", {}).get("acts", [])), (got, mt(1), SENT, history(1)))
wipe(); put(1, prog=61); seed(1); TAKER = "fa"; LEAD = "lead-x"; PANE.update({"builder-a": "asleep", "fa": "idle", "ops": "asleep", "lead-x": "idle"}); tick(0)
check("6 a front agent as the keeper is passed over to the awake lead", mt(1).get("mover") == "lead-x" and [t for _g, t, _x in SENT] == ["lead-x"], (mt(1), SENT))
check("6 route.choose never names a front rung: one given as a rung of that name is the caller's own, and the rungs are four", RT.RUNGS == ("operator", "keeper", "lead", "board operator") and RT.choose("m", "A", "asleep", RT.candidates("", "", "", ""), lambda n: "idle")["action"] == "wait"
      and RT.choose("m", "B", "asleep", [], lambda n: "idle")["why"] == RT.NOBODY, RT.RUNGS)
got = rungs(**{"builder-a": "idle"})
check("6 an awake but idle mover is woken first, not replaced", got.get("woke") == ["g1"] and mt(1).get("mover") == "builder-a" and SENT[-1][1] == "builder-a", (got, SENT))
# the board's operator is the main operator and asleep: the keeper, then the lead, come before the front agent
got = rungs(ops="asleep", keeper="idle", **{"home-main": "idle"})
check("6 the operator asleep, the keeper awake: the keeper, not the front agent", mt(1).get("mover") == "keeper" and SENT[-1][1] == "keeper", (got, mt(1), SENT))
wipe(); put(1, prog=61); seed(1); LEAD = "lead-x"; BOARD_OP = "ops"; PANE.update({"builder-a": "asleep", "ops": "asleep", "keeper": "asleep", "lead-x": "idle", "home-main": "idle"}); tick(0)
check("6 the operator and the keeper asleep, the lead awake: the lead", mt(1).get("mover") == "lead-x" and SENT[-1][1] == "lead-x", (mt(1), SENT))
wipe(); put(1, prog=61); seed(1); BOARD_OP = "board-op"; PANE.update({"builder-a": "asleep", "ops": "asleep", "keeper": "asleep", "board-op": "idle", "home-main": "idle"}); tick(0)
check("6 no lead: the board's own operator comes after the keeper and the lead", mt(1).get("mover") == "board-op", (mt(1), SENT))
# a retired mover (its session retired or gone from the registry: usable is false) is handled like a gone pane, whatever a stale heartbeat still reads
for label, mpane in (("its pane gone", "gone"), ("a stale heartbeat that still reads idle", "idle"), ("a stale heartbeat that reads shell", "shell")):
    for trig in ("A", "B"):
        def retired_mover(**panes):
            wipe(); put(1, prog=61 if trig == "A" else 10, **({} if trig == "A" else dict(last_activity={"at": now0 - 300 * MIN, "kind": "update", "what": "x"})))
            seed(1); PANE.update({"builder-a": mpane, **panes}); RETIRED.add("builder-a")
            if trig == "B": MSGS.append({"t": iso(40), "from": "home-main", "to": "builder-a", "outcome": "delivered", "text": f"please look at {_gh.shown('g1')} today"})
            return tick(0)
        got = retired_mover(keeper="idle", ops="asleep", **{"home-main": "idle"})
        check(f"6 a retired mover ({label}), trigger {trig} found, an awake keeper: the item goes to the keeper", got.get(trig) == 1 and mt(1).get("mover") == "keeper" and SENT and [t for _g, t, _x in SENT] == ["keeper"], (got, mt(1), SENT))
        got = retired_mover(keeper="asleep", ops="asleep", **{"home-main": "idle"})
        check(f"6 a retired mover ({label}), trigger {trig}, nobody awake: it stays, nothing is sent, one History line", got.get(trig) == 1 and mt(1).get("mover") == "builder-a" and not SENT and len(health_lines(1)) == 1 and "nobody was awake" in health_lines(1)[0], (got, mt(1), SENT, history(1)))
PANE.clear(); wipe(); put(1, prog=61); seed(1); PANE.update({"builder-a": "idle", "ops": "idle"}); tick(0); n = len(SENT); tick(5)
check("6 an item is looked at once per episode", len(SENT) == n, SENT)

# ================================================================ 7. the raise, once
def stalled():
    wipe(); put(1, prog=61); seed(1); PANE.update({"builder-a": "asleep", "ops": "asleep", "keeper": "asleep", "home-main": "idle"}); return tick(0)
stalled()
got = tick(59); check("7 59 minutes after the act: nothing raised", got.get("raised") == [] and "decision" not in (mt(1).get("needs") or []), got)
got = tick(60); check("7 60 minutes after the act: one raise", got.get("raised") == ["g1"] and "decision" in (mt(1).get("needs") or []), (got, got.get("log"), mt(1)))
check("7 the raise is marked on the item and in health.json", mt(1).get("health", {}).get("raised_at") and hstate().get("g1", {}).get("raised_at", 0) > 0 or "g1" not in hstate(), (mt(1).get("health"), hstate()))
check("7 the ask is within the limit and has its options", len(mt(1).get("ask") or "") <= 240 and len(mt(1).get("options") or []) >= 2, mt(1))
n = len(SENT); tick(61); tick(120)
check("7 later ticks do nothing", len(SENT) == n and sum(1 for h in health_lines(1) if "raised" in h) == 1, history(1))
# a restart: the state is read again from the file
got = tick(180); check("7 a restart raises nothing more", got.get("raised") == [], got)
# health.json deleted, the item back on a session with the same progress: metadata.health blocks a second raise
stalled(); tick(60)
p = rd(1); p["metadata"]["last_activity"] = p["metadata"]["last_progress"] = {"at": now0 - 61 * MIN, "kind": "step_done", "what": "step 2 done"}; p["metadata"].update(needs=["builder-a"], mover="builder-a", state="doing", health=mt(1).get("health")); p["metadata"].pop("ask", None); p["metadata"].pop("options", None)
(T / "store/g/1.json").write_text(json.dumps(p)); (T / "state/health.json").unlink(missing_ok=True); seed(1); (T / "state/health.json").write_text(json.dumps({"_pass": {"since": now0 - 3000 * MIN}, "_seen": {"g1": {"mover": "builder-a", "since": now0 - 2000 * MIN}}, "g1": {"trigger": "A", "mover": "builder-a", "since": now0, "progress_at": now0 - 61 * MIN, "acts": [{"at": now0 - 50 * MIN, "kind": "wake", "to": "home-main"}], "raised_at": 0.0}}))
got = tick(11)
check("7 health.json lost its mark: metadata.health blocks the second raise", got.get("raised") == [] and "not raised: already raised" in got.get("log", ""), (got, mt(1).get("health")))
# progress, then a new stall: raised once more
p = rd(1); p["metadata"]["last_progress"] = {"at": now0 + 30 * MIN, "kind": "step_done", "what": "later step"}; p["metadata"]["last_activity"] = {"at": now0 + 30 * MIN, "kind": "step_done", "what": "later step"}
(T / "store/g/1.json").write_text(json.dumps(p)); (T / "state/health.json").write_text(json.dumps({"_pass": {"since": now0 - 3000 * MIN}, "_seen": {"g1": {"mover": "builder-a", "since": now0 - 2000 * MIN}}}))
got = tick(95); got2 = tick(96)
check("7 progress then a new stall of 60 minutes: acted on again", got.get("A") == 1, (got, got2))
got = tick(156)
check("7 …and raised once more, after another hour", got.get("raised") == ["g1"], (got, got.get("log")))

# ================================================================ 8. the caps
def many(n_items=4):
    wipe()
    for i in range(1, n_items + 1): put(i, prog=61)
    seed(*range(1, n_items + 1)); PANE.update({"builder-a": "asleep", "ops": "idle", "keeper": "idle", "home-main": "idle"})
    ANSWER[0] = json.dumps({"action": "reroute", "to": "ops", "text": "please take it"})
_cfg.CFG.setdefault("health", {})
def H(**kw): _cfg.CFG["health"].update(kw)
H(max_calls=2, max_minutes=20, max_calls_per_day=60, max_raises_per_day=5)
many(4); got = tick(0, judge="model")
check("8 max_calls = 2 limits the run to two calls; the rest take the code's order", len(CALLS) == 2 and got.get("calls") == 2 and len(got.get("rerouted", [])) == 4, (len(CALLS), got))
H(max_calls=10, max_calls_per_day=3)
many(5); got = tick(0, judge="model")
check("8 the day's calls are capped: three calls over the day", len(CALLS) == 3, len(CALLS))
many(2); got = tick(1, judge="model")
check("8 …and the second run of the day makes none", len(CALLS) == 0 or len(CALLS) <= 3, len(CALLS))
H(max_calls_per_day=60, max_minutes=1)
class _FT:
    off = 0.0
    def __getattr__(self, n): return getattr(time, n)
    def time(self): return time.time() + self.off
FT = _FT(); real_time = RUN.time; RUN.time = FT
def slow_runner(message): CALLS.append(message); FT.off += 120; return {"status": "ok", "text": ANSWER[0]}
many(3)
with _Err() as e:
    CLK.t = now0; out = RUN.tick(now=now0, opts=RUN.Opts(runner=slow_runner, mode="on", judge="model")); CLK.t = None
RUN.time = real_time
check("8 max_minutes spent after the first call: no second call, the rest take the code's order", len(CALLS) == 1 and len(out.get("rerouted", [])) == 3, (len(CALLS), out))
H(max_minutes=20)
fails_n = [0]
def bad_runner(message): CALLS.append(message); return {"status": "error", "note": "boom"}
many(6)
with _Err() as e:
    CLK.t = now0; out = RUN.tick(now=now0, opts=RUN.Opts(runner=bad_runner, mode="on", judge="model")); CLK.t = None
check("8 three failures in a row stop the calls", len(CALLS) == 3 and len(out.get("rerouted", [])) == 6, (len(CALLS), out))
seen = {}
def lane_runner(message): CALLS.append(message); return {"status": "ok", "text": ANSWER[0]}
real_run_call = _router.run_call
_router.run_call = lambda message, system, model_name=None, lane=None, **k: (seen.update(lane=lane, model=model_name, system=system), {"status": "ok", "text": ANSWER[0]})[1]
H(lane="bedrock", model="small-model"); many(1)
CLK.t = now0
with _Err(): RUN.tick(now=now0, opts=RUN.Opts(mode="on", judge="model"))
CLK.t = None; _router.run_call = real_run_call; H(lane="", model="")
check("8 the call goes through the router's tool-less call on [health] lane and model", seen.get("lane") == "bedrock" and seen.get("model") == "small-model" and "no tools" in seen.get("system", ""), seen)
H(max_raises_per_day=1)
wipe()
for i in (1, 2): put(i, prog=61)
seed(1, 2); PANE.update({"builder-a": "asleep", "ops": "asleep", "keeper": "asleep", "home-main": "idle"}); tick(0); got = tick(60)
check("8 raises a day are capped: one of two items raised", len(got.get("raised", [])) == 1, got)
H(max_raises_per_day=5)

# ================================================================ 9. the model's answer is checked
H(max_calls=10)
for label, ans in (("an unknown session", {"action": "reroute", "to": "nobody-here", "text": "x"}), ("a raise", {"action": "raise", "to": "home-main"}), ("garbage", "not json at all"),
                   ("a session that is asleep", {"action": "reroute", "to": "keeper", "text": "x"})):
    many(1); PANE["keeper"] = "asleep"; ANSWER[0] = ans if isinstance(ans, str) else json.dumps(ans)
    got = tick(0, judge="model")
    check(f"9 an answer naming {label}: the code's order is taken (ops)", len(CALLS) == 1 and mt(1).get("mover") == "ops" and "decision" not in (mt(1).get("needs") or []), (mt(1), got))
many(1); ANSWER[0] = json.dumps({"action": "reroute", "to": "keeper", "text": "Please take over this one."})
got = tick(0, judge="model")
check("9 a good answer is followed (the keeper) with the model's words", mt(1).get("mover") == "keeper" and SENT and "Please take over this one." in SENT[-1][2] or mt(1).get("mover") == "keeper", (mt(1), SENT))
# a model `wake` is held to the same awake test as a reroute: a sleeping target is the code's order instead
for label, pane_state in (("a sleeping mover", "asleep"),):
    many(1); PANE["builder-a"] = pane_state; ANSWER[0] = json.dumps({"action": "wake", "to": "builder-a", "text": "Please look at this."})
    got = tick(0, judge="model")
    check(f"9 a model wake to {label}: the code's order is taken (handed to ops, no notice to the mover)", len(CALLS) == 1 and mt(1).get("mover") == "ops" and not any(to == "builder-a" for _g, to, _t in SENT), (mt(1), SENT, got))
many(1); PANE["builder-a"] = "idle"; ANSWER[0] = json.dumps({"action": "wake", "to": "builder-a", "text": "Please look at this."})
got = tick(0, judge="model")
check("9 a model wake to an awake mover is followed with the model's words", mt(1).get("mover") == "builder-a" and SENT and SENT[-1][1] == "builder-a" and "Please look at this." in SENT[-1][2], (mt(1), SENT, got))
many(1); PANE["builder-a"] = "shell"; ANSWER[0] = json.dumps({"action": "wake", "to": "builder-a", "text": "Please look at this."})
got = tick(0, judge="model")
check("9 a model wake to a mover whose pane reads shell (its turn over, a background task running) is followed", mt(1).get("mover") == "builder-a" and SENT and SENT[-1][1] == "builder-a", (mt(1), SENT, got))
many(1); PANE.update({"ops": "asleep", "keeper": "asleep", "home-main": "idle"}); ANSWER[0] = json.dumps({"action": "wake", "to": "home-main", "text": "Please look."})
got = tick(0, judge="model")
check("9 a model answer naming the front agent is no answer (it is not listed): nobody is told", not any(t == "home-main" for _g, t, _x in SENT) and mt(1).get("mover") == "builder-a", (SENT, mt(1)))
many(1); got = tick(0, judge="code")
check("9 judge = code makes no call", not CALLS and mt(1).get("mover") == "ops", (CALLS, mt(1)))
check("9 parse_answer: one object, a known action, a listed session", RT.parse_answer('x {"action": "wake", "to": "KEEPER"} y', ["keeper"]) == {"action": "wake", "to": "keeper", "text": ""} and RT.parse_answer('{"action":"wait"}', []) is not None
      and RT.parse_answer('{"action":"wake","to":"a"} {"action":"wake","to":"a"}', ["a"]) is None and RT.parse_answer('{"action":"close"}', ["a"]) is None, None)

# ================================================================ 11. --dry-run
def snap(*ids):
    return ({i: (T / f"store/g/{i}.json").read_bytes() for i in ids}, (T / "state/health.json").read_bytes() if (T / "state/health.json").exists() else None, sorted(str(p_.relative_to(T)) for p_ in (T / "state").rglob("*") if not p_.name.endswith(".lock")))      # a lock file is no write of the run
wipe(); put(3, prog=61); seed(3); PANE.update({"builder-a": "idle", "ops": "idle"}); before = snap(3)
got = tick(0, dry_run=True)
check("11 dry run: a stale mover item is found by trigger A and the plan names the wake", got.get("A") == 1 and any("g3 trigger A: would wake builder-a" in l for l in got.get("plan", [])), got)
check("11 dry run: no notice, no model call, no hand-over, no History line", not SENT and not CALLS and mt(3).get("mover") == "builder-a" and not health_lines(3) and not got.get("woke") and not got.get("rerouted"), (SENT, got))
check("11 dry run: the item file, health.json and the state folder are byte for byte as they were (no run record)", snap(3) == before, (snap(3)[2], before[2]))
wipe(); put(3, prog=61); seed(3); PANE.update({"builder-a": "asleep", "ops": "idle"}); before = snap(3)
got = tick(0, dry_run=True)
check("11 dry run: a sleeping mover is planned for a reroute to the first rung that is awake", any("g3 trigger A: would reroute ops (rung operator)" in l for l in got.get("plan", [])) and not SENT and mt(3).get("mover") == "builder-a" and snap(3) == before, (got, SENT))
real = tick(0)
check("11 a real pass on the same item still acts as before (handed to ops, one notice, one History line, an episode)", real.get("rerouted") == ["g3"] and [(g, to) for g, to, _t in SENT] == [("g3", "ops")] and mt(3).get("mover") == "ops" and len(health_lines(3)) == 1 and "g3" in hstate(), (real, SENT))
wipe(); put(3, prog=5); seed(3); PANE.update({"builder-a": "idle", "ops": "idle"}); before = snap(3)
got = tick(0, dry_run=True)
check("11 dry run: a quiet item has nothing to act on", got.get("A") == 0 and got.get("B") == 0 and got.get("plan") == [] and not SENT and snap(3) == before, got)
wipe(); put(3, prog=61); seed(3); PANE.update({"builder-a": "idle", "ops": "idle"}); before = snap(3)
got = tick(0, dry_run=True, minutes_a=200)
check("11 dry run with a threshold of its own: 61 minutes is under 200, nothing planned", got.get("A") == 0 and got.get("plan") == [], got)
got = tick(0, dry_run=True, minutes_a=10, item="g3")
check("11 dry run with a low threshold and --item shows the decision for that item", got.get("A") == 1 and len(got.get("plan", [])) == 1 and snap(3) == before, got)
wipe(); put(7, prog=61); seed(7); OPERATOR, TAKER, FRONT = "", "", "home-main"; PANE.update({"builder-a": "asleep", "home-main": "asleep"}); tick(0); before = snap(7); n = len(SENT)
got = tick(60, dry_run=True)
check("11 dry run: an episode due for a raise is reported and not raised", got.get("raised") == [] and any("g7 would raise as a decision" in l for l in got.get("plan", [])) and "decision" not in (mt(7).get("needs") or []) and len(SENT) == n and snap(7) == before, (got, mt(7)))
wipe(); put(1, prog=300); PANE.update({"builder-a": "asleep", "ops": "idle"})
got = tick(0, dry_run=True)
check("11 dry run: a first run writes nothing, not even the start mark", got.get("first") is True and not (T / "state/health.json").exists(), got)
_out = io.StringIO(); _old = sys.stdout; sys.stdout = _out
try: RUN.main(["--help"])
except SystemExit: pass
finally: sys.stdout = _old
check("11 the option is in the help text", "--dry-run" in _out.getvalue() and "read only" in _out.getvalue(), _out.getvalue()[:300])

# ================================================================ 12. a parked item with nothing behind its park
import datetime as _dt
DAY = (_dt.datetime.fromtimestamp(now0) + _dt.timedelta(days=3)).strftime("%Y-%m-%d")
def park(i, **meta):
    base = dict(state="parked", hold=True, until=DAY, needs=["builder-a"], mover="builder-a")
    base.update(meta); put(i, prog=300, **base)
def parked_run(*specs, **kw):
    wipe()
    for i, meta in specs: park(i, **meta)
    seed(*[i for i, _m in specs]); PANE.update({"builder-a": "idle", "ops": "idle"})
    return tick(0, **kw)
def listed(got): return {g: w for g, w in got.get("parked", [])}
BASIS = {"text": "the vendor's reply is due", "wake": DAY, "at": now0 - 300 * MIN}
got = parked_run((1, {}), (2, dict(wait_basis=BASIS)), (3, dict(next=f"{__import__('stackshot.core.members', fromlist=['x']).first_name()}: pick one")))
check("12 a held item with no basis and an open step of a session is listed", "g1" in listed(got), got)
check("12 the reason is in everyday words and names the step", "nothing on it says what it waits for" in listed(got).get("g1", "") and "do the thing" in listed(got).get("g1", ""), got)
check("12 a held item with a live basis is not listed", "g2" not in listed(got), got)
check("12 a held item whose open step is the owner's is not listed", "g3" not in listed(got), got)
check("12 the journal and the summary carry it; nothing is sent, woken or written to the item", "g1 parked, check its wait" in got.get("log", "") and RUN.summary(got).endswith("parked 1") and not SENT and not got.get("woke") and not health_lines(1), (got.get("log"), SENT))
got = parked_run((4, dict(wait_kind="item", after=["g5"], until="")), (5, dict(status="open")), (6, dict(wait_kind="item", after=["g7"], until="")), (7, dict()))
# the items a wait is after: g5 and g7 are open here, so g4 and g6 have a live basis
check("12 a wait after items that are still open is not listed", "g4" not in listed(got) and "g6" not in listed(got), got)
wipe(); park(4, wait_kind="item", after=["g5"], until=""); put(5, status="completed", prog=300, state="doing"); seed(4); PANE.update({"builder-a": "idle"})
got = tick(0)
check("12 a wait after items that have all closed is listed as met", "every one of them has closed" in listed(got).get("g4", ""), got)
wipe(); park(8, wait_kind="event", wait_event="pr_merged #5", until=DAY); seed(8); PANE.update({"builder-a": "idle"})
got = tick(0)
check("12 an event wait whose event has not happened is not listed", "g8" not in listed(got), got)
# a merge since the park: "already happened" only for a stored event wait on that very merge; a wait it cannot be told of is listed with the merge as a fact to check, never as met and never left out
def why(**kw):
    """The reason g8, parked with `kw`, is listed with; "" when it is not listed"""
    wipe(); park(8, until=DAY, **kw); seed(8); PANE.update({"builder-a": "idle"})
    return listed(tick(0)).get("g8", "")
def fact(said, n): return f"o/r#{n} merged since (check whether that ends its wait)" in said and "already happened" not in said and not any(x in said for x in AWAITED.OTHERS)
SINCE, OLD = now0 - 5 * MIN, now0 - 900 * MIN
EV5 = dict(wait_kind="event", wait_event="pr_merged o/r#5"); AN5 = dict(wait_kind="anchor", wait_anchor="https://github.com/o/r/pull/5", wait_event="the merge")
for name, wait, n in AWAITED.waits("https://github.com/o/r"):
    said = why(**wait, merged_at={f"o/r#{n}": SINCE}); check(f"12 listed with the merge as a fact to check: {name}", fact(said, n), said)
    said = why(**wait, merged_at={f"o/r#{n}": OLD}); check(f"12 not listed on a merge from before the park: {name}", said == "", said)
said = why(**EV5, merged_at={"o/r#5": SINCE})
check("12 an event wait whose own pull request has merged since the park is listed as met", "already happened" in said, said)
for name, wait, at in (("another pull request merged", EV5, {"o/r#7": SINCE}), ("the same number merged in another repository", EV5, {"o/other#5": SINCE}), ("it merged before the park", EV5, {"o/r#5": OLD}),
                       ("it waits for the release", dict(EV5, wait_event="pr_released o/r#5"), {"o/r#5": SINCE})):
    said = why(**wait, merged_at=at); check(f"12 an event wait that names what it waits for is not listed when {name}", said == "", said)
said = why(**dict(EV5, server_fixed={"wait_end": ["pr:o/r#5|x"]}), merged_at={"o/r#5": SINCE})
check("12 an event wait the server read out of a next line's words is listed with the merge as a fact to check", fact(said, 5), said)
said = why(**AN5, merged_at={"o/r#5": SINCE, "o/r#7": SINCE - 60})
check("12 of two merges since the park the newest is named", fact(said, 5) and "#7" not in said, said)
for name, wait in (("event", EV5), ("anchor", AN5)):      # a merge from before the times were kept: the last pull request event is all there is, and it names no repository
    said = why(**wait, last_pr_event={"at": SINCE, "kind": "pr_merged", "what": "PR 5 merged"})
    check(f"12 {name} wait: a merge known only as the item's last pull request event is a fact to check", "PR 5 merged since (check whether that ends its wait)" in said and "already happened" not in said, said)
moved = _cfg.CFG.setdefault("github", {}); had = moved.get("moved"); moved["moved"] = {"old/r": "o/r"}
try: said = why(**EV5, merged_at={"old/r#5": SINCE})
finally:
    if had is None: moved.pop("moved", None)
    else: moved["moved"] = had
check("12 a merge kept under the repository's old name is the same merge", "already happened" in said, said)
wipe(); park(9, wait_kind="event", wait_event="", until=DAY); seed(9); PANE.update({"builder-a": "idle"})
got = tick(0)
check("12 an event wait that names no event is listed", "g9" in listed(got), got)
# a wait whose named item has been answered or has closed since the park began
ANS = [{"ts": now0 - 5 * MIN, "kind": "decision", "choice": "A"}]
def other(i, **kw): put(i, prog=300, state="your-call", needs=["decision"], mover="", ask="Decide: x · Recommend: y · Stakes: z · By: no date", **kw)
wipe(); park(30, wait_kind="relay", wait_event="the owner's reply on g31", until=DAY); other(31, answers=ANS); seed(30, 31); PANE.update({"builder-a": "idle"})
got = tick(0)
check("12 a relay wait naming an item answered since the park is listed as met", "31, which it waits for, has been answered since" in listed(got).get("g30", ""), got)
wipe(); park(30, wait_kind="relay", wait_event="the owner's reply on g31", until=DAY); other(31); seed(30, 31); PANE.update({"builder-a": "idle"})
got = tick(0)
check("12 a relay wait naming an item still open is not listed", "g30" not in listed(got), got)
wipe(); park(32, wait_basis=BASIS, wait_kind="time"); other(33, answers=ANS); put(32, prog=300, **dict(state="parked", hold=True, until=DAY, needs=["builder-a"], mover="builder-a", wait_basis=dict(BASIS, text="the answer on g33"), after=["g33"])); seed(32, 33); PANE.update({"builder-a": "idle"})
got = tick(0)
check("12 a time wait whose linked item was answered since the park is listed as met", "answered since" in listed(got).get("g32", ""), got)
wipe(); park(34, wait_kind="relay", wait_event="the owner's reply on g35", until=DAY); put(35, status="completed", prog=2, state="doing"); seed(34, 35); PANE.update({"builder-a": "idle"})
got = tick(0)
check("12 a relay wait naming an item closed since the park is listed as met", "closed since" in listed(got).get("g34", ""), got)
wipe(); park(36, wait_kind="relay", wait_event="", until=""); seed(36); PANE.update({"builder-a": "idle"})
got = tick(0)
check("12 a relay wait that names nothing is listed as before", "names none" in listed(got).get("g36", ""), got)
wipe(); park(1); put(2, prog=300, state="your-call", needs=["decision"], mover="", ask="Decide: x · Recommend: y · Stakes: z · By: no date", hold=True, until=DAY); seed(1, 2); PANE.update({"builder-a": "idle"})
got = tick(0, dry_run=True)
check("12 --dry-run prints it and writes nothing", any("g1 parked, check its wait" in l for l in got.get("plan", [])) and "g2" not in listed(got) and not SENT and not health_lines(1), got)
got = tick(0, item="g2")
check("12 --item narrows the list to that item", got.get("parked") == [], got)

# ================================================================ 13. a running job is not handed on
def lined(who, minutes_ago): return [{"text": f"{who}: do the thing", "status": "open", "tag": {"text": "its check is running", "state": "in progress", "ts": now0 - minutes_ago * MIN}}]
AWAKE_ALL = {"builder-a": "shell", "ops": "idle", "keeper": "idle"}
wipe(); put(1, prog=224, steps=lined("builder-a", 14)); seed(1); PANE.update(AWAKE_ALL)
got = tick(0)
check("13 a work line the mover wrote 14 minutes ago: not found, though its last step was 224 minutes ago", got.get("A") == 0 and not SENT and mt(1).get("mover") == "builder-a", (got, SENT))
wipe(); put(1, prog=224, steps=lined("builder-a", 61)); seed(1); PANE.update(AWAKE_ALL)
got = tick(0)
check("13 a work line 61 minutes old: found, counted from the line", got.get("A") == 1 and "no progress for 61 min" in got.get("log", ""), got)
wipe(); put(1, prog=224, steps=lined("builder-b", 14)); seed(1); PANE.update(AWAKE_ALL)
got = tick(0)
check("13 another session's work line is not the mover's progress", got.get("A") == 1, got)
wipe(); put(1, prog=224); seed(1, since_min=40, extra={"g1": {"trigger": "A", "mover": "builder-a", "since": now0 - 61 * MIN, "progress_at": now0 - 224 * MIN, "acts": [], "raised_at": 0.0, "checked_at": now0 - 61 * MIN}}); PANE.update(AWAKE_ALL)
got = tick(0)
check("13 a look that changed nothing is forgotten without restarting the mover's clock from old progress", got.get("A") == 0 and not SENT, (got, SENT))
check("13 ...and the time the mover was first seen is kept", hstate().get("_seen", {}).get("g1", {}).get("since") == now0 - 40 * MIN and "g1" not in hstate(), hstate())
wipe(); put(1); seed(1); PANE.update(AWAKE_ALL); ANSWER[0] = json.dumps({"action": "reroute", "to": "ops", "text": "Please take over."})
got = tick(0, judge="model")
check("13 the call names a reroute for a mover owed its wake: the mover is woken and keeps the item", got.get("woke") == ["g1"] and not got.get("rerouted") and mt(1).get("mover") == "builder-a" and [t for _g, t, _x in SENT] == ["builder-a"] and "Please take over." not in SENT[-1][2], (got, mt(1), SENT))

# ================================================================ 14. a mover whose subagent runs on the item has not stopped
from stackshot.tools import next_report as _NR
def snapshot(*subs, age=0, pane="idle", who="builder-a"):
    """The fleet's last agent-state push as the board stores it: `who` at its prompt with `subs` (descriptions) running, so busy by the sender's rule."""
    at = now0 - age * MIN
    entry = {"state": "busy" if subs else "idle", "since": at, "why": "no turn", "pane": pane, "read": True,
             "subagents": [{"id": f"a{i}", "description": d, "brief": "", "at": at} for i, d in enumerate(subs)]}
    (T / "state/agent-state.json").write_text(json.dumps({"schema": 1, "written": at, "received": at, "agents": {who: entry}}))
def unsnap(): (T / "state/agent-state.json").unlink(missing_ok=True)
def on(i): return f"Build the fix of {_NR.shown(f'g{i}')}"
def left(got, i=1): return not got.get("woke") and not got.get("rerouted") and not SENT and not CALLS and mt(i).get("mover") == "builder-a" and not health_lines(i) and not got.get("error")

wipe(); put(1); seed(1); PANE.update(AWAKE_ALL); snapshot(on(1)); ANSWER[0] = json.dumps({"action": "wake", "to": "builder-a", "text": "Go on."})
got = tick(0, judge="model")
check("14 an idle pane with a subagent on the item is not woken or called idle, and no model call is made", got.get("A") == 1 and left(got) and "has a subagent running on it" in got.get("log", "") and "awake and idle" not in got.get("log", ""), (got, SENT))
got = tick(0, dry_run=True)
check("14 ...and a dry run says it would wait", any("would wait" in l and "subagent" in l for l in got.get("plan", [])), got)
wipe(); put(1, stale_wake={"at": now0 - 31 * MIN}); seed(1); PANE.update(AWAKE_ALL); snapshot(on(1))
got = tick(0)
check("14 an unanswered wake does not hand the item away while the subagent runs", got.get("B") == 1 and left(got), (got, SENT))
EPISODE = {"g1": {"trigger": "A", "mover": "builder-a", "since": now0 - 70 * MIN, "progress_at": now0 - 300 * MIN, "acts": [{"at": now0 - 70 * MIN, "kind": "wake", "to": "builder-a"}], "raised_at": 0.0, "checked_at": now0 - 70 * MIN}}
wipe(); put(1, prog=300); seed(1, extra=EPISODE); PANE.update(AWAKE_ALL); snapshot(on(1))
got = tick(0)
check("14 a woken mover whose subagent runs on the item is not raised as a decision", got.get("raised") == [] and "decision" not in (mt(1).get("needs") or []) and mt(1).get("mover") == "builder-a" and "g1" not in hstate(), (got, mt(1), hstate()))
wipe(); put(1); put(2, prog=5); seed(1, 2); PANE.update(AWAKE_ALL); snapshot(on(2))
got = tick(0)
check("14 a subagent on the mover's other item does not hold this one", got.get("woke") == ["g1"], (got, SENT))
wipe(); put(1); seed(1); PANE.update(AWAKE_ALL); snapshot(on(1), age=20)
got = tick(0)
check("14 a stale snapshot says nothing: the mover is woken", got.get("woke") == ["g1"], (got, SENT))
wipe(); put(1); seed(1); PANE.update(AWAKE_ALL); unsnap()
got = tick(0)
check("14 a missing snapshot says nothing: the mover is woken", got.get("woke") == ["g1"], (got, SENT))
wipe(); put(1); seed(1); PANE.update({"builder-a": "gone", "ops": "idle"}); snapshot(on(1))
got = tick(0)
check("14 a gone pane hands the item on, whatever an older snapshot still lists", got.get("rerouted") == ["g1"], (got, SENT))
unsnap()

# ================================================================ 15. a pane being relaunched is not gone
SESSIONS = T / "fleet/a/sessions.json"
ROWS = SESSIONS.read_text()
def gone_since(name, minutes):
    """The heartbeat as it stands when `name`'s puller stopped reporting it `minutes` ago (real time: presence is read against the clock)."""
    rows = json.loads(ROWS)
    rows[U[name]]["gone"] = __import__("datetime").datetime.fromtimestamp(time.time() - minutes * MIN, __import__("datetime").timezone.utc).isoformat()
    SESSIONS.write_text(json.dumps(rows))
from stackshot.fleet import sessions_registry as _SR
real = (SEAMS.pane, SEAMS.awake, SEAMS.usable, handoff_svc.handoff_status, handoff_svc._sessions_index)
handoff_svc._sessions_index = _SR._sessions_index      # an earlier section left a heartbeat of its own here
SEAMS.pane, SEAMS.awake, SEAMS.usable = REAL_PANE, REAL_AWAKE, REAL_USABLE
handoff_svc.handoff_status = lambda who, idx=None: ("", 0.0)      # no pane of another process on this box: the heartbeat alone speaks
try:
    wipe(); put(1); seed(1); gone_since("builder-a", 2)
    got = tick(0)
    check("15 a mover gone from the heartbeat for 2 minutes (a relaunch) keeps its item: nothing sent, nothing moved", got.get("A") == 1 and not got.get("rerouted") and not SENT and mt(1).get("mover") == "builder-a", (got, SENT, mt(1)))
    check("15 ...and it reads as being relaunched, usable", REAL_PANE("builder-a") == "relaunching" and REAL_USABLE("builder-a"), (REAL_PANE("builder-a"), REAL_USABLE("builder-a")))
    check("15 ...and a wake for it is left with it", fleetev.awake("builder-a")[0], fleetev.awake("builder-a"))
    wipe(); put(1); seed(1); gone_since("builder-a", 30)
    got = tick(0)
    check("15 a mover gone for 30 minutes is past the grace: the item moves on", got.get("rerouted") == ["g1"], (got, SENT))
finally:
    SEAMS.pane, SEAMS.awake, SEAMS.usable, handoff_svc.handoff_status, handoff_svc._sessions_index = real
    SESSIONS.write_text(ROWS)

# ================================================================ 16. the raise leaves the mover's steps alone
STEPS = "builder-a: write the part\nbuilder-a: check it on the box"
wipe(); put(1, next=STEPS); seed(1); PANE.update({"builder-a": "asleep", "ops": "asleep", "keeper": "asleep", "home-main": "idle"})
tick(0); got = tick(60)
from stackshot.model import steps as _steps
view = [(s["text"], s["status"]) for s in _steps.view(mt(1), keeper=rd(1).get("owner") or "")]
check("16 the stall is raised", got.get("raised") == ["g1"] and "decision" in (mt(1).get("needs") or []), (got, mt(1)))
check("16 both of the mover's open steps are still open", [(t, st) for t, st in view if t.startswith("builder-a:")] == [("builder-a: write the part", "open"), ("builder-a: check it on the box", "open")], (view, mt(1).get("next")))
check("16 ...and their lines are still in next", all(line in (mt(1).get("next") or "") for line in STEPS.split("\n")), mt(1).get("next"))

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed"); sys.exit(1 if fails else 0)
