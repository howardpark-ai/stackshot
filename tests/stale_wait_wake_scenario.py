"""Scenario test for the stale-wait wake (health/stale_wait_wake.py): a parked item held on a basis that already happened (the item it waited for was answered or closed since the park began) is found when it
happens and its mover is told once, at three moments besides the 30-minute pass, each run through its real entry point on a fixture board: the server's start (web/server.py `_late_passes`), an answer recorded
on an item (service/answer.py `_answer`), a release recorded (the client API's `released` call). No new timer and no second copy of the check's rules: the moments call `parked.flagged`. Fixture items in a temporary store, the
panes and the notices replaced by recordings, no network, no message really sent.

  1  the start finds the stale wait and tells its mover once; a second start tells nobody (same item, same reason)
  2  an answer recorded on the item another waits for tells that item's mover once; the same answer again tells nobody
  3  a release recorded that closed the item another waits for tells its mover once; a second release tells nobody; a dry run asks nothing
  4  a live wait (the awaited item still open) is told to nobody at any of the three moments
  5  an item no longer found drops out of the mark, so a later stale wait on the same item is told again; a notice that failed to send is tried again
  6  gates: [health] mode off does nothing, shadow journals and sends nothing and writes no mark; a mover that is retired is told to nobody
  7  the half-hour pass still lists and sends nothing, and keeps the mark the server wrote
  8  an answer and a release return while the check is still running; what is asked meanwhile gets one more run; a check reads the board's name a fixed number of times, however many items the store holds
  9  a real server, in a process of its own, stopped by SIGTERM or SIGINT while a background check is between its mark and its sends: the notices are sent before the process ends, for a limited time
 10  the minute runner's own process (web/minute.py `main`), stopped the same way while a check asked from a tick is between its mark and its sends: the notices are sent before it ends, inside the unit's stop timeout
"""
import io, json, os, re, sys, pathlib, time, logging
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="bhealth-"); T = pathlib.Path(tmp)
toml = _instance.apply(pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8"))
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/no-such-root", "{tmp}/transcripts"]', toml); assert n == 1
toml = _instance.set_person(toml)
toml, n = re.subn(r"(?m)^require_marks = true", "require_marks = false", toml); assert n == 1
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
(T / "home/.claude/sessions").mkdir(parents=True)
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", HOME=str(T / "home"), STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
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
from stackshot.service import handoff as handoff_svc, telling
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
try:
    from stackshot.health import stale_wait_wake as SW
except ImportError:
    SW = None
_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
telling.PUSH = [sys.executable, "-c", "pass"]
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
REAL_TELL = SEAMS.tell if SEAMS else None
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


# ---- what this suite adds to the recordings
FAIL_SEND = []             # a non-empty list makes the notice fail to send
WAITED = []                # the `wait` argument of each notice
def _tell(gid, to, text, wait=True):
    WAITED.append(wait)
    if FAIL_SEND: return False, "boom"
    SENT.append((gid, to, text)); return True, ""
SEAMS.tell = _tell
from stackshot.web.routes import client_api
from stackshot.service import released as relsvc
import datetime as _dt
DAY = (_dt.datetime.fromtimestamp(now0) + _dt.timedelta(days=3)).strftime("%Y-%m-%d")
ASK = "Decide: whether to ship · Recommend: yes · Stakes: none either way · By: no date"
OPTS = [{"label": "Wait", "line": "Wait for the next release", "recommended": False}, {"label": "Ship", "line": "Ship it now as it is", "recommended": True}]
def park(i, **meta):
    base = dict(state="parked", hold=True, until=DAY, needs=["builder-a"], mover="builder-a")
    base.update(meta); put(i, prog=300, **base)
def decision(i): put(i, prog=300, state="your-call", needs=["decision"], mover="", next="decide", ask=ASK, options=OPTS)
def close(i):
    d = rd(i); d["status"] = "completed"; d["metadata"]["outcome"] = "done"; d["state_updated"] = d["updated"] = time.time()
    (T / f"store/g/{i}.json").write_text(json.dumps(d))
def reopen(i):
    d = rd(i); d["status"] = "open"; d["metadata"].pop("outcome", None); (T / f"store/g/{i}.json").write_text(json.dumps(d))
def stale_mark(): return hstate().get("_stale")
def told(): return [(g, to) for g, to, _t in SENT]
def run_start():
    with _Err() as e: server._late_passes()
    settle(); return e.text
def post_release(**body):
    with _Err() as e: res = client_api._client_post("testbox", "released", {"pr": "https://example.invalid/o/r/pull/1", "sha": "abc", **body})
    settle(); return res
def reset():
    wipe(); FAIL_SEND.clear(); WAITED.clear(); PANE.update({"builder-a": "idle", "ops": "idle"})
    _cfg.CFG.setdefault("health", {})["mode"] = "on"
def stub_release(closes):
    """release.sh's call, with the git side replaced: a real (not dry) call closes the item the other waits for."""
    def released(pr, sha="", dry=False, checked=""):
        if not dry: [close(i) for i in closes]
        return {"pr": pr, "sha": sha, "items": []}
    relsvc.released = released
def stop_child(who, out, port, hang):
    """Sections 9 and 10's process, `who` the real serve loop or the real minute runner, with a background check on it. The sends are the real `seams.tell`, each sending thread slow (it writes the item to `out` when done; with `hang`, never in time)."""
    import anyio, signal, threading
    from stackshot.web import minute, stopping
    signal.signal(signal.SIGINT, signal.default_int_handler)      # a suite run in the background inherits SIGINT ignored; a server does not
    SEAMS.tell = REAL_TELL
    def slow_send(gid, *a, **k):
        def run():
            time.sleep(120 if hang else 1.0)
            with open(out, "a") as f: f.write(gid + "\n")
        th = threading.Thread(target=run, daemon=True); th.start(); return th
    telling.tell_woken = slow_send
    real_swap = HST.stale_swap
    def marked(found):
        new = real_swap(found)
        print("marked " + " ".join(sorted(new)), flush=True)
        time.sleep(1.0)                                            # the stop arrives here: the mark is written, nothing is sent yet
        return new
    HST.stale_swap = marked
    if hang: SW.STOP_WAIT = 3.0
    reset(); put(2, status="completed", prog=2, state="doing")
    for i in (1, 3): park(i, wait_kind="item", after=["g2"], until="")
    if who == "minute":
        from stackshot.core import runner as core_runner
        from stackshot.service import runner as svc_runner
        minute.wait_ready = lambda *a, **k: True                   # no server here to answer /healthz
        if hang: minute.LATE_WAIT = 3.0
        asked = []
        def ask():                                                 # on the runner's thread, as the tick that records an answer is
            if not asked: asked.append(1); SW.check_later("probe")
        svc_runner.RUNNER[:] = [core_runner.Runner([core_runner.Tick("probe", ask, "answers", "event")])]
        sys.exit(minute.main([]))
    _cfg.CFG["server"].update(host="127.0.0.1", port=port)
    stopping.AFTER_START.append(lambda: SW.check_later("probe"))
    anyio.run(server._serve)
if sys.argv[1:2] == ["--stop-child"]:
    stop_child(sys.argv[2], sys.argv[3], int(sys.argv[4]), sys.argv[5] == "hang"); sys.exit(0)

check("0 the stale-wait check exists", SW is not None and hasattr(SW, "check"))

# ================================================================ 1. the server's start
reset(); park(1, wait_kind="item", after=["g2"], until=""); put(2, status="completed", prog=2, state="doing")
log = run_start()
check("1 the start finds a parked item whose awaited item has closed and tells its mover once", told() == [("g1", "builder-a")], (SENT, log[-600:]))
check("1 the notice says what happened and that the step is open", SENT and "every one of them has closed" in SENT[0][2] and "do the thing" in SENT[0][2] and "no reply is owed" in SENT[0][2], SENT)
check("1 the notice is sent without holding the caller", WAITED == [False], WAITED)
check("1 the mark is kept in the health record", list((stale_mark() or {})) == ["g1"], hstate())
run_start()
check("1 a second start for the same item and basis tells nobody", told() == [("g1", "builder-a")], SENT)
check("1 the item itself is not written", not health_lines(1), history(1))

# ================================================================ 2. an answer recorded
reset(); park(1, wait_kind="relay", wait_event="the owner's reply on g31", until=DAY); decision(31)
if SW: SW.check("probe")
check("2 an item whose awaited decision is still open is told to nobody", not SENT and not stale_mark(), (SENT, hstate()))
with _Err() as e: res = answer_svc._answer("g31", "Ship", "", "answer")
settle()
check("2 the answer is recorded", res == "decision", res)
check("2 the answer tells the mover of the item that waited on it once", told() == [("g1", "builder-a")], (SENT, e.text[-500:]))
check("2 the notice names the answer", SENT and "has been answered since" in SENT[0][2], SENT)
with _Err(): res = answer_svc._answer("g31", "", "one more thought", "comment")
settle()
check("2 a second answer on the same item for the same basis tells nobody", told() == [("g1", "builder-a")], (res, SENT))
run_start()
check("2 nor does a start after it", told() == [("g1", "builder-a")], SENT)

# ================================================================ 3. a release recorded
reset(); park(1, wait_kind="item", after=["g2"], until=""); put(2, prog=300, state="doing"); stub_release([2])
post_release(dry_run=True)
check("3 a release call that settled nothing asks nothing", not SENT, SENT)
check("3 the awaited item is still open after a dry run", rd(2)["status"] == "open")
res = post_release()
check("3 the release call answers as before", res[0] == 200 and res[1].get("pr", "").endswith("/pull/1"), res)
check("3 the release that closed the awaited item tells the mover of the waiting item once", told() == [("g1", "builder-a")], SENT)
post_release()
check("3 a second release for the same item and basis tells nobody", told() == [("g1", "builder-a")], SENT)

# ================================================================ 4. a live wait
reset(); park(1, wait_kind="item", after=["g2"], until=""); put(2, prog=300, state="doing"); decision(31); decision(40); park(3, wait_kind="relay", wait_event="the owner's reply on g31", until=DAY)
run_start(); stub_release([]); post_release()
with _Err(): answer_svc._answer("g40", "Ship", "", "answer")
settle()
check("4 a wait on an item that is still open and unanswered is told at none of the three moments", not SENT, SENT)

# ================================================================ 5. drop out, send failure
reset(); park(1, wait_kind="item", after=["g2"], until=""); put(2, status="completed", prog=2, state="doing")
run_start(); n1 = len(SENT)
reopen(2); run_start()
check("5 an item no longer found drops out of the mark", n1 == 1 and stale_mark() == {}, (n1, hstate()))
close(2); run_start()
check("5 a later stale wait on the same item is told again", told() == [("g1", "builder-a")] * 2, SENT)
reset(); park(1, wait_kind="item", after=["g2"], until=""); put(2, status="completed", prog=2, state="doing"); FAIL_SEND.append(1)
run_start()
check("5 a notice that failed to send leaves no mark", not SENT and not stale_mark(), (SENT, hstate()))
FAIL_SEND.clear(); run_start()
check("5 the next moment tries it again", told() == [("g1", "builder-a")], SENT)

# ================================================================ 6. the gates
for mode in ("off", "shadow"):
    reset(); _cfg.CFG["health"]["mode"] = mode; park(1, wait_kind="item", after=["g2"], until=""); put(2, status="completed", prog=2, state="doing")
    log = run_start()
    check(f"6 mode {mode} sends nothing and writes no mark", not SENT and not stale_mark(), (SENT, hstate()))
    if mode == "shadow": check("6 shadow journals what it would do", "(shadow) stale wait found at start" in log, log[-500:])
reset(); park(1, wait_kind="item", after=["g2"], until=""); put(2, status="completed", prog=2, state="doing"); RETIRED.add("builder-a")
log = run_start()
check("6 a mover that cannot be told is told to nobody and not marked", not SENT and not stale_mark() and "no mover to wake" in log, (SENT, hstate(), log[-400:]))
RETIRED.clear(); run_start()
check("6 once it can be told, it is", told() == [("g1", "builder-a")], SENT)
reset(); handoff_svc.handoff_paused = lambda: True; park(1, wait_kind="item", after=["g2"], until=""); put(2, status="completed", prog=2, state="doing")
run_start(); handoff_svc.handoff_paused = lambda: False
check("6 a paused board does nothing", not SENT and not stale_mark(), (SENT, hstate()))

# ================================================================ 7. the half-hour pass
reset(); park(1, wait_kind="item", after=["g2"], until=""); put(2, status="completed", prog=2, state="doing"); seed(1)
run_start(); got = tick(0)
check("7 the pass still lists the item", "g1" in {g for g, _w in got.get("parked", [])}, got)
check("7 the pass sends nothing of its own and the mark survives its save", told() == [("g1", "builder-a")] and list((stale_mark() or {})) == ["g1"], (SENT, hstate()))

# ================================================================ 8. nobody waits for the check
import threading
from stackshot.health import parked as PK
from stackshot.github import ghsync as GH
reset(); park(1, wait_kind="relay", wait_event="the owner's reply on g31", until=DAY); decision(31); decision(40); stub_release([])
real_flagged, gate, entered, runs = PK.flagged, threading.Event(), threading.Event(), []
def slow_flagged(*a, **k):
    runs.append(1); entered.set(); gate.wait(timeout=20)
    return real_flagged(*a, **k)
def returns(fn):
    """True when `fn` came back while the check was still held."""
    th = threading.Thread(target=fn, daemon=True); th.start(); th.join(timeout=8)
    return not th.is_alive() and not gate.is_set()
PK.flagged = slow_flagged
try:
    with _Err():
        answered = returns(lambda: answer_svc._answer("g31", "Ship", "", "answer"))
        check("8 the answer returns while the check is still running", answered and entered.wait(timeout=5) and not SENT, (answered, runs, SENT))
        released = returns(lambda: client_api._client_post("testbox", "released", {"pr": "https://example.invalid/o/r/pull/1", "sha": "abc"}))
        check("8 the release returns while the check is still running", released, (released, runs))
        again = returns(lambda: answer_svc._answer("g40", "Ship", "", "answer"))
        check("8 a second answer does not start a second check beside the first", again and len(runs) == 1, (again, runs))
        gate.set(); settle()
finally:
    gate.set(); PK.flagged = real_flagged
check("8 what was asked while it ran got one more run, and the mover is told once", len(runs) == 2 and told() == [("g1", "builder-a")], (runs, SENT))

def name_reads(extra):
    reset(); decision(31)
    for i in (1, 2, 3): park(i, wait_kind="relay", wait_event="the owner's reply on g31", until=DAY)
    for i in range(100, 100 + extra): put(i, status="completed", state="doing")
    real, calls = GH.id_prefix, []
    GH.id_prefix = lambda: (calls.append(1), real())[1]
    try:
        with _Err(): SW.check("probe")
    finally:
        GH.id_prefix = real
    return len(calls)
few, many = name_reads(0), name_reads(200)
check("8 a bigger store does not make a check read the board's name more often", few == many, (few, many))


# ================================================================ 9. a stop of the server
import signal, socket, subprocess
def stopped(sig, hang=False, who="server"):
    """Start the server (or the minute runner), send `sig` once the check has written its mark → (the items marked, the items sent, the exit code, seconds from the signal to the end, the server's stderr)."""
    with socket.socket() as so:
        so.bind(("127.0.0.1", 0)); port = so.getsockname()[1]
    out, errf = T / f"sent-{who}-{sig.name}-{int(hang)}", T / f"err-{who}-{sig.name}-{int(hang)}"
    with open(errf, "w") as err:
        p = subprocess.Popen([sys.executable, os.path.abspath(__file__), "--stop-child", who, str(out), str(port), "hang" if hang else "send"], stdout=subprocess.PIPE, stderr=err, text=True)
        guard = threading.Timer(90, p.kill); guard.start()
        try:
            mark = next((line.split()[1:] for line in p.stdout if line.startswith("marked")), [])
            t0 = time.monotonic(); p.send_signal(sig); p.wait(timeout=60); took = time.monotonic() - t0
        finally:
            guard.cancel()
            if p.poll() is None: p.kill(); p.wait()
            p.stdout.close()
    return mark, sorted(out.read_text().split()) if out.exists() else [], p.returncode, took, errf.read_text()[-800:]
for sig in (signal.SIGTERM, signal.SIGINT):
    mark, sent, code, took, errs = stopped(sig)
    check(f"9 {sig.name} between the mark and the sends: every marked item's notice is sent before the server ends", mark == ["g1", "g3"] and sent == mark, (mark, sent, code, took, errs))
    check(f"9 {sig.name} still ends the server", code is not None and (sig != signal.SIGTERM or code == -signal.SIGTERM), (code, errs))
mark, sent, code, took, errs = stopped(signal.SIGTERM, hang=True)
check("9 a send that does not end holds the stop only up to the limit, and the log says a notice may be lost", mark == ["g1", "g3"] and not sent and 2.5 <= took < 30 and "may get no notice" in errs, (mark, sent, code, took, errs))
if SW and hasattr(SW, "finish"):
    reset(); park(1, wait_kind="item", after=["g2"], until=""); put(2, status="completed", prog=2, state="doing")
    SW.finish(); SW.check_later("probe"); settle()
    check("9 a check asked for after the stop began marks nothing, so the next start tells it", not SENT and not stale_mark(), (SENT, hstate()))
    SW._closing = False
    run_start()
    check("9 and the next start does", told() == [("g1", "builder-a")], SENT)

# ================================================================ 10. a stop of the minute runner
from stackshot.web import minute as MIN_RUN
for sig in (signal.SIGTERM, signal.SIGINT):
    mark, sent, code, took, errs = stopped(sig, who="minute")
    check(f"10 {sig.name} between the mark and the sends: every marked item's notice is sent before the minute runner ends", mark == ["g1", "g3"] and sent == mark, (mark, sent, code, took, errs))
    check(f"10 {sig.name} ends the minute runner with exit 0", code == 0, (code, errs))
mark, sent, code, took, errs = stopped(signal.SIGTERM, hang=True, who="minute")
check("10 a send that does not end holds the stop only up to the limit, and the log says a notice may be lost", mark == ["g1", "g3"] and not sent and code == 0 and 2.5 <= took < 30 and "may get no notice" in errs, (mark, sent, code, took, errs))
unit = pathlib.Path(STACK, "units/stackshot-minute.service.in").read_text()
limit = int(re.search(r"(?m)^TimeoutStopSec=(\d+)", unit).group(1))
check("10 the round's wait and the check's wait together stay under the unit's stop timeout", MIN_RUN.STOP_WAIT + getattr(MIN_RUN, "LATE_WAIT", 1e9) < limit, limit)

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed"); sys.exit(1 if fails else 0)
