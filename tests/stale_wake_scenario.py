"""Scenario test for the stale wake (audit/stale_wake.py, service/audit_ticks._stale_wake_tick, run from the ten-minute audit tick): an open item a session moves, with no visible activity (`metadata.last_activity`)
for more than 60 minutes, wakes its mover ONCE with a message naming the item and quoting its last line, and records `metadata.stale_wake = {at, for}` and a History line "woke <mover> at <time>". A later write moves the
last-activity record on, so a second stale spell wakes again; one spell wakes once. The rule has no key of its own and is the same on every board where `[audit] enabled` is true. Fixture items in a temporary store, a
fake clock, no live store, no network, no message really sent.

  1  an item whose mover is a session, last activity 61 minutes ago: woken once, the message names the item and quotes its last line, one History line, the record is saved, last_activity is not moved by it; a second tick wakes nobody
  2  59 minutes and exactly 60 minutes: not woken (strictly more than an hour, as the row reads red)
  3  an item already woken for its last-activity record: not woken
  4  an item parked on a time wait (`until`), and one on hold: not woken, however old
  5  an item whose mover is the owner: not woken
  6  a completed item: not woken
  7  an item written after its wake and stale again: woken a second time, once
  8  a front agent's item and an item queued nowhere else: only the session mover is woken; one message for a mover with two stale items
  9  two boards (two names): the rule fires on both, with the same text
  10 an audit that is off does nothing; the ten-minute tick runs the rule
  11 an offline mover: the wake is recorded and the History line is written (the message waits in the mover's queue)"""
import io, json, os, re, sys, pathlib, time, logging
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="stalewake-"); T = pathlib.Path(tmp)
toml = _instance.apply(pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8"))
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/no-such-root", "{tmp}/transcripts"]', toml); assert n == 1
toml = _instance.set_person(toml)
toml, n = re.subn(r"(?m)^require_marks = true", "require_marks = false", toml); assert n == 1
toml, n = re.subn(r'(?m)^(\[audit\][^\n]*\n)enabled = false', r'\g<1>enabled = true', toml); assert n == 1
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
(T / "home/.claude/sessions").mkdir(parents=True)
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", HOME=str(T / "home"), STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/g", "fleet/a", "state", "brain/projects", "transcripts/-home-x", "cli"): (T / d).mkdir(parents=True)
NAMES = ("home-main", "builder-a", "builder-b")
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
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:500]}" if got is not None else ""))
sys.path.insert(0, STACK); sys.path.insert(0, os.path.join(STACK, "tools")); logging.disable(logging.INFO)
from stackshot.web import server, wiring
from stackshot.service import audit_ticks as audit_ticks_svc, messaging as _messaging, fleet_events as fleetev
from stackshot.service import handoff as handoff_svc, telling
from stackshot.service import answer as answer_svc, event_activity as event_activity_svc, wait_fixes as _wait_fixes_svc
from stackshot.web import publish as _web_publish
from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route
from stackshot.core import config as _cfg, board_names as _bn
from stackshot.github import ghsync as _gh
from stackshot.waits import stall as ST
from stackshot.audit import audit_run as AR
try:
    from stackshot.audit import stale_wake as SW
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
sent = []
def fake_tell(gid, owner, note, tag="wake", result=None): sent.append((gid, owner, note, tag)); return None
telling.tell_woken = fake_tell
_messaging._message = lambda to, text, sender, auth="", origin="", fyi=False: (sent.append(("message", to, text, "message")), "delivered to " + to)[1]
fleetev.inbox_flag_send = lambda *a, **k: sent.append(("flag", "", "", "flag"))
handoff_svc.handoff_status = lambda who, idx=None: ("idle", now0 - 3600)
handoff_svc.handoff_pane = lambda who, idx=None: ""

def put(i, mover="builder-a", status="open", act=90, description=DESC, **meta):
    """An item on `mover`; its last real activity was `act` minutes before now0 (a completed one: when it was completed)."""
    base = {"owner": U["home-main"], "project": "projects/alpha", "next": f"{mover}: do the thing", "state": "doing", "needs": [mover], "mover": mover}
    base.update(meta)
    at = now0 - act * MIN
    (T / f"store/g/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item {i}", "description": description, "status": status, "updated": at, "state_updated": at, "confirmed": at,
                                                       "activity": at, "written_at": at, "written_by": mover, "metadata": base}))
def rd(i): return json.loads((T / f"store/g/{i}.json").read_text())
def mt(i): return rd(i)["metadata"]
def wipe():
    for p_ in (T / "store/g").glob("*.json"): p_.unlink()
    sent.clear()

def put(i, mover="builder-a", status="open", act=61, description=DESC, la=True, what="step 2 done", **meta):
    """An item on `mover`; its last visible activity was `act` minutes before now0 (the record `last_activity`, kind update, `what` its words; `la=False` stores none)."""
    base = {"owner": U["home-main"], "project": "projects/alpha", "next": f"{mover}: do the thing", "state": "doing", "needs": [mover], "mover": mover}
    base.update(meta)
    at = now0 - act * MIN
    if la: base.setdefault("last_activity", {"at": at, "kind": "update", "what": what})
    (T / f"store/g/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item {i}", "description": description, "status": status, "updated": at, "state_updated": at, "confirmed": at,
                                                       "activity": at, "written_at": at, "written_by": mover, "metadata": base}))
def rd(i): return json.loads((T / f"store/g/{i}.json").read_text())
def mt(i): return rd(i)["metadata"]
def wipe():
    for p_ in (T / "store/g").glob("*.json"): p_.unlink()
    sent.clear()
def tick(at=None, env=None):
    """One pass of the stale wake at `at` (default now0) -> the ids woken (None when the pass does not exist)."""
    at = now0 if at is None else at
    CLK.t = at
    try: return audit_ticks_svc._stale_wake_tick(now=at, env=env)
    except AttributeError: return None
    finally: CLK.t = None
def to(name): return [x for x in sent if x[1] == U[name]]
def history(i): return [e["text"] for e in ST.log_of(mt(i))]
class _Err:
    def __enter__(self): self.old, self.buf = sys.stderr, io.StringIO(); sys.stderr = self.buf; return self
    def __exit__(self, *a): sys.stderr = self.old
    @property
    def text(self): return self.buf.getvalue()
def until(minutes_ahead):
    import datetime as _dt
    return _dt.datetime.fromtimestamp(now0 + minutes_ahead * MIN, _cfg.tz()).strftime("%Y-%m-%dT%H:%M")

# ================================================================ 1. 61 minutes: woken once
wipe(); put(7, act=61, what="verified the export on staging")
la_before = mt(7)["last_activity"]
got = tick()
told = to("builder-a"); text = told[0][2] if told else ""
check("1 item 7 is woken", got == ["g7"], got)
check("1 the mover alone is told, once", len(told) == 1 and len(sent) == 1, sent)
check("1 the message names the item and quotes its last line", _gh.shown("g7") in text and "verified the export on staging" in text and "over an hour" in text, text)
check("1 the message says what to do", "Write where it really stands" in text and "do its next step" in text, text)
check("1 the record is saved: when, and the activity it was for", mt(7).get("stale_wake") == {"at": now0, "for": la_before["at"]}, mt(7).get("stale_wake"))
check("1 one History line says who was woken and when", len([h for h in history(7) if h.startswith("woke ")]) == 1 and "woke builder-a at " in " ".join(history(7)), history(7))
check("1 the wake is no activity: last_activity is as it was", mt(7)["last_activity"] == la_before, mt(7)["last_activity"])
check("1 the item is not edited: open, next as written", rd(7)["status"] == "open" and mt(7)["next"] == "builder-a: do the thing")
n = len(sent)
check("1 the next ticks of the same spell wake nobody", tick(now0 + 10 * MIN) == [] and tick(now0 + 50 * MIN) == [] and len(sent) == n and len(history(7)) == 1, (sent, history(7)))

# ================================================================ 2. 59 minutes and exactly 60
wipe(); put(7, act=59)
check("2 59 minutes is not woken", tick() == [] and sent == [], sent)
wipe(); put(7, act=60)
check("2 exactly 60 minutes is not woken (strictly more)", tick() == [] and sent == [], sent)
check("2 a minute later it is", tick(now0 + MIN) == ["g7"], sent)

# ================================================================ 3. already woken
wipe(); put(7, act=90, stale_wake={"at": now0 - 20 * MIN, "for": now0 - 90 * MIN})
check("3 an item already woken for its record is not woken again", tick() == [] and sent == [] and history(7) == [], sent)

# ================================================================ 4. parked
wipe(); put(7, act=120, wait_kind="time", until=until(300), next="builder-a: wait for the date")
check("4 an item parked on a time wait (until) is not woken", tick() == [] and sent == [] and "stale_wake" not in mt(7), (sent, mt(7)))
wipe(); put(7, act=120, hold=True)
check("4 an item on hold is not woken", tick() == [] and sent == [], sent)

# ================================================================ 5. the owner's item
owner = _cfg.owner()
wipe(); put(7, mover=owner, act=120, needs=[owner])
check("5 an item whose mover is the owner is not woken", tick() == [] and sent == [], (sent, owner))

# ================================================================ 6. completed
wipe(); put(7, status="completed", act=120, outcome="done")
check("6 a completed item is not woken", tick() == [] and sent == [], sent)

# ================================================================ 7. written after its wake, stale again
wipe(); put(7, act=130, what="first spell line", stale_wake={"at": now0 - 100 * MIN, "for": now0 - 130 * MIN})
check("7 the first spell is woken already: nobody is told", tick() == [] and sent == [], sent)
d = rd(7); d["metadata"]["last_activity"] = {"at": now0 - 70 * MIN, "kind": "update", "what": "wrote the real state"}; (T / "store/g/7.json").write_text(json.dumps(d))
got = tick(); text = to("builder-a")[0][2] if to("builder-a") else ""
check("7 a write after the wake, stale again 70 minutes on: woken a second time", got == ["g7"] and len(sent) == 1 and "wrote the real state" in text, (got, sent))
check("7 the record is for the new activity", mt(7)["stale_wake"]["for"] == now0 - 70 * MIN and mt(7)["stale_wake"]["at"] == now0, mt(7)["stale_wake"])
check("7 ...and the same spell wakes once", tick(now0 + 10 * MIN) == [] and len(sent) == 1, sent)

# ================================================================ 8. one mover, two items; a front agent
wipe(); put(7, act=70, what="line seven"); put(9, act=80, what="line nine")
got = tick(); told = to("builder-a")
check("8 both items woken, one message for the mover", got == ["g7", "g9"] and len(told) == 1 and "line seven" in told[0][2] and "line nine" in told[0][2], (got, sent))
import stackshot.audit.audit_run as _arun
wipe(); put(7, mover="home-main", act=120)
check("8 a front agent's item is not woken", tick(env=_arun.Env(front=lambda who, project: who == "home-main")) == [] and sent == [], sent)
wipe(); put(7, act=120, la=False)
check("8 an item with no activity record is not woken (nothing is made up)", tick() == [] and sent == [], sent)

# ================================================================ 9. two boards
texts = {}
for name in ("alpha", "beta"):
    _bn_old = _bn._own_name; _bn._own_name = lambda name=name: name
    try:
        wipe(); put(7, act=61)
        got = tick(); texts[name] = to("builder-a")[0][2] if to("builder-a") else ""
        check(f"9 board {name}: woken once", got == ["g7"] and len(sent) == 1, (got, sent))
    finally: _bn._own_name = _bn_old
check("9 the text is the same on both boards", texts.get("alpha", "x").replace("projects/alpha", "P").replace("alpha", "<b>") == texts.get("beta", "y").replace("projects/alpha", "P").replace("beta", "<b>") and bool(texts.get("alpha")), texts)

# ================================================================ 10. audit off; the tick runs it
wipe(); put(7, act=61)
_cfg.CFG["audit"]["enabled"] = False
try: r = audit_ticks_svc._silence_tick()
finally: _cfg.CFG["audit"]["enabled"] = True
check("10 an audit that is off does nothing", r is None and sent == [] and "stale_wake" not in mt(7) and history(7) == [], (r, sent))
with _Err() as e10:
    try: audit_ticks_svc._silence_tick()
    except Exception as ex: print(ex)
check("10 the ten-minute tick wakes the mover", any(x[1] == U["builder-a"] and "nothing visible has happened" in x[2] for x in sent) and "stale_wake" in mt(7), (sent, e10.text[-400:]))

# ================================================================ 11. an offline mover
handoff_svc.handoff_status = lambda who, idx=None: ("", 0)
wipe(); put(7, act=61, what="waiting for its turn")
check("11 an offline mover: the wake is recorded and the History line says so", tick() == ["g7"] and "stale_wake" in mt(7) and any(h.startswith("woke builder-a at ") for h in history(7)), (sent, history(7)))

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
