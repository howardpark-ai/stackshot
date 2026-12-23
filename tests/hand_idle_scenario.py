"""Scenario test for handing an idle item on (audit/hand_idle.py, service/audit_ticks._hand_idle_tick, run from the ten-minute silence tick right after the hourly line, `[audit] hand_idle`): an item on an agent that has had
no activity for an hour and whose hourly audit line says `idle, nothing verified` goes to a free builder, and the project's -main agent is told; the owner never is. Fixture items in a temporary store, a fake
clock (the pass is given its `now`), the pane registry replaced by a dict, no live store, no network, no model call, no message really sent.

Every rule is a probe that returns whether the rule held on a fixture, run twice: as the code is (it must hold) and with that one rule reverted by a patch (it must fail), so a check that cannot fail is caught.

  1  on by default: the example config documents `hand_idle = true`, absent or a TOML true is on; false / the string "true" / 1 do nothing; a read-only copy does nothing
  2  an idle item with a free builder is handed to it through the minute pass's own write: the builder is the mover, the hand-off record names it from the server, ONE History line says why and names the
     mover it left, the builder is told, -main gets ONE message that asks nothing, nobody else is told (the owner never), no step or decision is made for the owner
  3  what is read: the newest line must be idle (a verified one is not), not old (a line older than 6 hours 15 minutes is no news), and nothing may have moved the item since it
  4  what is left alone: a hold, a parked item, a stored wait, an item behind an open one, the owner's item, a closed item, an untaken hand-off, a front agent's item while a step of the owner's or of that agent's own is open on it (one with no such step is handed on)
  5  which builder is free: not one whose pane is in a turn, not one that moves an open item on an agent (an untaken hand-off to it counts), one that moves a held item is free; the project's own
     background agents only, never a builder of another project, however idle; a project with no background agent of its own, or none free, keeps the item and -main is told; the item's own mover is never picked;
     a name with no pane or an unreadable pane is not free
  6  no free builder: nothing moves, -main is told it once per item per 24 hours and the item's mover is told it holds an idle item, again every hour until it works on it or hands it back (the owner never), one History line says so;
     a project with no -main agent gets the History line and the mover's message
  7  the limits: an item is handed on once in 24 hours and may be handed again after that; at most 3 items per pass; two builders never get one item each of the same pass twice over
  8  a torn audit entry or a torn record of this pass does not raise and is no signal
  9  the tick: `_silence_tick` runs it after the hourly line; a failure in it stops nothing
  10 the idle mover's tell (`_mover_tell_tick`, `[audit] mover_tell`), its own tick that runs with `hand_idle` off: an idle on-agent item tells its mover and moves nowhere; not twice inside an hour; again after an hour;
     never for a waiting item or one queued behind another of its mover's, never for the owner; off with `mover_tell = false`; `_silence_tick` runs it and a failure in it stops nothing

    tests/run-suite hand_idle       -> exit 0 / 1"""
import io, json, os, re, sys, pathlib, time, logging, threading
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _stored_roles
import _stored_roles
tmp = _scratch.mkdtemp(prefix="handidle-"); T = pathlib.Path(tmp)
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
NAMES = ("home-main", "team-back", "team-aux", "other-back", "beta-main", "home-peer", "home-peer2", "home-stew", "lone-back", "lone-main", "gamma-main", "delta-main", "delta-one", "delta-two", "eps-main", "eps-one", "eps-two", "eps-recv", "zeta-main", "zeta-one", "zeta-two", "zeta-three")
U = {n: f"00000000-0000-4000-8000-0000000000{i:02d}" for i, n in enumerate(NAMES, 1)}
now0 = float(int(time.time()))
if min((now0 + 4 * 3600) % 86400, 86400 - (now0 + 4 * 3600) % 86400) < 4000: now0 -= 7200      # not near a local midnight: the times in the lines stay on one day
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0", "online": {"ok": True, "since": "2026-01-01T00:00:00Z"}}))
(T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a"} for n, u in U.items()}))
ALPHA = {"home-main": "the front", "team-back": "builds, merges and releases the code", "team-aux": "reviews the notes"}
BETA = {"beta-main": "the front", "other-back": "builds the beta code"}
LONE = {"lone-main": "the front", "lone-back": "reviews the notes"}
GAMMA = {"gamma-main": "the front"}                                      # a project with no background agent at all
DELTA = {"delta-main": "the front", "delta-one": "builds the code", "delta-two": "builds and releases the code"}      # a project with two builders
EPS = {"eps-main": "the front", "eps-one": "builds the code", "eps-two": "builds and releases the code", "eps-recv": "receives the anchor hubs' deliveries"}      # two builders and a receiver whose mandate is no builder's
ZETA = {"zeta-main": "the front", "zeta-one": "builds the code", "zeta-two": "builds the code", "zeta-three": "builds the code"}      # a project with three builders
pages = {"projects/zeta": ("zeta-main", ZETA), "projects/epsilon": ("home-stew", EPS), "projects/alpha": ("home-stew", ALPHA), "projects/beta": ("beta-main", BETA), "projects/gamma": ("gamma-main", GAMMA), "projects/delta": ("delta-main", DELTA)}
(T / "store/projects.json").write_text(json.dumps({"pages": {k: {"title": "x", "name": "x", "org": "home", "tags": [], "type": "project", "session": s, "status": "active", "board": [], "board_open": 0,
                                                                  "agents": ag, "back_agents": {n: m for n, m in ag.items() if not n.endswith("-main")}} for k, (s, ag) in pages.items()}}))
_stored_roles.backfill((T / "store/projects.json").parent)
for k, (s, ag) in pages.items():
    back = "".join(f"    {n}: {m}\n" for n, m in ag.items() if not n.endswith("-main")); front = "".join(f"  {n}: {m}\n" for n, m in ag.items() if n.endswith("-main"))
    (T / f"brain/{k}.md").parent.mkdir(parents=True, exist_ok=True)
    (T / f"brain/{k}.md").write_text(f"---\ntitle: {k}\ndisplay-name: {s}\nagents:\n{front}  background:\n{back}---\n\n# {k}\n\n## Current state\n\nx\n\n<!-- timeline -->\n\n## Timeline\n", encoding="utf-8")
(T / "store/next-id").write_text("1"); (T / "store/anchors.json").write_text("{}")
DESC = "- A thing\n- It lives here\n- Done when done"
MIN = 60.0; H = 3600.0
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:500]}" if got is not None else ""))
sys.path.insert(0, STACK); sys.path.insert(0, os.path.join(STACK, "tools")); logging.disable(logging.INFO)
from stackshot.core import members as _members
from stackshot.web import server, wiring
from stackshot.service import answer as answer_svc
from stackshot.service import event_activity as event_activity_svc
from stackshot.service import audit_ticks as audit_ticks_svc
from stackshot.service import wait_fixes as _wait_fixes_svc
from stackshot.web.tools import get as _get_tool
from stackshot.web.tools import notes as _notes_tool
from stackshot.service import client_reads as client_reads_svc, recycle as recycle_svc, merge_progress as mprog_svc
from stackshot.service import asks as asks_svc, wait_gates as wait_gates_svc, answer_handover as handover_svc
from stackshot.service import messaging as _messaging
from stackshot.service import agents as _agents
from stackshot.fleet import sessions_registry as _fleet_sessions_registry
from stackshot.core import readonly as _ro
from stackshot.core import config as _cfg
from stackshot.model import model as _model
from stackshot.anchors import anchors as _anc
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
from stackshot.web.tools import sessions as _wt_sessions
from stackshot.web.tools import anchors as _wt_anchors
from stackshot.web.tools import route as _wt_route
from stackshot.web.tools import text as _wt_text
from stackshot.service import telling
from stackshot.audit import hourly as HR, hand_idle as HI, silence as SL, agent_state as _AS
from stackshot.waits import stall as ST, handoff as HO
from stackshot.audit import hourly_log as HL
_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
_web_page_debts._owing_note = lambda debtor: ""
telling.PUSH = [sys.executable, "-c", "pass"]
class _Clock:
    """The server's `time` module for the saves below: the pass is given its `now`, and the saves stamp from the server's own clock."""
    t = None
    def __getattr__(self, n): return getattr(time, n)
    def time(self): return time.time() if self.t is None else self.t
CLK = _Clock(); wiring.time = answer_svc.time = event_activity_svc.time = client_reads_svc.time = recycle_svc.time = mprog_svc.time = _wait_fixes_svc.time = _notes_tool.time = _get_tool.time = fleetev.time = migsvc.time = stamp_svc.time = retire_svc.time = ghev_svc.time = pdebt_svc.time = handoff_svc.time = hcold_svc.time = checks_svc.time = proofs_svc.time = released_svc.time = asks_svc.time = audit_ticks_svc.time = wait_gates_svc.time = handover_svc.time = _pane_recovery.time = _mover_steps.time = _owner_words.time = CLK
_cfg.CFG["audit"]["pattern_review"] = "off"
_cfg.CFG["audit"]["mode"] = "script"
sent = []                                                          # every notice the server was asked to send: (items, recipient's id, text, tag)
def fake_tell(gid, owner, note, tag="wake", result=None): sent.append((gid, owner, note, tag)); return None
telling.tell_woken = fake_tell
_messaging._message = lambda to, text, sender, auth="", origin="", fyi=False: (sent.append(("message", to, text, "message")), "delivered to " + to)[1]
fleetev.inbox_flag_send = lambda *a, **k: sent.append(("flag", "", "", "flag"))
panes = {}; dead = {}                                              # a name -> its pane's registry status; a name -> why it has no pane
def fake_status(who, idx=None):
    st = panes.get(who, "")
    if st == "boom": raise OSError("registry unreadable")
    return (st, now0 - 3600) if st else ("", 0.0)
handoff_svc.handoff_status = fake_status
def fake_agent_state(who, now=None, snap=None):
    """What the agent-state snapshot says of a name (audit/agent_state.py): the dict's `busy` or `idle` is a fresh snapshot naming it; no entry is a snapshot that does not name it (unknown); "boom" is a read that raises."""
    st = panes.get(who, "")
    if st == "boom": raise OSError("snapshot unreadable")
    if st in ("busy", "idle"): return _AS.AgentState(st, "", "turn" if st == "busy" else "idle", now0 - 3600, ())
    return _AS.AgentState("unknown", "the agent is not in the agent-state snapshot", "", 0.0, ())
_real_agent_state = audit_ticks_svc._agent_state
audit_ticks_svc._agent_state = fake_agent_state       # the builders' freedom is the snapshot's word, never this box's pane registry
handoff_svc.handoff_pane = lambda who, idx=None: dead.get(who, "")
_fleet_sessions_registry._sessions_index = fleetev._sessions_index = pdebt_svc._sessions_index = _wt_sessions._sessions_index = handoff_svc._sessions_index = hcold_svc._sessions_index = proofs_svc._sessions_index = lambda: {}

def put(i, mover="home-peer", status="open", act=90, project="projects/alpha", idle_line=True, **meta):
    """An open doing item on `mover`; its last real activity was `act` minutes before now0. With `idle_line` it carries the hourly audit's idle line, written 5 minutes before now0."""
    base = {"owner": U["home-main"], "project": project, "next": f"{mover}: do the thing", "state": "doing", "needs": [mover], "mover": mover}
    base.update(meta)
    if idle_line and "hourly_audit" not in base: base["hourly_audit"] = {"log": [{"at": now0 - 5 * MIN, "text": "Audit 10:00: idle, nothing verified", "kind": "audit_idle"}]}
    at = now0 - act * MIN
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item {i}", "description": DESC, "status": status, "updated": now0 - 2 * MIN, "state_updated": at, "confirmed": now0 - 2 * MIN,
                                                       "activity": at, "written_at": at, "written_by": mover, "metadata": base}))
def rd(i): return json.loads((T / f"store/a/{i}.json").read_text())
def mt(i): return rd(i)["metadata"]
def mover_of(i): return mt(i).get("mover")      # the stored mover (a waiting item has no derived one)
def wipe():
    for p_ in (T / "store/a").glob("*.json"): p_.unlink()
    sent.clear(); panes.clear(); dead.clear()
def on(): _cfg.CFG["audit"]["hand_idle"] = True
def off(): _cfg.CFG["audit"]["hand_idle"] = False
def tick(at=None, **kw):
    """One pass of the hand-over at `at` (default now0), the server's clock set to it → the ids handed on."""
    at = now0 if at is None else at
    CLK.t = at
    try: return audit_ticks_svc._hand_idle_tick(now=at, **kw)
    finally: CLK.t = None
def to_main(): return [x for x in sent if x[1] == U["home-main"]]
def to_builder(name): return [x for x in sent if x[1] == U[name]]
def to_mover(name="home-peer"): return [x for x in sent if x[1] == U[name]]
def history(i): return [e["text"] for e in ST.log_of(mt(i))]
def hm(at): return time.strftime("%H:%M", time.gmtime(at + 4 * 3600))
class _Err:
    def __enter__(self): self.old, self.buf = sys.stderr, io.StringIO(); sys.stderr = self.buf; return self
    def __exit__(self, *a): sys.stderr = self.old
    @property
    def text(self): return self.buf.getvalue()

def mutated(patches, probe):
    """Run `probe` with each (object, name, value) of `patches` replaced, restoring them after. → the probe's answer."""
    old = [(o, n, getattr(o, n)) for o, n, _v in patches]
    for o, n, v in patches: setattr(o, n, v)
    try: return probe()
    finally:
        for o, n, v in old: setattr(o, n, v)
def rule(name, probe, patches):
    """The rule holds as the code is, and fails once `patches` revert it (a check that cannot fail proves nothing)."""
    for o_, n_, _v in patches: getattr(o_, n_)       # a patch of a name that is gone must fail here, not read as a reverted rule
    try: held = probe()
    except Exception as e_: held = f"raised {e_!r}"
    check(name, held is True, held)
    try: broke = mutated(patches, probe)
    except Exception as e_: broke = f"raised {e_!r}"
    check(name + " [reverted: the check fails]", broke is not True, broke)

# ================================================================ 1. on by default
wipe(); put(1, act=90, idle_line=False); panes["home-peer"] = "idle"
check("1 the example config documents `hand_idle = true` in [audit]", re.search(r"(?m)^hand_idle = true\b", pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8")) is not None)
check("1 …and the config as loaded (from that example) has it on; with no audit line on the item nothing is handed on and nobody is told", HI.enabled() is True and tick() == [] and mover_of(1) == "home-peer" and sent == [])
_cfg.CFG["audit"].pop("hand_idle", None)
check("1 …and with the key absent the code's default is on", HI.enabled() is True)
put(1, act=90)      # now with the hourly audit's idle line on it: only the switch decides whether it is handed on
for label, val in (("false", False), ("the string true", "true"), ("1", 1), ("yes", "yes")):
    _cfg.CFG["audit"]["hand_idle"] = val
    check(f"1 {label} leaves it off (only a TOML true leaves it on)", HI.enabled() is False and tick() == [] and mover_of(1) == "home-peer")
on()
check("1 a TOML true switches it on", HI.enabled() is True)
ro = _ro.is_read_only
_ro.is_read_only = lambda: True
check("1 a read-only standby copy hands nothing on", tick() == [] and mover_of(1) == "home-peer" and sent == [])
_ro.is_read_only = ro
off()
def probe_off():
    wipe(); put(1, act=90); panes["home-peer"] = "idle"; off()
    return tick() == [] and mover_of(1) == "home-peer" and sent == []
rule("1 off by default does nothing", probe_off, [(HI, "enabled", lambda: True)])

# ================================================================ 2. an idle item with a free builder
wipe(); on(); put(1, act=90); panes["home-peer"] = "idle"; panes["team-back"] = "idle"
before = rd(1)
with _Err() as err: got = tick()
m = mt(1)
check("2 the idle item is handed on: the pass says so", got == ["a1"], got)
check("2 the builder (the first background agent of the project whose mandate builds) is the mover", mover_of(1) == "team-back" and m["needs"][0] == "team-back" and m["mover"] == "team-back", (mover_of(1), m.get("needs"), m.get("mover")))
check("2 the hand-off record names the builder, from the server, with the reason", HO.record_of(rd(1))["to"] == "team-back" and "no activity for an hour, nothing verified" in str(HO.record_of(rd(1)).get("reason")), HO.record_of(rd(1)))
h1 = history(1)
check("2 ONE History line says why and names the mover it left", len(h1) == 1 and h1[0] == "handed to team-back: no activity for an hour, nothing verified (it was with home-peer)", h1)
check("2 the builder is told (the hand-off notice) and told once", len(to_builder("team-back")) == 1 and to_builder("team-back")[0][3] == "handoff" and "no activity for an hour, nothing verified" in to_builder("team-back")[0][2], to_builder("team-back"))
tm = to_main()
check("2 -main gets ONE message, through the notice path the ladder uses for it (tag stall_summary: it asks nothing, so the front gate treats it as news; no owner mark: nothing is for him)", len(tm) == 1 and tm[0][3] == "stall_summary" and tm[0][2].startswith("[stackshot] ") and _wt_text._FOR_OWNER not in tm[0][2] and tm[0][0] == "a1", tm)
check("2 …it says what happened and names both movers, and asks nothing", all(x in tm[0][2] for x in ("home-peer", "team-back", "no activity for an hour")) and "Nothing is asked of you" in tm[0][2] and "?" not in tm[0][2].split("\n", 1)[1], tm[0][2])
check("2 nobody else is told: every notice went to the builder or to -main, none to the owner, a message, a flag or anyone else", sorted(x[1] for x in sent) == sorted([U["team-back"], U["home-main"]]) and not any(x[3] in ("message", "flag") for x in sent), sent)
check("2 the owner is not put in the item: no decision or step of his, the next lines and the ask as they were, the item's state still doing",
      "decision" not in [str(x).lower() for x in m.get("needs", [])] and m.get("next") == before["metadata"]["next"] and not m.get("ask") and m.get("state") == "doing" and not any("Oliver" in str(v) for k, v in m.items() if k in ("needs", "next", "mover")), m)
check("2 the record of this pass says who it was handed from and to, and when", m["hand_idle"] == {"handed_at": now0, "from": "home-peer", "to": "team-back"}, m.get("hand_idle"))
check("2 the activity clock is as it was: the move is the server's own bookkeeping", all(rd(1)[k] == before[k] for k in ("activity", "written_by", "written_at")))
check("2 a second pass at once finds the item with an untaken hand-off and does nothing", tick(now0 + 10 * MIN) == [] and len(to_builder("team-back")) == 1 and len(to_main()) == 1 and history(1) == h1)
check("2 the server logs it on stderr", "idle, handed from home-peer to team-back" in err.text, err.text)

def probe_handed():
    wipe(); on(); put(1, act=90); panes["team-back"] = "idle"
    return tick() == ["a1"] and mover_of(1) == "team-back"
rule("2 an idle item is handed on", probe_handed, [(HI, "due_all", lambda items, now, front=None, *a: [])])
def probe_history():
    wipe(); on(); put(1, act=90); panes["team-back"] = "idle"; tick()
    return history(1) == ["handed to team-back: no activity for an hour, nothing verified (it was with home-peer)"]
rule("2 the History line says why and names the mover it left", probe_history, [(HI, "WHY", "")])
def probe_main_told():
    wipe(); on(); put(1, act=90); panes["team-back"] = "idle"; tick()
    return len(to_main()) == 1 and not [x for x in sent if x[1] not in (U["home-main"], U["team-back"])]
rule("2 -main is told, once, and nobody else is", probe_main_told, [(_agents, "_main_agent", lambda p: "")])
_real_main = _agents._main_agent
_agents._main_agent = lambda p: "Oliver"
def probe_owner_main():
    wipe(); on(); put(1, act=90); panes["team-back"] = "idle"; tick()
    return not any(x[1] in ("Oliver", _web_page_debts._session_id("Oliver")) for x in sent)
rule("2 …a page that names the owner as -main tells him nothing", probe_owner_main, [(_members, "is_member", lambda who: False)])
_agents._main_agent = _real_main

# ================================================================ 3. what is read
def probe_verified_not_handed():
    wipe(); on(); put(1, act=90, hourly_audit={"log": [{"at": now0 - 5 * MIN, "text": "Audit 10:00: verified the mover's pane is in a turn", "kind": "audit"}]}); panes["team-back"] = "idle"
    return tick() == [] and mover_of(1) == "home-peer" and sent == []
rule("3 an item whose newest line verified something is not handed on", probe_verified_not_handed, [(HR, "idle_marked", lambda meta, now=None: True)])
def probe_newest_line():
    wipe(); on(); old_idle = {"at": now0 - 65 * MIN, "text": "Audit 09:00: idle, nothing verified", "kind": "audit_idle"}; ok = {"at": now0 - 5 * MIN, "text": "Audit 10:00: verified x", "kind": "audit"}
    put(1, act=130, hourly_audit={"log": [old_idle, ok]}); panes["team-back"] = "idle"
    return tick() == [] and mover_of(1) == "home-peer"
rule("3 the NEWEST line decides: an idle line followed by a verified one is not idle", probe_newest_line, [(HR, "idle_marked", lambda meta, now=None: any(e.get("kind") == "audit_idle" for e in HL.log_of(meta)))])
def probe_no_line():
    wipe(); on(); put(1, act=90, idle_line=False); panes["team-back"] = "idle"
    return tick() == [] and mover_of(1) == "home-peer"
rule("3 an item with no audit line at all is not handed on", probe_no_line, [(HR, "idle_marked", lambda meta, now=None: True), (HR, "last_line", lambda meta, now=None: {"at": now0 - 5 * MIN, "text": "x", "kind": "audit_idle"})])
def probe_old_line():
    wipe(); on(); put(1, act=600, hourly_audit={"log": [{"at": now0 - 7 * H, "text": "Audit 03:00: idle, nothing verified", "kind": "audit_idle"}]}); panes["team-back"] = "idle"
    return tick() == [] and mover_of(1) == "home-peer"
rule("3 an idle line older than 6 hours 15 minutes is no news (the hourly pass is off, or the item left the agent)", probe_old_line, [(HI, "FRESH", 10 ** 9)])
def probe_fresh_line():
    wipe(); on(); put(1, act=600, hourly_audit={"log": [{"at": now0 - 6 * H, "text": "Audit 03:00: idle, nothing verified", "kind": "audit_idle"}]}); panes["team-back"] = "idle"
    return tick() == ["a1"]
check("3 …and one 6 hours old (the slow cadence after a day of silence) still is", probe_fresh_line() is True)
def probe_moved_since():
    wipe(); on(); put(1, act=90); d = rd(1); d["activity"] = now0 - 2 * MIN; (T / "store/a/1.json").write_text(json.dumps(d)); panes["team-back"] = "idle"
    return tick() == [] and mover_of(1) == "home-peer" and sent == []
rule("3 an item its mover wrote to after the line is not handed on", probe_moved_since, [(SL, "clock", lambda item, mover="": 0.0)])
def probe_state_since():
    wipe(); on(); put(1, act=90); d = rd(1); d["state_updated"] = now0 - 2 * MIN; (T / "store/a/1.json").write_text(json.dumps(d)); panes["team-back"] = "idle"
    return tick() == [] and mover_of(1) == "home-peer"
rule("3 …and so is one whose state changed after it", probe_state_since, [(SL, "clock", lambda item, mover="": 0.0)])
def probe_bare_confirm():
    wipe(); on(); put(1, act=90); panes["team-back"] = "idle"           # `confirmed` two minutes ago is set by put(): a bare confirm moves nothing
    return tick() == ["a1"]
check("3 a bare confirm after the line is no activity: the item is still handed on", probe_bare_confirm() is True)
def probe_full_hour():
    # the first audit line is owed after 45 minutes, so an idle line can be younger than an hour of silence: the item is handed on only after a full hour (60:00 yes, 59:59 no)
    wipe(); on(); put(1, act=46); panes["team-back"] = "idle"           # silent 46 minutes at now0, its idle line 5 minutes old
    early, late = tick(), tick(now0 + 13 * MIN + 59)
    return early == [] and late == [] and mover_of(1) == "home-peer" and sent == [] and tick(now0 + 14 * MIN) == ["a1"]
rule("3 an item is handed on only after a full hour without activity, even with an idle line written inside the hour (59 minutes 59 seconds no, 60 minutes yes)", probe_full_hour, [(HR, "HOUR", 0.0)])

# ================================================================ 4. what is left alone
def left_alone(name, **kw):
    def probe():
        wipe(); on(); panes["team-back"] = "idle"
        put(1, act=90, **kw.get("meta", {}))
        if kw.get("extra"): kw["extra"]()
        return tick() == [] and mover_of(1) == kw.get("mover", "home-peer") and sent == []
    return probe
wake_far = time.strftime("%Y-%m-%dT%H:%M", time.gmtime(now0 + 9 * H + 4 * H))
cases4 = {
    "a hold with a dated wake": dict(meta=dict(hold=True, wake=wake_far)),
    "a hold with no wake": dict(meta=dict(hold=True)),
    "a parked item": dict(meta=dict(state="parked", hold=True, wake=wake_far)),
    "a stored wait (a relay)": dict(meta=dict(wait_kind="relay")),
    "an item behind an open one": dict(meta=dict(state="blocked", supplies="its output", after=["a2"]), extra=lambda: put(2, mover="home-peer2", act=30, idle_line=False)),
    "the owner's item": dict(meta=dict(needs=["decision"], ask="pick one", state="your-call", next="Oliver: pick"), mover="Oliver"),
    "an untaken hand-off to a back agent": dict(meta={HO.KEY: HO.new_record("home-peer", "", "team-aux", now0 - 90 * MIN)}),
    "an untaken hand-off to a front agent": dict(meta={HO.KEY: HO.new_record("home-peer", "", "home-main", now0 - 90 * MIN)}),
}
for name, kw in cases4.items():
    if "owner" in name:
        def probe(kw=kw):
            wipe(); on(); panes["team-back"] = "idle"; put(1, mover="Oliver", act=90, **kw["meta"]); return tick() == [] and sent == []
    else:
        probe = left_alone(name, **kw)
    check(f"4 {name} is left alone: nothing handed on, nobody told", probe() is True)
def probe_closed():
    wipe(); on(); panes["team-back"] = "idle"; put(1, act=90, status="completed", outcome="done"); return tick() == [] and sent == []
check("4 a closed item is left alone", probe_closed() is True)
def probe_wait_skipped():
    wipe(); on(); panes["team-back"] = "idle"; put(1, act=90, wait_kind="relay"); return tick() == [] and mover_of(1) == "home-peer" and sent == []
rule("4 a waiting item (the board shows it waiting) is skipped", probe_wait_skipped, [(SL, "reading", lambda *a, **k: "agent")])
def probe_held_skipped():
    wipe(); on(); panes["team-back"] = "idle"; put(1, act=90, hold=True); return tick() == [] and mover_of(1) == "home-peer" and sent == []
rule("4 an item on hold is skipped", probe_held_skipped, [(HI._wt, "is_parked", lambda it: False), (SL, "reading", lambda *a, **k: "agent")])
def probe_untaken():
    wipe(); on(); panes["team-back"] = "idle"; put(1, act=90, **{HO.KEY: HO.new_record("home-peer", "", "team-aux", now0 - 90 * MIN)}); return tick() == [] and mover_of(1) == "home-peer" and sent == []
rule("4 an untaken hand-off is left to the hand-off audit", probe_untaken, [(HO, "awaiting_session", lambda it: False)])
def probe_front_mover():
    wipe(); on(); panes["team-back"] = "idle"; put(1, mover="home-main", act=90); return tick() == [] and mover_of(1) == "home-main" and sent == []
rule("4 an item a front agent moves is left where it is (it is the owner's work)", probe_front_mover, [(telling, "front_keeper", lambda w, p: (False, ""))])
def front_case(**meta):
    """A front agent's item idle for 90 minutes, with `meta` over the default (a step of the front agent's own is open) → the ids a pass hands on, the stored mover."""
    wipe(); on(); panes["team-back"] = "idle"; put(1, mover="home-main", act=90, **meta); return tick(), mover_of(1)
def probe_front_own_step():
    got, mv = front_case(); return got == [] and mv == "home-main" and sent == []
rule("4 a front agent's item with an open step of the front agent's own is left where it is", probe_front_own_step, [(HI, "_front_step_open", lambda m, mover, same=None: False)])
def probe_front_his_step():
    from stackshot.tools import next_report as nr
    got, mv = front_case(next="Oliver: pick one", needs=["decision"], ask="pick one", state="your-call")
    return got == [] and mv == "home-main" and sent == [] and HI.due(nr.load_all(None), "1", now0) is None      # with no front test at all it is still skipped: the board's reading skips it
check("4 a front agent's item with an open step of the owner's is left where it is (skipped by the board's reading, with no front test given)", probe_front_his_step() is True)
def probe_front_answered():
    got, mv = front_case(next="", needs=[])
    return got == ["a1"] and mv == "team-back" and len(to_builder("team-back")) == 1
rule("4 a front agent's item the owner has answered, with no open step of the owner's or of the front agent's, is handed to the project's builder like any other idle item", probe_front_answered, [(HI, "_front_step_open", lambda m, mover, same=None: True)])
def probe_front_third_step():
    got, mv = front_case(next="team-aux: look at it", needs=["team-aux"])
    return got == ["a1"] and mv == "team-back"
rule("4 a step of a third session does not keep a front agent's item", probe_front_third_step, [(HI, "_front_step_open", lambda m, mover, same=None: True)])
def probe_front_renamed(same, mover="home-peer2"):
    """A front agent renamed to `mover` (the same session; both names are known panes here): the `next` line still names its old name, home-peer. -> whether the open step is taken as the front agent's own and the item stays (`due` gives no row)."""
    from stackshot.tools import next_report as nr
    wipe(); on(); panes["team-back"] = "idle"; put(1, mover=mover, act=90, next="home-peer: do the thing", needs=["home-peer"])
    CLK.t = now0
    try: return HI.due(nr.load_all(None), "a1", now0, lambda w, p: True, same) is None
    finally: CLK.t = None
_pair = lambda a, b: {str(a).casefold(), str(b).casefold()} <= {"home-peer", "home-peer2"}
check("4 renamed front agent: the open step still under its old name is the front agent's own when `same` knows the two names are one session", probe_front_renamed(_pair) is True)
check("4 renamed front agent: with no registry answer (the raw name compare) the old name is another session's step and the item is idle as before", probe_front_renamed(HI._same_name) is False)
check("4 renamed front agent: unrenamed, the step under the mover's own name keeps the item with the raw compare", probe_front_renamed(HI._same_name, mover="home-peer") is True)
check("4 renamed front agent: `_front_step_open` takes the optional `same` and defaults to the raw compare", HI._front_step_open(rd(1)["metadata"], "home-peer2", _pair) is True and HI._front_step_open(rd(1)["metadata"], "home-peer2") is False)
def probe_unreadable():
    wipe(); on(); panes["team-back"] = "idle"; put(1, act=90); d = rd(1); d["metadata"]["next"] = 7; d["metadata"]["needs"] = {"x": 1}; (T / "store/a/1.json").write_text(json.dumps(d))
    return isinstance(tick(), list)
check("4 an item whose record the board's model cannot read does not raise the pass", probe_unreadable() is True)

def probe_stale_view():
    wipe(); on(); put(1, act=90); panes["team-back"] = "idle"
    from stackshot.tools import next_report as nr
    view = nr.load_all(None)                                                     # the view the pass made: the item idle
    d = rd(1); d["activity"] = now0 - 1 * MIN; (T / "store/a/1.json").write_text(json.dumps(d))      # its mover wrote to it since
    return tick(items=view) == [] and mover_of(1) == "home-peer" and sent == []
rule("4 an item its mover wrote to after the pass read it is read again under the lock and left where it is", probe_stale_view,
     [(HI, "due", lambda items, gid, now, front=None, *a: {"mover": "home-peer", "project": "projects/alpha", "line_at": 0, "told_none": False})])

# ================================================================ 5. which builder is free
def first_pick(**setup):
    wipe(); on(); put(1, act=90)
    for k, v in setup.get("panes", {}).items(): panes[k] = v
    for k, v in setup.get("dead", {}).items(): dead[k] = v
    if setup.get("extra"): setup["extra"]()
    got = tick()
    return got, mover_of(1)
def probe_busy_pane():
    got, mv = first_pick(panes={"team-back": "busy", "team-aux": "idle"})
    return got == ["a1"] and mv == "team-aux"
rule("5 a builder whose pane is in a turn is not free: the next background agent of the project takes it", probe_busy_pane, [(HI, "pick_free", lambda c, busy, status, dead, same, frm="": next((x for x in c if x), ""))])
def probe_busy_item():
    got, mv = first_pick(panes={"team-back": "idle", "team-aux": "idle"}, extra=lambda: put(2, mover="team-back", act=10, idle_line=False))
    return got == ["a1"] and mv == "team-aux"
rule("5 a builder that moves an open item on an agent is not free", probe_busy_item, [(HI, "busy_movers", lambda items, now: [])])
def probe_busy_untaken():
    got, mv = first_pick(panes={"team-back": "idle", "team-aux": "idle"}, extra=lambda: put(2, mover="team-back", act=10, idle_line=False, **{HO.KEY: HO.new_record("team-back", "", "home-peer2", now0 - 3 * MIN)}))
    return got == ["a1"] and mv == "team-aux"
check("5 …an untaken hand-off to it counts: it is about to take that item", probe_busy_untaken() is True)
def probe_held_builder_free():
    got, mv = first_pick(panes={"team-back": "idle"}, extra=lambda: put(2, mover="team-back", act=10, idle_line=False, hold=True))
    return got == ["a1"] and mv == "team-back"
rule("5 a builder that moves only a held item is free", probe_held_builder_free, [(HI, "busy_movers", lambda items, now: [it.get("metadata", {}).get("mover") for it in items.values() if it.get("status") == "open"])])
def old_builders(project):      # the reverted rule: the project's own background agents, then every other project's agent whose mandate says build
    out = list(handoff_svc.handoff_background(project))
    reg = _anc.registry()
    return out + [n for n, r in _anc.session_roles(reg).items() if r.get("role") == "back" and not r.get("retired") and n not in out
                  and re.search(r"\bbuild", str(((reg.get(r.get("project", "")) or {}).get("agents") or {}).get(n) or ""), re.I)]
def probe_other_project():
    got, mv = first_pick(panes={"team-back": "busy", "team-aux": "busy", "other-back": "idle", "delta-one": "idle"})
    return got == [] and mv == "home-peer" and to_builder("other-back") == [] and to_builder("delta-one") == [] and len(to_main()) == 1
rule("5 with none of the project's own free, a builder of another project is not offered, however idle: the item stays and -main is told", probe_other_project, [(audit_ticks_svc, "_hand_idle_builders", old_builders)])
def probe_own_project_pick():
    wipe(); on(); put(1, act=90); put(2, act=90, project="projects/beta")
    for n in ("team-back", "team-aux", "other-back", "delta-one", "delta-two"): panes[n] = "idle"
    got = tick()
    return got == ["a1", "a2"] and mover_of(1) == "team-back" and mover_of(2) == "other-back"
rule("5 an item goes to a builder of its own project: an item of alpha to alpha's, an item of beta to beta's", probe_own_project_pick, [(audit_ticks_svc, "_hand_idle_builders", lambda project: ["other-back", "team-back"] if project == "projects/alpha" else ["team-back", "other-back"])])
def probe_beta_never_alpha():
    wipe(); on(); put(1, act=90, project="projects/beta"); panes["other-back"] = "busy"
    for n in ("team-back", "team-aux", "delta-one"): panes[n] = "idle"
    got = tick()
    return got == [] and mover_of(1) == "home-peer" and to_builder("team-back") == [] and to_builder("team-aux") == [] and to_builder("delta-one") == []
rule("5 an item of beta whose own builder is in a turn is not handed to alpha's or delta's idle builder", probe_beta_never_alpha, [(audit_ticks_svc, "_hand_idle_builders", old_builders)])
def probe_no_background_agent():
    wipe(); on(); put(1, act=90, project="projects/gamma")
    for n in ("team-back", "team-aux", "other-back", "delta-one", "delta-two", "lone-back"): panes[n] = "idle"
    with _Err() as e: got = tick()
    tm = [x for x in sent if x[1] == U["gamma-main"]]
    return (got == [] and mover_of(1) == "home-peer" and len(sent) == 2 and len(tm) == 1 and tm[0][3] == "stall_summary" and "no builder was free" in tm[0][2] and "stays with home-peer" in tm[0][2]
            and len(to_mover()) == 1 and len(history(1)) == 1 and "no builder was free to take it: a summary goes to gamma-main" in history(1)[0] and mt(1)["hand_idle"] == {"none_at": now0, "mover_told_at": now0}
            and "idle, no builder free" in e.text)
rule("5 a project with no background agent of its own keeps the item, however many builders other projects have idle: the History line and -main say so", probe_no_background_agent, [(audit_ticks_svc, "_hand_idle_builders", old_builders)])
def probe_no_background_agent_once():
    wipe(); on(); put(1, act=90, project="projects/gamma"); panes["team-back"] = "idle"
    tick(); tick(now0 + 10 * MIN); tick(now0 + 23 * H)
    return len([x for x in sent if x[1] == U["gamma-main"]]) == 1 and len(history(1)) == 1 and to_builder("team-back") == []
check("5 …and that is told once per item per 24 hours, as for any item with no builder free", probe_no_background_agent_once() is True)
def probe_two_builders():
    wipe(); on(); put(1, act=90, project="projects/delta"); put(2, act=90, project="projects/delta"); put(3, mover="delta-one", act=10, idle_line=False, project="projects/delta")
    for n in ("delta-one", "delta-two", "team-back", "other-back"): panes[n] = "idle"
    got = tick()
    return got == ["a1"] and mover_of(1) == "delta-two" and mover_of(2) == "home-peer" and to_builder("team-back") == [] and to_builder("other-back") == []
rule("5 a project with two builders: the one that moves an open item is not free, the other takes the first item, the second item stays (no builder of another project takes it)", probe_two_builders, [(audit_ticks_svc, "_hand_idle_builders", old_builders), (HI, "busy_movers", lambda items, now: [])])
# ---- 5b. build work goes to a builder, never to a receiver whose mandate is not building
def eps_idle(mover, panes_, **meta):
    wipe(); on(); put(1, act=90, mover=mover, project="projects/epsilon", **meta)
    for k, v in panes_.items(): panes[k] = v
    return tick()
def probe_build_other_builder():
    got = eps_idle("eps-one", {"eps-one": "idle", "eps-two": "idle", "eps-recv": "idle"})
    return got == ["a1"] and mover_of(1) == "eps-two" and to_builder("eps-recv") == []
check("5b a build item idle with its builder goes to the project's other builder when that one is free", probe_build_other_builder() is True)
def probe_build_none_free():
    got = eps_idle("eps-one", {"eps-one": "idle", "eps-two": "busy", "eps-recv": "busy"})
    return got == [] and mover_of(1) == "eps-one" and len(to_mover("eps-one")) == 1 and "no builder was free" in to_mover("eps-one")[0][2]
check("5b a build item with no other builder free stays with its mover, who is told", probe_build_none_free() is True)
def probe_build_only_receiver_live():
    got = eps_idle("eps-one", {"eps-one": "idle", "eps-two": "busy", "eps-recv": "idle"})
    return got == [] and mover_of(1) == "eps-one" and to_builder("eps-recv") == [] and len(to_mover("eps-one")) == 1
rule("5b a build item is never handed to a receiver agent, however idle: with only it live the item stays with its mover", probe_build_only_receiver_live, [(audit_ticks_svc, "_hand_idle_receivers", lambda project: [])])
def probe_build_front_mover():
    got = eps_idle("eps-main", {"eps-main": "idle", "eps-two": "busy", "eps-recv": "idle"}, next="", needs=[])      # an answered front item: no open step, idle like any other
    return got == [] and mover_of(1) == "eps-main" and to_builder("eps-recv") == []
rule("5b …nor is an idle item of a front agent", probe_build_front_mover, [(audit_ticks_svc, "_hand_idle_receivers", lambda project: [])])
def probe_nonbuild_unchanged():
    got = eps_idle("home-peer", {"home-peer": "idle", "eps-one": "busy", "eps-two": "busy", "eps-recv": "idle"})
    return got == ["a1"] and mover_of(1) == "eps-recv"
check("5b an item no builder or front agent holds keeps today's pick: the receiver may take it", probe_nonbuild_unchanged() is True)

def probe_two_builders_first():
    wipe(); on(); put(1, act=90, project="projects/delta")
    for n in ("delta-one", "delta-two", "team-back"): panes[n] = "idle"
    return tick() == ["a1"] and mover_of(1) == "delta-two"
check("5 …with both free and holding the same open items, the tie goes to the builder that is not the lead (admission order)", probe_two_builders_first() is True)
def probe_dead():
    got, mv = first_pick(panes={"team-back": "idle", "team-aux": "idle"}, dead={"team-back": "a retired session, its pane gone"})
    return got == ["a1"] and mv == "team-aux"
rule("5 a name known to have no pane is not free", probe_dead, [(HI, "pick_free", lambda c, busy, status, dead, same, frm="": next((x for x in c if x and status(x) != "busy"), ""))])
def probe_boom():
    got, mv = first_pick(panes={"team-back": "boom", "team-aux": "idle"})
    return got == ["a1"] and mv == "team-aux"
rule("5 a builder whose pane cannot be read is not free", probe_boom, [(HI, "pick_free", lambda c, busy, status, dead, same, frm="": next((x for x in c if x), ""))])
def probe_unknown_not_free():
    got, mv = first_pick(panes={})
    return got == [] and mover_of(1) == "home-peer" and len(to_main()) == 1 and "no builder was free" in to_main()[0][2]
rule("5 a builder the agent-state snapshot does not name (no word for it) is not free: nothing moves and -main is told that none was", probe_unknown_not_free,
     [(HI, "pick_free", lambda c, busy, status, dead, same, frm="": next((x for x in c if x and status(x) != "busy"), ""))])
# the same through the server's own read of the snapshot file (the fake above replaced by the real `_agent_state`): idle and fresh is free; busy, absent, unknown, not read, a stale snapshot are not
from stackshot.service import agent_state as _SVC
def _snap(agents, written_ago=60, schema=1):
    _SVC.path().write_text(json.dumps({"schema": schema, "written": now0 - written_ago, "received": now0 - written_ago, "agents": agents}))
def _ent(state, read=True, pane=None): return {"state": state, "since": now0 - 600, "why": "", "pane": pane or ("turn" if state == "busy" else "idle"), "read": read, "subagents": []}
def real_pick(agents, **kw):
    audit_ticks_svc._agent_state = _real_agent_state
    try:
        wipe(); on(); put(1, act=90); _snap(agents, **kw)
        got = tick()
        return got, mover_of(1)
    finally:
        audit_ticks_svc._agent_state = fake_agent_state; _SVC.path().unlink(missing_ok=True)
def probe_snapshot_idle_only():
    a = real_pick({"team-back": _ent("idle"), "team-aux": _ent("idle")})
    b = real_pick({"team-back": _ent("busy"), "team-aux": _ent("idle")})
    c = real_pick({"team-aux": _ent("idle")})                                     # team-back absent from the snapshot
    d = real_pick({"team-back": _ent("unknown", read=False), "team-aux": _ent("idle")})
    e = real_pick({"team-back": _ent("unknown"), "team-aux": _ent("idle")})       # a state the sender could not tell
    f = real_pick({"Team-Back": _ent("idle")})                                   # a name in another case is the same agent
    return a == (["a1"], "team-back") and b == (["a1"], "team-aux") and c == (["a1"], "team-aux") and d == (["a1"], "team-aux") and e == (["a1"], "team-aux") and f == (["a1"], "team-back")
rule("5 through the snapshot file: a builder is free only when the fresh snapshot names it and says idle; busy, missing, unread and unknown ones are passed over for the next", probe_snapshot_idle_only,
     [(HI, "pick_free", lambda c, busy, status, dead, same, frm="": next((x for x in c if x and status(x) != "busy"), ""))])
def probe_snapshot_none_free():
    got_ = [real_pick({}), real_pick({"team-back": _ent("busy"), "team-aux": _ent("busy")}), real_pick({"team-back": _ent("idle")}, written_ago=16 * 60),
            real_pick({"team-back": _ent("idle")}, written_ago=-10 * 60), real_pick({"team-back": _ent("idle")}, schema=2)]
    return all(x == ([], "home-peer") for x in got_)
rule("5 …an empty snapshot, one where every builder is busy, one over 15 minutes old, one dated ahead of the clock and one of another schema free nobody: nothing moves", probe_snapshot_none_free,
     [(HI, "pick_free", lambda c, busy, status, dead, same, frm="": next((x for x in c if x and status(x) != "busy"), ""))])
def probe_own_mover():
    wipe(); on(); put(1, mover="delta-two", act=90, project="projects/delta"); panes["delta-one"] = "idle"; panes["delta-two"] = "idle"
    got = tick()
    return got == ["a1"] and mover_of(1) == "delta-one"
rule("5 an idle item a builder moves goes to ANOTHER builder, never back to the same one", probe_own_mover, [(HI, "busy_movers", lambda items, now: []), (HI, "pick_free", lambda c, busy, status, dead, same, frm="": next((x for x in c if x), ""))])

# ================================================================ 6. no builder free
def all_busy():
    for n in ("team-back", "team-aux", "other-back"): panes[n] = "busy"
def probe_none_free():
    wipe(); on(); put(1, act=90); all_busy()
    got = tick()
    return (got == [] and mover_of(1) == "home-peer" and len(to_main()) == 1 and len(sent) == 2 and "no builder was free" in to_main()[0][2] and "stays with home-peer" in to_main()[0][2] and "Oliver" not in to_main()[0][2].split("\n", 1)[1].replace("nothing here is for Oliver", "")
            and len(to_mover()) == 1 and to_mover()[0][3] == "stall" and "no builder was free to take it" in to_mover()[0][2] and "again every hour" in to_mover()[0][2] and "no activity on it for about 1 hour " in to_mover()[0][2]
            and "Oliver" not in to_mover()[0][2].split("\n", 1)[1].replace("nothing here is for Oliver", ""))
rule("6 with no builder free nothing moves, -main is told that none was and the mover is told it holds the idle item, and nobody else", probe_none_free, [(HI, "pick_free", lambda c, busy, status, dead, same, frm="": next((x for x in c if x), ""))])
wipe(); on(); put(1, act=90); all_busy(); tick()
h6 = history(1)
check("6 one History line says so, and the item keeps its mover and its record", len(h6) == 1 and h6[0] == "no activity for an hour and nothing verified, but no builder was free to take it: a summary goes to home-main, and the audit tells home-peer every hour while it stays idle" and mt(1)["hand_idle"] == {"none_at": now0, "mover_told_at": now0}, (h6, mt(1).get("hand_idle")))
check("6 the pass leaves the item's hand-off alone: no record, the next lines as they were", HO.record_of(rd(1)) is None or not HO.record_of(rd(1)), HO.record_of(rd(1)))
def probe_once_per_day():
    wipe(); on(); put(1, act=90); all_busy()
    tick(); n1 = len(to_main())
    tick(now0 + 10 * MIN); tick(now0 + 8 * H); tick(now0 + 23 * H)
    return n1 == 1 and len(to_main()) == 1 and len(history(1)) == 1
rule("6 -main is told that none was free once per item per 24 hours, not every tick", probe_once_per_day, [(HI, "none_told_recently", lambda meta, now: False)])
def probe_told_again_next_day():
    wipe(); on(); put(1, act=90); all_busy(); tick()
    d = rd(1); d["metadata"]["hourly_audit"] = {"log": [{"at": now0 + 24 * H - 5 * MIN, "text": "Audit: idle, nothing verified", "kind": "audit_idle"}]}; (T / "store/a/1.json").write_text(json.dumps(d))
    tick(now0 + 24 * H + MIN)
    return len(to_main()) == 2 and len(history(1)) == 2
check("6 …and again after 24 hours while it stays idle", probe_told_again_next_day() is True)
def probe_batched():
    wipe(); on(); put(1, act=90); put(2, act=90); put(3, act=90); all_busy(); tick()
    return len(to_main()) == 1 and to_main()[0][2].count("\n- ") == 3 and sorted(to_main()[0][0].split(",")) == ["a1", "a2", "a3"]
check("6 several items with no builder free are one message to -main, one line each", probe_batched() is True)
# a project whose page names no -main agent
def probe_no_main():
    wipe(); on(); put(1, act=90); all_busy()
    real = _agents._main_agent; _agents._main_agent = lambda p: ""
    try: tick()
    finally: _agents._main_agent = real
    return len(sent) == 1 and len(to_mover()) == 1 and len(history(1)) == 1 and "the project has no -main agent to tell, and the audit tells home-peer every hour" in history(1)[0]
check("6 a project with no -main agent gets the History line and the mover's message, and nobody else is told", probe_no_main() is True)

# the mover is told again every hour while the item stays idle, and a second pass inside the hour tells nobody
def probe_mover_hourly():
    wipe(); on(); put(1, act=90); all_busy(); tick(); n0 = len(to_mover())
    tick(now0 + 10 * MIN); n1 = len(to_mover())            # inside the hour: not again
    tick(now0 + 56 * MIN); n2 = len(to_mover())            # an hour (less the tick's slack) after the first: again
    tick(now0 + 70 * MIN); n3 = len(to_mover())            # inside the hour of the second
    tick(now0 + 112 * MIN); n4 = len(to_mover())           # and again
    return [n0, n1, n2, n3, n4] == [1, 1, 2, 2, 3] and len(history(1)) == 1 and len(to_main()) == 1 and "about 2 hours " in to_mover()[1][2] and "about 3 hours " in to_mover()[2][2]
rule("6 the mover of an item no builder was free to take is told again every hour while it stays idle: not inside the hour, one History line for the stretch and -main still told once", probe_mover_hourly,
     [(HI, "MOVER_EVERY", 10 ** 9)])
def probe_record_keeps():
    m = {}; HI.mark_mover_told(m, now0); HI.mark_none(m, now0 + 5)
    kept = m["hand_idle"].get("mover_told_at") == now0 and m["hand_idle"].get("none_at") == now0 + 5
    HI.mark_handed(m, now0 + 9, "a", "b")
    return kept and "mover_told_at" not in m["hand_idle"] and HI.mover_first({}, now0) and not HI.mover_first(m_told := {"hand_idle": {"mover_told_at": now0}}, now0 + HI.MOVER_STRETCH - 1) and HI.mover_first(m_told, now0 + HI.MOVER_STRETCH + 1)
rule("6 the record of the mover's last tell survives the day's note to -main, is dropped by a hand-over, and the first tell of a stretch is told apart from its repeats", probe_record_keeps,
     [(HI, "mark_handed", lambda meta, now, frm, to: meta.__setitem__("hand_idle", {**meta.get("hand_idle", {}), "handed_at": now}))])
def probe_mover_stops_when_it_works():
    wipe(); on(); put(1, act=90); all_busy(); tick()
    d = rd(1); d["activity"] = now0 + 30 * MIN; d["written_at"] = now0 + 30 * MIN; d["written_by"] = "home-peer"; (T / "store/a/1.json").write_text(json.dumps(d))      # the mover wrote to it after the idle line
    tick(now0 + 56 * MIN); tick(now0 + 112 * MIN)
    return len(to_mover()) == 1 and mover_of(1) == "home-peer"
rule("6 …and the tells end when the mover works on the item", probe_mover_stops_when_it_works, [(SL, "clock", lambda item, mover="": 0.0)])
def probe_mover_then_builder():
    wipe(); on(); put(1, act=90); all_busy(); tick()
    panes["team-back"] = "idle"; got = tick(now0 + 10 * MIN)
    n = len(to_mover())
    got2 = tick(now0 + 56 * MIN)
    return got == ["a1"] and mover_of(1) == "team-back" and n == 1 and len(to_mover()) == 1 and got2 == [] and len(to_builder("team-back")) == 1
check("6 …and a builder that frees up takes the item at the next pass, and the old mover is not told again", probe_mover_then_builder() is True)
def probe_mover_is_main():
    wipe(); on(); put(1, mover="home-main", act=90, next="", needs=[]); all_busy()      # the owner answered it: a front agent's idle item is an ordinary one, and its mover is the project's -main
    got = tick()
    return got == [] and mover_of(1) == "home-main" and len(to_main()) == 1 and "again every hour" in to_main()[0][2] and to_main()[0][3] == "stall" and "stays with" not in to_main()[0][2] and len(sent) == 1
check("6 a -main agent that is itself the mover is told once, as the mover, never twice", probe_mover_is_main() is True)

# ================================================================ 7. the limits
def probe_day_limit():
    wipe(); on(); put(1, act=90, project="projects/delta"); panes["delta-one"] = "idle"; panes["delta-two"] = "idle"
    first = tick()
    d = rd(1); d["metadata"].pop(HO.KEY, None)      # the hand-off was taken: only the 24-hour limit is left to hold the item
    d["metadata"]["hourly_audit"] = {"log": [{"at": now0 + 10 * H - 5 * MIN, "text": "Audit: idle, nothing verified", "kind": "audit_idle"}]}; (T / "store/a/1.json").write_text(json.dumps(d))
    second = tick(now0 + 10 * H)
    return first == ["a1"] and second == [] and mover_of(1) == "delta-two"
rule("7 an item is handed on once in 24 hours", probe_day_limit, [(HI, "handed_recently", lambda meta, now: False)])
def probe_day_again():
    wipe(); on(); put(1, act=90, project="projects/delta"); panes["delta-one"] = "idle"; panes["delta-two"] = "idle"
    first = tick()
    d = rd(1); d["metadata"].pop(HO.KEY, None)
    d["metadata"]["hourly_audit"] = {"log": [{"at": now0 + 25 * H - 5 * MIN, "text": "Audit: idle, nothing verified", "kind": "audit_idle"}]}; (T / "store/a/1.json").write_text(json.dumps(d))
    second = tick(now0 + 25 * H)
    return first == ["a1"] and second == ["a1"] and mover_of(1) == "delta-one" and mt(1)["hand_idle"]["from"] == "delta-two"
check("7 …and may be handed on again once it has been idle for 24 hours more (to another builder: the one that had it is not free)", probe_day_again() is True)
def probe_cap():
    wipe(); on()
    for i in range(1, 6): put(i, act=90)
    for n in ("team-back", "team-aux", "other-back", "lone-back"): panes[n] = "idle"
    real = audit_ticks_svc._hand_idle_builders; audit_ticks_svc._hand_idle_builders = lambda project: ["team-back", "team-aux", "other-back", "lone-back"]      # four free builders, five idle items
    try: got = tick(); more = tick(now0 + 10 * MIN)
    finally: audit_ticks_svc._hand_idle_builders = real
    return len(got) == 3 and len(more) <= 3 and len(set(mover_of(i) for i in range(1, 6)) - {"home-peer"}) == len(got) + len(more)
rule("7 at most three items are handed on in one pass (the next pass goes on with the rest)", probe_cap, [(HI, "MAX_PER_TICK", 99)])
def probe_distinct():
    wipe(); on()
    for i in range(1, 4): put(i, act=90)
    panes["team-back"] = "idle"; panes["team-aux"] = "busy"; panes["other-back"] = "busy"
    got = tick()
    return got == ["a1"] and mover_of(1) == "team-back" and mover_of(2) == "home-peer" and mover_of(3) == "home-peer"
rule("7 a builder that took an item this pass is no longer free: with one builder only the first item goes", probe_distinct, [(HI, "pick_free", lambda c, busy, status, dead, same, frm="": next((x for x in c if x and status(x) != "busy"), ""))])

# ================================================================ 8. a torn entry
def probe_torn_log():
    wipe(); on(); good = {"at": now0 - 5 * MIN, "text": "Audit 10:00: idle, nothing verified", "kind": "audit_idle"}
    torn = [{"at": "bad", "text": "x", "kind": "audit"}, {"at": float("inf"), "text": "x", "kind": "audit"}, {"at": 1e30, "text": "x", "kind": "audit"}, {"at": float("nan"), "text": "x", "kind": "audit"},
            {"at": now0 - 1, "kind": "audit"}, {"at": now0 - 2, "text": 7, "kind": "audit"}, {"at": None, "text": "x", "kind": "audit"}, "not a dict", {"at": True, "text": "x", "kind": "audit"}]
    put(1, act=90, hourly_audit={"log": [good] + torn}); panes["team-back"] = "idle"
    try: got = tick()
    except Exception as e_: return f"raised {e_!r}"
    return got == ["a1"] and mover_of(1) == "team-back"
rule("8 an hourly log holding torn entries does not raise, and the one good idle line is read", probe_torn_log, [(HL, "_well_formed", lambda x: True)])
def probe_torn_record():
    wipe(); on(); put(1, act=90, hand_idle={"handed_at": "yesterday", "none_at": float("nan"), "to": 5}); panes["team-back"] = "idle"
    try: got = tick()
    except Exception as e_: return f"raised {e_!r}"
    return got == ["a1"] and mover_of(1) == "team-back" and mt(1)["hand_idle"]["to"] == "team-back"
rule("8 a torn record of this pass (a stamp that is no number) does not raise and blocks nothing", probe_torn_record, [(HI, "_within", lambda stamp, now: now - stamp < HI.DAY)])
def probe_future_stamp():
    wipe(); on(); put(1, act=90, hand_idle={"handed_at": now0 + 400 * 86400.0}); panes["team-back"] = "idle"
    return tick() == ["a1"]
rule("8 a hand-over stamp dated far ahead blocks nothing (a clock set wrong once must not hold an item for good)", probe_future_stamp, [(HI, "_within", lambda stamp, now: isinstance(stamp, (int, float)) and now - stamp < HI.DAY)])
def probe_torn_item():
    wipe(); on(); put(1, act=90); items = {"a1": rd(1), "a2": {"status": "open", "metadata": "torn"}, "a3": {"status": "open"}}; panes["team-back"] = "idle"
    try: return isinstance(tick(items=items), list)
    except Exception as e_: return f"raised {e_!r}"
check("8 an item that cannot be read at all is left out and stops no other", probe_torn_item() is True, probe_torn_item())

# ================================================================ 9. the tick
wipe(); on(); put(1, act=90); panes["team-back"] = "idle"
_cfg.CFG["audit"]["hourly_line"] = True
order = []
real_hourly, real_hand = audit_ticks_svc._hourly_tick, audit_ticks_svc._hand_idle_tick
audit_ticks_svc._hourly_tick = lambda *a, **k: (order.append("hourly"), real_hourly(*a, **k))[1]
audit_ticks_svc._hand_idle_tick = lambda *a, **k: (order.append("hand"), real_hand(now=now0, *a, **k))[1]
try:
    CLK.t = now0
    audit_ticks_svc._hourly_tick = lambda *a, **k: (order.append("hourly"), [])[1]
    audit_ticks_svc._silence_tick()
finally:
    CLK.t = None
check("9 `_silence_tick` runs the hand-over after the hourly line, and it hands the idle item on", order == ["hourly", "hand"] and mover_of(1) == "team-back", (order, mover_of(1)))
def boom(*a, **k): raise OSError("store gone")
audit_ticks_svc._hand_idle_tick = boom
order.clear()
with _Err() as err9: audit_ticks_svc._silence_tick()
check("9 a failure in the hand-over is a stderr line and stops nothing", "idle items not handed on: OSError" in err9.text, err9.text)
audit_ticks_svc._hourly_tick, audit_ticks_svc._hand_idle_tick = real_hourly, real_hand
_cfg.CFG["audit"]["mode"] = "agent"
wipe(); on(); put(1, act=90); panes["team-back"] = "idle"
audit_ticks_svc._silence_tick()
check("9 the tick stands still when the audit runs in agent mode", mover_of(1) == "home-peer")
_cfg.CFG["audit"]["mode"] = "script"

# ================================================================ 10. the idle mover's tell, with hand_idle off
def mtick(at=None, **kw):
    at = now0 if at is None else at
    CLK.t = at
    try: return audit_ticks_svc._mover_tell_tick(now=at, **kw)
    finally: CLK.t = None
_cfg.CFG["audit"].pop("mover_tell", None)
check("10 the example config documents `mover_tell = true` in [audit], and absent it is on", re.search(r"(?m)^mover_tell = true\b", pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8")) is not None and HI.tell_enabled() is True)
def probe_tell_hand_idle_off():
    wipe(); off(); put(1, act=90); panes["team-back"] = "idle"
    got = mtick(); m_ = mt(1)
    return (got == ["a1"] and len(to_mover()) == 1 and len(sent) == 1 and mover_of(1) == "home-peer" and "no update for over an hour; update it or hand it back" in to_mover()[0][2]
            and "builder" not in to_mover()[0][2] and to_mover()[0][3] == "stall" and m_["hand_idle"] == {"mover_told_at": now0} and len(history(1)) == 1)
rule("10 with hand_idle off an idle on-agent item tells its mover (one short message, one History line) and goes to nobody", probe_tell_hand_idle_off, [(HI, "tell_all", lambda *a, **k: [])])
def probe_tell_names_park():
    wipe(); off(); put(1, act=90); mtick(); one = to_mover()[0][2] if to_mover() else ""
    wipe(); sent.clear(); off(); put(1, act=90); put(2, act=90); mtick(); two = to_mover()[0][2] if to_mover() else ""
    return ("or park it with `until` and a `wait_reason` (a date over 7 days out takes `wait_kind=\"time\"` and a `wait_basis` instead) if its open steps only wait for a time or an outside event" in one and one.count("park it") == 1
            and "update each or hand it back, or park it with `until` and a `wait_reason`" in two and two.count("park it") == 1)
rule("10 the tell names the park as an exit, in the one-item message and once in the several-item one", probe_tell_names_park, [(audit_ticks_svc, "PARK_EXIT", "")])
def probe_tell_once_an_hour():
    wipe(); off(); put(1, act=90); mtick(); n0 = len(to_mover())
    mtick(now0 + 10 * MIN); n1 = len(to_mover())
    mtick(now0 + 50 * MIN); n2 = len(to_mover())
    return [n0, n1, n2] == [1, 1, 1]
rule("10 not told twice inside an hour", probe_tell_once_an_hour, [(HI, "MOVER_EVERY", 0.0)])
def probe_tell_again():
    wipe(); off(); put(1, act=90); mtick(); mtick(now0 + 56 * MIN); n1 = len(to_mover()); mtick(now0 + 70 * MIN); n2 = len(to_mover()); mtick(now0 + 112 * MIN)
    return [n1, n2, len(to_mover())] == [2, 2, 3] and len(history(1)) == 1 and mover_of(1) == "home-peer"
rule("10 told again after an hour, at most once an hour, one History line for the stretch, the item never moves", probe_tell_again, [(HI, "MOVER_EVERY", 10 ** 9)])
def probe_tell_waiting():
    wipe(); off(); put(1, act=90, wait_kind="relay"); return mtick() == [] and sent == [] and "hand_idle" not in mt(1)
rule("10 an item that reads waiting is not told of", probe_tell_waiting, [(SL, "reading", lambda *a, **k: "agent")])
real_queued = SL.queued
def rd_all(): return audit_ticks_svc._hooks().next_report_all(None)
def probe_tell_queued():
    wipe(); off(); put(1, act=90); put(2, act=10, idle_line=False, last_activity={"at": now0 - 10 * MIN, "kind": "audit", "what": "audit verified the mover's pane is in a turn"})
    _cfg.CFG.setdefault("model", {})["queued_behind"] = True
    try: return real_queued(rd_all(), now0, audit_ticks_svc._silence_env()) == {"a1": "a2"} and mtick() == [] and sent == [] and "hand_idle" not in mt(1)
    finally: _cfg.CFG["model"].pop("queued_behind", None)
rule("10 an item queued behind another of its mover's is not told of", probe_tell_queued, [(SL, "queued", lambda *a, **k: {})])
def probe_tell_owner():
    wipe(); off(); put(1, mover="Oliver", act=90, needs=["decision"], ask="pick one", state="your-call", next="Oliver: pick"); return mtick() == [] and sent == []
check("10 the owner's item tells nobody", probe_tell_owner() is True)
def probe_tell_off():
    wipe(); off(); put(1, act=90); _cfg.CFG["audit"]["mover_tell"] = False
    try: return HI.tell_enabled() is False and mtick() == [] and sent == [] and "hand_idle" not in mt(1)
    finally: _cfg.CFG["audit"].pop("mover_tell", None)
rule("10 with mover_tell false nobody is told and nothing is written", probe_tell_off, [(HI, "tell_enabled", lambda: True)])
def probe_tell_fresh_read():
    wipe(); off(); put(1, act=90); snap = audit_ticks_svc._hooks().next_report_all(None)
    d = rd(1); d["activity"] = now0 + 1; d["written_at"] = now0 + 1; d["written_by"] = "home-peer"; (T / "store/a/1.json").write_text(json.dumps(d))
    return mtick(items=snap) == [] and sent == []
check("10 the item is read again under the lock: a write after the pass read it ends the tell", probe_tell_fresh_read() is True)
def probe_tell_with_hand_idle_on():
    wipe(); on(); put(1, act=90); all_busy(); tick(); n0 = len(to_mover()); mtick()
    return n0 == 1 and len(to_mover()) == 1
check("10 with hand_idle on and no builder free the two never tell the same mover twice (one clock)", probe_tell_with_hand_idle_on() is True)
off()
REAL_BT, REAL_HO, REAL_PK = audit_ticks_svc._busy_tell_tick, audit_ticks_svc._front_handon_tick, audit_ticks_svc._front_pickup_tick      # section 10 below swaps these ticks out and keeps them out
real_h, real_hd, real_mt = audit_ticks_svc._hourly_tick, audit_ticks_svc._hand_idle_tick, audit_ticks_svc._mover_tell_tick
order10 = []
audit_ticks_svc._hourly_tick = lambda *a, **k: order10.append("hourly"); audit_ticks_svc._hand_idle_tick = lambda *a, **k: order10.append("hand"); audit_ticks_svc._mover_tell_tick = lambda *a, **k: order10.append("tell")
audit_ticks_svc._front_handon_tick = lambda *a, **k: None; audit_ticks_svc._front_pickup_tick = lambda *a, **k: None; audit_ticks_svc._busy_tell_tick = lambda *a, **k: None; audit_ticks_svc._anchor_daily_tick = lambda *a, **k: None
try:
    audit_ticks_svc._silence_tick()
    def boom10(*a, **k): raise OSError("store gone")
    audit_ticks_svc._mover_tell_tick = boom10
    with _Err() as err10: audit_ticks_svc._silence_tick()
finally:
    audit_ticks_svc._hourly_tick, audit_ticks_svc._hand_idle_tick, audit_ticks_svc._mover_tell_tick = real_h, real_hd, real_mt
check("10 `_silence_tick` runs the mover's tell after the hand-over", order10[:3] == ["hourly", "hand", "tell"], order10)
check("10 a failure in the mover's tell is a stderr line and stops the rest", "idle movers not told: OSError" in err10.text and order10[3:] == ["hourly", "hand"], (err10.text, order10))

# ================================================================ 10b. an item its mover STARTED stays with it
STEPS_IP = [{"text": "home-peer: do the thing", "status": "open", "by": "", "at": 0, "tag": {"text": "coding", "state": "in progress", "ts": now0 - 95 * MIN}}]
def probe_started_stays():
    wipe(); on(); put(1, act=90, steps=STEPS_IP); put(2, act=90); panes["team-back"] = "idle"
    got = tick(); mover_got = mtick()
    return (got == ["a2"] and mover_of(2) == "team-back" and mover_of(1) == "home-peer" and "hand_idle" not in mt(1) | {} or "handed_at" not in mt(1).get("hand_idle", {})) and mover_got == ["a1"] \
        and len(to_builder("team-back")) == 1 and "a1" not in str(to_main()) and len(to_mover()) == 1 and "no update for over an hour" in to_mover()[0][2]
rule("10b with a mover's started item and an unstarted one idle, only the unstarted one goes to the free builder; the started one stays and its mover is told", probe_started_stays, [(HI, "started_reason", lambda *a, **k: "")])
def probe_started_history():
    wipe(); on(); put(1, act=90, steps=STEPS_IP); all_busy(); tick(); mtick()
    h = history(1)
    return len(h) == 1 and "has started it, so it stays with home-peer" in h[0] and "no builder was free" not in h[0] and len(to_main()) == 0
rule("10b a started item with no builder free gets its own one History line (not 'no builder was free'), and -main is told nothing", probe_started_history, [(HI, "started_reason", lambda *a, **k: "")])
def probe_started_once():
    wipe(); on(); put(1, act=90, steps=STEPS_IP); panes["team-back"] = "idle"
    tick(); mtick(); mtick(now0 + 56 * MIN); tick(now0 + 56 * MIN)
    return len(history(1)) == 1 and len(to_mover()) == 2 and mover_of(1) == "home-peer"
check("10b the History line is once per stretch; the hourly tell repeats", probe_started_once() is True)
off()

# ================================================================ 11. a failed job's item that nobody progresses
from stackshot.service import job_alert as _job_alert_svc
_cfg.CFG["job_alert"] = {"intervals": {"nightly.service": "once"}}      # its item opens at the first failed run
def job_item(project):
    """File the item the way a machine does (the job-failed route's own code) and return its id; a script's items live in the store's `s` folder."""
    for p_ in (T / "store/s").glob("*.json"): p_.unlink()
    ran_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(min(now0, time.time())))
    st, out = _job_alert_svc._jobalert_failed_post("a", {"unit": "nightly.service", "host": "testbox", "time": ran_at, "project": project})
    assert st == 200 and out["action"] == "opened", (st, out)
    return out["item"]
def job_meta(gid): return json.loads((T / f"store/s/{gid[1:]}.json").read_text())["metadata"]
def job_history(gid): return [e["text"] for e in ST.log_of(job_meta(gid))]
def two_hours_later():
    """The hourly audit line, then the hand-over, as the ten-minute tick runs them, with nothing written to the item since it was filed."""
    at = max(now0, time.time()) + 2 * H
    CLK.t = at
    try:
        audit_ticks_svc._hourly_tick(now=at)
        return audit_ticks_svc._hand_idle_tick(now=at)
    finally: CLK.t = None
wipe(); on(); i = job_item("projects/delta")
first = job_meta(i).get("mover"); second = "delta-two" if first == "delta-one" else "delta-one"; panes["delta-one"] = "idle"; panes["delta-two"] = "idle"
check("11 the item is filed on one of the project's builders", first in ("delta-one", "delta-two"), first)
sent.clear(); got = two_hours_later()
m11 = job_meta(i)
check("11 two hours with nothing written: the idle hand-over passes the job's item to the project's other builder", got == [i] and m11.get("mover") == second, (got, first, second, m11.get("mover"), job_history(i)))
check("11 …the History line says why and who had it, and the new mover is told", job_history(i)[-1:] == [f"handed to {second}: no activity for an hour, nothing verified (it was with {first})"] and len(to_builder(second)) == 1, (job_history(i), sent))
check("11 …it stays the job's item (the next success still closes it) and asks the owner nothing", m11.get("job_alert") == "nightly.service on testbox" and not m11.get("ask") and "decision" not in (m11.get("needs") or []), m11)
ok_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time()))
st11, out11 = _job_alert_svc._jobalert_ok_post("a", {"unit": "nightly.service", "host": "testbox", "time": ok_at})
check("11 …and the next success closes it under its new mover", st11 == 200 and out11["closed"] == [i], (st11, out11))
wipe(); on(); i = job_item("projects/beta"); panes["other-back"] = "idle"
sent.clear(); got = two_hours_later()
check("11 a project with one builder has nobody to hand to: the item stays and that builder is told it holds an idle item", got == [] and job_meta(i).get("mover") == "other-back" and len(to_builder("other-back")) == 1, (got, job_meta(i).get("mover"), sent))
for p_ in (T / "store/s").glob("*.json"): p_.unlink()
off(); _cfg.CFG.pop("job_alert", None)

# ================================================================ 12. a sleeping session: the mover is told once per sleep, a sleeping builder is never free
SLEEP_IDX = {}
_real_index = _fleet_sessions_registry._sessions_index
_fleet_sessions_registry._sessions_index = lambda: SLEEP_IDX
def iso(t): return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
def sleep(name, since):
    if since is None: SLEEP_IDX.pop(U[name], None)
    else: SLEEP_IDX[U[name]] = {"name": name, "machine": "a", "sleeping": iso(since)}
def sleep_reset(): SLEEP_IDX.clear()
def probe_sleeping_told_once():
    wipe(); sleep_reset(); on(); put(1, act=90); all_busy(); sleep("home-peer", now0 - 30 * MIN)
    tick(); n0 = len(to_mover()); tick(now0 + 56 * MIN); n1 = len(to_mover()); tick(now0 + 112 * MIN); n2 = len(to_mover()); tick(now0 + 300 * MIN)
    sleep_reset(); return [n0, n1, n2, len(to_mover())] == [1, 1, 1, 1] and len(to_main()) == 1 and to_mover()[0][3] == "stall"
rule("12 a sleeping mover is told once, and not again after MOVER_EVERY passes while the same sleep lasts (-main still told once)", probe_sleeping_told_once, [(audit_ticks_svc, "_sleep_since", lambda who, idx=None: 0.0)])
def probe_sleep_again():
    wipe(); sleep_reset(); on(); put(1, act=90); all_busy(); sleep("home-peer", now0 - 30 * MIN)
    tick(); tick(now0 + 56 * MIN); n1 = len(to_mover())
    sleep("home-peer", None); sleep("home-peer", now0 + 60 * MIN)      # woke, then slept again: a newer sleep
    tick(now0 + 120 * MIN); n2 = len(to_mover()); tick(now0 + 180 * MIN); n3 = len(to_mover())
    sleep_reset(); return [n1, n2, n3] == [1, 2, 2]
rule("12 a mover that woke and slept again gets one new tell for the new sleep, and no more while that sleep lasts", probe_sleep_again, [(HI, "told_since", lambda meta, since, now: False)])
def probe_awake_every():
    wipe(); sleep_reset(); on(); put(1, act=90); all_busy()
    tick(); tick(now0 + 10 * MIN); tick(now0 + 56 * MIN); tick(now0 + 112 * MIN)
    return len(to_mover()) == 3
check("12 an awake mover is told every MOVER_EVERY as before", probe_awake_every() is True)
def probe_sleeper_not_free():
    wipe(); sleep_reset(); on(); put(1, act=90); panes["team-back"] = "idle"; panes["team-aux"] = "idle"; sleep("team-back", now0 - 10 * MIN)
    got = tick(); a = (got, mover_of(1))
    wipe(); sleep_reset(); on(); put(1, act=90); panes["team-back"] = "idle"; sleep("team-back", now0 - 10 * MIN)
    got = tick(); b = (got, mover_of(1), len(to_main()))
    wipe(); sleep_reset(); on(); put(1, act=90); panes["team-back"] = "idle"; panes["team-aux"] = "idle"
    c = (tick(), mover_of(1))
    return a == (["a1"], "team-aux") and b == ([], "home-peer", 1) and c == (["a1"], "team-back")
rule("12 a sleeping builder is skipped by the free test (the next idle one takes the item, none free keeps it), an awake one is picked", probe_sleeper_not_free, [(audit_ticks_svc, "_sleep_since", lambda who, idx=None: 0.0)])
def probe_balancer_skips_sleeper():
    load = {}; same = HO.ho_same if hasattr(HO, "ho_same") else (lambda a, b: a == b)
    sleep_reset(); sleep("team-back", now0 - 10 * MIN)
    dead_ = lambda who: audit_ticks_svc._builder_dead(who, SLEEP_IDX)
    got = HI.pick_least(["team-back", "team-aux"], load, lambda w: "idle", dead_, same, "home-peer")
    sleep_reset(); return got == "team-aux"
rule("12 the balancer's least-loaded pick does not pick a sleeping builder", probe_balancer_skips_sleeper, [(audit_ticks_svc, "_sleep_since", lambda who, idx=None: 0.0)])
def probe_read_fails_open():
    wipe(); sleep_reset(); on(); put(1, act=90); all_busy(); sleep("home-peer", now0 - 30 * MIN)
    def boom(*a, **k): raise OSError("sleep marks unreadable")
    real = audit_ticks_svc._lv.sleeping; audit_ticks_svc._lv.sleeping = boom
    try:
        with _Err() as e_:
            tick(); tick(now0 + 56 * MIN)
            wipe_sent = len(to_mover())
            bld = audit_ticks_svc._builder_dead("team-back", SLEEP_IDX)
    finally: audit_ticks_svc._lv.sleeping = real
    sleep_reset(); return wipe_sent == 2 and bld == "" and "sleep" in e_.text
rule("12 a failing sleep read acts as awake (the mover is told every hour, a builder is not skipped) and prints one stderr note", probe_read_fails_open, [(audit_ticks_svc, "_sleep_since", lambda who, idx=None: 0.0)])
def probe_started_sleeper_told_once():
    wipe(); sleep_reset(); off(); put(1, act=90); sleep("home-peer", now0 - 30 * MIN)
    mtick(); n0 = len(to_mover()); mtick(now0 + 56 * MIN); n1 = len(to_mover()); mtick(now0 + 112 * MIN); n2 = len(to_mover())
    sleep_reset(); return [n0, n1, n2] == [1, 1, 1] and len(history(1)) == 1
rule("12 the mover tell (hand_idle off) tells a sleeping mover once, not again every hour of the same sleep", probe_started_sleeper_told_once, [(audit_ticks_svc, "_sleep_since", lambda who, idx=None: 0.0)])
def probe_tell_sleep_again():
    wipe(); sleep_reset(); off(); put(1, act=90); sleep("home-peer", now0 - 30 * MIN)
    mtick(); mtick(now0 + 56 * MIN); n1 = len(to_mover())
    sleep("home-peer", None); sleep("home-peer", now0 + 60 * MIN)
    mtick(now0 + 120 * MIN); n2 = len(to_mover()); mtick(now0 + 180 * MIN); n3 = len(to_mover())
    sleep_reset(); return [n1, n2, n3] == [1, 2, 2]
rule("12 the mover tell: a mover that woke and slept again gets one new tell", probe_tell_sleep_again, [(HI, "told_since", lambda meta, since, now: False)])
def probe_tell_awake_hourly():
    wipe(); sleep_reset(); off(); put(1, act=90); mtick(); mtick(now0 + 10 * MIN); mtick(now0 + 56 * MIN); mtick(now0 + 112 * MIN)
    return len(to_mover()) == 3
check("12 the mover tell: an awake mover is told every hour as before", probe_tell_awake_hourly() is True)
def probe_tell_fails_open():
    wipe(); sleep_reset(); off(); put(1, act=90); sleep("home-peer", now0 - 30 * MIN)
    def boom(*a, **k): raise OSError("sleep marks unreadable")
    real = audit_ticks_svc._lv.sleeping; audit_ticks_svc._lv.sleeping = boom
    try:
        with _Err() as e_: mtick(); mtick(now0 + 56 * MIN); n = len(to_mover())
    finally: audit_ticks_svc._lv.sleeping = real
    sleep_reset(); return n == 2 and "sleep" in e_.text
rule("12 the mover tell: a failing sleep read acts as awake", probe_tell_fails_open, [(audit_ticks_svc, "_sleep_since", lambda who, idx=None: 0.0)])
def probe_why_asleep():
    got = HI.pick_free_why(["team-back", "team-aux"], {}, lambda w: "idle", lambda w: "asleep" if w == "team-back" else "", lambda a, b: a == b, "home-peer")
    return got == ("team-aux", ["team-back (asleep)"])
rule("12 the skipped-builder reason of the congested rule says asleep, not no pane", probe_why_asleep, [(HI, "ASLEEP", "x")])
def probe_why_reads_once():
    calls = []
    def dead_(w): calls.append(w); return HI.ASLEEP
    got = HI.pick_free_why(["team-back"], {}, lambda w: "idle", dead_, lambda a, b: a == b, "home-peer")
    return calls == ["team-back"] and got == ("", ["team-back (asleep)"])
check("12 pick_free_why asks `dead` once per candidate, so a failing sleep read prints one line", probe_why_reads_once() is True)
# ---- 12b. a started item whose mover sleeps on after its tell goes to a free builder once the tell is SLEEPER_BOUND old
def sleeper_told(free=True):
    """A started item on a sleeping mover, told at now0 (its sleep began 30 minutes before); a builder is idle when `free`."""
    wipe(); sleep_reset(); on(); put(1, act=90, steps=STEPS_IP); sleep("home-peer", now0 - 30 * MIN)
    if free: panes["team-back"] = "idle"
    mtick()
def probe_sleeper_handed():
    sleeper_told(); n_before = len(to_builder("team-back")); got = tick(now0 + HI.SLEEPER_BOUND)
    sleep_reset(); h = history(1)
    return (HI.SLEEPER_BOUND == 2 * H and n_before == 0 and got == ["a1"] and mover_of(1) == "team-back" and len(to_builder("team-back")) == 1
            and len(h) == 2 and h[1].startswith("handed to team-back:") and "home-peer was asleep and was told" in h[1] and "after 2 hours" in h[1] and "(it was with home-peer)" in h[1])
rule("12b a started item whose mover slept on 2 hours after its tell goes to a free builder, and its History line says the mover was asleep and told", probe_sleeper_handed, [(HI, "sleeper_told_long", lambda *a: False)])
def probe_sleeper_main_notice():
    sleeper_told(); tick(now0 + HI.SLEEPER_BOUND); tm = to_main(); sleep_reset()
    return len(tm) == 1 and tm[0][2].split("\n", 1)[0].endswith("to team-back, its mover being asleep after the tell.")
rule("12b the project's main agent is told that the item went on and that its mover was asleep after the tell", probe_sleeper_main_notice, [(HI, "sleeper_told_long", lambda *a: False)])
def probe_sleeper_too_soon():
    sleeper_told(); got = tick(now0 + 2 * H - MIN); sleep_reset()
    return got == [] and mover_of(1) == "home-peer" and len(to_builder("team-back")) == 0
rule("12b a sleeper told less than the bound ago keeps its item", probe_sleeper_too_soon, [(HI, "SLEEPER_BOUND", 0.0)])
def probe_awake_started():
    wipe(); sleep_reset(); on(); put(1, act=90, steps=STEPS_IP); panes["team-back"] = "idle"; mtick()
    got = tick(now0 + 3 * H); return got == [] and mover_of(1) == "home-peer"
rule("12b a started item whose mover is awake stays with it, however long ago it was told", probe_awake_started, [(audit_ticks_svc, "_sleep_since", lambda who, idx=None: 1.0 if who == "home-peer" else 0.0)])
def probe_sleeper_never_told():
    wipe(); sleep_reset(); on(); put(1, act=90, steps=STEPS_IP); panes["team-back"] = "idle"; sleep("home-peer", now0 - 30 * MIN)
    got = tick(now0 + 3 * H); sleep_reset(); return got == [] and mover_of(1) == "home-peer"
rule("12b a sleeper that was never told is not handed on yet (the tell comes first)", probe_sleeper_never_told, [(HI, "sleeper_told_long", lambda meta, since, now: True)])
def probe_sleeper_told_before_sleep():
    wipe(); sleep_reset(); on(); put(1, act=90, steps=STEPS_IP, hand_idle={"mover_told_at": now0 - 3 * H}); panes["team-back"] = "idle"; sleep("home-peer", now0 - 30 * MIN)
    got = tick(now0 + 3 * H); sleep_reset(); return got == [] and mover_of(1) == "home-peer"
check("12b a tell from before the present sleep does not count", probe_sleeper_told_before_sleep() is True)
def probe_sleeper_not_again():
    wipe(); sleep_reset(); on(); put(1, act=90, steps=STEPS_IP, hand_idle={"mover_told_at": now0, "handed_at": now0 + H, "from": "x", "to": "team-back"}); panes["team-back"] = "idle"; sleep("home-peer", now0 - 30 * MIN)
    got = tick(now0 + HI.SLEEPER_BOUND); sleep_reset(); return got == [] and mover_of(1) == "home-peer"
rule("12b an item handed on within the day is not handed again by the sleeper bound", probe_sleeper_not_again, [(HI, "handed_recently", lambda meta, now: False)])
def probe_sleeper_no_builder():
    sleeper_told(free=False); all_busy(); got = tick(now0 + HI.SLEEPER_BOUND); n = len(to_mover()); sleep_reset()
    return got == [] and mover_of(1) == "home-peer" and n == 1
check("12b with no builder free the sleeper's item stays and the sleeper is not told again", probe_sleeper_no_builder() is True)
def probe_sleeper_note():
    sleeper_told(); h = history(1); sleep_reset()
    return len(h) == 1 and "has started it and is asleep" in h[0] and "goes to a free builder if home-peer is still asleep 2 hours on" in h[0]
check("12b the first tell of a sleeper's started item says the item goes on if the mover still sleeps after 2 hours", probe_sleeper_note() is True)
def probe_awake_note():
    wipe(); sleep_reset(); off(); put(1, act=90, steps=STEPS_IP); mtick(); h = history(1)
    return len(h) == 1 and "has started it, so it stays with home-peer and goes to no builder while it is awake" in h[0]
check("12b the first tell of an awake mover's started item still says it goes to no builder", probe_awake_note() is True)
# ---- 12c. a RED started item whose mover is mid-turn on other work goes to a free engineer (the label's own clock, `last_activity.red`)
from stackshot.model import last_activity as LA
STEPS_FRESH = [{**STEPS_IP[0], "tag": {"text": "coding", "state": "in progress", "ts": now0 - 20 * MIN}}]      # a build subagent the mover started 20 minutes ago, still in progress
TL = [{"at": now0 - 100 * MIN, "by": "home-peer", "text": "opened the parser work"}]
def bput(i, act=90, la_age=None, mover="home-peer", **kw):
    """A started item on `mover` (a step in progress, 95 minutes old: no running subagent) quiet for `act` minutes, whose last-activity record (the board's label) is `la_age` minutes old (default: the same)."""
    kw.setdefault("steps", STEPS_IP); kw.setdefault("timeline", TL)
    put(i, mover=mover, act=act, last_activity={"at": now0 - (act if la_age is None else la_age) * MIN, "kind": "update", "what": "wrote a note"}, **kw)
def busy_setup(**kw):
    wipe(); sleep_reset(); on(); bput(1, **kw); panes["home-peer"] = "busy"; panes["team-back"] = "idle"
def probe_busy_moved_once():
    busy_setup(); got = tick(); h = history(1); tb = to_builder("team-back")
    return (got == ["a1"] and mover_of(1) == "team-back" and len(h) == 1 and "mid-turn on other work" in h[0] and "opened the parser work" in h[0] and "branch: not recorded" in h[0] and "PR: none" in h[0]
            and len(tb) == 1 and "PR: none" in tb[0][2] and "opened the parser work" in tb[0][2]) or (got, mover_of(1), h)
rule("12c a red started item on a busy mover with a free engineer moves once, with the last timeline line, the branch and the PR (none)", probe_busy_moved_once, [(HI, "busy_started", lambda *a, **k: False)])
def probe_busy_not_again():
    busy_setup(); tick(); second = tick(now0 + 10 * MIN); h = history(1)
    return second == [] and mover_of(1) == "team-back" and len(h) == 1
check("12c a second pass does not move it again", probe_busy_not_again() is True)
def probe_busy_marker():
    busy_setup(hand_idle={"handed_at": now0 - 2 * H, "from": "x", "to": "y"}); got = tick()
    return got == [] and mover_of(1) == "home-peer"
rule("12c the stored hand-over marker keeps an item that moved within the day where it is", probe_busy_marker, [(HI, "handed_recently", lambda meta, now: False)])
def probe_not_red():
    busy_setup(la_age=50); got = tick()
    return got == [] and mover_of(1) == "home-peer" and to_builder("team-back") == []
rule("12c an item that is not red on the label does not move", probe_not_red, [(LA, "red", lambda item, now: True)])
def probe_exactly_hour():
    busy_setup(act=90, la_age=60); return tick() == [] and mover_of(1) == "home-peer"
rule("12c exactly an hour is amber on the label, so it does not move either", probe_exactly_hour, [(LA, "BAND_BAD_S", 3599.0)])
def probe_label_rule_same():
    busy_setup(); real = LA.age_band
    LA.age_band = lambda rec, now: (0.0, LA.OK)
    try: got = tick()
    finally: LA.age_band = real
    import inspect
    from stackshot.web.ui import render_home as _rh
    return got == [] and mover_of(1) == "home-peer" and "_lastact.age_band(" in inspect.getsource(_rh) and "_lastact.band(" not in inspect.getsource(_rh)
check("12c the label and the moving rule read the same function: when it says not red, nothing moves, and the board row takes its band from it", probe_label_rule_same() is True)
def probe_label_agree():
    for age in (44 * MIN, 45 * MIN, 59 * MIN + 59, 60 * MIN, 60 * MIN + 1, 90 * MIN):
        it = {"metadata": {"last_activity": {"at": now0 - age, "kind": "update", "what": "x"}}}
        if LA.red(it, now0) != (LA.age_band(LA.read(it, now0), now0)[1] == LA.BAD) or LA.red(it, now0) != (age > 3600): return age
    return True
check("12c `last_activity.red` is the label's band BAD at every edge (red only strictly past an hour)", probe_label_agree() is True)
def probe_subagent_tied():
    busy_setup(steps=STEPS_FRESH); got = tick()
    return got == [] and mover_of(1) == "home-peer" and to_builder("team-back") == []
rule("12c a red item with a subagent running on it is not moved", probe_subagent_tied, [(HI, "_running_on", lambda item, now: False)])
def probe_mover_not_busy():
    busy_setup(); panes["home-peer"] = "idle"; got = tick(); return got == [] and mover_of(1) == "home-peer"
rule("12c a mover that is not mid-turn keeps its started item", probe_mover_not_busy, [(HI, "busy_started", lambda *a, **k: True)])
def probe_no_free():
    busy_setup(); all_busy(); got = tick()
    return got == [] and mover_of(1) == "home-peer" and history(1) == [] and to_main() == []
check("12c no free engineer: nothing moves and nothing is written or said", probe_no_free() is True)
def probe_target_busy_asleep():
    busy_setup(); panes["team-back"] = "busy"; a = tick()
    busy_setup(); dead["team-back"] = HI.ASLEEP; b = tick()
    return a == [] and b == [] and mover_of(1) == "home-peer"
check("12c an engineer that is busy or asleep is never the receiver", probe_target_busy_asleep() is True)
def probe_front_kept():
    wipe(); sleep_reset(); on(); bput(1, mover="home-main", steps=[{**STEPS_IP[0], "text": "home-main: do the thing"}]); panes["home-main"] = "busy"; panes["team-back"] = "idle"
    return tick() == [] and mover_of(1) == "home-main"
check("12c a front agent's started item is not moved by this rule", probe_front_kept() is True)
def probe_main_told():
    busy_setup(); tick(); tm = to_main()
    return len(tm) == 1 and "busy on other work" in tm[0][2]
check("12c the project's main agent is told as for any hand-over, and the owner nothing", probe_main_told() is True)
def probe_cap():
    return HI.BUSY_MAX_PER_TICK == 2 and HI.BUSY_MAX_PER_TICK <= HI.MAX_PER_TICK
check("12c at most two such moves per pass, inside the pass's three", probe_cap() is True)
def probe_busy_cap_in_pass():
    wipe(); sleep_reset(); on()
    for i, who in ((1, "home-peer"), (2, "home-peer2"), (3, "home-stew")):
        bput(i, mover=who, project="projects/zeta", steps=[{**STEPS_IP[0], "text": f"{who}: do the thing"}]); panes[who] = "busy"
    for n in ("zeta-one", "zeta-two", "zeta-three"): panes[n] = "idle"
    moved = lambda: [i for i in (1, 2, 3) if mover_of(i) in ("zeta-one", "zeta-two", "zeta-three")]
    first = tick(); m1 = moved(); h1 = {i: history(i) for i in m1}; m0 = {i: mover_of(i) for i in m1}; kept = [mover_of(i) for i in (1, 2, 3) if i not in m1]; tick(now0 + 10 * MIN)
    return (len(first) == 2 and len(m1) == 2 and len(kept) == 1 and kept[0] in ("home-peer", "home-peer2", "home-stew") and all(history(i) == h1[i] and mover_of(i) == m0[i] for i in m1)) or (first, m1, h1)
rule("12c three red started items on busy movers with free builders: two move in one pass, the third stays, and a following pass does not move the two again", probe_busy_cap_in_pass, [(HI, "BUSY_MAX_PER_TICK", 3)])
# the untied-subagent exemption has a time limit (hourly.UNTIED_S)
def hr_kind(act):
    wipe(); put(1, act=act, idle_line=False); put(2, act=10, idle_line=False); panes["home-peer"] = "busy"
    items = {f"a{i}": rd(i) for i in (1, 2)}
    line = HR.due(items, "a1", now0, None, lambda who: "busy", None, lambda who: [{"id": "s1", "text": "Build part D. Nothing here names an item.", "at": now0 - 60}], {}, {})
    return (line or {}).get("kind")
def probe_untied_limit():
    return hr_kind(100) == "audit_unknown" and hr_kind(130) == "audit_idle"
rule("12c an untied running subagent keeps the item out of the rule for 2 hours of quiet only; past it the line is idle", probe_untied_limit, [(HR, "UNTIED_S", 1e12)])
check("12c the limit is the 2 hours of the sleeper bound", HR.UNTIED_S == 2 * HR.HOUR == HI.SLEEPER_BOUND)
_fleet_sessions_registry._sessions_index = _real_index
sleep_reset()


# ================================================================ 13. a front agent's idle item: its mover is told, the item stays; every gate that skips an idle line is named once an hour
def front_told(act=90, **kw):
    """A front agent's item (a step of its own open) idle for `act` minutes → the ids the mover tell tells."""
    wipe(); off(); audit_ticks_svc._BALANCE_LOGGED.clear(); panes["team-back"] = "idle"; put(1, mover="home-main", act=act, **kw); return mtick()
def probe_front_tell():
    got = front_told(); on(); hand = tick(); off()
    msg = to_mover("home-main")
    return (got == ["a1"] and len(msg) == 1 and "no write for over an hour" in msg[0][2] and "write a step done or a work line" in msg[0][2] and "hand the step on" in msg[0][2] and msg[0][3] == "stall"
            and hand == [] and mover_of(1) == "home-main" and to_builder("team-back") == [] and len(sent) == 1)
check("13 a front agent's item with a step of its own open and an hour of silence tells the front agent (what to do), and is handed to nobody", probe_front_tell() is True)
def probe_front_before_hour():
    return front_told(act=50) == [] and sent == []
check("13 …but not before the hour of silence", probe_front_before_hour() is True)
def probe_front_tell_off():
    wipe(); _cfg.CFG["audit"]["mover_tell"] = False
    try: return front_told() == [] and sent == []
    finally: _cfg.CFG["audit"].pop("mover_tell", None)
check("13 …and not with mover_tell off", probe_front_tell_off() is True)
def probe_front_repeat():
    front_told(); n0 = len(sent); mtick(now0 + 10 * MIN); n1 = len(sent); mtick(now0 + 50 * MIN); n2 = len(sent); mtick(now0 + 56 * MIN); n3 = len(sent)
    return ([n0, n1, n2] == [1, 1, 1] and n3 == 2 and mover_of(1) == "home-main") or [n0, n1, n2, n3]
x13 = probe_front_repeat(); check("13 …and not again inside MOVER_EVERY, again after it", x13 is True, x13)
def probe_front_renamed_text():
    front_told(); put(2, act=90); mtick(); one = [x[2] for x in to_mover("home-peer")]
    return len(one) == 1 and "update it or hand it back" in one[0] and "no write for over an hour" not in one[0]
check("13 an item of a non-front mover is told as before", probe_front_renamed_text() is True)
def probe_skip_log():
    wipe(); off(); audit_ticks_svc._BALANCE_LOGGED.clear(); put(1, act=50)
    with _Err() as e1: mtick()
    with _Err() as e2: mtick(now0 + 10 * MIN)
    with _Err() as e3: mtick(now0 + 61 * MIN)
    return (e1.text.count("a1 idle line, left alone: under a full hour without activity") == 1 and "left alone" not in e2.text and "left alone" not in e3.text and len(to_mover()) == 1 and mover_of(1) == "home-peer")
check("13 an idle line the pass leaves alone for the hour of silence is named once, not again within the hour", probe_skip_log() is True)
def probe_skip_log_front():
    wipe(); off(); audit_ticks_svc._BALANCE_LOGGED.clear(); _cfg.CFG["audit"]["mover_tell"] = False
    try:
        put(1, mover="home-main", act=90)
        with _Err() as e1: mtick()
        with _Err() as e2: mtick(now0 + 30 * MIN)
        with _Err() as e3: mtick(now0 + 61 * MIN)
    finally: _cfg.CFG["audit"].pop("mover_tell", None)
    g = "a1 idle line, left alone: front agent with its own step open"
    return e1.text.count(g) == 1 and g not in e2.text and e3.text.count(g) == 1 and sent == []
check("13 the front gate is named once an hour, with mover_tell off too (no message goes out)", probe_skip_log_front() is True)
def probe_skip_log_none():
    wipe(); off(); audit_ticks_svc._BALANCE_LOGGED.clear()
    put(1, mover="home-main", act=90, hourly_audit={"log": [{"at": now0 - 5 * MIN, "text": "Audit 10:00: ok", "kind": "audit_ok"}]}); put(2, act=90, idle_line=False)
    with _Err() as e: mtick()
    return "left alone" not in e.text
check("13 an item whose newest line is no idle line is named by no gate", probe_skip_log_none() is True)


# ---- 13b. one message per item per hour between the front pick-up, the busy-stretch tell and the mover tell; the tell never meets a hand-on in a tick
FP = audit_ticks_svc._hooks().audit_mod("front_pickup")
def fp_marks_clear():
    for q in (T / "state").glob("*front-pickup*"): q.unlink()
def probe_front_after_pickup():
    wipe(); off(); fp_marks_clear(); put(1, mover="home-main", act=90); FP.mark("a1", now0 - 45 * MIN)
    held = mtick() == [] and sent == []
    fp_marks_clear(); FP.mark("a1", now0 - 61 * MIN); late = mtick()
    fp_marks_clear(); return (held and late == ["a1"] and len(to_mover("home-main")) == 1) or (held, late, len(to_mover("home-main")))
x13 = probe_front_after_pickup(); check("13 a front agent the pick-up started a turn for within the hour is not told by the mover tell as well (told again once the mark is an hour old)", x13 is True, x13)
def probe_front_after_busy_tell():
    wipe(); off(); fp_marks_clear(); put(1, mover="home-main", act=90, busy_tell={"at": now0 - 20 * MIN}); return mtick() == [] and sent == []
check("13 …nor one the busy-stretch tell told within the hour", probe_front_after_busy_tell() is True)
def probe_pickup_after_tell():
    m = {"hand_idle": {"mover_told_at": now0 - 10 * MIN}}; old = {"hand_idle": {"mover_told_at": now0 - 61 * MIN}}
    return FP.told_lately(m, now0) is True and FP.told_lately(old, now0) is False and FP.told_lately({}, now0) is False
check("13 the pick-up reads the mover tell's clock: an item told within the hour is not nudged again", probe_pickup_after_tell() is True)
def probe_unreadable_marks():
    wipe(); off(); fp_marks_clear(); put(1, mover="home-main", act=90); (T / "state").mkdir(exist_ok=True); (T / "state/front-pickup.json").write_text("{torn")
    try: return mtick() == [] and sent == []
    finally: fp_marks_clear()
check("13 a pick-up record that cannot be read: no front agent is told that tick (a non-front mover still is)", probe_unreadable_marks() is True)
def probe_handon_same_tick():
    wipe(); off(); fp_marks_clear(); put(1, mover="home-main", act=90)
    got_skip = mtick(skip={"a1"}) == [] and sent == []
    seen, order = [], []
    saved = {n: getattr(audit_ticks_svc, n) for n in ("_hourly_tick", "_hand_idle_tick", "_mover_tell_tick", "_front_handon_tick", "_front_pickup_tick", "_busy_tell_tick", "_anchor_daily_tick")}
    try:
        audit_ticks_svc._hourly_tick = lambda *a, **k: None; audit_ticks_svc._hand_idle_tick = lambda *a, **k: None; audit_ticks_svc._anchor_daily_tick = lambda *a, **k: None; audit_ticks_svc._busy_tell_tick = lambda *a, **k: None
        audit_ticks_svc._front_pickup_tick = lambda *a, **k: order.append("pickup")
        def handon(acted=None, **k): order.append("handon"); acted.add("a1")
        def tell(*a, **k): order.append("tell"); seen.append(set(k.get("skip", ())))
        audit_ticks_svc._front_handon_tick = handon; audit_ticks_svc._mover_tell_tick = tell
        audit_ticks_svc._silence_tick()
    finally:
        for n, v in saved.items(): setattr(audit_ticks_svc, n, v)
    return (got_skip and order == ["handon", "pickup", "tell"] and seen == [{"a1"}]) or (got_skip, order, seen)
x13 = probe_handon_same_tick(); check("13 an item the front hand-on acted on at this tick is not told at the same tick: the tell runs after the hand-on and the pick-up and is given what they acted on", x13 is True, x13)
def probe_log_when_told():
    wipe(); off(); audit_ticks_svc._BALANCE_LOGGED.clear(); put(1, mover="home-main", act=90)
    with _Err() as e: got = mtick()
    return got == ["a1"] and "left alone" not in e.text
check("13 a front agent's item that is being told is not logged as left alone", probe_log_when_told() is True)
def probe_log_raises():
    wipe(); off(); put(1, act=90); real = HI.skips
    def boom(*a, **k): raise OSError("x")
    HI.skips = boom
    try:
        with _Err() as e: got = mtick()
    finally: HI.skips = real
    return got == ["a1"] and "skipped idle lines not named: OSError" in e.text
check("13 a failure in the skip log does not cost the minute's tell", probe_log_raises() is True)


# ---- 13c. the busy-stretch tell and the front hand-on keep to the same one message an hour
BT = audit_ticks_svc._hooks().audit_mod("busy_tell"); FH = audit_ticks_svc._hooks().audit_mod("front_handon")
def btick(at=None):
    at = now0 if at is None else at
    CLK.t = at
    try: return REAL_BT(now=at)
    finally: CLK.t = None
def probe_busy_same_tick():
    wipe(); off(); fp_marks_clear(); put(1, mover="home-main", act=250)
    isf = lambda m, p: m == "home-main"
    due = [g for g, _r in BT.due_all(rd_all(), now0, isf, {}, BT.hours())]
    told = mtick(); busy = btick()
    return (due == ["a1"] and len(to_mover("home-main")) == 1 and (told == [] or busy == [])) or (due, told, busy, len(to_mover("home-main")))
x13 = probe_busy_same_tick(); check("13 a front item the busy-stretch tell tells at this tick is not also told by the mover tell: one message", x13 is True, x13)
def probe_handon_after_tell():
    wipe(); off(); fp_marks_clear(); put(1, mover="home-main", act=90); mtick()
    isf, idle, here = (lambda m, p: m == "home-main"), (lambda w: True), (lambda w: False)
    early = FH.due(rd_all(), "a1", now0 + 10 * MIN, isf, idle, here, HI._same_name)
    late = FH.due(rd_all(), "a1", now0 + 61 * MIN, isf, idle, here, HI._same_name)
    return (len(to_mover("home-main")) == 1 and early is None and late is not None) or (len(to_mover("home-main")), early, late)
x13 = probe_handon_after_tell(); check("13 a front item its mover was told of (\"not handed to anyone\") is not handed on inside the hour, and is once the hour is out", x13 is True, x13)


# ---- 13d. the real ticks, in the real order, on the ten-minute grid, for a front item nobody works on: one message an hour to the agent, and a builder gets it
def simulate(free_from, front_from=6000.0, hours=8):
    """A front agent's item idle from 50 minutes before t0 that its agent never touches, run through the hand-over, the front hand-on, the pick-up, the mover tell and the busy-stretch tell (the real functions, in the audit tick's order) every
    600 s for `hours`, each pass reading the clock on its own (a second later than the one before). → (the (second, tag, text) of every message to the front agent, the second the item reached a builder or None)."""
    wipe(); off(); on(); fp_marks_clear(); audit_ticks_svc._BALANCE_LOGGED.clear(); put(1, mover="home-main", act=50)
    panes["team-aux"] = "busy"
    isf, nobody = (lambda m, p: m == "home-main"), (lambda w: False)
    msgs, went = [], None
    real_tell = telling.tell_woken
    def delivering(gid, owner, note, tag="wake", result=None):      # a delivery that works, as the real push does (a failed one would be tried again every half hour)
        sent.append((gid, owner, note, tag))
        if result is not None: result.update(ok=True, why="")
        th = threading.Thread(target=lambda: None); th.start(); return th
    telling.tell_woken = delivering
    def run(fn, at, **kw):
        n0 = len(sent); CLK.t = at
        try: fn(now=at, **kw)
        finally: CLK.t = None
        msgs.extend((at - now0, x[3], x[2]) for x in sent[n0:] if x[1] == U["home-main"])
    for k in range(int(hours * 6) + 1):
        t = now0 + 600.0 * k
        panes["home-main"] = "idle" if t - now0 >= front_from else "busy"      # the front agent is in a turn for the first 100 minutes: only the mover tell speaks to it then
        panes["team-back"] = "idle" if free_from is not None and t - now0 >= free_from else "busy"
        if k and k % 6 == 0 and mover_of(1) == "home-main":      # the hourly line, written again every hour (the audit's own pass is not what is under test)
            d = rd(1); d["metadata"]["hourly_audit"] = {"log": [{"at": t - 300, "text": "Audit: idle, nothing verified", "kind": "audit_idle"}]}; (T / "store/a/1.json").write_text(json.dumps(d))
        acted = set()
        run(audit_ticks_svc._hand_idle_tick, t)
        run(REAL_HO, t + 1, front=isf, present=nobody, acted=acted)
        run(REAL_PK, t + 2, front=isf, present=nobody, skip=acted)
        run(audit_ticks_svc._mover_tell_tick, t + 3, skip=acted)
        run(REAL_BT, t + 4)
        if went is None and mover_of(1) != "home-main": went = t - now0
    telling.tell_woken = real_tell
    return msgs, went
def spaced(msgs): return all(b[0] - a[0] >= 3590 for a, b in zip(msgs, msgs[1:]))
def probe_sim_builder_free():
    msgs, went = simulate(6000.0)
    first = msgs[0][0] if msgs else None
    return (spaced(msgs) and went is not None and first is not None and went - first <= 7500 and mover_of(1) == "team-back") or (spaced(msgs), went, [(m[0], m[1]) for m in msgs])
x13 = probe_sim_builder_free(); check("13 a front item nobody works on, its agent and the builder busy for the first 100 minutes: the agent is told at most once in any hour, and the hand-on gives the item to the builder within about two hours of the first message", x13 is True, x13)
def probe_sim_no_builder():
    msgs, went = simulate(None, 0.0)
    return (spaced(msgs) and went is None and len(msgs) >= 5 and mover_of(1) == "home-main") or (spaced(msgs), went, [(m[0], m[1]) for m in msgs])
x13 = probe_sim_no_builder(); check("13 with no builder free the same item is told at most once an hour for eight hours (the busy-stretch tell at four hours lands inside no hour of a tell) and is handed to nobody", x13 is True, x13)

# ---- the tell names the wait the item's own words state (a status line on a step, not read before as a wait)
from stackshot.service import item_read as _ir13
def _named13(ref):      # this suite's items are a<N>: item 2 is a2, when that item exists and is open
    f = T / "store/a/2.json"
    return "a2" if str(ref).lower() == "board" + "#2" and f.exists() and json.loads(f.read_text()).get("status") == "open" else ""
_ir13._open_item_named = _named13
def _tag13(text, state="in progress"): return {"text": text, "state": state, "ts": now0 - 100 * MIN}
def _st13(lines_, tags): return [{"text": ln, "status": "open", "by": "", "at": 0, **({"tag": _tag13(tg)} if tg else {})} for ln, tg in zip(lines_, tags)]
def told_words(mover, lines_, tags, act=90):
    """The one message an idle item whose steps `lines_` carry the status lines `tags` sends its mover (a second open item 2 is there to wait for)."""
    wipe(); off(); audit_ticks_svc._BALANCE_LOGGED.clear(); panes["team-back"] = "idle"
    put(2, mover="home-peer", act=5, idle_line=False)
    put(1, mover=mover, act=act, next="\n".join(f"{mover}: {x}" for x in lines_), steps=_st13([f"{mover}: {x}" for x in lines_], tags)); mtick()
    return [x[2] for x in to_mover(mover)]
def probe_tell_words_front():
    one = told_words("home-main", ["fix the check", "run it on the case and report"], ["Folds into ledger (board 2) st.1", ""])
    return len(one) == 1 and "no write for over an hour" in one[0] and "update(after=[" in one[0] or one
check("13 the front agent's item whose first step reads 'Folds into ledger (board 2)' and stores no wait (the case the front tell was built for, with the words a back agent writes): the tell carries the call that sets the wait", probe_tell_words_front() is True, probe_tell_words_front())
def probe_tell_words_back():
    one = told_words("home-peer", ["fix the rows"], ["\ubcf4\ub958: \uc6d0\uc7a5 3\ub2e8\uacc4 (item 2) \uc774\ud6c4"])
    return len(one) == 1 and "update it or hand it back" in one[0] and "update(after=[" in one[0] or one
check("13 …a back agent's started item with a Korean status line naming the item: the same call", probe_tell_words_back() is True, probe_tell_words_back())
def probe_tell_words_none():
    one = told_words("home-peer", ["fix the rows"], ["working on the panel"])
    return len(one) == 1 and "update(" not in one[0] or one
check("13 …a status line that states no wait leaves the tell as it was", probe_tell_words_none() is True, probe_tell_words_none())
def probe_tell_words_closed():
    wipe(); off(); panes["team-back"] = "idle"
    put(1, mover="home-peer", act=90, next="home-peer: fix the rows", steps=_st13(["home-peer: fix the rows"], ["Folds into ledger (board 2) st.1"])); mtick()
    one = [x[2] for x in to_mover("home-peer")]
    return len(one) == 1 and "update(" not in one[0] or one
check("13 …and a target that is not an open item gives no call (a wait is never invented)", probe_tell_words_closed() is True, probe_tell_words_closed())

# ---- 14. the case of item 1164 (a front agent's item with a step of its own open, idle for hours, nobody told, no reason logged), with the audit line the board stored for it (item 1183)
# SHAPE, not a replay: the item itself (owner board, item 2750, 12:39 on 2026-12-14) is not readable from here, so its step lines are not known and are not invented as real ones. What is real is its
# newest audit line, which is the one below (the mover's pane idle, no subagent, no commit, review or CI in the hour); the mover is a stand-in front agent with a step of its own open.
REAL_2750_LINE = "Audit 12:39: idle, nothing verified (the mover's pane is idle; no subagent is running for the mover; no commit, review or CI in the hour)"
def real_2750(act=90):
    wipe(); off(); audit_ticks_svc._BALANCE_LOGGED.clear(); panes["team-back"] = "idle"
    put(1, mover="home-main", act=act, hourly_audit={"log": [{"at": now0 - 5 * MIN, "text": REAL_2750_LINE, "kind": "audit_idle"}]})
    with _Err() as e: got = mtick()
    return got, e.text
def probe_2750_shape():
    got, err = real_2750(); msg = to_mover("home-main"); on(); hand = tick(); off()
    return (got == ["a1"] and len(msg) == 1 and "no write for over an hour" in msg[0][2] and hand == [] and mover_of(1) == "home-main" and to_builder("team-back") == []
            ) or (got, [x[2] for x in msg], hand, mover_of(1), err)
rule("14 shape of item 2750 (real audit line, front agent with a step of its own open, 90 minutes idle): the front agent is told, the item is handed to nobody", probe_2750_shape, [(HI, "_front_step_open", lambda m, mover, same=None: False)])
def probe_2750_skip_log():
    wipe(); off(); audit_ticks_svc._BALANCE_LOGGED.clear(); _cfg.CFG["audit"]["mover_tell"] = False
    try:
        put(1, mover="home-main", act=90, hourly_audit={"log": [{"at": now0 - 5 * MIN, "text": REAL_2750_LINE, "kind": "audit_idle"}]})
        with _Err() as e: mtick()
    finally: _cfg.CFG["audit"].pop("mover_tell", None)
    return "a1 idle line, left alone: front agent with its own step open" in e.text or e.text
rule("14 …and with the tell off the gate that leaves it alone is named in the log", probe_2750_skip_log, [(HI, "GATE_FRONT", "")])
def probe_2750_hand_alone():
    wipe(); on(); panes["team-back"] = "idle"
    put(1, mover="home-main", act=90, hourly_audit={"log": [{"at": now0 - 5 * MIN, "text": REAL_2750_LINE, "kind": "audit_idle"}]})
    return tick() == [] and mover_of(1) == "home-main" and to_builder("team-back") == [] and sent == []
rule("14 …and the hand-over pass alone, on the same real line, leaves it with its front agent", probe_2750_hand_alone, [(HI, "_front_step_open", lambda m, mover, same=None: False)])

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
