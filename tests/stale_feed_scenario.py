"""Scenario test for the one notice a quiet agent-state push sends (service/audit_ticks.py `_stale_feed_tick`, audit/agent_state.py `feed_why` and `feed_fault`) and for the hourly audit holding back its per-item
faults while the push is quiet (`_hourly_tick`: a line whose reader reason is a feed fault is no `unread` entry and no row for `_unread_alarm` or `_unread_mover_tell`). Fixture items in a temporary store, an
injected clock, snapshot and sender; no network, no message really sent.

  1  `feed_why` is "" for a fresh snapshot and the one reason `state_of` gives every agent otherwise (absent, torn, no time, over 15 minutes, dated ahead); `feed_fault` is true for exactly those four, not for a per-agent reason
  2  a stale snapshot with six due items on two projects and three movers: ONE message to the builder of the configured project, none from the lead's alarm or the mover's tell (two passes, so "twice in a row" would have fired)
  3  a second tick in the same outage sends nothing more; a fresh snapshot removes the marker, and the next outage tells again
  4  a delivery that fails (a refusal or a raise) leaves no marker and is tried again at the next tick
  5  a missing snapshot is one notice that says none could be read; no builder found is a stderr line and no marker; a read-only copy sends nothing; the tick runs it first
  6  a per-agent reason (the agent is not in a FRESH snapshot) still alarms the lead and tells the mover, as before
  7  after an outage the first per-agent unread line is run 1, not a continuation of the lines written during the outage

    tests/run-suite stale_feed       -> exit 0 / 1"""
import io, json, os, re, sys, pathlib, time, logging
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="stalefeed-"); T = pathlib.Path(tmp)
toml = _instance.apply(pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8"))
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/no-such-root", "{tmp}/transcripts"]', toml); assert n == 1   # never the host's transcripts
toml = _instance.set_person(toml)
toml, n = re.subn(r"(?m)^require_marks = true", "require_marks = false", toml); assert n == 1
toml, n = re.subn(r'(?m)^(\[audit\][^\n]*\n)enabled = false', r'\g<1>enabled = true', toml); assert n == 1
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
(T / "home/.claude/sessions").mkdir(parents=True)                                              # an isolated HOME: never the host's pane registry
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", HOME=str(T / "home"), STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state", "brain/projects", "transcripts/-home-x", "cli"): (T / d).mkdir(parents=True)
NAMES = ("home-front", "team-back", "home-peer", "home-peer2", "home-stew")
U = {n: f"00000000-0000-4000-8000-0000000000{i:02d}" for i, n in enumerate(NAMES, 1)}
now0 = float(int(time.time()))
# Not near a local midnight: a row's words carry a date once its time is on another day than the clock it is read at, and check 16 reads an event 80 minutes before
# `now0` (and the row 2 minutes after it). The distance is 100 minutes either side and a hit moves the clock back four hours, which lands 140 to 240 minutes before a
# midnight (a smaller step, or a distance of 4000 seconds, left a clock at 01:07 local with that event on the day before).
if min((now0 + 4 * 3600) % 86400, 86400 - (now0 + 4 * 3600) % 86400) < 6000: now0 -= 4 * 3600
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0", "online": {"ok": True, "since": "2026-01-01T00:00:00Z"}}))
(T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a"} for n, u in U.items()}))
ALPHA = {"home-front": "the front", "team-back": "builds, merges and releases the code"}
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "x", "name": "x", "org": "home", "tags": [], "type": "project", "session": "home-stew", "status": "active", "board": [], "board_open": 0,
                                                                                  "agents": ALPHA, "back_agents": {"team-back": ALPHA["team-back"]}}}}))
(T / "brain/projects/alpha.md").write_text("---\ntitle: alpha\ndisplay-name: home-stew\nagents:\n  home-front: the front\n  background:\n    team-back: builds, merges and releases the code\n---\n\n# alpha\n\n## Current state\n\nx\n\n<!-- timeline -->\n\n## Timeline\n", encoding="utf-8")
(T / "store/next-id").write_text("1"); (T / "store/anchors.json").write_text("{}")
DESC = "- A thing\n- It lives here\n- Done when done"
MIN = 60.0; H = 3600.0
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:400]}" if got is not None else ""))
sys.path.insert(0, STACK); sys.path.insert(0, os.path.join(STACK, "tools")); logging.disable(logging.INFO)
from stackshot.service import gates
from stackshot.core import members as _members
from stackshot.web import server, wiring
from stackshot.service import answer as answer_svc
from stackshot.service import event_activity as event_activity_svc
from stackshot.service import audit_ticks as audit_ticks_svc
from stackshot.service import wait_fixes as _wait_fixes_svc
from stackshot.web.tools import notes as _notes_tool
from stackshot.web.tools import get as _get_tool
from stackshot.service import client_reads as client_reads_svc, recycle as recycle_svc, merge_progress as mprog_svc
from stackshot.service import asks as asks_svc, wait_gates as wait_gates_svc, answer_handover as handover_svc
from stackshot.service import messaging as _messaging
from stackshot.fleet import sessions_registry as SR24
from stackshot.service import writes as WR24
from stackshot.core import readonly as _ro
from stackshot.service import store as _service_store
from stackshot.core import instance as _core_instance
from stackshot.core import config as _cfg
from stackshot.model import model as _model
from stackshot.web import publish as _web_publish
from stackshot.web import page_debts as _web_page_debts
from stackshot.service import migrations as migsvc
from stackshot.service import stamp as stamp_svc
from stackshot.service import retire_passes as retire_svc
from stackshot.service import github_events as ghev_svc
from stackshot.service import page_debt as pdebt_svc
from stackshot.service import fleet_events as fleetev
from stackshot.service import handoff as handoff_svc
from stackshot.service import handoff_cold as hcold_svc
from stackshot.service import checks as checks_svc, proofs as proofs_svc, released as released_svc
from stackshot.service import pane_recovery as _pane_recovery
from stackshot.service import mover_steps as _mover_steps
from stackshot.service import owner_words as _owner_words
from stackshot.service import ladder as ladder_svc, stall as stall_svc, stall_tick as stalltick_svc
from stackshot.web.tools import sessions as _wt_sessions
from stackshot.web.tools import anchors as _wt_anchors
from stackshot.web.tools import route as _wt_route
from stackshot.service import telling
from stackshot.audit import hourly as HR, silence as SL
from stackshot.waits import stall as ST, handoff as HO
from stackshot.audit import hourly_log as HL
from stackshot.model import last_activity as LA, activity as ACT
_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
_web_page_debts._owing_note = lambda debtor: ""
telling.PUSH = [sys.executable, "-c", "pass"]
class _Clock:
    """The server's `time` module for the saves below: the pass is given its `now`, and the saves stamp from the server's own clock."""
    t = None
    def __getattr__(self, n): return getattr(time, n)
    def time(self): return time.time() if self.t is None else self.t
CLK = _Clock(); wiring.time = answer_svc.time = event_activity_svc.time = client_reads_svc.time = recycle_svc.time = mprog_svc.time = _wait_fixes_svc.time = _notes_tool.time = _get_tool.time = fleetev.time = migsvc.time = stamp_svc.time = retire_svc.time = ghev_svc.time = pdebt_svc.time = handoff_svc.time = hcold_svc.time = checks_svc.time = proofs_svc.time = released_svc.time = asks_svc.time = audit_ticks_svc.time = wait_gates_svc.time = handover_svc.time = _pane_recovery.time = _mover_steps.time = _owner_words.time = stall_svc.time = stalltick_svc.time = CLK
_cfg.CFG["audit"]["pattern_review"] = "off"
_cfg.CFG["audit"]["mode"] = "script"
sent = []                                                          # every message the server was asked to send: none is expected from this pass
_messaging._message = lambda to, text, sender, auth="", origin="", fyi=False: (sent.append((to, text)), "delivered to " + to)[1]
telling.tell_woken = lambda *a, **k: sent.append(("tell_woken", a))
fleetev.inbox_flag_send = lambda *a, **k: sent.append(("flag", a))
panes = {}                                                         # mover -> the pane's status as the hourly line reads it ("busy" for a pane in a turn); "boom" = unreadable
def fake_status(who, idx=None):
    st = panes.get(who, "")
    if st == "boom": raise OSError("registry unreadable")
    return (st, now0 - 3600) if st else ("", 0.0)
handoff_svc.handoff_status = fake_status
def fake_pane(who):
    """The pane read the hourly line is given by `tick`: what the agent-state snapshot would say (busy | idle | shell, "" unknown); this suite gives the pane and the subagents itself, tests/agent_state_scenario.py reads the snapshot."""
    st = panes.get(who, "")
    if st == "boom": raise OSError("agent state unreadable")
    return st
REAL_SR_INDEX, REAL_SR_LABEL = SR24._sessions_index, SR24._session_label      # the registry's own reader and the label that reads it inside the module: the index this suite replaces below is the one the server's callers read, and the label keeps the real one
def label_on_real_index(name):
    cur = SR24._sessions_index; SR24._sessions_index = REAL_SR_INDEX
    try: return REAL_SR_LABEL(name)
    finally: SR24._sessions_index = cur
SR24._session_label = label_on_real_index
SR24._sessions_index =fleetev._sessions_index = pdebt_svc._sessions_index = _wt_sessions._sessions_index = handoff_svc._sessions_index = hcold_svc._sessions_index = proofs_svc._sessions_index = stalltick_svc._sessions_index = ladder_svc._sessions_index = lambda: {}

def put(i, mover="home-peer", status="open", act=90, **meta):
    """An open doing item on `mover`; its last real activity was `act` minutes before now0 (a bare confirm and the server's saves are recent)."""
    base = {"owner": U["home-front"], "project": "projects/alpha", "next": f"{mover}: do the thing", "state": "doing", "needs": [mover], "mover": mover}
    base.update(meta)
    at = now0 - act * MIN
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item {i}", "description": DESC, "status": status, "updated": now0 - 2 * MIN, "state_updated": at, "confirmed": now0 - 2 * MIN,
                                                       "activity": at, "written_at": at, "written_by": mover, "metadata": base}))
def rd(i): return json.loads((T / f"store/a/{i}.json").read_text())
def mt(i): return rd(i)["metadata"]
def lines(i): return HL.log_of(mt(i))
SUBS = {}; ANCH = {}                                                  # mover -> its running subagents ([{"text": description and brief}]); item id -> the pull requests anchored to it
def BID(n): return "board" + "#" + str(n)                              # an item id as a brief names it, built from pieces
def run_on(mover, *words): SUBS.setdefault(mover, []).append({"id": f"s{len(SUBS.get(mover, []))}", "text": "\n".join(words), "at": now0 - 60})
def tick(at=None, **kw):
    """One pass of the hourly line at `at` (default now0), the server's clock set to it → the ids written. The mover's running subagents and the anchored pull requests are the dicts above."""
    at = now0 if at is None else at
    CLK.t = at
    kw.setdefault("subagents", lambda who: SUBS.get(who, [])); kw.setdefault("anchored", ANCH); kw.setdefault("pane", fake_pane)
    try: return audit_ticks_svc._hourly_tick(now=at, **kw)
    finally: CLK.t = None
def on(): _cfg.CFG["audit"]["hourly_line"] = True
def off(): _cfg.CFG["audit"]["hourly_line"] = False
def hm(at): return time.strftime("%H:%M", time.gmtime(at + 4 * 3600))      # the instance zone is Asia/Dubai, UTC+4
def clean_pane(): panes.clear(); SUBS.clear(); ANCH.clear()
class _Err:
    def __enter__(self): self.old, self.buf = sys.stderr, io.StringIO(); sys.stderr = self.buf; return self
    def __exit__(self, *a): sys.stderr = self.old
    @property
    def text(self): return self.buf.getvalue()


# ---------------------------------------------------------------- the fixture of this suite
from stackshot.audit import agent_state as AS
from stackshot.service import agents as _agents
STATE = T / "state"; MARKER = STATE / "agent-state-stale.json"
PROJECT = "projects/box-a"                                         # what [audit] stale_feed_project names in this suite
BUILDER = "builder-x"
asked = []                                                         # the project every `_builder_for` was asked about
builder_now = [BUILDER]
def fake_builder(project): asked.append(project); return builder_now[0]
_agents._builder_for = fake_builder
msgs = []                                                          # what the default sender (the filing deliver) gave the message route: (to, text, fyi)
_messaging._message = lambda to, text, sender, auth="", origin="", fyi=False: (msgs.append((to, text, fyi)), "delivered to " + to)[1]
SNAP = [None]                                                      # what the audit's reader returns as the stored snapshot
AS.snapshot = lambda: SNAP[0]
def ag(): return {"state": "idle", "since": now0 - 3600, "why": "", "pane": "idle", "read": True}
def snap_of(written, agents=None): return {"schema": 1, "written": written, "agents": {"somebody-else": ag()} if agents is None else agents}
got = []; mode = ["ok"]                                            # every notice the sender was given; "ok" delivers, "refuse" answers (False, ..), "raise" raises
def send(to, text):
    if mode[0] == "raise": raise RuntimeError("the sender broke")
    if mode[0] == "refuse": return False, "refused"
    got.append((to, text)); return True, "delivered"
MOVERS = ("home-peer", "home-peer", "home-peer", "home-peer2", "home-peer2", "team-back")
def put_n(n_items):
    """Up to six items on three movers (three, two and one) and two projects (the first three on projects/alpha, the rest on projects/beta), each idle for 90 minutes, so each is owed a line."""
    for i in range(1, n_items + 1): put(i, mover=MOVERS[i - 1], act=90, project="projects/alpha" if i <= 3 else "projects/beta")
def clear_items():
    for p_ in (T / "store/a").glob("*.json"): p_.unlink()
def htick(at):
    """The real hourly pass at `at`: no pane and no subagents given, so it reads the snapshot the way the server does."""
    CLK.t = at
    try:
        with _Err(): return audit_ticks_svc._hourly_tick(now=at, anchored={})
    finally: CLK.t = None
def alarms(): return [x for x in sent if x[0] == "tell_woken" and "Idle over an hour" not in x[1][2]]
def mover_tells(): return [x for x in sent if x[0] == "tell_woken" and "Idle over an hour" in x[1][2]]
def feed(at, snap, **kw):
    kw.setdefault("send", send)
    with _Err() as e: out = audit_ticks_svc._stale_feed_tick(now=at, snap=snap, **kw)
    feed.err = e.text; return out
def reset():
    _cfg.CFG["audit"]["stale_feed_project"] = PROJECT; clear_items(); sent.clear(); got.clear(); asked.clear(); msgs.clear(); mode[0] = "ok"; builder_now[0] = BUILDER; SNAP[0] = None; MARKER.unlink(missing_ok=True)

# ================================================================ 1. the reasons of the feed, in one place
FRESH = snap_of(now0 - 60)
cases = {"absent": None, "torn": {"agents": "x"}, "no agents": {"written": now0}, "no time": {"agents": {}}, "huge": {"written": 1e30, "agents": {}},
         "old": snap_of(now0 - 40 * MIN), "just over 15": snap_of(now0 - 15 * MIN - 5), "ahead": snap_of(now0 + 3600)}
check("1 a fresh snapshot (one minute old) has no feed reason, and neither has one 3 minutes ahead (a skew of clocks)", AS.feed_why(now0, FRESH) == "" and AS.feed_why(now0, snap_of(now0 + 3 * MIN)) == "", (AS.feed_why(now0, FRESH),))
check("1 every feed case has a reason, `feed_fault` knows it, and it is the very `why` `state_of` gives an agent", all(AS.feed_why(now0, s) and AS.feed_fault(AS.feed_why(now0, s)) and AS.state_of("somebody-else", now0, s).why == AS.feed_why(now0, s) for s in cases.values()), {k: AS.feed_why(now0, s) for k, s in cases.items()})
check("1 the reasons read as before (none sent, no time, N minutes old (over 15), dated ahead)",
      AS.feed_why(now0, None) == "the fleet's session manager has sent no agent state the server can read" and AS.feed_why(now0, cases["no time"]) == "the agent-state snapshot has no time"
      and AS.feed_why(now0, cases["old"]) == "the agent-state snapshot is 40 minutes old (over 15)" and AS.feed_why(now0, cases["ahead"]) == "the agent-state snapshot is dated ahead of the clock")
per_agent = ["the agent is not in the agent-state snapshot", "the agent's state was not read: x", "the agent's state is unknown", "the agent's entry holds a since that is no time", "", "boom", "the mover's subagents could not be read"]
check("1 a per-agent reason is no feed fault", not any(AS.feed_fault(w) for w in per_agent), [w for w in per_agent if AS.feed_fault(w)])
check("1 an agent absent from a fresh snapshot has a per-agent reason", AS.feed_why(now0, FRESH) == "" and not AS.feed_fault(AS.state_of("home-peer", now0, FRESH).why) and AS.state_of("home-peer", now0, FRESH).why == "the agent is not in the agent-state snapshot")

# ================================================================ 2. a quiet push with six due items: one notice, no alarm and no tell
reset(); put_n(6)
stale = snap_of(now0 - 40 * MIN); SNAP[0] = stale
w1 = htick(now0); w2 = htick(now0 + 50 * MIN)
check("2 the hourly pass still writes its unknown line for each of the six items, twice (kind audit_unknown, nothing verified)", len(w1) == 6 and len(w2) == 6 and all(len(lines(i)) == 2 and all(l["kind"] == "audit_unknown" and "nothing verified" in l["text"] for l in lines(i)) for i in range(1, 7)), (w1, w2, lines(1)))
check("2 …and none carries `unread`, so a run of two never forms", all("unread" not in l for i in range(1, 7) for l in lines(i)) and all(HR.unread_run(mt(i), now0 + 50 * MIN) == (0, False) for i in range(1, 7)), lines(1))
check("2 …the lead's alarm and the mover's tell send nothing at either pass (six items, two projects, three movers)", sent == [], sent)
out = feed(now0 + 50 * MIN, stale)
check("2 the tick sends ONE message, to the builder of the configured project (asked for the key's value)", len(got) == 1 and got[0][0] == BUILDER and asked == [PROJECT] and out and out["delivered"] is True, (got, asked, out))
txt = got[0][1] if got else ""
check("2 …it says in plain words that the push has been quiet, how long (90 minutes by the snapshot's own time), what is held back and where to look", "gone quiet" in txt and "90 minutes" in txt and "held back" in txt and "could not be read" in txt and "docs/agents-box.md" in txt, txt)
check("2 …the marker records the outage (since, told, why, to), written after the delivery", MARKER.exists() and json.loads(MARKER.read_text()).get("to") == BUILDER and json.loads(MARKER.read_text()).get("since") == now0 + 50 * MIN and "90 minutes old" in json.loads(MARKER.read_text()).get("why", "x"), MARKER.read_text() if MARKER.exists() else None)
MARKER.unlink(); msgs.clear()
feed(now0, stale, send=None)
check("2 the tick's own sender is the filing deliver: one message to the builder that asks the engineer to check the push (not an fyi)", len(msgs) == 1 and msgs[0][0] == BUILDER and msgs[0][2] is False and "Please check" in msgs[0][1] and MARKER.exists(), msgs)

# ================================================================ 3. the same outage tells once; the end of it clears the marker
r2 = feed(now0 + 60 * MIN, stale); r3 = feed(now0 + 70 * MIN, snap_of(now0 - 55 * MIN))
check("3 a second and a third tick in the same outage (the snapshot older still) send nothing more", len(got) == 1 and r2 is None and r3 is None, got)
back = feed(now0 + 80 * MIN, snap_of(now0 + 79 * MIN))
check("3 a fresh snapshot removes the marker and sends nothing", back is None and not MARKER.exists() and len(got) == 1, (back, MARKER.exists(), got))
check("3 …a fresh snapshot with no marker is a plain no-op", feed(now0 + 90 * MIN, snap_of(now0 + 89 * MIN)) is None and len(got) == 1)
feed(now0 + 140 * MIN, snap_of(now0 + 100 * MIN))
check("3 a NEW outage tells again: two messages in all, the marker back", len(got) == 2 and got[1][0] == BUILDER and "40 minutes" in got[1][1] and MARKER.exists(), got)
MARKER.write_text("{torn")
check("3 a marker that does not read (torn) reads as none: the next quiet tick tells again and writes it whole", feed(now0 + 150 * MIN, snap_of(now0 + 100 * MIN)) is not None and len(got) == 3 and json.loads(MARKER.read_text())["to"] == BUILDER)

# ================================================================ 4. a delivery that failed is tried again
reset(); mode[0] = "refuse"
o1 = feed(now0, stale)
check("4 a refused delivery writes no marker and says it will try again", not MARKER.exists() and got == [] and o1 and o1["delivered"] is False and "tries again" in feed.err, (o1, feed.err))
mode[0] = "raise"
o2 = feed(now0 + 10 * MIN, snap_of(now0 - 50 * MIN))
check("4 a sender that raises is the same: no marker, nothing raised into the tick", not MARKER.exists() and got == [] and o2 and o2["delivered"] is False, (o2, feed.err))
mode[0] = "ok"
o3 = feed(now0 + 20 * MIN, snap_of(now0 - 60 * MIN))
check("4 the next tick delivers, once, and then writes the marker", len(got) == 1 and MARKER.exists() and o3["delivered"] is True and "80 minutes" in got[0][1], (got, o3))
check("4 …and the one after it sends nothing", feed(now0 + 30 * MIN, snap_of(now0 - 70 * MIN)) is None and len(got) == 1)
MARKER.unlink()
check("4 a sender that answers a bare True counts as delivered", feed(now0, stale, send=lambda to, text: True)["delivered"] is True and MARKER.exists())

# ================================================================ 5. a missing snapshot; no builder; a read-only copy; the tick
reset()
feed(now0, None)
check("5 a missing snapshot is one notice that says none could be read", len(got) == 1 and "No snapshot could be read" in got[0][1] and "gone quiet" in got[0][1] and MARKER.exists(), got)
check("5 …and the next tick, still with none, sends nothing", feed(now0 + 10 * MIN, None) is None and len(got) == 1)
reset(); builder_now[0] = ""
o = feed(now0, None)
check("5 no builder found: a stderr line, no message, no marker, and the next tick looks again", o is None and got == [] and not MARKER.exists() and "no builder is found" in feed.err, (o, feed.err))
builder_now[0] = BUILDER; feed(now0 + 10 * MIN, None)
check("5 …a builder found by then is told", len(got) == 1 and MARKER.exists())
reset(); _cfg.CFG["audit"]["stale_feed_project"] = ""
o = feed(now0, None)
check("5 [audit] stale_feed_project unset: no builder asked, no message, no marker, only a stderr line that says why", o is None and got == [] and msgs == [] and asked == [] and not MARKER.exists() and "stale_feed_project" in feed.err and "quiet" in feed.err, (o, asked, feed.err))
o = feed(now0 + 10 * MIN, None)
check("5 …the same on the next tick (nothing is marked, so setting the key later tells)", o is None and got == [] and not MARKER.exists())
_cfg.CFG["audit"]["stale_feed_project"] = PROJECT; feed(now0 + 20 * MIN, None)
check("5 …and with the key set the outage is told", len(got) == 1 and asked == [PROJECT] and MARKER.exists(), (got, asked))
reset(); real_ro = _ro.is_read_only; _ro.is_read_only = lambda: True
try: o = feed(now0, None)
finally: _ro.is_read_only = real_ro
check("5 a read-only copy sends nothing and writes nothing", o is None and got == [] and not MARKER.exists() and asked == [])
reset()
def boom_snapshot(): raise OSError("disk gone")
AS.snapshot = boom_snapshot
try:
    with _Err() as e: o = audit_ticks_svc._stale_feed_tick(now=now0, send=send)
finally: AS.snapshot = lambda: SNAP[0]
check("5 a read that raises never raises into the tick", o is None and got == [] and "not run" in e.text, e.text)
order = []
real = {n: getattr(audit_ticks_svc, n) for n in ("_stale_feed_tick", "_hourly_tick", "_hand_idle_tick", "_mover_tell_tick", "_front_handon_tick", "_front_pickup_tick", "_busy_tell_tick", "_anchor_daily_tick", "_twin_daily_tick")}
for n in real: setattr(audit_ticks_svc, n, (lambda n: lambda *a, **k: order.append(n))(n))
try: audit_ticks_svc._silence_tick()
finally:
    for n, f in real.items(): setattr(audit_ticks_svc, n, f)
check("5 the audit tick runs the stale-feed notice first, before the hourly line", order[:2] == ["_stale_feed_tick", "_hourly_tick"] and len(order) == 9, order)
def bad_feed(*a, **k): raise RuntimeError("x")
for n in real: setattr(audit_ticks_svc, n, (lambda n: lambda *a, **k: order.append(n))(n))
order.clear(); audit_ticks_svc._stale_feed_tick = bad_feed
try:
    with _Err(): audit_ticks_svc._silence_tick()
finally:
    for n, f in real.items(): setattr(audit_ticks_svc, n, f)
check("5 a stale-feed notice that raises stops no other pass", order[0] == "_hourly_tick" and len(order) == 8, order)

# ================================================================ 6. a per-agent reason still alarms exactly as before
reset(); put_n(6)
def fresh_other(at): return snap_of(at - 60)                      # a fresh snapshot that names somebody else: every mover is "not in the agent-state snapshot"
SNAP[0] = fresh_other(now0); htick(now0)
check("6 a fresh snapshot that does not name the movers: the unknown lines carry `unread` with the per-agent reason", all(lines(i)[0].get("unread") is True and lines(i)[0]["kind"] == "audit_unknown" for i in range(1, 7)), lines(1))
a1 = alarms()
check("6 …most of one mover's items are unread: the lead is told (the alarm as it was), and the three movers are told they are idle over an hour", len(a1) >= 1 and "Audit fault" in a1[0][1][2] and len(mover_tells()) == 3, (len(a1), len(mover_tells())))
check("6 …and the stale-feed notice has nothing to say about it", feed(now0, fresh_other(now0)) is None and got == [] and not MARKER.exists())
sent.clear(); SNAP[0] = fresh_other(now0 + 50 * MIN); htick(now0 + 50 * MIN)
check("6 the next pass with the same reason makes a run of two, and a mover told for the run is not told again", all(HR.unread_run(mt(i), now0 + 50 * MIN)[0] == 2 for i in range(1, 7)) and mover_tells() == [], [HR.unread_run(mt(i), now0 + 50 * MIN) for i in (1, 2)])

# ================================================================ 7. after an outage the first per-agent unread line is run 1
reset(); put_n(2)
for k in (0, 1):                                                   # two lines written during the outage: a stale snapshot
    SNAP[0] = snap_of(now0 + k * 50 * MIN - 40 * MIN); htick(now0 + k * 50 * MIN)
check("7 two feed-fault lines are written, none a fault", all(len(lines(i)) == 2 and all("unread" not in l for l in lines(i)) for i in (1, 2)) and sent == [], (lines(1), sent))
at = now0 + 100 * MIN; SNAP[0] = fresh_other(at); htick(at)
check("7 the first per-agent unread line after the outage is run 1, not 3: no alarm yet", all(HR.unread_run(mt(i), at)[0] == 1 for i in (1, 2)) and alarms() == [], ([HR.unread_run(mt(i), at) for i in (1, 2)], alarms()))
at = now0 + 150 * MIN; SNAP[0] = fresh_other(at); htick(at)
check("7 the second one is run 2 and now tells the lead, once", all(HR.unread_run(mt(i), at)[0] == 2 for i in (1, 2)) and len(alarms()) == 1, ([HR.unread_run(mt(i), at) for i in (1, 2)], alarms()))
reset()
check("7 no stray temp file is left in the state folder", not any(p.name.endswith(".tmp") for p in STATE.iterdir()), sorted(p.name for p in STATE.iterdir()))

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
