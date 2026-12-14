"""Scenario test for the hourly audit line (audit/hourly.py, service/audit_ticks._hourly_tick, called from the ten-minute audit tick, `[audit] hourly_line`, on by default): an item on an agent with no activity for 45 minutes gets ONE
History line saying what the audit verified, or that it is idle. Fixture items in a temporary store, a fake clock (the pass is given its `now`), the agent state (what the audit reads of a pane and its subagents) replaced by a dict, no live store, no
network, no model call, no message sent.

  1  due and verified: the mover's pane is busy, a subagent runs (a status line in progress, the mover's own), a tied pull request had a CI result in the last hour (metadata.last_activity), or several of
     them: `Audit hh:mm: verified …` in the instance's zone; the entry of the item's own log, metadata.hourly_audit.log (not the stall ladder's metadata.stall.log), has kind `audit`; a line that rests on a busy pane or a subagent alone says `live state only`; a line that verified something is stamped as the item's last-activity record (section 16), one that verified nothing or rests on a recorded event alone is not; the activity clock, `updated` and the
     writer are as they were; an idle, shell or unreadable pane, another agent's status line, a done or old one, and a pull request event older than an hour verify nothing
  2  due and nothing verified: `Audit hh:mm: idle, nothing verified`, kind `audit_idle`, `hourly.idle_marked`; the last-activity record is untouched
  3  not due: under 45 minutes of silence (a confirm just now moves nothing), a recent write, an item that just left a hold; the quiet-time clock (`silence.clock`) decides
  4  twice in 45 minutes: a second pass writes nothing, the next line comes 45 minutes after the first, and a mover's write in between starts the 45 minutes again
  5  not on an agent: a hold (dated wake or none), a parked item, a stored wait, an item behind an open one, the owner's item, a closed item, an untaken hand-off to a back agent are skipped; one to a front
     agent is written
  6  the switch: absent or a TOML true writes the line (on by default); false, the string "true" and 1 write nothing; the example config documents it as true; read-only copies write nothing
  7  a front agent's item gets its line like any other and nothing is sent to anyone (no message, no ladder entry)
  8  the tick: `_silence_tick` (the audit tick) runs it (with the audit on in script mode) and stands still when the audit is off or in agent mode; an item read again under the lock that is no longer due is left alone; one that cannot
     be saved stops no other
  9  the pure parts: the line's words, `last_line`, the log's cap, a malformed item, a log entry dated far ahead, an item with no timestamp, each tied-pull-request kind, `new_entries`
  10 the cap on lines: one every 50 minutes on the ten-minute grid for the first 24 hours of silence (27), then one every 6 hours (51 in a week, the clock stepped), a clock that goes backwards delays the next line without a second write
  11 the lines are kept out of the stall ladder's log: its entries are untouched and not crowded out, `get` prints the newest as `audit:` and never as `stall:`, both History renderers show the line
  12 a last-activity record dated ahead of the clock is no event
  13 the audit tick stands still as a whole while the audit is off
  14 tick jitter: on a ten-minute grid with 0 to 8 seconds of jitter the lines come every 50 minutes in the first day and every 6 hours after
  15 a torn entry in the log never raises
  16 a verified line is the item's last activity: the row reads its time and words, an idle line leaves the record alone, an older line never replaces a newer real event, the backfill does not undo it
  18 the row never reads "idle over 1 h" between two lines (read through act_parts and band at the worst landing time); the record never goes backwards (a stepped-back clock, a record dated ahead)
  17 the tie to the ITEM: what each unreadable thing reads as (unknown), the pure tie
  19 a running subagent tied to no item leaves the mover's items unknown, not idle (and not handed on); a front agent's busy pane still verifies
  21 an empty or partial fleet index lists the machines it cannot read; the lookups by a session id beside the lookups by name
  22 a role map that cannot be read reads the mover as front (never as a builder) for the hourly line
  23 a pull request number written alone is the item's own repository's: two items anchored to the same number in two repositories are told apart by the URL or `owner/repo#n`
  24 a mover's own status write with new text is the item's hourly update (kind `update`, the text its words, the row reads it), as the audit's line is: the same text again, a write by anyone but the mover and a cleared status
     are not; the audit's own line still stamps beside it and the newer of the two is the record
  26 the first line is owed after 45 minutes without activity (`hourly.EVERY`, the same as `FAST_GAP`), so it lands inside the hour: none at 44 minutes, one at 46, the cadence after it and the slow stretch unchanged, the constants pinned by value, the idle hand-over still waits a full hour, a tied pull request's event still verifies within the hour
  27 an idle line says why nothing was verified in one short clause after the unchanged words `idle, nothing verified`: a busy pane that proves nothing of this item (the mover's other items on agents), a pane that is idle, turn over with a background shell running, asleep or not given,
     a subagent tied to other items or none running, no recorded event in the hour; the clause is capped, stored whole, and every reader (kind, `idle_marked`, the idle hand-over, `get`, the History) is unchanged
  20 the tie by description first, a read error kept for the pass, a front test that raises

  Where the state comes from (the snapshot the fleet's session manager pushes, its staleness, the unknown cases, no ssh and no transcript read) is tests/agent_state_scenario.py.

    tests/run-suite audit_hourly       -> exit 0 / 1"""
import io, json, os, re, sys, pathlib, time, logging
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="hourly-"); T = pathlib.Path(tmp)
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
def pr_event(i, kind, what, ago_min): mt_ = rd(i); mt_["metadata"]["last_activity"] = {"at": now0 - ago_min * MIN, "kind": kind, "what": what}; (T / f"store/a/{i}.json").write_text(json.dumps(mt_))
def then_update(i, kind, n, ago_min, update_ago):
    """A pull request event stamped on the item the way the event pass does, then the mover's own later update, which takes the last-activity record over."""
    it = rd(i); LA.apply(it, [LA.pr_candidate(kind, n, now0 - ago_min * MIN, now0)], now0); LA.apply(it, [LA.update_signal("", "wired the thing", now0 - update_ago * MIN)], now0); (T / f"store/a/{i}.json").write_text(json.dumps(it))
def work(state, ago_min, agent="home-peer"): return [{"id": "build-it", "text": "build it", "agent": agent, "state": state, "ts": now0 - ago_min * MIN}]

# ================================================================ 6a. the switch is on by default
put(1, act=90); panes["home-peer"] = "busy"
check("6 the example config documents `hourly_line = true` in [audit]", re.search(r"(?m)^hourly_line = true\b", pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8")) is not None)
check("6 …and the config as loaded (from that example) has it on", HR.enabled() is True)
_cfg.CFG["audit"].pop("hourly_line", None)
check("6 …and with the key absent the code's default is on: a pass writes the line", HR.enabled() is True and tick() == ["a1"] and len(lines(1)) == 1, lines(1))
for p_ in (T / "store/a").glob("*.json"): p_.unlink()
put(1, act=90)
for label, val in (("false", False), ("the string true", "true"), ("1", 1), ("yes", "yes")):
    _cfg.CFG["audit"]["hourly_line"] = val
    check(f"6 {label} leaves it off (only a TOML true leaves it on)", HR.enabled() is False and tick() == [] and lines(1) == [])
on()
check("6 a TOML true switches it on", HR.enabled() is True)
ro = _ro.is_read_only
_ro.is_read_only = lambda: True
check("6 a read-only standby copy writes nothing", tick() == [] and lines(1) == [])
_ro.is_read_only = ro

# ================================================================ 1a. a push, a verdict or a merge in the hour counts though a later update holds the record
clean_pane(); on()
for i in (1, 2, 3, 4): put(i, act=90); panes["home-peer"] = "idle"
then_update(1, "commit", 5, 55, 50); then_update(2, "verdict", 6, 55, 50); then_update(3, "merged", 7, 55, 50); then_update(4, "verdict", 8, 61, 50)
tick()
for i, words in ((1, "commit on PR 5"), (2, "verdict on PR 6"), (3, "PR 7 merged")):
    check(f"1a {words}, 55 minutes ago and under a later update: verified, never idle", [(x["text"], x["kind"]) for x in lines(i)] == [(f"Audit {hm(now0)}: verified {words}", "audit")]
          and mt(i)["last_activity"]["kind"] == "update" and not HR.idle_marked(mt(i), now0), (lines(i), mt(i).get("last_activity")))
check("1a …one older than an hour verifies nothing", [x["kind"] for x in lines(4)] == ["audit_idle"], lines(4))

# ================================================================ 1b. a FAIL verdict is an event but verifies nothing: its own idle line, and the item stays open to a hand-off
from stackshot.audit import hand_idle as HI1b
def stamp1b(i, *evs):
    it = rd(i)
    for kind, n, ago in evs: LA.apply(it, [LA.pr_candidate(kind, n, now0 - ago * MIN, now0)], now0)
    LA.apply(it, [LA.update_signal("", "wired the thing", now0 - 50 * MIN)], now0); (T / f"store/a/{i}.json").write_text(json.dumps(it))
clean_pane(); on()
for i in range(5, 10): put(i, act=90); panes["home-peer"] = "idle"
stamp1b(5, ("verdict", 6, 55)); stamp1b(6, ("verdict_fail", 6, 55)); stamp1b(7, ("verdict_fail", 6, 55), ("commit", 6, 40)); stamp1b(8, ("commit", 6, 56), ("verdict_fail", 6, 52)); stamp1b(9, ("verdict_fail", 6, 70))
tick()
check("1b a PASS verdict under a later update verifies; a FAIL verdict in the same place does not: idle, and the line names it",
      lines(5)[0]["kind"] == "audit" and lines(5)[0]["text"] == f"Audit {hm(now0)}: verified verdict on PR 6" and lines(6)[0]["kind"] == "audit_idle" and HR.idle_marked(mt(6))
      and lines(6)[0]["text"].startswith(f"Audit {hm(now0)}: idle, nothing verified (verdict FAIL on PR 6, not verified; ") and "verified verdict" not in lines(6)[0]["text"], (lines(5), lines(6)))
check("1b a FAIL followed by a newer push verifies that push", lines(7)[0]["text"] == f"Audit {hm(now0)}: verified commit on PR 6" and not HR.idle_marked(mt(7)), lines(7))
check("1b a push followed by a newer FAIL is idle (the newest event wins)", lines(8)[0]["kind"] == "audit_idle" and "verdict FAIL on PR 6" in lines(8)[0]["text"], lines(8))
check("1b a FAIL older than an hour is no news: the plain idle line", lines(9)[0]["kind"] == "audit_idle" and "FAIL" not in lines(9)[0]["text"], lines(9))
same1b = lambda a, b: str(a or "").casefold() == str(b or "").casefold()
fl = rd(6); LA.apply(fl, [LA.pr_candidate("verdict_fail", 6, now0 - 5 * MIN, now0)], now0); pl = rd(6); LA.apply(pl, [LA.pr_candidate("verdict", 6, now0 - 5 * MIN, now0)], now0)
check("1b the hand-off decision: a FAIL as the last activity is no started work (the item may be handed on), a PASS verdict is",
      HI1b.started_reason(fl, "home-peer", now0, same1b) == "" and HI1b.started_reason(pl, "home-peer", now0, same1b) == "a pull request event is its last activity", (fl["metadata"].get("last_activity"), pl["metadata"].get("last_activity")))
for p_ in (T / "store/a").glob("*.json"): p_.unlink()

# ================================================================ 1. due and verified
clean_pane(); put(1, mover="team-back", act=90); put(2, act=90); put(3, act=90); put(4, act=90); put(5, act=90); put(6, act=90, work=work("in progress", 30))
panes["home-peer"] = "busy"; panes["team-back"] = "busy"                                          # item 1 is team-back's only item (a busy pane); 4 and 6 are home-peer's; 2, 3 and 5 are home-peer2's (an idle pane)
put(2, mover="home-peer2", act=90); panes["home-peer2"] = "idle"
put(3, mover="home-peer2", act=90, work=work("in progress", 30, agent="home-peer2"))               # a status in progress on the mover's own step, which proves nothing; a subagent of the mover's whose brief names this item does
run_on("home-peer2", f"Build {BID(3)}: the thing")
put(4, act=90, last_activity={"at": now0 - 20 * MIN, "kind": "ci_result", "what": "CI failed on PR 5"})
put(5, mover="home-peer2", act=90, last_activity={"at": now0 - 20 * MIN, "kind": "review", "what": "review on PR 9"})
put(6, act=90, work=work("in progress", 30), last_activity={"at": now0 - 20 * MIN, "kind": "ci_result", "what": "CI passing again on PR 7"})
run_on("home-peer", f"Fix {BID(6)}")
before = {i: rd(i) for i in range(1, 7)}
with _Err() as err: got = tick()
check("1 a pass over the six writes a line on the items with something verified and the idle ones too: items 1 to 6 are all due", got == ["a1", "a2", "a3", "a4", "a5", "a6"], got)
L = {i: lines(i) for i in range(1, 7)}
check("1 a busy pane of a mover with no other item on an agent: `Audit hh:mm: verified the mover's pane is in a turn (live state only, …)`, the time in the instance's zone, kind audit", len(L[1]) == 1 and L[1][0]["text"] == f"Audit {hm(now0)}: verified the mover's pane is in a turn" + HR.LIVE_ONLY and "live state only, nothing recorded on the item" in L[1][0]["text"] and L[1][0]["kind"] == "audit" and L[1][0]["at"] == now0, L[1])
check("1 an idle pane verifies nothing: the line says idle", len(L[2]) == 1 and L[2][0]["text"].startswith(f"Audit {hm(now0)}: idle, nothing verified") and L[2][0]["kind"] == "audit_idle", L[2])
check("1 a running subagent of the mover's whose brief names this item is verified (the pane idle), a status line in progress is not read", len(L[3]) == 1 and L[3][0]["text"] == f"Audit {hm(now0)}: verified a subagent is running on it" + HR.LIVE_ONLY, L[3])
check("1 a CI result of a tied pull request in the last hour (metadata.last_activity) is verified, in the record's words, and a line that rests on a recorded event carries no live-state note (the mover's busy pane says nothing of this item: it has another)", L[4][0]["text"] == f"Audit {hm(now0)}: verified CI failed on PR 5", L[4])
check("1 …a review likewise", L[5][0]["text"] == f"Audit {hm(now0)}: verified review on PR 9", L[5])
check("1 …several signals are joined in one line", L[6][0]["text"] == f"Audit {hm(now0)}: verified a subagent is running on it, CI passing again on PR 7", L[6])
W1 = {1: "audit verified the mover's pane is in a turn", 3: "audit verified a subagent is running on it", 6: "audit verified a subagent is running on it, CI passing again on PR 7"}
check("1 a line that verified something is stamped as the item's last-activity record (kind audit, the line's phrases), one that verified nothing (item 2) is not, and one that rests on a recorded event alone (item 5) leaves that event as it was, at its own time and kind",
      all(mt(i).get("last_activity") == {"at": now0, "kind": "audit", "what": W1[i]} for i in (1, 3, 6))
      and "last_activity" not in mt(2) and mt(4)["last_activity"] == before[4]["metadata"]["last_activity"] and mt(5)["last_activity"] == before[5]["metadata"]["last_activity"] == {"at": now0 - 20 * MIN, "kind": "review", "what": "review on PR 9"}, [mt(i).get("last_activity") for i in range(1, 7)])
check("1 the save is the server's own bookkeeping: the activity clock, `updated`, the confirm and the writer are exactly as they were",
      all(all(rd(i)[k] == before[i][k] for k in ("activity", "updated", "state_updated", "confirmed", "written_by", "written_at")) for i in range(1, 7)))
ch = lambda i: {k for k in mt(i) if mt(i)[k] != before[i]["metadata"].get(k)}
check("1 …the History shows it: the revision's new entries of the item's own log are the line (hourly_log.new_entries), and nothing else changed in the metadata but the log and the phase stamp every save adds",
      [e["text"] for e in HL.new_entries(before[1]["metadata"], before[1]["metadata"])] == [] and [e["text"] for e in HL.new_entries(before[2]["metadata"], rd(2)["metadata"])] == [L[2][0]["text"]]
      and ch(2) == {"hourly_audit", "phase"} and ch(4) == {"hourly_audit", "phase"} and ch(6) == {"hourly_audit", "phase", "last_activity"}, (ch(2), ch(4), ch(6)))
check("1 nothing is sent to anyone: no message, no notice, no flag", sent == [], sent)
check("1 the server logs each line on stderr", err.text.count("hourly line: Audit") == 6, err.text)
# what verifies nothing
def nothing_fixtures():
    for p_ in (T / "store/a").glob("*.json"): p_.unlink()
    put(1, act=90); put(2, act=90, work=work("in progress", 30, agent="home-peer2")); put(3, act=90, work=work("done", 30)); put(4, act=90, work=work("in progress", 120))
    put(5, act=90, last_activity={"at": now0 - 90 * MIN, "kind": "ci_result", "what": "CI failed on PR 5"}); put(6, act=90, last_activity={"at": now0 - 20 * MIN, "kind": "step_done", "what": "step 1 done"})
    put(7, act=90, last_activity={"at": now0 - 20 * MIN, "kind": "update", "what": "building"})
clean_pane()
for pane_st in ("idle", "shell", "boom", ""):
    panes["home-peer"] = pane_st
    nothing_fixtures()
    got_n = tick()
    check(f"1 a pane that is {pane_st or 'not in the snapshot'} verifies nothing, and no other signal on items 1 to 7 does: all seven say idle",
          got_n == ["a1", "a2", "a3", "a4", "a5", "a6", "a7"] and all(lines(i)[-1]["kind"] == "audit_idle" for i in range(1, 8)), [lines(i) for i in range(1, 8)])
nothing_fixtures()
check("1 …(another agent's status line, a done one, one older than 90 minutes, a pull request event older than an hour, a step done and a bare update, each on its own item)",
      all(lines(i) == [] for i in range(1, 8)) and all(mt(i).get("stall") is None and mt(i).get("hourly_audit") is None for i in range(1, 8)))
panes["home-peer"] = "busy"
tick()
check("1 …they say idle, and with the pane busy they still do: the mover has seven items on an agent, so its busy pane says nothing of any one", [e["text"].startswith(f"Audit {hm(now0)}: idle, nothing verified") for i in range(1, 8) for e in lines(i)] == [True] * 7, [lines(i) for i in range(1, 8)])

# ================================================================ 2. due and nothing verified
clean_pane()
for p_ in (T / "store/a").glob("*.json"): p_.unlink()
put(1, act=90)
check("2 nothing verified: the line says idle, kind audit_idle, `idle_marked` reads it, the last-activity record is untouched",
      tick() == ["a1"] and lines(1)[0]["text"].startswith(f"Audit {hm(now0)}: idle, nothing verified") and lines(1)[0]["kind"] == "audit_idle" and HR.idle_marked(mt(1)) and "last_activity" not in mt(1))
panes["home-peer"] = "busy"
tick(now0 + 61 * MIN)
check("2 the next hour verifies the pane: idle_marked reads the newest line, not the first", len(lines(1)) == 2 and not HR.idle_marked(mt(1)) and HR.last_line(mt(1))["kind"] == "audit")

# ================================================================ 3. not due
clean_pane(); panes["home-peer"] = "busy"
put(1, act=44); put(2, act=46); put(3, act=10); put(4, act=90, hold=False)
put(5, act=240); d5 = rd(5); d5["state_updated"] = now0 - 20 * MIN; (T / "store/a/5.json").write_text(json.dumps(d5))           # silent four hours, but left a hold twenty minutes ago
put(6, act=90); d6 = rd(6); d6["confirmed"] = now0 - 1 * MIN; (T / "store/a/6.json").write_text(json.dumps(d6))                      # a bare confirm just now moves nothing: due
got = tick()
check("3 under 45 minutes without activity is not due (44 minutes, 10 minutes); 46 and a confirm just now are", got == ["a2", "a4", "a6"], got)
check("3 an item that left a hold twenty minutes ago counts from then (the quiet-time clock), not from its activity four hours back", lines(5) == [] and SL.clock(rd(5), "home-peer") == now0 - 20 * MIN)
put(7, act=44.9); check("3 the limit is exact: 44 minutes 54 seconds is not due", tick() == [])
put(7, act=45); check("3 …45 minutes is", tick() == ["a7"], tick())

# ================================================================ 4. twice in an hour
clean_pane(); panes["home-peer"] = "busy"
for i in range(1, 12): (T / f"store/a/{i}.json").unlink(missing_ok=True)
put(1, act=90)
first = tick()
second = tick(now0 + 10 * MIN); third = tick(now0 + 44 * MIN)
check("4 a second and a third pass inside 45 minutes (10 and 44 minutes after the line) write nothing: one line", first == ["a1"] and second == [] and third == [] and len(lines(1)) == 1, (first, second, third, lines(1)))
check("4 45 minutes after the first line (`FAST_GAP`), an item still silent gets the next", tick(now0 + 45 * MIN) == ["a1"] and len(lines(1)) == 2 and lines(1)[1]["at"] == now0 + 45 * MIN)
put(9, act=90); tick(); b1 = tick(now0 + 44 * MIN + 59); b2 = tick(now0 + 45 * MIN)
check("4 the gap is exact: 44 minutes 59 seconds after the line nothing, 45 minutes the next line", "a9" not in b1 and "a9" in b2 and [e["at"] for e in lines(9)] == [now0, now0 + 45 * MIN], (b1, b2, lines(9)))
put(2, act=90); tick(); d2 = rd(2); d2["activity"] = now0 + 5 * MIN; (T / "store/a/2.json").write_text(json.dumps(d2))
r48, r51 = tick(now0 + 48 * MIN), tick(now0 + 51 * MIN)
check("4 a write by the mover after the line starts the 45 minutes again: 43 minutes after it nothing (48 after the line), 46 minutes after it (and 51 after the line) the next line",
      "a2" not in r48 and "a2" in r51 and len(lines(2)) == 2, (r48, r51, lines(2)))
put(3, act=90); tick(now0 + 130 * MIN); tick(now0 + 131 * MIN)
check("4 two passes close together write one line", len([e for e in lines(3) if e["at"] == now0 + 130 * MIN]) == 1 and not any(e["at"] == now0 + 131 * MIN for e in lines(3)), lines(3))
# the stale view: a pass whose list was made before another pass wrote the line
put(4, act=90); put(8, act=90); stale_items = {"a4": rd(4), "a8": rd(8)}      # the view the slower pass made: both open, no line yet
tick()
with _Err():
    real_pass = HR.pass_
    put(8, act=90, status="completed", outcome="done")
    HR.pass_ = lambda items, now, env=None, pane=None, same=None, *a, **k: [("a4", {"text": "stale", "verified": [], "recorded": [], "kind": "audit_idle"}), ("a8", {"text": "stale", "verified": [], "recorded": [], "kind": "audit_idle"})]      # the list a slower pass made before the line was written, and an item that closed since
    try: stale = audit_ticks_svc._hourly_tick(now=now0 + 5 * MIN, items=stale_items)
    finally: HR.pass_ = real_pass
check("4 an item read again under the lock that is no longer due (a line written since, or closed since) is left alone", stale == [] and len(lines(4)) == 1 and lines(8) == [], (stale, lines(4), lines(8)))

# ================================================================ 5. not on an agent
clean_pane(); panes["home-peer"] = "busy"; panes["team-back"] = "busy"; panes["home-front"] = "busy"
for p in (T / "store/a").glob("*.json"): p.unlink()
put(1, act=90, hold=True, wake=time.strftime("%Y-%m-%dT%H:%M", time.gmtime(now0 + 5 * H + 4 * H)))           # a hold until a dated wake (instance zone)
put(2, act=90, hold=True)                                                                                  # a hold, no wake
put(3, act=90, state="parked", hold=True, wake=time.strftime("%Y-%m-%dT%H:%M", time.gmtime(now0 + 3 * H + 4 * H)))
put(4, act=90, wait_kind="relay")
put(5, act=90, state="blocked", supplies="its output", after=["a6"])
put(6, act=30)                                                                                              # the open item a5 waits after: recent, not due itself
put(7, mover="Oliver", act=90, state="your-call", needs=["decision"], ask="pick one", next="Oliver: pick")
put(8, act=90, status="completed", outcome="done")
put(9, mover="team-back", act=90, **{HO.KEY: HO.new_record("team-back", "", "home-front", now0 - 90 * MIN)})      # handed to a back agent, not taken
put(10, mover="home-front", act=90, **{HO.KEY: HO.new_record("home-front", "", "team-back", now0 - 90 * MIN)})   # handed to a front agent, not taken: checked
put(11, mover="home-peer", act=90, wake=time.strftime("%Y-%m-%dT%H:%M", time.gmtime(now0 + 5 * H + 4 * H)))     # a wake with no wait behind it leaves the item on agent
d1 = rd(1); got5 = tick()
check("5 a hold (dated wake or none), a parked item, a stored wait, an item behind an open one, the owner's item, a closed item, an untaken hand-off to a back agent, and an item not yet due: none written",
      not any(g in got5 for g in ("a1", "a2", "a3", "a4", "a5", "a6", "a7", "a8", "a9")), got5)
check("5 …an untaken hand-off to a front agent is written and so is an item with a wake alone", sorted(got5) == ["a10", "a11"], got5)
check("5 the skipped items are byte for byte as they were", rd(1) == d1)

# ================================================================ 7. a front agent's item
clean_pane(); panes["home-front"] = "idle"
for p in (T / "store/a").glob("*.json"): p.unlink()
put(1, mover="home-front", act=90)
check("7 the test's front agent is one for the server's own answer", telling.front_keeper("home-front", "projects/alpha")[0] is True and telling.front_keeper("team-back", "projects/alpha")[0] is False)
got7 = tick()
check("7 a front agent's item due gets its line like any other (a pane that is not in a turn: idle)", got7 == ["a1"] and lines(1)[0]["text"].startswith(f"Audit {hm(now0)}: idle, nothing verified"), lines(1))
check("7 …and nothing is sent to it or to anyone: no message, no notice, no ladder entry", sent == [] and stall_svc.stall_load().get("a1") is None, (sent, stall_svc.stall_load()))
panes["home-front"] = "busy"; tick(now0 + 61 * MIN)
check("7 …a front agent in a turn is verified the same", lines(1)[1]["text"] == f"Audit {hm(now0 + 61 * MIN)}: verified the mover's pane is in a turn" + HR.LIVE_ONLY, lines(1))

# ================================================================ 8. the tick
clean_pane(); panes["home-peer"] = "busy"
for p in (T / "store/a").glob("*.json"): p.unlink()
put(1, act=90); put(2, act=90)
_cfg.CFG["audit"]["enabled"] = False
check("8 `_silence_tick` stands still while the audit is off: no line", audit_ticks_svc._silence_tick() is None and lines(1) == [])
_cfg.CFG["audit"]["enabled"] = True; _cfg.CFG["audit"]["mode"] = "agent"
check("8 …and in agent mode (the rollback)", audit_ticks_svc._silence_tick() is None and lines(1) == [])
_cfg.CFG["audit"]["mode"] = "script"
real_now = time.time
res = audit_ticks_svc._silence_tick()
check("8 with the audit on in script mode the audit tick writes the hourly line: one on each item", len(lines(1)) == 1 and len(lines(2)) == 1, (res, lines(1), lines(2)))
off()
for i in (1, 2): put(i, act=90)
audit_ticks_svc._silence_tick()
check("8 …and with `hourly_line` off the same tick writes none", lines(1) == [] and lines(2) == [])
on()
real_save = WR24.save
def save_fail(gid, *a, **k):
    if gid == "a1": raise OSError("disk full")
    return real_save(gid, *a, **k)
WR24.save = save_fail
for i in (1, 2): put(i, act=90)
with _Err() as e8: got8 = tick()
WR24.save = real_save
check("8 one item that cannot be saved stops no other, and the failure is logged", got8 == ["a2"] and "a1 hourly line not written: OSError" in e8.text and lines(2) != [], (got8, e8.text))
real_hourly = audit_ticks_svc._hourly_tick
def boom(**kw): raise RuntimeError("pass failed")
audit_ticks_svc._hourly_tick = boom
with _Err() as e8b: r8 = audit_ticks_svc._silence_tick()
audit_ticks_svc._hourly_tick = real_hourly
check("8 a hourly pass that raises never stops the audit tick that called it", e8b.text.count("hourly line not run: RuntimeError") == 1, e8b.text)

# ================================================================ 13. the audit tick with the audit off stands still as a whole
clean_pane(); panes["home-peer"] = "busy"
for p_ in (T / "store/a").glob("*.json"): p_.unlink()
put(1, act=90); put(2, act=90)
_cfg.CFG["audit"]["enabled"] = False
audit_ticks_svc._silence_tick()
_cfg.CFG["audit"]["enabled"] = True
check("13 with the audit off the tick stands still as a whole: no line", lines(1) == [] and lines(2) == [])

# ================================================================ 10. the cap on lines, a clock that goes backwards
clean_pane(); panes["home-peer"] = "busy"
for p_ in (T / "store/a").glob("*.json"): p_.unlink()
put(1, act=90)                                                      # silent from 90 minutes before now0
t_ = now0; n_ = 0; stamps = []
while t_ <= now0 + 7 * 24 * H:
    got10 = tick(t_)
    if got10: stamps.append(t_)
    t_ += 10 * MIN                                                  # the ten-minute tick, for a week
silent_at = lambda t: t - (now0 - 90 * MIN)
gaps = [b_ - a_ for a_, b_ in zip(stamps, stamps[1:])]
check("10 a week of silence on a busy pane writes 51 lines (27 in the first day, one every 50 minutes on the ten-minute grid from 1.5 hours of silence; then one every 6 hours), not 168", len(stamps) == 51, len(stamps))
check("10 …one every 50 minutes (the first ten-minute tick past 45) for the first 24 hours of silence, then one every 6 hours", gaps[:26] == [50 * MIN] * 26 and gaps[26:] == [6 * H] * 24 and all(silent_at(a_) < 24 * H for a_ in stamps[:27]) and silent_at(stamps[27]) >= 24 * H, (len(gaps), gaps[24:29]))
check("10 …the log keeps its last eight and the item's last-activity record is the newest line (every line of a busy pane verified something and is stamped)", len(lines(1)) == 8 and mt(1)["last_activity"] == {"at": stamps[-1], "kind": "audit", "what": "audit verified the mover's pane is in a turn"}, (len(lines(1)), mt(1).get("last_activity")))
# a clock that goes backwards delays the next line and never doubles it
put(2, act=90); tick(now0 + 5 * H); k0 = len(lines(2))
back = tick(now0 + 5 * H - 30 * MIN); again = tick(now0 + 5 * H + 20 * MIN); later_ = tick(now0 + 5 * H + 61 * MIN)
check("10 a clock that goes backwards writes nothing, and the next line comes an hour after the last line, never earlier", k0 == 1 and "a2" not in back and "a2" not in again and "a2" in later_ and len(lines(2)) == 2, (k0, back, again, later_, len(lines(2))))

# ================================================================ 11. kept out of the stall ladder's log
clean_pane(); panes["home-peer"] = "busy"
for p_ in (T / "store/a").glob("*.json"): p_.unlink()
ladder_log = [{"at": now0 - 100 * MIN + k, "text": f"ladder step {k}"} for k in range(8)]
put(1, act=90, stall={"log": ladder_log})
before11 = rd(1)
tick(); tick(now0 + 61 * MIN); tick(now0 + 122 * MIN)
check("11 the lines are not in the stall ladder's log: its eight entries are exactly as they were, none crowded out, and no Audit text is in it", mt(1)["stall"] == {"log": ladder_log} and len(lines(1)) == 3, (mt(1).get("stall"), len(lines(1))))
txt11 = _get_tool._fmt(_service_store._load("a1"))
check("11 `get` prints the newest line with its own prefix (audit:) and the ladder's last three as stall: lines, never an Audit line as a stall step",
      sum(1 for l in txt11.splitlines() if l.startswith("audit: ")) == 1 and "Audit " + hm(now0 + 122 * MIN) in txt11 and not any(l.startswith("stall: ") and "Audit " in l for l in txt11.splitlines())
      and sum(1 for l in txt11.splitlines() if l.startswith("stall: ")) == 3, [l for l in txt11.splitlines() if l.startswith(("audit:", "stall:"))])
from stackshot.web import render as board_render
from stackshot.web.ui import render as ui_render
for label, mod in (("the board's renderer", board_render), ("the signed-in UI's renderer", ui_render)):
    bd = mod.Board(str(T / "store")); row = bd.item("a1") if hasattr(bd, "item") else next(r for r in bd.rows if r["gid"] == "a1")
    bd.item_versions = lambda r: [(now0 - 500, before11), (now0 - 400, rd(1))]
    evs, _more = bd.item_events(row)
    got11 = [x for x in evs if x[1] == "stall" and "Audit " in x[2]]
    check(f"11 {label} shows the audit lines in the History, one each, said by stackshot", len(got11) == 3 and all(x[2].startswith("stackshot: Audit ") for x in got11) and not any("ladder step" in x[2] for x in evs if "Audit" in x[2]), evs)
# an update that rewrites other metadata keeps the log (the key is the server's, like the ladder's)
check("11 the key is a re-park-quiet bookkeeping key like the ladder's and the front agent's", "hourly_audit" in gates._REPARK_QUIET)

# ================================================================ 12. a record dated ahead is no event; an absent key is off
clean_pane(); panes["home-peer"] = "idle"
for p_ in (T / "store/a").glob("*.json"): p_.unlink()
put(1, act=90, last_activity={"at": now0 + 10 * MIN, "kind": "ci_result", "what": "CI failed on PR 5"})
put(2, act=90, last_activity={"at": now0 - 10 * MIN, "kind": "ci_result", "what": "CI failed on PR 6"})
tick()
check("12 a last-activity record dated ahead of the clock is no recorded event (the line says idle, the record is left alone); the same event ten minutes in the past is verified (and neither is stamped)",
      lines(1)[0]["text"].startswith(f"Audit {hm(now0)}: idle, nothing verified") and mt(1)["last_activity"]["at"] == now0 + 10 * MIN
      and lines(2)[0]["text"] == f"Audit {hm(now0)}: verified CI failed on PR 6" and mt(2)["last_activity"] == {"at": now0 - 10 * MIN, "kind": "ci_result", "what": "CI failed on PR 6"}, (lines(1), mt(1).get("last_activity"), lines(2)))
put(3, act=90); off()
check("12 with `hourly_line = false` in the loaded config the pass is off and writes nothing", _cfg.CFG["audit"]["hourly_line"] is False and HR.enabled() is False and tick() == [] and lines(3) == [])
on()

# ================================================================ 14. tick jitter: an hour on the grid is an hour
clean_pane(); panes["home-peer"] = "busy"
for p_ in (T / "store/a").glob("*.json"): p_.unlink()
import random
rng = random.Random(7)
put(1, act=90)                                                      # silent from 90 minutes before now0
t_ = now0; stamps14 = []
while t_ <= now0 + 3 * 24 * H:
    if tick(t_ + rng.uniform(0, 8)): stamps14.append(t_ + 0.0)      # the ten-minute tick reads its clock 0 to 8 seconds late, a different amount each time
    t_ += 10 * MIN
# (the stamp is the grid time; the line itself is dated by the jittered clock)
gaps14 = [b_ - a_ for a_, b_ in zip(stamps14, stamps14[1:])]
first_day = [a_ for a_ in stamps14 if a_ - (now0 - 90 * MIN) < 24 * H]
check("14 on a ten-minute grid with 0 to 8 seconds of jitter an item silent for 3 days gets 27 lines in the first 24 hours of silence, as on an exact grid, not 23", len(first_day) == 27, (len(first_day), len(stamps14)))
check("14 …one every 50 minutes on the grid: every gap in the first day is exactly 50 minutes (never 60), then one every 6 hours (never 6 hours 10 minutes)", gaps14[:26] == [50 * MIN] * 26 and gaps14[26:] and all(g == 6 * H for g in gaps14[26:]), (gaps14[:3], gaps14[24:29]))

# ================================================================ 15. a torn entry in the log never raises
clean_pane(); panes["home-peer"] = "busy"
for p_ in (T / "store/a").glob("*.json"): p_.unlink()
good = {"at": now0 - 600, "text": "Audit 10:00: idle, nothing verified", "kind": "audit_idle"}
torn = [{"at": "bad", "text": "x", "kind": "audit"}, {"at": float("inf"), "text": "x", "kind": "audit"}, {"at": 1e30, "text": "x", "kind": "audit"}, {"at": float("nan"), "text": "x", "kind": "audit"},
        {"at": now0 - 300, "kind": "audit"}, {"at": now0 - 200, "text": 7, "kind": "audit"}, {"at": None, "text": "x", "kind": "audit"}, "not a dict", {"at": True, "text": "x", "kind": "audit"}]
put(1, act=90, hourly_audit={"log": [good] + torn})
txt15 = _get_tool._fmt(_service_store._load("a1"))
check("15 `get` on an item whose log holds torn entries (a time that is no number, inf, 1e30, nan, no text, a text that is no string, not a dict) does not raise and prints the one good line", sum(1 for l in txt15.splitlines() if l.startswith("audit: ")) == 1 and "Audit 10:00: idle, nothing verified" in txt15, [l for l in txt15.splitlines() if l.startswith("audit:")])
check("15 …the torn entries are left out of the log, not read", HL.log_of(mt(1)) == [good] and HR.last_line(mt(1))["at"] == good["at"])
put(2, act=90); base15 = rd(2)
for label, mod in (("the board's renderer", board_render), ("the signed-in UI's renderer", ui_render)):
    bd = mod.Board(str(T / "store")); row = bd.item("a1") if hasattr(bd, "item") else next(r for r in bd.rows if r["gid"] == "a1")
    bd.item_versions = lambda r: [(now0 - 500, base15), (now0 - 400, rd(1))]
    try: evs15, _m = bd.item_events(row); err15 = None
    except Exception as e_: evs15, err15 = [], e_
    got15 = [x for x in evs15 if "Audit " in x[2]]
    check(f"15 {label} shows the one good line and does not raise on the torn ones", err15 is None and len(got15) == 1, (err15, evs15))
# a good entry that repeats the text of an older one a day later is a new line, not a re-read
m_d = {}; HL.note(m_d, 100.0, "Audit 10:00: idle, nothing verified", "audit_idle")
m_e = json.loads(json.dumps(m_d)); HL.note(m_e, 100.0 + 86400, "Audit 10:00: idle, nothing verified", "audit_idle")
check("15 new_entries: the same words a day later are a new History line", [e["at"] for e in HL.new_entries(m_d, m_e)] == [100.0 + 86400], HL.new_entries(m_d, m_e))

# ================================================================ 9. the pure parts
clean_pane(); put(1, act=90); put(2, act=90)
meta = {"hourly_audit": {"log": [{"at": 20.0, "text": "plain", "kind": "other"}, {"at": 9.0, "text": "Audit 10:00: idle, nothing verified", "kind": "audit_idle"}, {"at": 7.0, "text": "Audit 09:00: verified x", "kind": "audit"}, {"at": "bad", "text": "x", "kind": "audit"}, {"at": True, "text": "x", "kind": "audit"}]}}
check("9 last_line is the newest audit entry by time, skipping an entry of another kind and a torn one", HR.last_line(meta)["at"] == 9.0 and HR.idle_marked(meta) and HR.last_line({}) is None and HR.last_line(None) is None and not HR.idle_marked({"hourly_audit": {"log": [{"at": 1, "text": "x", "kind": "audit"}]}}))
check("9 the stall ladder's own log is not read: an entry there with an audit kind is no audit line", HR.last_line({"stall": {"log": [{"at": 9.0, "text": "Audit 10:00: idle, nothing verified", "kind": "audit_idle"}]}}) is None)
m9b = {}
for k in range(10): HL.note(m9b, float(k), f"line {k}", "audit")
check("9 the log keeps eight entries", len(HL.log_of(m9b)) == 8 and HL.log_of(m9b)[0]["text"] == "line 2" and "stall" not in m9b)
check("9 the line's words: verified a, b / idle, nothing verified, hh:mm in the instance zone", HR.text(now0, ["a", "b"], ["b"]) == f"Audit {hm(now0)}: verified a, b" and HR.text(now0, ["a"], []) == f"Audit {hm(now0)}: verified a" + HR.LIVE_ONLY and HR.text(now0, []) == f"Audit {hm(now0)}: idle, nothing verified")
check("9 the pass reads only: pass_ over the items writes nothing and gives the same list twice", (lambda items: HR.pass_(items, now0, audit_ticks_svc._silence_env(), lambda w: "busy", handoff_svc.ho_same) == HR.pass_(items, now0, audit_ticks_svc._silence_env(), lambda w: "busy", handoff_svc.ho_same))({"a1": rd(1), "a2": rd(2)}))
check("9 an item the pass cannot read is left out, and a pane callable that raises verifies nothing", HR.pass_({"a1": {"status": "open", "metadata": "torn"}, "a2": rd(2)}, now0, audit_ticks_svc._silence_env(), lambda w: (_ for _ in ()).throw(OSError("x")), handoff_svc.ho_same)[0][1]["kind"] == "audit_idle")
check("9 a pane callable of None verifies nothing", HR.verified(rd(2), rd(2)["metadata"], "home-peer", now0, None, handoff_svc.ho_same) == ([], []))

# a log entry dated far ahead hides no later line
far = {"hourly_audit": {"log": [{"at": now0 + 400 * 86400.0, "text": "Audit 10:00: idle, nothing verified", "kind": "audit_idle"}]}}
near = {"hourly_audit": {"log": [{"at": now0 + 30 * MIN, "text": "Audit 10:00: idle, nothing verified", "kind": "audit_idle"}]}}
check("9 last_line given the clock ignores an entry dated more than an hour ahead of it, and keeps one dated 30 minutes ahead; without the clock it reads both", HR.last_line(far, now0) is None and HR.last_line(near, now0) is not None and HR.last_line(far) is not None)
clean_pane(); panes["home-peer"] = "busy"
for p_ in (T / "store/a").glob("*.json"): p_.unlink()
put(1, act=90, hourly_audit=far["hourly_audit"]); put(2, act=90, hourly_audit=near["hourly_audit"])
got9 = tick()
check("9 an item whose log holds an entry dated 400 days ahead gets its line now; one whose log holds an entry 30 minutes ahead waits (a clock stepped back a little only delays the line)", got9 == ["a1"] and len(lines(1)) == 2 and len(lines(2)) == 1, (got9, len(lines(1)), len(lines(2))))
# every tied pull request kind verifies, a merge and a comment included
clean_pane(); panes["home-peer"] = "idle"
for p_ in (T / "store/a").glob("*.json"): p_.unlink()
kinds9 = {1: ("pr_merged", "PR 4 merged"), 2: ("comment", "comment on PR 4"), 3: ("ci_result", "CI passed on PR 4"), 4: ("review", "review on PR 4"), 5: ("commit", "commit on PR 4")}
for i_, (k_, w_) in kinds9.items(): put(i_, act=90, last_activity={"at": now0 - 5 * MIN, "kind": k_, "what": w_})
put(6, act=90, last_activity={"at": now0 - 61 * MIN, "kind": "commit", "what": "commit on PR 4"})      # a new head commit an hour and a minute old: past the hour, nothing verified
put(7, act=90, last_activity={"at": now0 - 59 * MIN, "kind": "commit", "what": "commit on PR 4"})      # …and one 59 minutes old still verifies
tick()
check("9 a tied pull request's merge, comment, CI result, review and new head commit each verify, in the record's words", all(lines(i_)[0]["text"] == f"Audit {hm(now0)}: verified {w_}" for i_, (k_, w_) in kinds9.items()), [lines(i_) for i_ in kinds9])
check("9 a recorded commit under an hour old verifies (recorded, so the line is no live-only one) and one older than an hour verifies nothing (idle)", lines(7)[0]["text"] == f"Audit {hm(now0)}: verified commit on PR 4" and lines(7)[0]["kind"] == "audit"
      and lines(6)[0]["text"].startswith(f"Audit {hm(now0)}: idle, nothing verified") and lines(6)[0]["kind"] == "audit_idle" and LA.PR_KINDS == frozenset({"ci_result", "review", "comment", "pr_merged", "pr_opened", "commit", "verdict", "verdict_fail"}) and LA.PR_VERIFIED == LA.PR_KINDS - {"verdict_fail"}, [lines(6), lines(7)])
# an item with no timestamp at all
nots = rd(1); [nots.pop(k_, None) for k_ in ("activity", "updated", "state_updated", "created", "confirmed", "written_at")]
try: wt = HR.due({"a1": nots}, "a1", now0, audit_ticks_svc._silence_env(), lambda w: "busy", handoff_svc.ho_same)
except Exception as e_: wt = e_
check("9 an item with no timestamp at all is read without an error, and a line for it is written or not at all (never a crash)", wt is None or isinstance(wt, dict), wt)
# new_entries: a later revision does not re-emit an older line
m_a = {}; HL.note(m_a, 100.0, "Audit 10:00: idle, nothing verified", "audit_idle")
m_b = json.loads(json.dumps(m_a)); HL.note(m_b, 4000.0, "Audit 11:00: verified x", "audit")
m_c = json.loads(json.dumps(m_b)); m_c["other"] = 1
check("9 new_entries: the revision that adds a second line shows only that one; a later revision that changes something else shows none, never the older lines again",
      [e["text"] for e in HL.new_entries(m_a, m_b)] == ["Audit 11:00: verified x"] and HL.new_entries(m_b, m_c) == [] and [e["text"] for e in HL.new_entries(None, m_a)] == ["Audit 10:00: idle, nothing verified"])

# ================================================================ 16. a verified line is the item's last activity (the On agent row reads it)
import datetime
from stackshot.model import last_activity_pass as LAP
from stackshot.web.ui import render as ui_render16
def board16(at):
    tz = datetime.timezone(datetime.timedelta(hours=4))      # the instance zone of this test (Asia/Dubai)
    return ui_render16.Board(str(T / "store"), now=datetime.datetime.fromtimestamp(at, tz))
def parts(gid, at): b = board16(at); return b.act_parts(b.item(gid))
def last_words(html): m = re.search(r'<span class="ir-lwhat">([^<]*)</span>', html or ""); return __import__("html").unescape(m.group(1)) if m else None
clean_pane(); panes["team-back"] = "busy"; panes["home-front"] = "busy"; panes["home-peer2"] = "idle"
for p_ in (T / "store/a").glob("*.json"): p_.unlink()
OLD = {"at": now0 - 80 * MIN, "kind": "step_done", "what": "step 1 done"}
put(1, mover="team-back", act=90, last_activity=OLD)                       # silent 90 minutes, its last event 80 minutes ago: the row reads "idle over 1 h"; the mover's one item, its pane busy
put(2, mover="home-peer2", act=90, last_activity=OLD)                       # the same, but the mover's pane is idle: nothing is verified
put(3, mover="home-peer2", act=90)                                         # idle pane, no record at all
put(4, mover="home-front", act=90, last_activity={"at": now0, "kind": "ci_result", "what": "CI failed on PR 5"})      # a real event at the very time of the line (a pane that is busy besides)
a1, a2 = parts("a1", now0), parts("a2", now0)
check("16 before the line: the row of an item whose last event was 80 minutes ago reads idle over 1 h and that event", a1 is not None and 'data-b="bad"' in a1[0] and "idle over 1 h" in a1[1] and last_words(a1[1]) == f"Last: step 1 done at {hm(now0 - 80 * MIN)}", a1)
snap16 = {i: rd(i) for i in (1, 2, 3, 4)}
got16 = tick()
check("16 the pass wrote a line on all four", got16 == ["a1", "a2", "a3", "a4"], got16)
check("16 verified (a busy pane): the item's last activity is the audit at the line's time, in the line's words; the row reads active, the age <1m and `Last: audit verified … at hh:mm`",
      mt(1)["last_activity"] == {"at": now0, "kind": "audit", "what": "audit verified the mover's pane is in a turn"}, mt(1).get("last_activity"))
b1 = parts("a1", now0 + 2 * MIN)
check("16 …on the home row: the pill is active (green), the words and the clock are the audit's", b1 is not None and 'data-b="ok"' in b1[1] and ">active<" in b1[1] and last_words(b1[1]) == f"Last: audit verified the mover's pane is in a turn at {hm(now0)}", b1)
check("16 …and the item's own clocks are as they were: the audit's write does not move `activity` (the silence clock reads the same as before the line), `updated` and the writer too",
      all(rd(1)[k] == snap16[1][k] for k in ("activity", "updated", "state_updated", "confirmed", "written_by", "written_at")) and SL.clock(rd(1), "team-back") == SL.clock(snap16[1], "team-back") == now0 - 90 * MIN)
check("16 idle (nothing verified): the record is untouched and the row still reads idle over 1 h and the older event; an item with no record gets none",
      mt(2)["last_activity"] == OLD and mt(2)["last_activity"] == snap16[2]["metadata"]["last_activity"] and lines(2)[0]["kind"] == "audit_idle" and "last_activity" not in mt(3) and lines(3)[0]["kind"] == "audit_idle"
      and "idle over 1 h" in parts("a2", now0 + 2 * MIN)[1] and last_words(parts("a2", now0 + 2 * MIN)[1]) == f"Last: step 1 done at {hm(now0 - 80 * MIN)}" and parts("a3", now0) is None, (mt(2).get("last_activity"), lines(2), parts("a2", now0)))
check("16 an older audit line never replaces a newer real event: a real event at the line's own time stays (newest wins, strictly later), and an audit signal older than the stored event changes nothing",
      mt(4)["last_activity"] == {"at": now0, "kind": "ci_result", "what": "CI failed on PR 5"} and lines(4)[0]["kind"] == "audit"
      and LA.apply(rd(4), [LA.audit_signal("audit verified x", now0 - 5 * MIN)], now0) is False and (lambda it: (LA.apply(it, [LA.audit_signal("audit verified x", now0 - 5 * MIN)], now0), it["metadata"]["last_activity"]["kind"])[1])(rd(4)) == "ci_result", mt(4))
later_real = rd(1); later_real["metadata"]["last_activity"] = {"at": now0 + 30 * MIN, "kind": "comment", "what": "comment on #5"}; (T / "store/a/1.json").write_text(json.dumps(later_real))
tick(now0 + 61 * MIN)
check("16 …a real event the hub recorded after the audit line (30 minutes later) is the record until a line later than it is written: the next line, an hour on, is later and takes it (newest wins both ways)",
      mt(1)["last_activity"] == {"at": now0 + 61 * MIN, "kind": "audit", "what": "audit verified the mover's pane is in a turn, comment on #5"} and len(lines(1)) == 2, (mt(1).get("last_activity"), lines(1)))
check("16 the backfill does not undo it: an item that carries an audit record has a record (the backfill leaves it alone), and the audit's save is no signal in the History the backfill replays",
      LAP.has_record(rd(1), now0 + 62 * MIN) and LAP.replay([(now0 - 100 * MIN, snap16[1]), (now0, rd(1))], now0 + 62 * MIN)[0] == LAP.replay([(now0 - 100 * MIN, snap16[1])], now0 + 62 * MIN)[0], LAP.replay([(now0 - 100 * MIN, snap16[1]), (now0, rd(1))], now0 + 62 * MIN))
# a line of a recorded event alone, and the pure signal
put(5, mover="home-peer2", act=90, last_activity={"at": now0 - 10 * MIN, "kind": "ci_result", "what": "CI failed on PR 6"}); tick()
check("16 a line that rests on a recorded event alone leaves that event as it was (its own time and kind), never stamping the audit over it", mt(5)["last_activity"] == {"at": now0 - 10 * MIN, "kind": "ci_result", "what": "CI failed on PR 6"} and "verified CI failed on PR 6" in lines(5)[0]["text"], (mt(5), lines(5)))
sg = HR.stamp_signal
check("16 stamp_signal: a verified line gives the audit signal at its time, a line that verified nothing or only a recorded event gives none, a torn or empty line gives none, and the words stay one line of at most 80 characters (a recorded phrase that does not fit is left out whole)",
      sg({"kind": "audit", "verified": ["the mover's pane is in a turn", "a subagent is running on it", "CI passing again on PR 7"], "recorded": ["CI passing again on PR 7"]}, 50.0)["what"] == "audit verified the mover's pane is in a turn, a subagent is running on it" and
      sg({"kind": "audit", "verified": ["a subagent is running on it"], "recorded": []}, 50.0) == {"at": 50.0, "kind": "audit", "what": "audit verified a subagent is running on it"}
      and sg({"kind": "audit", "verified": ["the mover's pane is in a turn", "CI failed on PR 5"], "recorded": ["CI failed on PR 5"]}, 50.0)["what"] == "audit verified the mover's pane is in a turn, CI failed on PR 5"
      and sg({"kind": "audit_idle", "verified": [], "recorded": []}, 50.0) is None and sg({"kind": "audit", "verified": [], "recorded": []}, 50.0) is None
      and sg({"kind": "audit_idle", "verified": ["a subagent is running on it"], "recorded": []}, 50.0) is None and sg({"kind": "other", "verified": ["x"], "recorded": []}, 50.0) is None
      and sg({"kind": "audit", "verified": ["CI failed on PR 5"], "recorded": ["CI failed on PR 5"]}, 50.0) is None and sg(None, 50.0) is None and sg({}, 50.0) is None
      and len(sg({"kind": "audit", "verified": ["x" * 200], "recorded": []}, 50.0)["what"]) == LA.MAX_WHAT and sg({"kind": "audit", "verified": ["x"], "recorded": []}, "soon") is None)


# ================================================================ 17. a running subagent is tied to the item, not to the mover
from stackshot.audit import subagent_tie as TIE
WI = "https://github.com/acme/widgets"
clean_pane(); panes["home-peer"] = "busy"
for p_ in (T / "store/a").glob("*.json"): p_.unlink()
same_status = work("in progress", 20)                                           # the very same status text on three items of one mover
for i in (1, 2, 3): put(i, act=90, work=same_status)
run_on("home-peer", f"Build the thing for {BID(1)}", "Work only in the worktree; open one pull request.")
got17 = tick()
check("17 one mover with three items, each with a status in progress, one subagent running whose brief names the first: all three are owed a line", got17 == ["a1", "a2", "a3"], got17)
check("17 only the item the subagent is tied to reads verified (a subagent is running on it), and it is stamped as the item's last activity",
      lines(1)[0]["text"] == f"Audit {hm(now0)}: verified a subagent is running on it" + HR.LIVE_ONLY and lines(1)[0]["kind"] == "audit" and mt(1)["last_activity"]["what"] == "audit verified a subagent is running on it", (lines(1), mt(1).get("last_activity")))
check("17 …the other two read idle, nothing verified, though they carry the same status in progress and the mover's pane is busy: marked idle (kind audit_idle, so part F hands them on) and not stamped",
      all(lines(i)[0]["text"].startswith(f"Audit {hm(now0)}: idle, nothing verified") and lines(i)[0]["kind"] == "audit_idle" and HR.idle_marked(mt(i)) and "last_activity" not in mt(i) for i in (2, 3)), [lines(i) for i in (2, 3)])
# what ties, and what does not
for p_ in (T / "store/a").glob("*.json"): p_.unlink()
clean_pane(); panes["home-peer"] = "busy"
for i in (1, 2, 3, 4, 5, 6, 7): put(i, act=90)
ANCH.update({"a2": {"acme/widgets#160"}, "a3": {"acme/widgets#161"}, "a4": {"acme/widgets#160", "acme/widgets#7"}})
run_on("home-peer", "Move the update writes", f"Goal: PR 160 in {WI} (branch moves-the-writes). Run the suites and push.")
run_on("home-peer", "Fix the row", f"see {BID(12)} and {BID(15)}, and {WI}/pull/161 for the row")
got17b = tick()
tied17 = {i: lines(i)[0]["text"].endswith("a subagent is running on it" + HR.LIVE_ONLY) for i in range(1, 8)}
check("17 a subagent names a pull request anchored to the item (`PR 160`, in the item's own repository): items 2 and 4 are tied; the pull request's URL (161) ties item 3; item 1, which no brief names, and the items no anchor reaches are idle",
      tied17 == {1: False, 2: True, 3: True, 4: True, 5: False, 6: False, 7: False} and all(lines(i)[0]["kind"] == "audit_idle" for i in (1, 5, 6, 7)), (tied17, [lines(i)[0]["text"] for i in range(1, 8)]))
clean_pane(); panes["home-peer"] = "busy"; panes["home-peer2"] = "busy"
for p_ in (T / "store/a").glob("*.json"): p_.unlink()
for i in (1, 12, 13): put(i, act=90)
put(8, mover="home-peer2", act=90); put(9, mover="home-peer2", act=90)
ANCH.update({"a1": {"acme/widgets#40"}, "a12": {"other/repo#40"}})
run_on("home-peer", f"Fix {BID(12)}", f"{BID(123)} is the follow-up; PR 400 in {WI} is another one, #4 and PR 4 are not it")
run_on("home-peer2", f"Fix {BID(1)}")
tick()
tied17b = {i: lines(i)[0]["text"].endswith("a subagent is running on it" + HR.LIVE_ONLY) for i in (1, 12, 13, 8, 9)}
check("17 an id is named whole (board 12 is not 1, 13 or 123), another mover's subagent ties nothing of this mover's (home-peer2's brief names item 1, which is home-peer's), a pull request number alone is not a bare `#4` or another number, and a pull request of another repository with the same number ties nothing",
      tied17b == {1: False, 12: True, 13: False, 8: False, 9: False}, (tied17b, [lines(i)[0]["text"] for i in (1, 12, 13, 8, 9)]))
# the description alone, a subagent that cannot be read, and no view of subagents at all
clean_pane(); panes["home-peer2"] = "idle"
for p_ in (T / "store/a").glob("*.json"): p_.unlink()
put(1, mover="home-peer2", act=90); put(2, mover="home-peer2", act=90); put(3, mover="home-peer2", act=90); put(4, mover="home-peer2", act=90)
run_on("home-peer2", f"{BID(1)}")                                                    # its description is the item's id and nothing else
tick()
check("17 a subagent whose description is the item's id and nothing else is tied to it", lines(1)[0]["kind"] == "audit" and all(lines(i)[0]["kind"] == "audit_idle" for i in (2, 3, 4)), [lines(i) for i in (1, 2, 3, 4)])
for p_ in (T / "store/a").glob("*.json"): p_.unlink()
put(1, mover="home-peer2", act=90); put(2, mover="home-peer2", act=90)
def boom_subs(who): raise OSError("transcript unreadable")
with _Err() as e17: got17c = tick(subagents=boom_subs)
check("17 a subagent view that cannot be read fails safe: a line is written, it reads UNKNOWN (kind audit_unknown, not audit_idle), says the subagents could not be read, stamps nothing, and the item is not idle-marked",
      got17c == ["a1", "a2"] and all(lines(i)[0]["kind"] == "audit_unknown" and "could not be read" in lines(i)[0]["text"] and not HR.idle_marked(mt(i)) and "last_activity" not in mt(i) for i in (1, 2)), (got17c, [lines(i) for i in (1, 2)]))
for i in (1, 2): put(i, mover="home-peer2", act=90)
def gone_subs(who): raise RuntimeError("the agent's state is unknown: no live pane of this session on this box")      # the sender's words for a session whose pane runs a shell with no claude (audit/agent_state.py state_of)
with _Err() as e17g: tick(subagents=gone_subs)
check("17 a mover whose pane runs a shell with no claude (the sender found no live pane of the session) reads unknown like any unread mover, but the line says claude exited at a shell prompt and that sala's bare-pane revive restarts it, not 'could not be read'",
      all(lines(i)[0]["kind"] == "audit_unknown" and lines(i)[0]["text"].endswith("claude exited at a shell prompt; sala's bare-pane revive restarts it within about 6 minutes, nothing verified") and "could not be read" not in lines(i)[0]["text"] and lines(i)[0].get("unread") for i in (1, 2)), [lines(i) for i in (1, 2)])
for i in (1, 2): put(i, mover="home-peer2", act=90)
tick(subagents=lambda who: [{"id": "x", "text": "", "at": 0.0, "unreadable": True}])
check("17 a subagent entry the sender could not read (listed running with no words) ties to nothing: the mover's items read unknown, not idle", all(lines(i)[0]["kind"] == "audit_unknown" for i in (1, 2)), [lines(i) for i in (1, 2)])
for p_ in (T / "store/a").glob("*.json"): p_.unlink()
put(1, mover="home-peer2", act=90, work=work("in progress", 20, agent="home-peer2"))
tick(subagents=lambda who: [])
check("17 no subagent running, only a status in progress on the item: idle (the status is the mover's claim, not read)", lines(1)[0]["kind"] == "audit_idle", lines(1))

# the busy pane counts only for a mover's one item on an agent
clean_pane(); panes["home-peer"] = "busy"; panes["home-peer2"] = "busy"; panes["team-back"] = "busy"
for p_ in (T / "store/a").glob("*.json"): p_.unlink()
put(1, act=90); put(2, act=90)                                                       # home-peer: two items on an agent
put(3, mover="home-peer2", act=90); put(4, mover="home-peer2", act=90, hold=True, wake=time.strftime("%Y-%m-%dT%H:%M", time.gmtime(now0 + 9 * H + 4 * H)))     # home-peer2: one on an agent, one held
put(5, mover="team-back", act=90); put(6, mover="team-back", act=90, status="completed", outcome="done")      # team-back: one on an agent, one closed
tick()
check("17 a busy pane verifies an item only when it is the mover's one item on an agent: a mover with two says nothing of either, one whose other item is held or closed has its one item verified",
      [lines(i)[0]["kind"] if lines(i) else None for i in (1, 2, 3, 5)] == ["audit_idle", "audit_idle", "audit", "audit"] and lines(4) == [] and lines(6) == [], [lines(i) for i in range(1, 7)])

check("17 the pure tie: the id whole, a pull request by its URL or `PR n`/`#n` for the repository it is anchored in, never another number, another repository or a longer id; no text and no keys tie nothing",
      TIE.names_item(f"x {BID(1)}.", BID(1)) and TIE.names_item(f"X {BID(1).upper()}", BID(1)) and not TIE.names_item(BID(12), BID(1)) and not TIE.names_item("x" + BID(1), BID(1)) and not TIE.names_item("x" + BID(1), BID(1))
      and TIE.names_item("see PR 160", BID(9), ["acme/widgets#160"]) and TIE.names_item("see #160", BID(9), ["acme/widgets#160"]) and TIE.names_item(f"{WI}/pull/160", BID(9), ["Acme/Widgets#160"]) and not TIE.names_item("see PR 1600", BID(9), ["acme/widgets#160"])
      and not TIE.names_item("https://github.com/other/repo/pull/160", BID(9), ["acme/widgets#160"]) and not TIE.names_item("", BID(1), ["acme/widgets#160"]) and not TIE.names_item("PR 160", "", []) and TIE.tied([{"text": f"a {BID(1)}"}], BID(1)) and not TIE.tied([], BID(1)) and not TIE.tied(None, BID(1)))
# what the other passes still read from the pane registry and the fleet's heartbeat index (the audit's busy or idle no longer does: it asks the agent-state snapshot, tests/agent_state_scenario.py)
import uuid as _uuid
from stackshot.fleet import fleet as FL, sessions_registry as SR
SID = str(_uuid.UUID("00000000-0000-4000-8000-0000000000aa"))
sess_dir = T / "home/.claude/sessions"
row_path = sess_dir / f"{os.getpid()}.json"
OTHER_ROW = {"sess-z9": {"machine": "b", "name": "home-stew", "seen": "2026-01-01T00:00:00Z"}}      # a whole fleet index that holds no row of the mover (neutral fixture ids)
def registry(status="busy", sid=SID, kind="interactive", name="home-peer"): row_path.write_text(json.dumps({"pid": os.getpid(), "sessionId": sid, "kind": kind, "name": name, "status": status, "statusUpdatedAt": int(now0 * 1000), "updatedAt": int(now0 * 1000)}))
try:
    # the real index: a machine whose sessions.json is torn or absent is listed, and the index says so
    (T / "fleet/b").mkdir(exist_ok=True); (T / "fleet/b/machine.json").write_text(json.dumps({"letter": "b", "fleet": "otherbox", "claude": "1.0.0"}))
    (T / "fleet/b/sessions.json").write_text("{torn")
    got_torn = (FL.sessions_unreadable(), REAL_SR_INDEX().unreadable)
    (T / "fleet/b/sessions.json").unlink(); got_absent = FL.sessions_unreadable()
    (T / "fleet/b/sessions.json").write_text("[]"); got_list = FL.sessions_unreadable()
    (T / "fleet/b/sessions.json").write_text(json.dumps({"sess-b1": {"name": "home-peer", "machine": "b"}})); got_ok = (FL.sessions_unreadable(), REAL_SR_INDEX().unreadable)
    for f_ in (T / "fleet/b").glob("*.json"): f_.unlink()
    (T / "fleet/b").rmdir()
    check("21 the fleet index lists the machines whose sessions.json is torn, absent or not an object (`.unreadable`), and none when every machine's file reads", got_torn == (["b"], ["b"]) and got_absent == ["b"] and got_list == ["b"] and got_ok == ([], []), (got_torn, got_absent, got_list, got_ok))
    # a lookup by a session ID beside the name lookups: the mover is named by an id (a transcript id, a heartbeat id), not by its name
    registry("busy", name="home-other"); by_tid = handoff_svc.handoff_pane_row(SID, OTHER_ROW)
    by_name_miss = handoff_svc.handoff_pane_row("home-peer", OTHER_ROW)
    check("21 a pane's registry row is found by its session id when the mover is named by it (the row's own name is another), and not by a name that is none of its names", by_tid is not None and by_tid[1]["sessionId"] == SID and by_name_miss is None, (by_tid, by_name_miss))
    registry("busy", sid="sess-a1", name="home-other")
    by_fixture_id = handoff_svc.handoff_pane_row("sess-a1", OTHER_ROW); other_id = handoff_svc.handoff_pane_row("sess-a2", OTHER_ROW)
    check("21 …a neutral id (sess-a1) matches the row that carries it as its session id, another id (sess-a2) matches nothing", by_fixture_id is not None and by_fixture_id[1]["sessionId"] == "sess-a1" and other_id is None and handoff_svc.handoff_registered("sess-a1", OTHER_ROW) and not handoff_svc.handoff_registered("sess-a2", OTHER_ROW), (by_fixture_id, other_id))
finally:
    row_path.unlink(missing_ok=True)

# ================================================================ 18. the row never reads "idle over 1 h" between two lines; the record never goes backwards
clean_pane(); panes["team-back"] = "busy"
for p_ in (T / "store/a").glob("*.json"): p_.unlink()
rng18 = random.Random(11)
put(1, mover="team-back", act=90)
t_ = now0; landed = []
while t_ <= now0 + 24 * H:
    at_ = t_ + rng18.uniform(0, 68)                                  # the ten-minute set runs in the first paced round after the tenth minute (up to a minute late) and reads its clock a few seconds late
    if tick(at_): landed.append(at_)
    t_ += 10 * MIN
gaps18 = [b_ - a_ for a_, b_ in zip(landed, landed[1:])]
check("18 on the ten-minute grid with a late round and jitter, the next line lands 50 minutes on and never later than 51 minutes 10 seconds after the last (the true bound is 50 minutes plus the difference of two lateness values, at most 68 seconds; an hour would turn the row red)", len(landed) > 20 and max(gaps18) <= 50 * MIN + 70 and max(gaps18) < 55 * MIN and min(gaps18) >= 45 * MIN, (max(gaps18), min(gaps18), len(landed)))
worst = max(gaps18)
i_worst = gaps18.index(worst)
d18 = rd(1); d18["metadata"]["last_activity"] = {"at": landed[i_worst], "kind": "audit", "what": "audit verified the mover's pane is in a turn"}; (T / "store/a/1.json").write_text(json.dumps(d18))
row18 = parts("a1", landed[i_worst] + worst - 0.5)                    # the row an instant before the next line lands: the longest it ever shows one line's time
check("18 …the row read at that worst landing time (through act_parts and band) is not red: it is amber at most, and carries the audit's time", row18 is not None and 'data-b="bad"' not in row18[0] and 'data-b="bad"' not in row18[1] and LA.band(worst) != LA.BAD and 'data-b="warn"' in row18[1], (worst, row18))
check("18 …and the old gap would have shown it: a line landing an hour and a tick-jitter after the last is red", LA.band(H + 8) == LA.BAD and LA.band(H) == LA.WARN)

# a stamp never moves the record to an earlier time
TIME_ = 1.0e9
ahead = {"status": "open", "metadata": {"last_activity": {"at": now0 + 20 * MIN, "kind": "comment", "what": "comment on #5"}}}
line_ok = {"kind": "audit", "verified": ["the mover's pane is in a turn"], "recorded": []}
check("18 a stored record dated ahead of the clock by less than the skew (a clock stepped back, an event dated just ahead) stays: the audit line at an earlier time does not replace it", HR.stamp(ahead, line_ok, now0) is False and ahead["metadata"]["last_activity"]["kind"] == "comment" and ahead["metadata"]["last_activity"]["at"] == now0 + 20 * MIN, ahead)
far = {"status": "open", "metadata": {"last_activity": {"at": now0 + 5 * H, "kind": "comment", "what": "comment on #5"}}}
check("18 …a record dated further ahead than the skew is no record (a clock that jumped once): the line replaces it, as every signal does", HR.stamp(far, line_ok, now0) is True and far["metadata"]["last_activity"]["kind"] == "audit" and far["metadata"]["last_activity"]["at"] == now0, far)
older = {"status": "open", "metadata": {"last_activity": {"at": now0 - 5 * MIN, "kind": "comment", "what": "comment on #5"}}}
same_t = {"status": "open", "metadata": {"last_activity": {"at": now0, "kind": "comment", "what": "comment on #5"}}}
check("18 an older record is replaced by the line, a record at the very time of the line is kept (strictly later wins), and an idle line or no line changes nothing",
      HR.stamp(older, line_ok, now0) is True and older["metadata"]["last_activity"]["kind"] == "audit" and HR.stamp(same_t, line_ok, now0) is False and same_t["metadata"]["last_activity"]["kind"] == "comment"
      and HR.stamp({"status": "open", "metadata": {}}, {"kind": "audit_idle", "verified": ["x"], "recorded": []}, now0) is False and HR.stamp({"status": "open", "metadata": {}}, None, now0) is False)
clean_pane(); panes["team-back"] = "busy"
for p_ in (T / "store/a").glob("*.json"): p_.unlink()
put(1, mover="team-back", act=90, last_activity={"at": now0 + 20 * MIN, "kind": "comment", "what": "comment on #5"})
tick()
check("18 through the tick: a line written while the item's record stands 20 minutes ahead is written and the record stays as it was", len(lines(1)) == 1 and lines(1)[0]["kind"] == "audit" and mt(1)["last_activity"] == {"at": now0 + 20 * MIN, "kind": "comment", "what": "comment on #5"}, (lines(1), mt(1).get("last_activity")))
put(2, mover="team-back", act=90); put(1, mover="home-peer2", act=90); panes["home-peer2"] = "busy"
tick(now0 + 2 * H); stamped2 = mt(1)["last_activity"]
tick(now0 + 2 * H - 30 * MIN)                                        # the clock stepped back half an hour: the line is not owed (it is within 45 minutes of the last), and nothing moves the record back
tick(now0 + 2 * H + 3 * H)
check("18 a clock stepped back never moves the record to an earlier time: the stamp of the later line stays through passes at earlier clocks", stamped2["at"] == now0 + 2 * H and mt(1)["last_activity"]["at"] >= stamped2["at"], (stamped2, mt(1).get("last_activity")))

# ================================================================ 19. a subagent tied to no item leaves the mover's items unknown, not idle (and not handed on); a front agent's busy pane still verifies
from stackshot.audit import hand_idle as HI
def handed_on(now_):
    items_ = {f"a{i}": rd(i) for i in range(1, 12) if (T / f"store/a/{i}.json").exists()}
    return [g for g, _r in HI.due_all(items_, now_, lambda who, project: telling.front_keeper(who, project)[0])]
clean_pane(); panes["home-peer"] = "busy"
for p_ in (T / "store/a").glob("*.json"): p_.unlink()
for i in (1, 2, 3): put(i, act=90)
run_on("home-peer", "Build part D", "Goal: build it in the worktree and open a pull request. Nothing here names an item.")
tick()
check("19 one subagent that names nothing and three items on the mover: all three read unknown (a subagent of the mover is running, not tied to an item), none is idle-marked, none is stamped",
      all(lines(i)[0]["kind"] == "audit_unknown" and lines(i)[0]["text"] == f"Audit {hm(now0)}: a subagent of the mover is running, not tied to an item, nothing verified" and not HR.idle_marked(mt(i)) and "last_activity" not in mt(i) for i in (1, 2, 3)), [lines(i) for i in (1, 2, 3)])
check("19 …none is handed on: the hand-over reads audit_idle alone (the control below is handed on)", handed_on(now0 + 60) == [], handed_on(now0 + 60))
check("19 the unknown line is a line like the others: it is the newest line (the next one is owed 45 minutes on), and the log keeps it as audit_unknown", HR.last_line(mt(1))["kind"] == "audit_unknown" and tick(now0 + 30 * MIN) == [] and "a1" in tick(now0 + 45 * MIN))
# (b) the live case: one subagent tied to the first item, two other items of the mover
clean_pane(); panes["home-peer"] = "busy"
for p_ in (T / "store/a").glob("*.json"): p_.unlink()
for i in (1, 2, 3): put(i, act=90, **({"work": work("in progress", 20)} if i == 1 else {}))      # only the first is started: an item the mover started is not handed on (hand_idle.started_reason)
run_on("home-peer", f"Build {BID(1)}: the thing")
tick()
check("19 one subagent tied to the first of three items: the first reads verified, the other two idle, are idle-marked and are handed on",
      lines(1)[0]["kind"] == "audit" and all(lines(i)[0]["kind"] == "audit_idle" and HR.idle_marked(mt(i)) for i in (2, 3)) and sorted(handed_on(now0 + 60)) == ["a2", "a3"], ([lines(i) for i in (1, 2, 3)], handed_on(now0 + 60)))
# two subagents, one tied and one naming nothing: an untied item is unknown (it may be what the second builds)
clean_pane(); panes["home-peer"] = "busy"
for p_ in (T / "store/a").glob("*.json"): p_.unlink()
for i in (1, 2): put(i, act=90)
run_on("home-peer", f"Build {BID(1)}"); run_on("home-peer", "Build part D")
tick()
check("19 two subagents, one tied to the first item and one naming nothing: the first is verified, the second unknown", lines(1)[0]["kind"] == "audit" and lines(2)[0]["kind"] == "audit_unknown", [lines(1), lines(2)])
# a subagent tied to an item of the mover's that is on hold: it is tied to an item, so the mover's other item is idle
clean_pane(); panes["home-peer"] = "busy"
for p_ in (T / "store/a").glob("*.json"): p_.unlink()
put(1, act=90); put(3, act=90); put(2, act=90, hold=True, wake=time.strftime("%Y-%m-%dT%H:%M", time.gmtime(now0 + 9 * H + 4 * H)))
run_on("home-peer", f"Build {BID(2)}")
tick()
check("19 a subagent tied to another item of the mover's (here one on hold) is tied to an item: the two due items read idle, as built", lines(1)[0]["kind"] == "audit_idle" and lines(3)[0]["kind"] == "audit_idle" and lines(2) == [], [lines(1), lines(2), lines(3)])
# front agent: its busy pane still verifies every item, so no stream of idle lines
clean_pane(); panes["home-front"] = "busy"; panes["team-back"] = "busy"
for p_ in (T / "store/a").glob("*.json"): p_.unlink()
for i in (1, 2, 3): put(i, mover="home-front", act=90)
for i in (4, 5, 6): put(i, mover="team-back", act=90)
tick()
check("19 a front agent with three items on an agent and its pane in a turn: each is verified by the pane (the old phrase, live state only), none is idle; a back agent with three (the control) reads all three idle",
      all(lines(i)[0]["kind"] == "audit" and lines(i)[0]["text"] == f"Audit {hm(now0)}: verified the mover's pane is in a turn" + HR.LIVE_ONLY for i in (1, 2, 3)) and all(lines(i)[0]["kind"] == "audit_idle" for i in (4, 5, 6)), [lines(i) for i in range(1, 7)])
check("19 …the front agent's items are never handed on either way, and the back agent's three are", sorted(handed_on(now0 + 60)) == ["a4", "a5", "a6"], handed_on(now0 + 60))
panes["home-front"] = "idle"
for i in (1, 2, 3): put(i, mover="home-front", act=90)
tick(now0 + 3 * H)
check("19 a front agent whose pane is not in a turn reads idle as before (nothing to verify), and still is not handed on", all(lines(i)[-1]["kind"] == "audit_idle" for i in (1, 2, 3)) and not any(g in handed_on(now0 + 3 * H + 60) for g in ("a1", "a2", "a3")), [lines(i) for i in (1, 2, 3)])
# ================================================================ 20. the tie by description first; a front test that raises
check("20 the tie reads the DESCRIPTION first: a description that names an item ties to it alone; a brief that only mentions another item ('a follow-up of item 1') does not tie when the description names one; a description that names none lets the brief decide",
      TIE.tied_to({"description": f"Build {BID(2)}", "brief": f"A follow-up of {BID(1)}"}, {"a1": (BID(1), ()), "a2": (BID(2), ())}) == {"a2"}
      and TIE.tied_to({"description": "Build part D", "brief": f"A follow-up of {BID(1)}"}, {"a1": (BID(1), ()), "a2": (BID(2), ())}) == {"a1"}
      and TIE.tied_to({"description": "Build part D", "brief": "nothing here"}, {"a1": (BID(1), ())}) == set()
      and TIE.tied_to({"text": f"Build {BID(2)}"}, {"a2": (BID(2), ())}) == {"a2"}, "pure")
check("20 …and one candidate alone: a description that names it ties, one that names none of the candidates lets the brief decide (the audit offers every item of the mover as a candidate, so a description naming one of them wins over a brief that mentions another)",
      TIE.tied([{"description": f"Build {BID(1)}", "brief": "x"}], BID(1)) is True and TIE.tied([{"description": "Build part D", "brief": f"a follow-up of {BID(1)}"}], BID(1)) is True and TIE.tied([{"description": "Build part D", "brief": "x"}], BID(1)) is False, "single")
check("20 a description that names an item of ANOTHER mover (not a candidate) while the brief names one of this mover's items still ties by the brief: a known limit, pinned (a false verified, never a false idle); a description naming two of the mover's items ties both",
      TIE.tied_to({"description": f"Build {BID(9)}", "brief": f"a follow-up of {BID(1)}"}, {"a1": (BID(1), ()), "a2": (BID(2), ())}) == {"a1"}
      and TIE.tied_to({"description": f"Build {BID(1)} and {BID(2)}", "brief": f"{BID(3)}"}, {"a1": (BID(1), ()), "a2": (BID(2), ()), "a3": (BID(3), ())}) == {"a1", "a2"}, "limit")
clean_pane(); panes["home-peer"] = "busy"
for p_ in (T / "store/a").glob("*.json"): p_.unlink()
put(1, act=90); put(2, act=90)
SUBS.setdefault("home-peer", []).append({"id": "f1", "description": f"Build {BID(2)}", "brief": f"a follow-up of {BID(1)}", "text": f"Build {BID(2)}\na follow-up of {BID(1)}", "at": now0 - 60})
tick()
check("20 through the audit: a subagent whose description names item 2 and whose brief mentions item 1 verifies item 2, and item 1 reads idle (tied to another item), not verified by a mention",
      lines(2)[0]["kind"] == "audit" and lines(1)[0]["kind"] == "audit_idle", [lines(1), lines(2)])


# a front-agent test that raises reads as front: the busy pane verifies each item and nothing is handed on, never an error out of the audit
clean_pane(); panes["home-peer"] = "busy"
for p_ in (T / "store/a").glob("*.json"): p_.unlink()
for i in (1, 2, 3): put(i, act=90)
env20 = audit_ticks_svc._silence_env()
class RaisingFront:
    def __getattr__(self, n): return getattr(env20, n)
    def is_front(self, who, project): raise RuntimeError("keeper lookup failed")
    def is_front_or_unread(self, who, project): raise RuntimeError("keeper lookup failed")
with _Err() as e20: got20f = tick(env=RaisingFront())
check("20 a front test that raises reads as front, not as an error out of the pass: three items on a busy pane are each verified by it (the front rule), none idle, and the pass wrote its lines",
      got20f == ["a1", "a2", "a3"] and all(lines(i)[0]["kind"] == "audit" for i in (1, 2, 3)), (got20f, [lines(i) for i in (1, 2, 3)], e20.text[-300:]))

# ================================================================ 22. a role map that cannot be read reads as front, never as a builder
from stackshot.audit import audit_run as AR
reg_path = T / "store/projects.json"; reg_text = reg_path.read_text(encoding="utf-8")
def two_items_busy():
    clean_pane(); panes["team-back"] = "busy"
    for p_ in (T / "store/a").glob("*.json"): p_.unlink()
    put(1, mover="team-back", act=90); put(2, mover="team-back", act=90)
try:
    sane = (telling.front_keeper("team-back", "projects/alpha"), telling.front_keeper("team-back", "projects/alpha", unread_front=True), telling.front_keeper("home-front", "projects/alpha", unread_front=True)[0])
    two_items_busy(); tick(); k_read = [lines(i)[0]["kind"] for i in (1, 2)]
    reg_path.write_text("{torn", encoding="utf-8")
    torn = (telling.front_keeper("team-back", "projects/alpha"), telling.front_keeper("team-back", "projects/alpha", unread_front=True))
    env_t = audit_ticks_svc._silence_env()
    torn_env = (env_t.is_front("team-back", "projects/alpha"), env_t.is_front_or_unread("team-back", "projects/alpha"), AR.Env(roles={}).is_front_or_unread("team-back", "projects/alpha"))
    two_items_busy(); tick(); k_torn = [lines(i)[0]["kind"] for i in (1, 2)]; ids_torn = [HR.idle_marked(mt(i)) for i in (1, 2)]
finally:
    reg_path.write_text(reg_text, encoding="utf-8")
check("22 a readable role map answers as before (a background agent is no front agent, the front agent is one), with or without the unread-is-front mode", sane == ((False, ""), (False, ""), True), sane)
check("22 a project registry that cannot be read (its file torn) reads the mover as no front agent by the plain test and as FRONT by the hourly's (`unread_front`, Env.is_front_or_unread); an Env given a role map of its own is read as given",
      torn == ((False, ""), (True, "")) and torn_env == (False, True, False), (torn, torn_env))
check("22 …through the audit: a background agent with two items and a busy pane reads each idle with the registry readable (the pane says nothing of either), and each verified by its pane, none idle-marked, with the registry unreadable",
      k_read == ["audit_idle", "audit_idle"] and k_torn == ["audit", "audit"] and ids_torn == [False, False], (k_read, k_torn, ids_torn))

# ================================================================ 23. a pull request number written alone is the item's own repository's
A_, B_ = ("acme/widgets#5", "other/repo#5")
cand = {"a1": (BID(1), (A_,)), "a2": (BID(2), (B_,))}
t_both = TIE.tied_to({"description": "Build PR 5", "brief": ""}, cand)
t_url_b = TIE.tied_to({"description": "Build https://github.com/other/repo/pull/5", "brief": ""}, cand)
t_full_a = TIE.tied_to({"description": "Build acme/widgets#5", "brief": ""}, cand)
t_url_then_bare = TIE.tied_to({"description": "Build PR 5 (https://github.com/other/repo/pull/5)", "brief": ""}, cand)
t_alone = (TIE.tied_to({"description": "Build PR 5", "brief": ""}, {"a1": (BID(1), (A_,))}), TIE.tied_to({"description": "Build #5", "brief": ""}, {"a1": (BID(1), (A_,)), "a2": (BID(2), ("other/repo#6",))}))
check("23 `PR 5` written alone ties neither of two items anchored to pull request 5 of two repositories; the URL or `owner/repo#n` tells them apart; a bare number with the URL of the other repository's pull request beside it is that one's",
      t_both == set() and t_url_b == {"a2"} and t_full_a == {"a1"} and t_url_then_bare == {"a2"}, (t_both, t_url_b, t_full_a, t_url_then_bare))
check("23 …a bare number still ties the one item anchored to it (and a number the other item does not share), as before",
      t_alone == ({"a1"}, {"a1"}), t_alone)
check("23 …names_item: a number whose pull request the text gives by URL in another repository is not the item's, and `owner/repo#n` written out is, in the item's own repository only",
      not TIE.names_item("PR 160 https://github.com/other/repo/pull/160", BID(9), ["acme/widgets#160"]) and TIE.names_item("PR 160 https://github.com/acme/widgets/pull/160", BID(9), ["acme/widgets#160"])
      and TIE.names_item("see acme/widgets#160", BID(9), ["acme/widgets#160"]) and not TIE.names_item("see other/repo#160", BID(9), ["acme/widgets#160"]) and not TIE.names_item("see acme/widgets#1600", BID(9), ["acme/widgets#160"])
      and not TIE.names_item("PR 160", BID(9), ["acme/widgets#160"], ["acme/widgets#160"]) and TIE.names_item("PR 160 acme/widgets#160", BID(9), ["acme/widgets#160"], ["acme/widgets#160"]))
clean_pane()
for p_ in (T / "store/a").glob("*.json"): p_.unlink()
panes["home-peer2"] = "idle"
put(1, mover="home-peer2", act=90); put(2, mover="home-peer2", act=90)
ANCH["a1"] = [A_]; ANCH["a2"] = [B_]
run_on("home-peer2", "Build PR 5")
tick(); k_amb = [lines(i)[0]["kind"] for i in (1, 2)]
for p_ in (T / "store/a").glob("*.json"): p_.unlink()
put(1, mover="home-peer2", act=90); put(2, mover="home-peer2", act=90); SUBS.clear(); run_on("home-peer2", "Build https://github.com/acme/widgets/pull/5")
tick(); k_url = [lines(i)[0]["kind"] for i in (1, 2)]
check("23 …through the audit: a subagent whose brief says `PR 5` while two of the mover's items are anchored to pull request 5 of two repositories leaves both UNKNOWN (not idle, not handed on); with the URL of one of them only that item is verified and the other reads idle",
      k_amb == ["audit_unknown", "audit_unknown"] and k_url == ["audit", "audit_idle"], (k_amb, k_url))


# ================================================================ 24. a mover's status write with new text is the hourly update
from stackshot.service import writes as WR24
WR24.time = CLK      # the save stamps from the server's own (fake) clock
def tagged(text, state="in progress", ts=0.0, who="home-peer"):
    """The mover's one open step, with a status line (its tag) when `text` is given."""
    st = {"text": f"{who}: do the thing", "status": "open", "by": who, "at": 0}
    if text: st["tag"] = {"text": text, "state": state, "ts": ts}
    return st
def save24(i, at, mutate, writer="home-peer", **kw):
    """A real save of item `i` by `writer` at the fake time `at`, `mutate` changing the loaded item's metadata first."""
    d_ = _service_store._load(f"a{i}"); mutate(d_["metadata"]); CLK.t = at
    try: WR24.save(f"a{i}", d_, writer=writer, **kw)
    finally: CLK.t = None
def status_of(i, text, state="in progress", ts=0.0, who="home-peer"): return lambda m: m.update(steps=[tagged(text, state, ts, who)])
def rec24(i): return mt(i).get("last_activity")
clean_pane()
for p_ in (T / "store/a").glob("*.json"): p_.unlink()
for i_ in (1, 2, 3, 4, 5): put(i_, mover="home-peer", act=90, steps=[tagged(None)])
T0 = now0 - 30 * MIN
save24(1, T0, status_of(1, "building the fix", ts=T0))
check("24 the mover's first status line is an update: the record is kind update at the save's time, the words the text itself; the activity clock moved too",
      rec24(1) == {"at": T0, "kind": "update", "what": "building the fix"} and rd(1)["activity"] == T0, (rec24(1), rd(1).get("activity")))
a24 = parts("a1", T0 + 2 * MIN)
check("24 …the On agent row reads it as an audit line's: active, the age <1m, `Last: building the fix at hh:mm`", a24 is not None and 'data-b="ok"' in a24[1] and ">active<" in a24[1] and last_words(a24[1]) == f"Last: building the fix at {hm(T0)}", a24)
save24(1, T0 + 10 * MIN, status_of(1, "tests pass, opening the PR", ts=T0 + 10 * MIN))
check("24 a second, different text is the newer update", rec24(1) == {"at": T0 + 10 * MIN, "kind": "update", "what": "tests pass, opening the PR"}, rec24(1))
save24(1, T0 + 20 * MIN, status_of(1, "  TESTS pass,   opening the PR ", ts=T0 + 10 * MIN))
check("24 the same text again (case and spacing aside) is no update: the record keeps its time, and the save still moved the activity clock", rec24(1) == {"at": T0 + 10 * MIN, "kind": "update", "what": "tests pass, opening the PR"} and rd(1)["activity"] == T0 + 20 * MIN, (rec24(1), rd(1).get("activity")))
save24(1, T0 + 22 * MIN, lambda m: m.update(steps=[tagged("tests pass, opening the PR", "done", T0 + 22 * MIN)]))
check("24 …nor is the same text moved to another state: only the words count", rec24(1)["at"] == T0 + 10 * MIN, rec24(1))
save24(1, T0 + 24 * MIN, lambda m: m.update(steps=[tagged(None)]))
check("24 …nor a cleared status line", rec24(1)["at"] == T0 + 10 * MIN, rec24(1))
# a write by anyone but the mover
save24(2, T0, status_of(2, "building the fix", ts=T0), writer="home-front")
save24(2, T0 + MIN, status_of(2, "somebody else's words", ts=T0 + MIN), writer="home-peer2")
save24(2, T0 + 2 * MIN, status_of(2, "the owner's words", ts=T0 + 2 * MIN), writer="", author=("Oliver", "board"))
save24(2, T0 + 3 * MIN, status_of(2, "a bookkeeping save", ts=T0 + 3 * MIN), writer="")
save24(2, T0 + 4 * MIN, status_of(2, "the audit's own write", ts=T0 + 4 * MIN), writer=_core_instance.NAME)
check("24 a status written by someone who is not the item's mover (a front agent, another session, the owner's answer, the server's own save, the audit's writer) is no update: the item has no record", rec24(2) is None, rec24(2))
save24(3, T0, status_of(3, "by the session id", ts=T0), writer=U["home-peer"])
check("24 the mover writing under its session id (not its name) is the mover", rec24(3) == {"at": T0, "kind": "update", "what": "by the session id"}, rec24(3))
save24(4, T0, lambda m: m.update(steps=[tagged("building the fix", ts=T0), {"text": "home-peer: second", "status": "open", "by": "home-peer", "at": 0}]), writer="home-peer")
save24(4, T0 + 5 * MIN, lambda m: m.update(steps=[{**tagged("building the fix", ts=T0), "text": "home-peer: do the thing, reworded"}, {"text": "home-peer: second", "status": "open", "by": "home-peer", "at": 0}]), writer="home-peer")
check("24 a step reworded with its status line kept is no update (the text is one the session already had)", rec24(4) == {"at": T0, "kind": "update", "what": "building the fix"}, rec24(4))
# the audit's own line still stamps, and the newest wins
clean_pane(); panes["home-peer"] = "busy"
for p_ in (T / "store/a").glob("*.json"): p_.unlink()      # the mover's one item on an agent, so its busy pane verifies it
put(5, mover="home-peer", act=90, steps=[tagged(None)])
save24(5, now0 - 70 * MIN, status_of(5, "an hour ago", ts=now0 - 70 * MIN))
d5 = rd(5); d5["activity"] = now0 - 90 * MIN; wr5 = (T / "store/a/5.json"); wr5.write_text(json.dumps(d5))      # the hour's silence is the item's, whatever the save above moved
got24 = tick()
check("24 the audit's own line still stamps (kind audit, its words) over an older update, and the update's own text is no longer the record", got24 == ["a5"] and rec24(5) == {"at": now0, "kind": "audit", "what": "audit verified the mover's pane is in a turn"} and lines(5)[0]["kind"] == "audit", (got24, rec24(5), lines(5)))
save24(5, now0 + 5 * MIN, status_of(5, "back at it", ts=now0 + 5 * MIN))
check("24 …and a later mover's update is newer than the audit line: newest wins both ways", rec24(5) == {"at": now0 + 5 * MIN, "kind": "update", "what": "back at it"}, rec24(5))
# the hourly clock: an update resets it as the audit line does
clean_pane(); panes["home-peer"] = "idle"
for p_ in (T / "store/a").glob("*.json"): p_.unlink()
put(6, mover="home-peer", act=90, steps=[tagged(None)])
save24(6, now0 - 5 * MIN, status_of(6, "still going", ts=now0 - 5 * MIN))
check("24 an item whose mover wrote new text 5 minutes ago is not owed a line (the update is the hourly update), the row reads its words and an age under an hour",
      tick() == [] and lines(6) == [] and last_words(parts("a6", now0)[1]) == f"Last: still going at {hm(now0 - 5 * MIN)}" and 'data-b="ok"' in parts("a6", now0)[1], parts("a6", now0))
check("24 …an hour after the write (56 minutes on), when the mover has written nothing more, the audit's line is owed again (an idle one: nothing verified, the update stays the record)",
      tick(now0 + 56 * MIN) == ["a6"] and lines(6)[0]["kind"] == "audit_idle" and rec24(6)["kind"] == "update", (lines(6), rec24(6)))
clean_pane()
# --- what the first review found: a status text reused on a later stage, and each way a write is no update
clean_pane()
for p_ in (T / "store/a").glob("*.json"): p_.unlink()
S1 = {"text": "home-peer: stage 1", "status": "done", "by": "home-peer", "at": 1, "tag": {"text": "waiting for CI", "state": "done", "ts": 1.0}}
S2 = {"text": "home-peer: stage 2", "status": "open", "by": "home-peer", "at": 0}
put(7, mover="home-peer", act=90, steps=[S1, S2], next="home-peer: stage 2")
save24(7, T0, lambda m: m.update(steps=[S1, {**S2, "tag": {"text": "waiting for CI", "state": "in progress", "ts": T0}}]))
check("24 a status text the mover used on an earlier stage is a first status on a later step that already existed with none: it is an update", rec24(7) == {"at": T0, "kind": "update", "what": "waiting for CI"}, rec24(7))
# a mover that is the audit's own name: the audit's writes are never an update
put(8, mover=_core_instance.NAME, act=90, steps=[tagged(None, who=_core_instance.NAME)], next=f"{_core_instance.NAME}: do the thing", needs=[_core_instance.NAME])
save24(8, T0, status_of(8, "the audit's own words", ts=T0, who=_core_instance.NAME), writer=_core_instance.NAME)
check("24 the audit's own writer is no mover for this: the audit's name as the item's mover and as the writer stamps no update (the audit's writes never count as work)", rec24(8) is None, rec24(8))
# a mover's write filed under another kind of activity, or under none the clock counts
put(9, mover="home-peer", act=90, steps=[tagged(None)])
for n_, kind_ in enumerate((ACT.MESSAGE, ACT.EVENT), 1): save24(9, T0 + n_ * MIN, status_of(9, f"filed as {kind_}", ts=T0), activity=kind_)
check("24 a mover's save filed as a message or an event of an anchor (kinds the activity clock counts) is no status write by the mover: no update", rec24(9) is None, rec24(9))
for n_, kind_ in enumerate((ACT.BOOKKEEPING, ACT.MIGRATION, ACT.CONFIRM), 3): save24(9, T0 + n_ * MIN, status_of(9, f"filed as {kind_}", ts=T0), activity=kind_)
check("24 …nor is a save of the server's own kind (bookkeeping, a migration, a confirm) written under the mover's name: it is no real write about the work", rec24(9) is None, rec24(9))
save24(9, T0 + 9 * MIN, status_of(9, "a plain write", ts=T0 + 9 * MIN))
check("24 …while the same mover's plain write (no kind given) does", rec24(9) == {"at": T0 + 9 * MIN, "kind": "update", "what": "a plain write"}, rec24(9))
# the owner is the mover (the item waits on his decision): a session's status write is no update
put(10, mover="home-peer", act=90, steps=[tagged(None)], needs=["decision"], state="your-call")
save24(10, T0, status_of(10, "building while he decides", ts=T0))
check("24 a session writing a status while the owner is the item's mover (it waits on his decision) is no update, whatever mover the item stores", (rec24(10) or {}).get("kind") != "update" and _members.is_member(_model.derive(rd(10)).mover), (rec24(10), _model.derive(rd(10)).mover))
put(16, mover="home-peer", act=90, steps=[tagged(None)]); d16 = rd(16); d16["metadata"].pop("mover"); (T / "store/a/16.json").write_text(json.dumps(d16))      # no stored mover: the model reads it from the needs
save24(16, T0, status_of(16, "mover read from the needs", ts=T0), ctx=WR24.QUIET)
put(17, mover="Oliver", act=90, steps=[tagged(None, who="Oliver")], next="Oliver: do the thing", needs=["decision"], state="your-call")
save24(17, T0, status_of(17, "a session named as the owner", ts=T0, who="Oliver"), writer="Oliver")
check("24 the mover is the model's, not the stored field alone (an item with no stored mover whose needs name the session: its write is an update), and a session that carries the owner's name while he is the mover is not him: no update",
      rec24(16) == {"at": T0, "kind": "update", "what": "mover read from the needs"} and rec24(17) is None and _members.is_member(_model.derive(rd(17)).mover), (rec24(16), rec24(17), mt(16).get("mover")))
# a mover known by another name of the same session: the registry's alias, and its id
from stackshot.fleet import sessions_registry as SR24
sala24 = T / "sala/a"; sala24.mkdir(parents=True)
PID = "00000000-0000-4000-8000-0000000000aa"
(sala24 / "session-registry.json").write_text(json.dumps({"schema": 1, "machine": "a", "written": "2026-10-22T07:00:00Z", "sessions": {PID: {"id": PID, "name": "home-peer-new", "aliases": ["home-peer-old"], "project": None, "project_key": None,
        "role": None, "lane": "max", "model": "opus", "effort": "medium", "pane": "home-peer-new", "cwd": "/srv/work", "state": "live", "created": "2026-10-21T21:00:00Z", "retired_at": None, "transcripts": []}}}))
cl24 = _cfg.CFG.setdefault("client", {}); had24 = cl24.get("session_links"); cl24["session_links"] = str(T / "sala"); SR24.reset()
try:
    put(11, mover="home-peer-old", act=90, steps=[tagged(None, who="home-peer-old")], next="home-peer-old: do the thing", needs=["home-peer-old"])
    save24(11, T0, status_of(11, "under its new name", ts=T0, who="home-peer-old"), writer="home-peer-new")
    a24_ = rec24(11)
    put(12, mover=PID, act=90, steps=[tagged(None, who=PID)], next=f"{PID}: do the thing", needs=[PID])
    save24(12, T0, status_of(12, "by its name, stored as its id", ts=T0, who=PID), writer="home-peer-new")
    b24_ = rec24(12)
    put(13, mover="home-peer-old", act=90, steps=[tagged(None, who="home-peer-old")], next="home-peer-old: do the thing", needs=["home-peer-old"])
    save24(13, T0, status_of(13, "somebody else", ts=T0, who="home-peer-old"), writer="home-peer2")
    c24_ = rec24(13)
finally:
    if had24 is None: cl24.pop("session_links", None)
    else: cl24["session_links"] = had24
    SR24.reset()
check("24 a mover stored under an old name (the registry's alias) is the mover when its current name writes, and one stored as its permanent id likewise; another session is still not",
      a24_ == {"at": T0, "kind": "update", "what": "under its new name"} and b24_ == {"at": T0, "kind": "update", "what": "by its name, stored as its id"} and c24_ is None, (a24_, b24_, c24_))
# an odd earlier version or item never takes the step, state or merge stamp of the same save with it
d24 = _service_store._load("a7"); d24["metadata"]["steps"] = "not a list"; CLK.t = T0 + MIN
try: WR24.save("a7", d24, writer="home-peer")
finally: CLK.t = None
bad_before = _service_store._load("a7"); bad_before["metadata"] = ["torn"]
err24 = _Err()
with err24: ups24 = WR24._update_signals(rd(7), bad_before, "home-peer", T0), WR24._update_signals({"id": "x", "metadata": None}, None, "home-peer", T0), WR24._update_signals({"id": "x"}, {"metadata": 3}, "home-peer", T0)
check("24 an earlier version or item that is not what it should be gives no update and never raises out of the save's stamp", ups24 == ([], [], []), (ups24, err24.text))
def tripped(*a, **k): raise RuntimeError("fleet unreadable")
mv24 = WR24._is_mover; WR24._is_mover = tripped
try:
    put(14, mover="home-peer", act=90, steps=[tagged(None)]); d14 = _service_store._load("a14"); d14["metadata"]["state"] = "verifying"; d14["metadata"]["steps"] = [tagged("x", ts=T0)]; CLK.t = T0
    with _Err() as e14: WR24.save("a14", d14, writer="home-peer")
finally: WR24._is_mover = mv24; CLK.t = None
check("24 a mover test that fails costs only the update: the save is written, the state change of the same save is still stamped, and the failure is on stderr", rec24(14) is not None and rec24(14)["kind"] == "state_change" and "update not recorded" in e14.text, (rec24(14), e14.text))
calls24 = []; mv24 = WR24._is_mover; WR24._is_mover = lambda *a, **k: (calls24.append(1), mv24(*a, **k))[1]
try:
    put(15, mover="home-peer", act=90, steps=[tagged("same words", ts=T0)])
    save24(15, T0 + MIN, lambda m: m.update(note="no status change here")); save24(15, T0 + 2 * MIN, status_of(15, "same words", ts=T0)); n_plain = len(calls24)
    save24(15, T0 + 3 * MIN, status_of(15, "new words", ts=T0 + 3 * MIN)); n_new = len(calls24)
finally: WR24._is_mover = mv24
check("24 the mover test (it reads the fleet's sessions) is asked only when a save carries new status text: none for a save with no status change or the same text, one for a new text", (n_plain, n_new) == (0, 1), (n_plain, n_new))

# ================================================================ 26. the first line is owed after 45 minutes without activity, so it lands inside the hour
clean_pane(); panes["home-peer"] = "busy"
for p_ in (T / "store/a").glob("*.json"): p_.unlink()
check("26 the constants, by value: the first line waits 2700 seconds (`EVERY`), the gap between two lines is 2700 seconds (`FAST_GAP`), the hour (`HOUR`) is 3600, and the slow stretch is as it was (24 hours, then one every 6 hours less 5 minutes of slack)",
      HR.EVERY == 2700.0 and HR.FAST_GAP == 2700.0 and HR.HOUR == 3600.0 and HR.LONG_AFTER == 86400.0 and HR.SLOW_EVERY == 21600.0 and HR.SLACK == 300.0, (HR.EVERY, HR.FAST_GAP, HR.HOUR, HR.LONG_AFTER, HR.SLOW_EVERY, HR.SLACK))
put(1, act=30); put(2, act=44); put(3, act=44.9); put(4, act=46); put(5, act=45)
put(12, mover="home-peer2", act=46); panes["home-peer2"] = "busy"      # a mover with this one item and a pane in a turn: its first line verifies
got26 = tick()
check("26 no line is owed while activity is recent: 30 minutes, 44 minutes and 44 minutes 54 seconds owe nothing; 45 minutes (the limit) and 46 minutes owe their first line", got26 == ["a4", "a5", "a12"] and lines(1) == [] and lines(2) == [] and lines(3) == [], (got26, lines(1), lines(2), lines(3)))
check("26 …the first line is the audit's own write and a verified one stamps the item's last activity (kind `audit`, at the line's time), as the later lines do",
      lines(12)[0]["kind"] == "audit" and LA.read(rd(12)) is not None and LA.read(rd(12))["kind"] == "audit" and LA.read(rd(12))["at"] == now0 and SL.clock(rd(12), "home-peer2") == now0 - 46 * MIN, (lines(12), LA.read(rd(12)), SL.clock(rd(12), "home-peer2")))
check("26 …and the row of that item, read an hour after its last real activity (14 minutes after the line), carries the audit's time and words and is not red: with no first line until then it would read \"idle over 1 h\"",
      (lambda r: r is not None and 'data-b="bad"' not in r[0] and 'data-b="bad"' not in r[1] and 'data-b="ok"' in r[0] and "audit verified" in r[1])(parts("a12", now0 + 14 * MIN)), parts("a12", now0 + 14 * MIN))
# the cadence after the first line is the one it was
put(6, act=46); tick()
c1, c2, c3 = tick(now0 + 10 * MIN), tick(now0 + 44 * MIN + 59), tick(now0 + 45 * MIN)
check("26 after the first line the gap is the same 45 minutes: nothing 10 minutes and 44 minutes 59 seconds after it, the next line at 45", "a6" not in c1 and "a6" not in c2 and "a6" in c3 and [e["at"] for e in lines(6)] == [now0, now0 + 45 * MIN], (c1, c2, c3, lines(6)))
# the slow stretch is as it was: the fast gap until 24 hours of silence, then 5 hours 55 minutes
put(7, act=23 * 60); tick()
d1, d2 = tick(now0 + 44 * MIN + 59), tick(now0 + 45 * MIN)          # 23 hours 45 minutes of silence at the second line: still the fast gap
d3, d4 = tick(now0 + 45 * MIN + 45 * MIN), tick(now0 + 45 * MIN + 5 * H + 54 * MIN + 59)      # past 24 hours: a line only every 6 hours less the slack
d5 = tick(now0 + 45 * MIN + 5 * H + 55 * MIN)
check("26 the fast stretch lasts to 24 hours of silence (a first line at 23 hours, the next 45 minutes on) and then the lines thin out: nothing 45 minutes later and 5 hours 54 minutes 59 seconds after the line, the next at 5 hours 55 minutes",
      "a7" not in d1 and "a7" in d2 and "a7" not in d3 and "a7" not in d4 and "a7" in d5 and [e["at"] for e in lines(7)] == [now0, now0 + 45 * MIN, now0 + 45 * MIN + 5 * H + 55 * MIN], (d1, d2, d3, d4, d5, [e["at"] for e in lines(7)]))
put(8, act=25 * 60); tick(); e1, e2 = tick(now0 + 5 * H + 54 * MIN + 59), tick(now0 + 5 * H + 55 * MIN)
check("26 an item silent for 25 hours gets its first line at once and the next after 5 hours 55 minutes, not 45 minutes", "a8" not in e1 and "a8" in e2 and len(lines(8)) == 2, (e1, e2, lines(8)))
# a tied pull request's event still verifies an item within the hour, so a first line at 46 minutes is not idle
panes["home-peer"] = ""
put(9, act=46); pr_event(9, LA.CI_RESULT, "CI passed on PR 4", 46)
put(10, act=59); pr_event(10, LA.CI_RESULT, "CI passed on PR 5", 59)
put(11, act=61); pr_event(11, LA.CI_RESULT, "CI passed on PR 6", 61)
tick()
check("26 a CI result 46 or 59 minutes old still verifies the item (the event window is the hour, not the 45 minutes); one 61 minutes old does not",
      lines(9)[0]["kind"] == "audit" and "CI passed on PR 4" in lines(9)[0]["text"] and lines(10)[0]["kind"] == "audit" and lines(11)[0]["kind"] == "audit_idle", (lines(9), lines(10), lines(11)))
# a log entry dated ahead of the clock is torn only past the hour (`HOUR`), as it was: a clock stepped back 50 minutes only delays the next line
def meta26(at_): return {"hourly_audit": {"log": [{"at": at_, "text": "Audit 10:00: idle, nothing verified", "kind": "audit_idle"}]}}
check("26 an entry dated 50 minutes ahead of the clock still counts as the newest line (a clock stepped back a little only delays the next line), one dated 61 minutes ahead is torn",
      HR.last_line(meta26(now0 + 50 * MIN), now0) is not None and HR.last_line(meta26(now0 + 61 * MIN), now0) is None, (HR.last_line(meta26(now0 + 50 * MIN), now0), HR.last_line(meta26(now0 + 61 * MIN), now0)))
# the idle hand-over still waits for a full hour without activity: an idle first line written at 46 minutes hands nothing on yet
for p_ in (T / "store/a").glob("*.json"): p_.unlink()
put(1, act=46); tick()
items26 = lambda: {"a1": rd(1)}
front26 = lambda who, project: telling.front_keeper(who, project)[0]
h46, h59, h60, h61 = (HI.due_all(items26(), now0 + m * MIN, front26) for m in (0, 13, 14, 15))
check("26 the idle line written at 46 minutes of silence hands nothing on until the item has been silent a full hour (not at 46 or 59 minutes, handed at 60 and 61)", idle_marked26 := HR.idle_marked(mt(1)) and h46 == [] and h59 == [] and [g for g, _r in h60] == ["a1"] and [g for g, _r in h61] == ["a1"], (h46, h59, h60, h61, lines(1)))
# the hour's two boundaries to the second: a recorded event exactly an hour old still verifies, one second older does not; a log entry dated exactly an hour ahead still counts, one second more is torn
for p_ in (T / "store/a").glob("*.json"): p_.unlink()
panes["home-peer"] = ""
put(1, act=70); pr_event(1, LA.CI_RESULT, "CI passed on PR 8", 60)
put(2, act=70); pr_event(2, LA.CI_RESULT, "CI passed on PR 9", 60 + 1 / 60)
tick()
check("26 a CI result exactly an hour (60:00) old verifies the item, one at 60:01 does not", lines(1)[0]["kind"] == "audit" and "CI passed on PR 8" in lines(1)[0]["text"] and lines(2)[0]["kind"] == "audit_idle", (lines(1), lines(2)))
check("26 a log entry dated exactly an hour (+60:00) ahead of the clock still counts as the newest line, one second more (+60:01) is torn",
      HR.last_line(meta26(now0 + HR.HOUR), now0) is not None and HR.last_line(meta26(now0 + HR.HOUR + 1), now0) is None, (HR.last_line(meta26(now0 + HR.HOUR), now0), HR.last_line(meta26(now0 + HR.HOUR + 1), now0)))

# ================================================================ 27. an idle line says why nothing was verified (one short clause after the unchanged words)
IDLE27 = lambda at: f"Audit {hm(at)}: idle, nothing verified"
NO_SUB, NO_EV = "no subagent is running for the mover", "no commit, review or CI in the hour"
def wipe27(): clean_pane(); [p_.unlink() for p_ in (T / "store/a").glob("*.json")]
def idle27(i): return lines(i)[-1]["text"]
# a busy pane of a mover that carries other items on agents proves nothing of this one: the clause says so, with the count
wipe27()
for i in (1, 2, 3, 4): put(i, act=90)
panes["home-peer"] = "busy"; tick()
check("27 busy pane, three other items on agents: the clause names the busy pane and the count, then the other reasons, after the unchanged words",
      all(idle27(i) == IDLE27(now0) + f" (the mover's pane is busy, but it carries 3 other items on agents; {NO_SUB}; {NO_EV})" for i in (1, 2, 3, 4)) and all(lines(i)[-1]["kind"] == "audit_idle" for i in (1, 2, 3, 4)), [idle27(i) for i in (1, 2)])
wipe27(); put(1, act=90); put(2, act=90); panes["home-peer"] = "busy"; tick()
check("27 busy pane, one other item on an agent: singular", idle27(1) == IDLE27(now0) + f" (the mover's pane is busy, but it carries 1 other item on an agent; {NO_SUB}; {NO_EV})", idle27(1))
# a pane that is not in a turn: its state in the snapshot is the reason
for st, words in (("idle", "the mover's pane is idle"), ("shell", "the mover's turn is over, a background shell still runs"), ("sleeping", "the mover's pane is asleep"), ("dozing", "the mover's pane is dozing")):
    wipe27(); put(1, act=90); panes["home-peer"] = st; tick()
    check(f"27 a pane that is {st}: the clause says so", idle27(1) == IDLE27(now0) + f" ({words}; {NO_SUB}; {NO_EV})", idle27(1))
check("27 the words for a shell pane never place the pane at a prompt (the word is Claude's own status: a background shell runs after the turn is over)", ("at a " + "shell") not in HR.PANE_STATE["shell"] and "background shell" in HR.PANE_STATE["shell"], HR.PANE_STATE["shell"])
# a pane word the pass is not given (an empty one, or a reading that raises); a missing, old or unread snapshot never gets here: the line is audit_unknown
for st in ("", "boom"):
    wipe27(); put(1, act=90); panes["home-peer"] = st; tick()
    check(f"27 a pane that is {'not in the snapshot' if not st else 'unreadable'}: the clause says the pane state was not given", idle27(1) == IDLE27(now0) + f" ({HR.PANE_UNREAD}; {NO_SUB}; {NO_EV})" and HR.PANE_UNREAD == "the mover's pane state was not given", idle27(1))
wipe27(); put(1, act=90); panes["home-peer"] = "idle"; tick(pane=None)
check("27 no pane reading given at all reads as the pane state not given", idle27(1) == IDLE27(now0) + f" ({HR.PANE_UNREAD}; {NO_SUB}; {NO_EV})", idle27(1))
# subagents: one running for the mover but tied to another of its items
wipe27(); put(1, act=90); put(2, act=90); panes["home-peer"] = "idle"; run_on("home-peer", f"Build {BID(2)}: the thing"); tick()
check("27 a subagent runs for the mover but names another item: the line for this item says its subagents are tied to other items; the other item is verified",
      idle27(1) == IDLE27(now0) + f" (the mover's pane is idle; its running subagents are tied to other items; {NO_EV})" and lines(2)[-1]["kind"] == "audit", (idle27(1), idle27(2)))
# a recorded event older than the hour is no event: the reason stays
wipe27(); put(1, act=90, last_activity={"at": now0 - 61 * MIN, "kind": "ci_result", "what": "CI failed on PR 5"}); panes["home-peer"] = "idle"; tick()
check("27 a recorded event 61 minutes old is none in the hour", idle27(1) == IDLE27(now0) + f" (the mover's pane is idle; {NO_SUB}; {NO_EV})", idle27(1))
# the unchanged prefix, the kind and every reader of the line
wipe27(); put(1, act=90); put(2, act=90); put(3, act=90); panes["home-peer"] = "busy"; tick()
t27 = idle27(1)
check("27 the words `idle, nothing verified` stay at the start of the line, right after the time, whatever clause follows; the kind is audit_idle and `idle_marked` reads it",
      t27.startswith(IDLE27(now0) + " (") and t27.endswith(")") and HR.IDLE == "idle, nothing verified" and lines(1)[-1]["kind"] == "audit_idle" and HR.idle_marked(mt(1)) and "last_activity" not in mt(1), t27)
check("27 `text` without a reason is exactly the old line, and a verified line takes no clause", HR.text(now0, []) == IDLE27(now0) and HR.text(now0, [], [], []) == IDLE27(now0)
      and HR.text(now0, ["a"], ["a"], ["ignored"]) == f"Audit {hm(now0)}: verified a", (HR.text(now0, []), HR.text(now0, ["a"], ["a"], ["ignored"])))
# a line with the clause is read by get and the History as it was, and the idle hand-over still reads it
check("27 `get` prints the whole line with its clause", f"audit: " in _get_tool._fmt(_service_store._load("a1")) and t27 in _get_tool._fmt(_service_store._load("a1")), _get_tool._fmt(_service_store._load("a1"))[-600:])
check("27 the History shows the line (the log entry), clause included", [e["text"] for e in HL.new_entries({}, mt(1))] == [t27], HL.new_entries({}, mt(1)))
# the log keeps the whole line: the longest clause is far inside the clip, and the clause never passes WHY_MAX
longest = HR.text(now0, [], [], HR.idle_why("busy", 99, 0))
longest2 = HR.text(now0, [], [], HR.idle_why("busy", 99, 3))
check("27 the longest clause fits WHY_MAX (160) and the whole line is inside the log's clip, so the entry is stored whole",
      all(len(x.split(" (", 1)[1]) - 1 <= HR.WHY_MAX and len(x) < HL.CLIP for x in (longest, longest2)) and HR.WHY_MAX == 160 and HL.CLIP >= 240, (len(longest), len(longest2)))
mm27 = {}; HL.note(mm27, now0, longest2, "audit_idle")
check("27 …and stored through the log it is not clipped", HL.log_of(mm27)[0]["text"] == longest2, HL.log_of(mm27))
# whole reasons only past the limit: the first reasons stay, the first that does not fit ends the clause
over = HR.text(now0, [], [], ["a" * 100, "b" * 100, "c"])
check("27 past WHY_MAX whole reasons are dropped from the end, never cut in the middle, and nothing after a reason that did not fit is kept", over == IDLE27(now0) + " (" + "a" * 100 + ")" and HR.text(now0, [], [], ["x" * 200]) == IDLE27(now0), over)
# the cap is on the joined reasons, inclusive: exactly WHY_MAX characters are kept (the clause is then WHY_MAX + 3 with " (" and ")"), one more drops the last reason
exact = ["a" * 100, "b" * (HR.WHY_MAX - 102)]
one_over = ["a" * 100, "b" * (HR.WHY_MAX - 101)]
t_exact, t_over = HR.text(now0, [], [], exact), HR.text(now0, [], [], one_over)
check("27 reasons joined to exactly WHY_MAX characters are all kept, the clause being WHY_MAX + 3 long", len("; ".join(exact)) == HR.WHY_MAX and t_exact == IDLE27(now0) + " (" + "; ".join(exact) + ")" and len(t_exact) - len(IDLE27(now0)) == HR.WHY_MAX + 3, t_exact)
check("27 reasons joined to WHY_MAX + 1 characters lose the last reason", len("; ".join(one_over)) == HR.WHY_MAX + 1 and t_over == IDLE27(now0) + " (" + exact[0] + ")", t_over)
kept3, over3 = ["a" * 100, "b" * (HR.WHY_MAX - 105), "c"], ["a" * 100, "b" * (HR.WHY_MAX - 104), "c"]
check("27 the same with a one-character third reason: joined to WHY_MAX it is kept, joined to WHY_MAX + 1 it is dropped and the first two stay",
      len("; ".join(kept3)) == HR.WHY_MAX and len("; ".join(over3)) == HR.WHY_MAX + 1 and HR.text(now0, [], [], kept3) == IDLE27(now0) + " (" + "; ".join(kept3) + ")" and HR.text(now0, [], [], over3) == IDLE27(now0) + " (" + "; ".join(over3[:2]) + ")", (HR.text(now0, [], [], kept3), HR.text(now0, [], [], over3)))
# the idle hand-over's reason is unchanged and still hands the item on from a line that carries the clause
check("27 the idle hand-over reads the line with the clause (kind and start of the words) and its own reason text is unchanged", [g for g, _r in HI.due_all({"a1": rd(1)}, now0 + 15 * MIN, lambda who, project: telling.front_keeper(who, project)[0])] == ["a1"] and HI.WHY == "no activity for an hour, nothing verified")

# ---- 28. an item idle over an hour whose mover's subagents could not be read tells the MOVER, once per run of such lines
clean_pane()
for p_ in (T / "store/a").glob("*.json"): p_.unlink()
def mover_tells(): return [x for x in sent if x[0] == "tell_woken" and "Idle over an hour" in x[1][2]]
sent.clear()
put(1, mover="home-peer2", act=90); put(2, mover="home-peer2", act=90)
with _Err(): tick(subagents=boom_subs)
told28 = mover_tells()
check("28 an item idle 90 minutes with its mover's subagents unread tells the mover: one message for both items, to the mover, naming the items and saying it could not read the subagents",
      len(told28) == 1 and told28[0][1][1] == U["home-peer2"] and told28[0][1][0] == "a1,a2" and "could not read what your subagents are running" in told28[0][1][2], told28)
check("28 the run is marked told to the mover (mover_told on its newest line) and not as told to the lead (told stays off): the two alarms are separate",
      all(HR.unread_run(mt(i), now0, "mover_told") == (1, True) and HR.unread_run(mt(i), now0, "told")[1] is False for i in (1, 2)), [lines(i) for i in (1, 2)])
sent.clear()
with _Err(): tick(at=now0 + 46 * MIN, subagents=boom_subs)
check("28 the next line of the same run tells the mover nothing again", mover_tells() == [] and all(HR.unread_run(mt(i), now0 + 46 * MIN, "mover_told") == (2, True) for i in (1, 2)), (mover_tells(), [lines(i) for i in (1, 2)]))
sent.clear()
for i in (1, 2): put(i, mover="home-peer2", act=50)
with _Err(): tick(subagents=boom_subs)
check("28 an item idle only 50 minutes is not told (the line is owed, the hour is not past)", mover_tells() == [] and all(lines(i) and lines(i)[-1]["kind"] == "audit_unknown" for i in (1, 2)), (mover_tells(), [lines(i) for i in (1, 2)]))
# a send that raises leaves the items unmarked, so the next tick tells the mover again
_tell_ok = telling.tell_woken
def _tell_boom(*a, **k): raise RuntimeError("push down")
telling.tell_woken = _tell_boom
sent.clear()
try:
    with _Err(): tick(subagents=boom_subs)
finally:
    telling.tell_woken = _tell_ok
check("28 a send that raises marks no item as told to the mover", all(HR.unread_run(mt(i), now0, "mover_told")[1] is False for i in (1, 2)), [lines(i) for i in (1, 2)])
sent.clear()
with _Err(): tick(at=now0 + 46 * MIN, subagents=boom_subs)
told28b = mover_tells()
check("28 …and the next tick tells the mover of both items", len(told28b) == 1 and told28b[0][1][0] == "a1,a2" and all(HR.unread_run(mt(i), now0 + 46 * MIN, "mover_told")[1] is True for i in (1, 2)), (told28b, [lines(i) for i in (1, 2)]))
for i in (1, 2): put(i, mover="home-peer2", act=90)
sent.clear()
tick(subagents=lambda who: [])
check("28 subagents that read fine (none running) tell the mover nothing: an idle line, not an unread one", mover_tells() == [] and lines(1)[-1]["kind"] == "audit_idle", (mover_tells(), lines(1)))

# ================================================================ 29. an idle line names the wait the item's words state, and a queued pull request verifies
def tagged29(i, lines_, tags, **meta):
    """An item idle 90 minutes whose open steps are `lines_`, each with its status line from `tags` ("" for none)."""
    st = [{"text": ln, "status": "open", "by": "", "at": 0, **({"tag": {"text": tg, "state": "in progress", "ts": now0 - 95 * MIN}} if tg else {})} for ln, tg in zip(lines_, tags)]
    put(i, next="\n".join(lines_), steps=st, **meta)
clean_pane(); panes["home-peer"] = "idle"
for pth in (T / "store/a").glob("*.json"): pth.unlink()
put(2, mover="home-peer2", act=10)                                 # the open item the status lines wait on
from stackshot.service import item_read as _ir29
_ir29._open_item_named = lambda ref: {"board" + "#2": "a2"}.get(str(ref).lower(), "")      # this suite's items are a<N>: item 2 as a status line names it is a2
tagged29(1, ["home-peer: fix the check", "home-peer: run it on the case and report"], ["Folds into ledger (board 2) st.1", ""])
tagged29(3, ["home-peer: fix the rows"], ["\ubcf4\ub958: \uc6d0\uc7a5 3\ub2e8\uacc4 (item 2) \uc774\ud6c4"])
tagged29(4, ["home-peer: fix the rows"], ["working on the panel"])
tagged29(8, ["home-peer: fix the rows"], ["Waiting for board 2, built the rest"])
tagged29(9, ["home-peer: fix the rows"], ["Built the parser after item 2 changed the schema; verifying"])
tagged29(10, ["home-peer: fix the rows"], ["CI \ub300\uae30"])
tagged29(11, ["home-peer: fix the rows"], ["\uc0c8 \uac80\uc218 \ub300\uae30"])
tagged29(12, ["home-peer: fix the rows"], ["Kim \ud655\uc778 \ub300\uae30(1204)"])
tagged29(13, ["home-peer: held\u00b7ack on the notice"], ["verifying the patch"])
tagged29(14, ["home-peer: ship the fix"], ["PR 1249 \uac80\uc218 \ud1b5\uacfc, \ubc30\ud3ec \ub300\uae30"])      # live: the pull request first, its wait in the next comma clause
tagged29(15, ["home-peer: ship the fix"], ["PR 1253 \uac80\uc218 \uc911, CI \ub3c4\ub294 \uc911"])      # live: review and CI run, nothing waits
tagged29(16, ["home-peer: ship the fix"], ["0.5.2 published; wait Kim's install"])
from stackshot.service import wait_fixes as _wf29
_wf_facts29 = _wf29._wait_end_facts
_wf29._wait_end_facts = lambda: _wf_facts29()._replace(item_prs=lambda gid: ["acme/widgets#1249"] if gid == "a14" else [])      # item 14 is anchored to the pull request its status line names
tagged29(5, ["home-peer: fix the rows"], ["wait until " + time.strftime("%b ", time.gmtime(now0 + 3 * 86400)) + str(time.gmtime(now0 + 3 * 86400).tm_mday)])
sent.clear()
tick()
t1, t3, t4, t5 = (lines(i)[-1]["text"] for i in (1, 3, 4, 5))
t8, t9 = (lines(i)[-1]["text"] for i in (8, 9))
check("29 a past verb after a clause break does not hide the wait on the id: the line ends with the after call", "update(after=[" in t8, t8)
check("29 …and one right after the id (the id's own news) states no wait: no call", "update(" not in t9, t9)
check("29 an idle item whose status line says it folds into another open item: the line ends with the update call that sets the wait", t1.startswith(f"Audit {hm(now0)}: idle, nothing verified") and "update(after=[" in t1 and t1.endswith("])") and "2" in t1.rsplit("update(", 1)[1], t1)
check("29 …in Korean too (on hold, the item, after)", "update(after=[" in t3, t3)
check("29 …a status line that states no wait leaves the line as it was", t4.startswith(f"Audit {hm(now0)}: idle, nothing verified (") and "update(" not in t4 and HR.HINT_LEAD not in t4, t4)
check("29 …a dated wait in the status line names the dated park", 'update(until="' in t5 and "wait_reason" in t5, t5)
t10, t11, t12, t13 = (lines(i)[-1]["text"] for i in (10, 11, 12, 13))
check("29 an idle item whose status line waits on CI or a review only (no event the server can read): the line carries the call that sets a merge wait", all(HR.HINT_LEAD + 'update(wait_kind="event", wait_event="pr_merged <owner/repo>#N"' in t for t in (t10, t11)), (t10, t11))
_wf29._wait_end_facts = _wf_facts29
t14, t15, t16 = (lines(i)[-1]["text"] for i in (14, 15, 16))
check("29 an idle item whose status line names a pull request first and its wait in the next comma clause: the line carries the call that sets a merge wait on it", HR.HINT_LEAD + 'update(wait_kind="event", wait_event="pr_merged acme/widgets#1249"' in t14, t14)
check("29 …a status line of a review and a CI that run: no call, an idle line as before", "update(" not in t15 and HR.HINT_LEAD not in t15 and lines(15)[-1]["kind"] == "audit_idle", t15)
check("29 …'wait <Name>'s ...': the line says to set needs and mover to that person", HR.HINT_LEAD + 'update(needs=["<person>"], mover="<person>")' in t16, t16)
check("29 …a wait on a person: the line says to set needs and mover to that person", HR.HINT_LEAD + 'update(needs=["<person>"], mover="<person>")' in t12, t12)
check("29 …'held\u00b7ack' in a next line of an item whose status is no wait: no hint", HR.HINT_LEAD not in t13 and "update(" not in t13, t13)
check("29 …these lines stay inside the clip and are still idle lines", all(len(t) <= HL.CLIP and lines(i)[-1]["kind"] == "audit_idle" for i, t in ((10, t10), (11, t11), (12, t12), (13, t13))), [len(x) for x in (t10, t11, t12, t13)])
check("29 …every line stays inside the log's clip, and the wait words never change the kind", all(len(lines(i)[-1]["text"]) <= HL.CLIP and lines(i)[-1]["kind"] == "audit_idle" for i in (1, 3, 4, 5)), [len(x) for x in (t1, t3, t4, t5)])
check("29 …the pass wrote nothing but the lines: no message, and the item's wait fields are as they were", sent == [] and "after" not in mt(1) and "wait_kind" not in mt(1), (sent, mt(1)))
long_why = ["x" * 150, "y" * 40]
check("29 the reasons give way to the call inside the clip, the call is kept whole", (lambda t: len(t) <= HL.CLIP and t.endswith('update(after=["a"])'))(HR.text(now0, [], [], long_why, 'update(after=["a"])')), HR.text(now0, [], [], long_why, 'update(after=["a"])'))
check("29 …and a call longer than the limit is left off, not cut", "update" not in HR.text(now0, [], [], ["a"], "update(" + "z" * 200 + ")"), None)
# a pull request in the merge queue the server holds verifies the item; one not queued does not
clean_pane(); panes["home-peer"] = "idle"
for pth in (T / "store/a").glob("*.json"): pth.unlink()
import os
import pathlib as _pl29
from stackshot.service import green_tick as _gt29
put(6, mover="home-peer"); put(7, mover="home-peer")
ANCH["a6"] = {"acme/widgets#44"}; ANCH["a7"] = {"acme/widgets#45"}
mk = _gt29.marker_path("acme/widgets", 44); mk.parent.mkdir(parents=True, exist_ok=True); mk.write_text("")
tick()
check("29 a pull request anchored to the item and queued to merge: the line is verified, in a live phrase", lines(6)[-1]["kind"] == "audit" and "its pull request acme/widgets#44 is queued to merge" in lines(6)[-1]["text"] and lines(6)[-1]["text"].endswith(HR.LIVE_ONLY), lines(6))
check("29 …one that is not queued verifies nothing", lines(7)[-1]["kind"] == "audit_idle", lines(7))
os.utime(mk, (now0 - 7 * 3600, now0 - 7 * 3600))
tick(now0 + 50 * MIN)
check("29 …a marker older than the limit (7 hours) verifies nothing: the pull request may have closed since", lines(6)[-1]["kind"] == "audit_idle", lines(6)[-1])
# release.sh's queue file lists numbers with no time per entry: a neighbour's new entry moves its file time, so it must not keep a stuck pull request fresh
qf = _gt29._cfg.state("releases", "queue"); qf.parent.mkdir(parents=True, exist_ok=True); qf.write_text("44\n45\n"); os.utime(qf, (now0, now0))
tick(now0 + 130 * MIN)
check("29 …a pull request that stands in release.sh's queue file, whose file time a neighbour's entry keeps fresh, and whose own marker is stale: still no verification", lines(6)[-1]["kind"] == "audit_idle" and lines(7)[-1]["kind"] == "audit_idle", (lines(6)[-1], lines(7)[-1]))
qf.unlink()
mk.unlink(); mk.parent.rmdir()

# ================================================================ 28. the audit lines the board really stored for the idle items of 2026-12-14 (items 1163 and an owner-board item 2750), word for word, from the state each line itself states
# A replay of the OUTPUT: the five lines below are the lines the board stored; the pane state, the item counts and the subagent facts are what each line says of itself (the board kept no other record of them).
# Only the hour at the start of each line differs (the scenario's clock is its own), so the check compares the words after it.
REAL28 = {"busy, 3 other items, a subagent tied to others (item 1163, 12:49)": "idle, nothing verified (the mover's pane is busy, but it carries 3 other items on agents; its running subagents are tied to other items; no commit, review or CI in the hour)",
          "pane idle, a subagent tied to others (item 1163, 13:49)": "idle, nothing verified (the mover's pane is idle; its running subagents are tied to other items; no commit, review or CI in the hour)",
          "busy, 5 other items, a subagent tied to others (item 1163, 14:46)": "idle, nothing verified (the mover's pane is busy, but it carries 5 other items on agents; its running subagents are tied to other items; no commit, review or CI in the hour)",
          "busy, 4 other items, no subagent (item 1163, 15:52)": "idle, nothing verified (the mover's pane is busy, but it carries 4 other items on agents; no subagent is running for the mover; no commit, review or CI in the hour)",
          "pane idle, no subagent (owner-board item 2750, 12:39)": "idle, nothing verified (the mover's pane is idle; no subagent is running for the mover; no commit, review or CI in the hour)"}
def real28(label, pane, others, tied):
    wipe27()
    for i in range(1, others + 2): put(i, act=90)
    panes["home-peer"] = pane
    if tied: run_on("home-peer", f"Build {BID(2)}: the thing")
    tick()
    return idle27(1).split(": ", 1)[1]
for label_, args_ in (("busy, 3 other items, a subagent tied to others (item 1163, 12:49)", ("busy", 3, True)), ("pane idle, a subagent tied to others (item 1163, 13:49)", ("idle", 1, True)),
                      ("busy, 5 other items, a subagent tied to others (item 1163, 14:46)", ("busy", 5, True)), ("busy, 4 other items, no subagent (item 1163, 15:52)", ("busy", 4, False)),
                      ("pane idle, no subagent (owner-board item 2750, 12:39)", ("idle", 0, False))):
    got_ = real28(label_, *args_)
    check(f"28 replay of the stored line, {label_}: the pass writes the same words", got_ == REAL28[label_], got_)

clean_pane()
print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
