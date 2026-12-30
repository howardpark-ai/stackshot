"""Scenario test: a stall wake, a cold call's or hand-over's notice and a script's notice for a gone session count as taken only when a pane that is awake and working has them.
Fixture registry, heartbeats and agent-state snapshot; the push is a recorder, the keeper and lead lookups are replaced; no network, no pane.

  1  the case that started it: the mover's pane has slept for 15 hours, the board has no operator, a stall wake fires. Before: the wake was "delivered" to the sleeper and the item recorded nothing.
     Now: the next awake session of the fallback order has it, and the item records the wake undelivered to its mover, with the reason
  2  a pane whose claude is gone (the snapshot lists it with no pane) is not awake; a pane the snapshot shows as `shell` (the turn is over, a background task runs, claude waits at the prompt) is awake and takes the line
  3  a working pane (in a turn, or idle at the prompt) is woken as before: pushed to, hand-off counted delivered, nothing recorded; a notice of any other tag is sent as before to a sleeper
  4  every rung of the order: the mover, the board's operator, the project's keeper, its lead; with none awake the wake is recorded undelivered and no front agent is told
  7  a front agent is never on the order: a front keeper, lead or operator is skipped, and the board's front agent is no rung
  5  fleet_events.fallback_taker(awake_only=True) skips a sleeping operator, keeper and lead; the recovery request still names someone when none is awake
  9  an alert filed as a failed job (`sala-question.…`, `sala-promise.…`): its item opens at once, says go answer, is moved by a session that can act, and one session has one open item
  6  a script's notice for a gone session no project takes (retired_recipient.handle): a taker has it; with none awake the line says `undelivered` (never `queued`), and a person's message is returned as before

    tests/run-suite wake_taken         -> exit 0 / 1"""
import json, os, pathlib, subprocess, sys, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _env
tmp = _scratch.mkdtemp(prefix="waketaken-"); T = pathlib.Path(tmp)
sys.path.insert(0, STACK)

toml = pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8")
_env.write(tmp, toml, person=True, rulebook=False, home=True, sessions="links")
(T / "home/.claude/sessions").mkdir(parents=True)
for d in ("store/a", "brain/projects", "fleet/a", "links/a", "state", "secrets", "touch"): (T / d).mkdir(parents=True)
(T / "store/anchors.json").write_text("{}"); (T / "store/projects.json").write_text(json.dumps({"pages": {}})); (T / "store/next-id").write_text("1")
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0", "online": {"ok": True, "since": "2026-01-01T00:00:00Z"}}))

from stackshot.core import config as _cfg
from stackshot.fleet import sessions_registry as _sr
from stackshot.fleet import retired_recipient as rr
from stackshot.web import server          # installs the hooks the passes read
from stackshot.service import fleet_events as FE
from stackshot.service import telling as _telling
from stackshot.service import wake_route as _wake_route
from stackshot.service import pane_recovery as PR
from stackshot.anchors import anchors as _anc
from stackshot.audit import agent_state as AS
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))

NAMES = ("mover", "keeper", "lead", "ops", "front")
ID = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate(NAMES, 1)}
ASLEEP_SINCE = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 15 * 3600))
def fleet(asleep=(), gone=()):
    """Every name has a registered session and a heartbeat; the names in `asleep` carry the sleeping mark, those in `gone` are retired."""
    (T / "links/a/session-registry.json").write_text(json.dumps({"schema": 1, "sessions": {ID[n]: {"id": ID[n], "name": n, "state": "retired" if n in gone else "live", "aliases": [], "transcripts": []} for n in NAMES}}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({ID[n]: {"name": n, "machine": "a", **({"sleeping": ASLEEP_SINCE} if n in asleep else {})} for n in NAMES if n not in gone}))
    _sr.reset()
SNAP: list = [None]
AS.snapshot = lambda: SNAP[0]
def snapshot(**agents):
    """agents: name → ("idle"|"busy", pane) for a read entry, or "no pane" for the sender's own line of a session that has no pane."""
    out = {}
    for n, v in agents.items():
        out[n] = ({"state": "unknown", "since": 0, "why": AS.NO_PANE, "pane": "", "read": False, "subagents": []} if v == "no pane"
                  else {"state": v[0], "since": time.time() - 60, "why": "", "pane": v[1], "read": True, "subagents": []})
    SNAP[0] = {"written": time.time(), "agents": out}
def operator(v): _cfg.CFG.setdefault("fleet", {})["operator_session"] = v
KEEPER, LEAD, FRONT = {}, {}, [""]
_telling.page_keeper = lambda p, reg=None: KEEPER.get(p, "")
_anc.chore_main = lambda p, *a, **k: LEAD.get(p, "")
_anc.front_only = lambda p, reg=None: False
_anc.sole_front = lambda reg=None: FRONT[0]
_anc.front_value = lambda: FRONT[0]
_telling._hold_project = lambda target, gid="": "projects/x"
_telling.front_gate = lambda *a, **k: False
FRONTS: set = set()
_telling.front_sender = lambda who: str(who) in FRONTS
_telling.door_target = lambda *a, **k: ""
def chain(keeper="", lead="", ops="", front=""):
    KEEPER.clear(); LEAD.clear()
    if keeper: KEEPER["projects/x"] = keeper
    if lead: LEAD["projects/x"] = lead
    operator(ops); FRONT[0] = front

PUSHES, UNDELIVERED, HANDOFF = [], [], []
class _R:
    def __init__(self, to): self.stdout, self.stderr = f"delivered → {to}\n", ""
subprocess.run = lambda cmd, **kw: (PUSHES.append((cmd[-2], cmd[-1])), _R(cmd[-2]))[1]
_telling.record_undelivered = lambda gids, to, tag, why: (UNDELIVERED.append((gids, to, tag, why)), [gids])[1]
class _Hooks:
    def __init__(self, real): self._real = real
    def __getattr__(self, k): return getattr(self._real, k)
    def handoff_pushed(self, gids, owner, outcome, why=""): HANDOFF.append((gids, owner, outcome, why))
_real_hooks = _telling._hooks
_telling._hooks = lambda: _Hooks(_real_hooks())
def wake(owner="mover", tag="stall", gid="g-1", note="[stackshot] it has been quiet"):
    PUSHES.clear(); UNDELIVERED.clear(); HANDOFF.clear(); getattr(_wake_route, "_ROUTED", {}).clear()
    th = _telling.tell_woken(gid, owner, note, tag=tag); th.join(30)
    return list(PUSHES), list(UNDELIVERED), list(HANDOFF)
def sent_to(pushes): return [t for t, _x in pushes]

# ---- 1. the idle-for-a-day case: the mover's pane slept 15 hours, no operator, a stall wake fires
fleet(asleep=("mover",)); snapshot(ops=("idle", "idle")); chain(ops="ops")
p, u, h = wake()
check("1 a stall wake to a pane that has slept 15 h is not pushed to it", "mover" not in sent_to(p), p)
check("1 the next awake session on the order (the operator: no keeper, no lead) has it, and the line says whom it was meant for", sent_to(p) == ["ops"] and "meant for mover" in p[0][1] and "quiet" in p[0][1], p)
check("1 the item records the wake undelivered to its mover, with the reason", len(u) == 1 and u[0][1] == "mover" and "asleep" in u[0][3] and "ops" in u[0][3], u)
check("1 the hand-off is counted as not taken (so it falls through)", h and h[0][1] == "mover" and h[0][2] == "failed", h)
check("1 the hand-off's one retry does not send the taker the line twice", (lambda: (_telling.tell_woken("g-1", "mover", "n", tag="stall").join(30), sent_to(PUSHES).count("ops") == 1)[1])(), PUSHES)

# ---- 2. a pane that runs only a shell
fleet(); snapshot(mover="no pane", ops=("idle", "idle")); chain(ops="ops")
p, u, h = wake()
check("2 a pane whose claude is gone (the shell prompt) is not woken: the next awake one is", sent_to(p) == ["ops"] and u and "shell" in u[0][3], (p, u))
snapshot(mover=("idle", "shell"), ops=("idle", "idle"))
p, u, h = wake()
check("2 a pane the snapshot shows as `shell` (turn over, a background task runs, claude at the prompt) is awake: the wake goes to it, nothing is rerouted or recorded", sent_to(p) == ["mover"] and not u and h == [("g-1", "mover", "delivered \u2192 mover", "")], (p, u, h))
check("2 awake() says so for a `shell` pane", FE.awake("mover") == (True, ""), FE.awake("mover"))
snapshot(mover=("idle", "sleeping"), ops=("idle", "idle"))
p, u, h = wake()
check("2 a pane the snapshot shows sleeping is not awake (the index has no mark)", sent_to(p) == ["ops"] and u and "asleep" in u[0][3], (p, u))

# ---- 3. a working pane is woken as before
for label, snap in (("in a turn", ("busy", "turn")), ("idle at the prompt", ("idle", "idle"))):
    fleet(); snapshot(mover=snap, front=("idle", "idle")); chain(keeper="keeper", front="front")
    p, u, h = wake()
    check(f"3 a pane {label} is pushed to, nothing is rerouted or recorded, the hand-off counts delivered", sent_to(p) == ["mover"] and p[0][1] == "[stackshot] it has been quiet" and not u and h == [("g-1", "mover", "delivered → mover", "")], (p, u, h))
fleet(); SNAP[0] = None; chain(front="front")
p, u, h = wake()
check("3 no snapshot and no sleeping mark: nobody can say it is asleep, the wake goes as before", sent_to(p) == ["mover"] and not u, (p, u))
fleet(asleep=("mover",)); snapshot(); chain(front="front")
p, u, h = wake(tag="check")
check("3 a notice of another tag (a check, a comment) is sent as ever, even to a sleeper: its wake is the point", sent_to(p) == ["mover"] and not u, (p, u))

# ---- 4. every rung of the order
ORDER = ("ops", "keeper", "lead")
for i, want in enumerate(ORDER):
    asleep = ("mover", *ORDER[:i])
    fleet(asleep=asleep); snapshot(**{n: ("idle", "idle") for n in ORDER[i:]}); chain(keeper="keeper", lead="lead", ops="ops", front="front")
    p, u, h = wake()
    check(f"4 the mover and {i} rung(s) above it asleep: {want} has the wake", sent_to(p) == [want] and u and "mover" in u[0][3] and all(a in u[0][3] for a in asleep), (p, u))
fleet(asleep=("mover", "keeper")); snapshot(lead=("idle", "idle")); chain(keeper="keeper", lead="lead", ops="keeper", front="front")
p, u, h = wake()
check("4 one session on two rungs (the keeper is the operator) counts once", sent_to(PUSHES) == ["lead"], p)
fleet(asleep=NAMES); snapshot(); chain(keeper="keeper", lead="lead", ops="ops", front="front")
p, u, h = wake()
check("4 none awake: the wake is recorded undelivered with every rung's reason", len(u) == 1 and all(f"{r}" in u[0][3] for r in ("keeper", "lead", "operator")) and u[0][1] == "mover", u)
check("4 none awake: the board's front agent is not told, whatever its state: the record on the item is the notice", p == [], p)
check("4 none awake: the hand-off is counted as failed", h and h[0][2] == "failed", h)
fleet(asleep=NAMES); chain(keeper="keeper", lead="lead", ops="ops", front="")
p, u, h = wake()
check("4 none awake and the board names no front agent: still recorded undelivered, nothing is pushed", p == [] and len(u) == 1, (p, u))
fleet(asleep=("mover",)); snapshot(ops=("idle", "idle")); chain(ops="ops")
p, u, h = wake(tag="handoff", note="[stackshot] this item is handed to you")
check("4 a hand-over notice is held to the same rule", sent_to(p) == ["ops"] and "handed to you" in p[0][1] and u, (p, u))

def taker(**kw):
    try: return FE.fallback_taker("projects/x", **kw)
    except TypeError as e: return f"({e})"          # a build without awake_only: the check fails, the suite goes on
# ---- 5. fallback_taker's awake_only, and the recovery target
fleet(asleep=("ops", "keeper")); snapshot(lead=("idle", "idle")); chain(keeper="keeper", lead="lead", ops="ops")
check("5 fallback_taker(awake_only) skips a sleeping operator and keeper: the lead", taker(awake_only=True) == "lead", taker(awake_only=True))
check("5 without awake_only the order is as PR 1366 left it: the sleeping operator", taker() == "ops", taker())
check("5 the recovery request goes to the awake lead", PR._recovery_target("projects/x", "mover")[0] == "lead", PR._recovery_target("projects/x", "mover"))
fleet(asleep=("ops", "keeper", "lead")); snapshot()
check("5 none awake: awake_only answers nobody, and the recovery request still names the operator", taker(awake_only=True) == "" and PR._recovery_target("projects/x", "mover")[0] == "ops", PR._recovery_target("projects/x", "mover"))

# ---- 6. a script's notice for a gone session (the server's own wake, stall and hand-over notices are sent from its own name)
sent = []
def deliver(to, text, sender=""): sent.append((to, text, sender)); return 0
(T / "fleet/a/sessions.json").write_text(json.dumps({**{ID[n]: {"name": n, "machine": "a"} for n in NAMES if n != "mover"}, "00000000-0000-4000-8000-0000000000aa": {"name": "zz-gone", "machine": "a", "gone": "2026-01-01T00:00:00Z"}})); _sr.reset()
snapshot(ops=("idle", "idle")); chain(ops="ops")
view = (_sr._sessions_index(), {})
res = rr.handle("zz-gone", "[stackshot] a stall notice", "stackshot", deliver=deliver, view=view, log_to=T / "retired.jsonl")
check("6 a script's line for a gone session is undelivered (never queued, never only logged) and nothing is sent", res is not None and res.action == "undelivered" and res.line.startswith("undelivered (retired: zz-gone") and not sent, (res and res.line, sent))
# the same line, pushed by the server: tell_woken records it on the item and tells the front agent (other tags: the wake tags are routed before the push)
_sub = subprocess.run
class _U:
    stdout, stderr = "undelivered (retired: zz-gone, gone; no project takes its messages) \u2192 zz-gone\n", ""
subprocess.run = lambda cmd, **kw: (PUSHES.append((cmd[-2], cmd[-1])), _U())[1]
chain(ops="ops", front="front")
p, u, h = wake(owner="zz-gone", tag="check")
check("6 tell_woken records a push that answered undelivered on the item, with the reason", len(u) == 1 and u[0][1] == "zz-gone" and "undelivered (retired" in u[0][3], (p, u))
subprocess.run = _sub
sent.clear()
sent.clear(); snapshot(ops=("idle", "idle")); chain(ops="ops")
res = rr.handle("zz-gone", "[stackshot message] a person's words", "front", deliver=deliver, view=view, log_to=T / "retired.jsonl")
check("6 a message from a running session is returned to it as before, not sent on to the operator", res is not None and res.action == "returned" and sent and sent[0][0] == "front", (res and res.line, sent))
# ---- 7. a front agent is never on the order
FRONTS.update({"keeper", "front"})
fleet(asleep=("mover",)); snapshot(keeper=("idle", "idle"), lead=("idle", "idle"), ops=("idle", "idle"), front=("idle", "idle")); chain(keeper="keeper", lead="lead", ops="ops", front="front")
p, u, h = wake()
check("7 the operator takes a failed push before the project's keeper (a front agent here) and lead", sent_to(p) == ["ops"], p)
fleet(asleep=("mover", "ops")); snapshot(keeper=("idle", "idle"), lead=("idle", "idle"), front=("idle", "idle"))
p, u, h = wake()
check("7 the operator asleep: the front keeper is skipped, the project's back session has it", sent_to(p) == ["lead"] and "a front agent" in u[0][3], (p, u))
fleet(asleep=("mover", "ops", "lead")); snapshot(keeper=("idle", "idle"), front=("idle", "idle"))
p, u, h = wake()
check("7 only front agents awake: nothing is pushed to any of them, the wake is recorded undelivered", p == [] and len(u) == 1 and "front" not in u[0][3].replace("front agent", ""), (p, u))
FRONTS.add("ops")
fleet(asleep=("mover",)); snapshot(ops=("idle", "idle"), lead=("idle", "idle")); chain(keeper="keeper", lead="lead", ops="ops", front="front")
p, u, h = wake()
check("7 a front agent named as the board's operator is skipped as well", sent_to(p) == ["lead"], p)
FRONTS.clear()
# ---- 8. the session manager's alert about a pane left at a question (`client.py message … --sender sala-watch`)
from stackshot.service import messaging as _messaging
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/x": {"title": "X", "name": "X", "org": "home", "tags": [], "type": "project", "status": "active", "board": [], "board_open": 0,
                                                                            "agents": {"mover": "the builder", "lead": "the second"}, "back_agents": {"mover": "the builder", "lead": "the second"}}}}))
_telling.stand_in_keeper = lambda k, *a, **kw: "mover"
_messaging._project_of_name = lambda to, roles, idx: "projects/x"
def alert(to, stuck="zz-stuck", sender="sala-watch"):
    PUSHES.clear()
    try: _messaging._message(to, f"[sala watch] {stuck} has waited 5 min at a question in its terminal", sender, "machine:a", "a")
    except Exception as e: return [f"refused: {e}"]
    return sent_to(PUSHES)
def prompt_row(name):
    f = T / "store/a/77.json"
    if name: f.write_text(json.dumps({"id": "77", "subject": "[x] answer", "description": "- a pane waits", "status": "open", "updated": 1, "metadata": {"terminal_prompt": name}}))
    else: f.unlink(missing_ok=True)
def all_idle(): snapshot(**{n: ("idle", "idle") for n in NAMES})
operator(""); LEAD["projects/x"] = "lead"; KEEPER.clear()
for to, what in (("mover", "a name"), ("projects/x", "a page key")):
    fleet(); all_idle(); got = alert(to)
    check(f"8 {what}: an awake recipient has the alert as before", got == ["mover"], got)
    fleet(asleep=("mover",)); snapshot(lead=("idle", "idle")); got = alert(to)
    check(f"8 {what}: the recipient asleep: the awake lead has it", got == ["lead"], got)
    fleet(); snapshot(mover="no pane", lead=("idle", "idle")); got = alert(to)
    check(f"8 {what}: claude is gone from the recipient's pane: the awake lead has it", got == ["lead"], got)
    fleet(); all_idle(); prompt_row("mover"); got = alert(to); prompt_row("")
    check(f"8 {what}: the recipient waits at a question itself: the lead has it", got == ["lead"], got)
    fleet(); all_idle(); got = alert(to, stuck="mover")
    check(f"8 {what}: the recipient is the session the alert is about: the lead has it", got == ["lead"], got)
fleet(asleep=("mover", "lead")); snapshot(); got = alert("mover")
check("8 nobody awake: sent to the configured recipient as before (a line wakes a sleeper)", got == ["mover"], got)
fleet(); snapshot(lead=("idle", "idle"), mover=("idle", "sleeping")); got = alert("mover", sender="nightly-report")
check("8 another script's message is not rerouted", got == ["mover"], got)
def promise(to, about):
    PUSHES.clear()
    _messaging._message(to, f"[sala promise] session {about} promised the owner an answer in the chat, and after 30 min the chat has shown none: p-1.", "sala-watch", "machine:a", "a")
    return sent_to(PUSHES)
for to, what in (("mover", "a name"), ("projects/x", "a page key")):
    fleet(asleep=("mover",)); snapshot(lead=("idle", "idle")); got = promise(to, "mover")
    check(f"8 {what}: an overdue promise of the sleeping recipient goes to the awake lead", got == ["lead"], got)
    fleet(); all_idle(); got = promise(to, "mover")
    check(f"8 {what}: an overdue promise is not sent to the session it is about", got == ["lead"], got)
FRONTS.add("front"); _telling.stand_in_keeper = lambda k, *a, **kw: "front"
fleet(); all_idle(); got = alert("projects/x")
check("8 a page key whose stand-in is a front agent: the lead has it, the front gate holds nothing", got == ["lead"], got)
fleet(asleep=("lead",)); snapshot(front=("idle", "idle")); LEAD.clear()
PUSHES.clear(); out = _messaging._message("projects/x", "[sala watch] zz-stuck has waited 5 min at a question in its terminal", "sala-watch", "machine:a", "a")
check("8 only a front agent there: sent as ever (to the router or its keeper), not held for the front agent's turn", "next turn" not in out and "not passed on" not in out, out)
FRONTS.clear(); LEAD["projects/x"] = "lead"; _telling.stand_in_keeper = lambda k, *a, **kw: "zz-nobody"
fleet(); all_idle(); got = alert("projects/x")
check("8 a page key whose stand-in nothing knows: the lead has it", got == ["lead"], got)
chain(keeper="zz-nobody", lead="lead")
fleet(asleep=("mover",)); snapshot(lead=("idle", "idle")); p, u, h = wake()
check("7 a fallback rung nothing knows is not awake: the lead has the wake", sent_to(p) == ["lead"] and "knows it" in u[0][3], (p, u))
def ghost():
    """A live session in the registry that no heartbeat carries: it reads as awake, and the send path refuses it."""
    f = T / "links/a/session-registry.json"; d = json.loads(f.read_text()); gid = "00000000-0000-4000-8000-000000000099"
    d["sessions"][gid] = {"id": gid, "name": "ghost", "state": "live", "aliases": [], "transcripts": []}
    f.write_text(json.dumps(d)); _sr.reset()
chain(keeper="ghost", lead="lead")
fleet(asleep=("mover", "lead")); ghost(); snapshot(); got = alert("mover")
check("8 a name: the taker is one the send path refuses: sent to the configured recipient as before", got == ["mover"], got)
_telling.stand_in_keeper = lambda k, *a, **kw: "ghost"
fleet(asleep=("lead",)); ghost(); snapshot(); got = alert("projects/x")
check("8 a page key: the taker is one the send path refuses: the alert goes by the page key as before, not refused", not any(g.startswith("refused") for g in got), got)
_telling.stand_in_keeper = lambda k, *a, **kw: "mover"
# ---- 9. the fleet watcher's refused alerts, filed as failed jobs `sala-question.<session>.<epoch>` / `sala-promise.…`: an item at once, "go answer", for a session that can act
from stackshot.service import job_alert as JA, store as _svcstore
chain(keeper="", lead="lead"); LEAD["projects/x"] = "lead"; _telling.stand_in_keeper = lambda k, *a, **kw: "mover"
_cfg.CFG.pop("job_alert", None)
JA._item_read._front_keepers = lambda key, reader: ["front"]
CLOCK = [0]
def stamp():
    CLOCK[0] += 1
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 3600 + CLOCK[0]))
def job(unit, at=""):
    return JA._jobalert_failed_post("a", {"unit": unit, "host": "box", "time": at or stamp(), "project": "projects/x"})
def good(unit):
    return JA._jobalert_ok_post("a", {"unit": unit, "host": "box", "time": stamp()})
def filed(out):
    gids = JA._jobalert_items(f"{out['unit'].rsplit('.', 1)[0]} on box", True)
    return _svcstore._load(gids[0]) if len(gids) == 1 else {"metadata": {}}
def who(x): return _sr._session_label(str(x or ""))
for what, stuck, setup, want in (
        ("an awake builder", "zz-stuck", lambda: (fleet(), all_idle()), "mover"),
        ("the builder asleep", "zz-stuck", lambda: (fleet(asleep=("mover",)), snapshot(lead=("idle", "idle"))), "lead"),
        ("the builder gone", "zz-stuck", lambda: (fleet(gone=("mover",)), snapshot(lead=("idle", "idle"))), "lead"),
        ("the builder is the stuck session", "mover", lambda: (fleet(), all_idle()), "lead"),
        ("the builder waits at a question itself", "zz-stuck", lambda: (fleet(), all_idle(), prompt_row("mover")), "lead"),
        ("the builder is a front agent", "zz-stuck", lambda: (fleet(), all_idle(), FRONTS.add("mover")), "lead"),
        ("nobody awake, the builder is the stuck session", "mover", lambda: (fleet(asleep=("mover", "lead")), snapshot()), "lead")):
    for kind in ("question", "promise"):
        setup()
        unit = f"sala-{kind}.{stuck}.1790000000"
        st, out = job(unit)
        it = filed(out) if st == 200 else {"metadata": {}}
        m = it["metadata"]
        check(f"9 {kind}, {what}: opened at once, moved by {want}, who is told", st == 200 and out["action"] == "opened" and who(m.get("mover")) == want and [who(x) for x in m.get("needs") or []] == [want], (st, out, m.get("needs")))
        head = f"Go answer {stuck}" if kind == "question" else f"Go get the overdue answer from {stuck}"
        todo = f"go answer {stuck}'s question in its terminal" if kind == "question" else f"go get the overdue answer from {stuck}"
        d = str(it.get("description") or "")
        check(f"9 {kind}, {what}: worded as a task to answer, never to read a journal", it.get("subject") == head and d.startswith("- Goal: ") and stuck in d and "journal" not in d + str(m.get("next"))
              and "successful run" not in d + str(m.get("next")) and str(m.get("next")).split(": ", 1)[-1] == todo, (it.get("subject"), d, m.get("next")))
        good(unit); FRONTS.clear(); prompt_row("")
# 9, a held caller (a VM's token): the board refuses an item that names a session not its own, so the board's operator that is none of its own is passed over, and the alert still ends in an item
from stackshot.service import member_scope as _scope
operator("ops")
_scope.own_names = lambda who="": frozenset({"mover", "lead", "front"})      # the board's own sessions: the operator is another board's
for listed in (False, True):      # the operator is no project's agent (the needs gate refuses it), or another project's (only a held caller's own-sessions rule does)
    if listed:
        pages = json.loads((T / "store/projects.json").read_text())
        pages["pages"]["projects/y"] = {**pages["pages"]["projects/x"], "title": "Y", "name": "Y", "agents": {"ops": "the operator"}, "back_agents": {"ops": "the operator"}}
        (T / "store/projects.json").write_text(json.dumps(pages))
    for what, setup in (("the builder asleep", lambda: (fleet(asleep=("mover",)), snapshot(ops=("idle", "idle"), lead=("idle", "idle")))),
                        ("only the operator awake", lambda: (fleet(asleep=("mover", "lead")), snapshot(ops=("idle", "idle"))))):
        for kind in ("question", "promise"):
            for caller, name in (("a held caller", _scope.MACHINE + "vmbox"), ("a caller of the board's own", "")):
                setup()
                held = (_scope.CALLER.set(name), _scope.BY_NAME.set(bool(name)))
                try: st, out = job(f"sala-{kind}.zz-held.1790000000")
                finally: _scope.CALLER.reset(held[0]); _scope.BY_NAME.reset(held[1])
                m = filed(out)["metadata"] if st == 200 else {}
                want = ("ops",) if listed and not name else ("lead", "mover")
                check(f"9 {kind}, {caller}, {what}, operator listed={listed}: an item is filed, moved by {' or '.join(want)}", st == 200 and out["action"] == "opened" and who(m.get("mover")) in want
                      and (want == ("ops",) or "ops" not in [who(x) for x in m.get("needs") or []]), (st, out, m.get("mover")))
                good(f"sala-{kind}.zz-held.1790000000")
operator("")
fleet(); all_idle()
first = job("sala-question.zz-a.1790000001", at=stamp())[1]
again = job("sala-question.zz-a.1790000001", at=first and time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 3600 + CLOCK[0])))[1]
later = job("sala-question.zz-a.1790000900")[1]
other = job("sala-question.zz-b.1790000900")[1]
check("9 the same alert sent twice is seen, a later one of the same session joins its open item, another session has its own", [again["action"], later["action"], other["action"]] == ["seen", "added", "opened"]
      and later["item"] == first["item"] != other["item"], (first, again, later, other))
st, out = good("sala-question.zz-a.1790000001")
check("9 job-ok with any epoch of that session closes the one item", out["closed"] == [first["item"]], out)
st, out = job("nightly-report.service")
check("9 another unit of unknown interval still waits out its grace period", out["action"] == "pending", out)
print(f"{len(ran) - len(fails)}/{len(ran)} checks passed"); sys.exit(1 if fails else 0)
