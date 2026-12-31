"""Scenario test for what the balancer, the hourly audit and the board health check read of a session on a board's agents VM (audit/agent_state.py `vm_read`): its VM's report, never the agent-state snapshot, and
nothing done when the report does not tell. Fixture data in a temporary folder; no live store, no network, no message really sent. The snapshot's reader is replaced by one that calls every session idle, so a pass
that consulted it for a VM session would act.

  1  the reading: working, idle, helpers running, a stale report, an unknown activity, no `helpers`
  2  the balancer: a busy and an idle session's item moves, a silent or unknown one's does not, and neither takes one
  3  the hourly audit: its line, the idle hand-over, a sleeping builder, the idle mover's tell and the busy-stretch tell
  4  the health check: who is woken, a VM rung it cannot read and what it raises
  5  the dry reading: the same answers with the audit and the balancer off, nothing written, nothing sent
  6  the stale wake, the folded tell and the stale-wait wake: an unread VM mover is not woken, and is once it reads
  7  the two front passes: a VM front agent's item is neither handed on nor started, whatever stamp the server holds, and one on no VM goes on; a placement that cannot be read is never "away"

    tests/run-suite vm_states        -> exit 0 / 1"""
import contextlib, io, json, logging, os, pathlib, re, sys, time
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _stored_roles, _env

tmp = _scratch.mkdtemp(prefix="vmstates-"); T = pathlib.Path(tmp)
toml = _instance.apply(pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8"))
toml, n = re.subn(r'(?m)^(\[audit\][^\n]*\n)enabled = false', r'\g<1>enabled = true', toml); assert n == 1
VMS = {"vm-busy": "vm-one", "vm-idle": "vm-one", "vm-free": "vm-one", "vm-helper": "vm-one", "vm-unknown": "vm-one", "vm-silent": "vm-two"}
toml += '\n[behind_frontdoor]\nboard_name = "testboard"\n[session_state]\nboards = ["testboard"]\n[session_state.vms]\n' + "".join(f'"{k}" = "{v}"\n' for k, v in VMS.items())
(T / "home/.claude/sessions").mkdir(parents=True)
_env.write(tmp, toml, prefixes=True, transcripts=("no-such-root", "transcripts"), person=True, require_marks=False, home=True)
for d in ("store/a", "fleet/a", "state", "brain/projects", "transcripts/-home-x", "cli"): (T / d).mkdir(parents=True)
U = {"home-main": "00000000-0000-4000-8000-000000000001"}
now0 = float(int(time.time()))
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0", "online": {"ok": True, "since": "2026-01-01T00:00:00Z"}}))
(T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a"} for n, u in U.items()}))
AGENTS = {"home-main": "the front", **{k: "builds and releases the code" for k in VMS}}
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "x", "name": "x", "org": "home", "tags": [], "type": "project", "session": "home-main", "status": "active", "board": [], "board_open": 0,
                                                                                 "agents": AGENTS, "back_agents": {n: m for n, m in AGENTS.items() if n != "home-main"}}}}))
_stored_roles.backfill(T / "store")
back = "".join(f"    {n}: {m}\n" for n, m in AGENTS.items() if n != "home-main")
(T / "brain/projects/alpha.md").write_text(f"---\ntitle: projects/alpha\ndisplay-name: home-main\nagents:\n  home-main: the front\n  background:\n{back}---\n\n# alpha\n\n## Current state\n\nx\n\n<!-- timeline -->\n\n## Timeline\n", encoding="utf-8")
(T / "store/next-id").write_text("1"); (T / "store/anchors.json").write_text("{}")
MIN = 60.0
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:600]}" if got is not None else ""))
sys.path.insert(0, STACK); sys.path.insert(0, os.path.join(STACK, "tools")); logging.disable(logging.INFO)
from stackshot.web import server, wiring  # noqa: E402,F401 — importing them installs the hook tables the passes run through
from stackshot.service import audit_ticks as at, messaging as _messaging, fleet_events as fleetev, stall as stall_svc
from stackshot.audit import agent_state as AS, hourly as H, hourly_log as HL
from stackshot.core import config as _cfg
from stackshot.waits import handoff as HO
from stackshot.health import run as RUN, seams as SEAMS, state as HST
from stackshot.tools import dry_reading, next_report as NR
_env.no_publish()
_env.no_owing_note()
_env.no_push()
_cfg.CFG["audit"]["pattern_review"] = "off"
_cfg.CFG["audit"]["mode"] = "script"
sent = []                  # (recipient, text) of every notice
_env.notices(lambda gid, owner, note, tag="wake", result=None: sent.append((owner, note)))
_messaging._message = lambda to, text, sender, auth="", origin="", fyi=False: (sent.append((to, text)), "delivered to " + to)[1]
fleetev.inbox_flag_send = lambda *a, **k: None
AS.state_of = lambda *a, **k: AS.AgentState(AS.IDLE, "", "idle", now0 - 3600, ())      # the snapshot calls everyone idle: it must never be asked about a VM session
stall_svc.stall_on = lambda now=None: True
SEAMS.tell = lambda gid, to, text, wait=True: (sent.append((to, text)), (True, ""))[1]
SEAMS.main_operator = SEAMS.board_operator = lambda: ""
SEAMS.keeper = SEAMS.lead = lambda project: ""


def report(helper_items=(), activity=None):
    """The stored reports: vm-one's is fresh, vm-two's is an hour old (a silent VM). `activity` {session: word} overrides what vm-one says of them."""
    def said(activity, count=0, items=()):
        return {"mode": "auto", "activity": activity, "since": now0 - 3600, "window": "none", "helpers": {"count": count, "items": list(items)}}
    one = {"vm-busy": said("working"), "vm-idle": said("idle"), "vm-free": said("idle"), "vm-helper": said("idle", 1, helper_items), "vm-unknown": said("unknown")}
    for who, word_ in (activity or {}).items(): one[who] = said(word_)
    (T / "state/session-state.json").write_text(json.dumps({"schema": 1, "machines": {"vm-one": {"written": now0, "received": now0, "sessions": one},
                                                                                      "vm-two": {"written": now0 - 3600, "received": now0 - 3600, "sessions": {"vm-silent": said("idle")}}}}))


def put(i, mover, act=90, **meta):
    base = {"owner": "home-main", "project": "projects/alpha", "next": f"{mover}: do the thing", "state": "doing", "needs": [mover], "mover": mover, **meta}
    at_ = now0 - act * MIN
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item {i}", "description": "- A thing\n- It lives here\n- Done when done", "status": "open", "updated": now0 - 2 * MIN,
                                                       "state_updated": at_, "confirmed": now0 - 2 * MIN, "activity": at_, "written_at": at_, "written_by": mover, "metadata": base}))
def untaken(mover):
    r = HO.new_record(mover, "", "home-main", now0 - 12 * MIN); r["delivered_at"] = now0 - 12 * MIN
    return {HO.KEY: {k: v for k, v in r.items() if v is not None or k == "taken_at"}}
def idle_line():
    meta = {}
    HL.note(meta, now0 - 60, "Audit 00:00: idle, nothing verified", "audit_idle")
    return meta
def meta_(i): return json.loads((T / f"store/a/{i}.json").read_text())["metadata"]
def lines(i): return [e["text"] for e in (meta_(i).get("hourly_audit") or {}).get("log", [])]
def snapshot_files(): return {str(p.relative_to(T)): p.read_bytes() for d in ("store", "state") for p in sorted((T / d).rglob("*")) if p.is_file() and not p.name.endswith(".lock")}
def wipe():
    for p_ in (T / "store/a").glob("*.json"): p_.unlink()
    (T / "state/health.json").unlink(missing_ok=True)
    sent.clear(); at._BALANCE_LOGGED.clear(); report()
def quiet(fn):
    with contextlib.redirect_stderr(io.StringIO()) as err:
        got = fn()
    return got, err.getvalue()

# ================================================================ 1. the reading
wipe()
def word(who): return at._state_word(who, now0)
check("1 working is busy, idle is idle, a running helper is busy", (word("vm-busy"), word("vm-idle"), word("vm-helper")) == ("busy", "idle", "busy"), (word("vm-busy"), word("vm-idle"), word("vm-helper")))
check("1 a silent VM and an unknown activity read unknown, though the snapshot says idle", (word("vm-silent"), word("vm-unknown")) == ("", ""), (word("vm-silent"), word("vm-unknown")))
check("1 a session on no VM is read from the snapshot as before", word("home-main") == "idle" and at._vm_read("home-main", now0) is None)
doc = json.loads((T / "state/session-state.json").read_text())
for s in doc["machines"]["vm-one"]["sessions"].values(): del s["helpers"]
(T / "state/session-state.json").write_text(json.dumps(doc))
check("1 with no `helpers` an idle session is unknown, a working one busy and still left alone", (word("vm-idle"), word("vm-busy")) == ("", "busy") and at._vm_blind("vm-busy", now0), (word("vm-idle"), word("vm-busy")))

# ================================================================ 2. the balancer
_cfg.CFG["audit"]["balance"] = True
def balance(): return quiet(lambda: at._balance_tick(now0))
for mover, moves in (("vm-busy", True), ("vm-idle", True), ("vm-silent", False), ("vm-unknown", False)):
    wipe(); put(1, mover, act=15, **untaken(mover))
    got, err = balance()
    to = meta_(1).get("mover")
    if moves:
        check(f"2 the untaken item of {mover} moves, to a session that reads idle", got == ["a1"] and to in ("vm-idle", "vm-free"), (got, to))
    else:
        check(f"2 nothing moves from {mover}, one line says so", got == [] and to == mover and sent == [] and err.count("left alone, the VM reports no readable state") == 1, (got, to, err))
wipe(); put(1, "vm-busy", act=15, **untaken("vm-busy"))
report(activity={who: "unknown" for who in ("vm-idle", "vm-free", "vm-helper")})      # no other builder can be read
got, err = balance()
check("2 nothing moves to a silent or unknown session, however empty it is, and no note says there is no builder", got == [] and meta_(1).get("mover") == "vm-busy" and "stall" not in meta_(1) and sent == [], (got, meta_(1), sent))

# ================================================================ 3. the hourly audit, the idle hand-over, the mover's tell
wipe()
for i, who in enumerate(("vm-busy", "vm-idle", "vm-silent", "vm-unknown"), 1): put(i, who)
_w, err = quiet(lambda: at._hourly_tick(now0))
check("3 a busy session's item is verified, an idle one's reads idle", bool(lines(1)) and "idle" not in lines(1)[-1] and bool(lines(2)) and "idle, nothing verified" in lines(2)[-1], (lines(1), lines(2)))
check("3 a silent and an unknown session get no line at all, and one journal line names both", lines(3) == [] and lines(4) == [] and err.count("left alone") == 1 and "vm-silent, vm-unknown" in err, (lines(3), lines(4), err))
wipe(); put(1, "vm-silent", **idle_line()); put(2, "vm-unknown", **idle_line()); put(3, "vm-idle", **idle_line())      # the blind items come first: unfiltered, one would take the only free builder
moved, err = quiet(lambda: at._hand_idle_tick(now0))
check("3 the idle hand-over moves the idle session's item to the free one and nothing of a silent or unknown session", moved == ["a3"] and meta_(3).get("mover") == "vm-free" and (meta_(1).get("mover"), meta_(2).get("mover")) == ("vm-silent", "vm-unknown"), (moved, meta_(3).get("mover"), err))
wipe(); put(1, "vm-idle", **idle_line()); report(activity={"vm-free": "asleep"})
moved, err = quiet(lambda: at._hand_idle_tick(now0))
check("3 a session its VM says is asleep reads idle and is no free builder", word("vm-free") == "idle" and at._builder_dead("vm-free") == "asleep" and moved == [] and meta_(1).get("mover") == "vm-idle", (word("vm-free"), at._builder_dead("vm-free"), moved, err))
wipe(); put(5, "vm-silent", **idle_line()); put(6, "vm-unknown", **idle_line()); put(7, "vm-idle", **idle_line())
told, err = quiet(lambda: at._mover_tell_tick(now0))
check("3 only the idle session is told of its idle item", told == ["a7"], (told, err))
wipe(); put(8, "vm-helper"); report([NR.shown("a8")])
quiet(lambda: at._hourly_tick(now0))
check("3 a helper's item id ties it to the item", bool(lines(8)) and "a subagent is running on it" in lines(8)[-1], lines(8))
def busy_for_hours():
    meta = {}
    for minutes in (240, 180, 120, 60, 1): HL.note(meta, now0 - minutes * MIN, "Audit 00:00: verified the mover's pane is in a turn", H.KIND_OK, pane_only=True)
    return meta
wipe(); put(9, "vm-busy", act=300, **busy_for_hours())
doc = json.loads((T / "state/session-state.json").read_text())
del doc["machines"]["vm-one"]["sessions"]["vm-busy"]["helpers"]
(T / "state/session-state.json").write_text(json.dumps(doc))
told, err = quiet(lambda: at._busy_tell_tick(now0))
check("3 a working session with no `helpers` is not told of as busy for hours, one line says so", told == [] and sent == [] and err.count("left alone, the VM reports no readable state: vm-busy") == 1, (told, sent, err))
report()
told, err = quiet(lambda: at._busy_tell_tick(now0))
check("3 the same stretch is told once the helpers are reported", told == ["a9"], (told, err))

# ================================================================ 4. the health check
MOVERS = ("vm-busy", "vm-idle", "vm-silent", "vm-unknown")
def stalled():
    wipe()
    for i, who in enumerate(MOVERS, 1): put(i, who, act=200)
    HST.save({"_pass": {"since": now0 - 7200}, "_seen": {f"a{i}": {"mover": who, "since": now0 - 7200} for i, who in enumerate(MOVERS, 1)}})
stalled()
out, err = quiet(lambda: RUN.tick(now0, opts=RUN.Opts(minutes_a=60, minutes_b=30, mode="on", judge="code")))
check("4 the idle session is woken; the busy, silent and unknown ones are not, and nothing is rerouted", out["woke"] == ["a2"] and out["rerouted"] == [] and [to for to, _t in sent] == ["vm-idle"], (out, sent, err))
check("4 one line names the silent and the unknown session", err.count("left alone, the VM reports no readable state: vm-silent, vm-unknown") == 1, err)

wipe()
for i in (1, 2): put(i, "home-build", act=200)
HST.save({"_pass": {"since": now0 - 7200}, "_seen": {f"a{i}": {"mover": "home-build", "since": now0 - 7200} for i in (1, 2)}})
SEAMS.lead = lambda project: "vm-silent"
out, err = quiet(lambda: RUN.tick(now0, opts=RUN.Opts(minutes_a=60, minutes_b=30, mode="on", judge="code")))
SEAMS.lead = lambda project: ""
check("4 an unread VM rung is skipped, never woken or given the item", out["woke"] == [] and out["rerouted"] == [] and sent == [] and meta_(1).get("mover") == "home-build", (out, sent, err))
check("4 a mover on no VM keeps its note", all("nobody was awake to take it" in json.dumps(meta_(i)) for i in (1, 2)), meta_(1))
check("4 the skipped rung is named once, not per item", err.count("left alone, the VM reports no readable state: vm-silent") == 1, err)
opts = RUN.Opts(mode="on", raise_after=60, dry_run=True)
quiet(lambda: RUN.raise_due(at._hooks().next_report_all(None), now0 + 61 * MIN, HST.load(), opts))
check("4 and its raise clock", [p.split()[0] for p in opts.plan if "would raise" in p] == ["a1", "a2"], opts.plan)

stalled()
st = HST.load()
for i, who in enumerate(MOVERS, 1): st[f"a{i}"] = {"trigger": "A", "mover": who, "since": now0 - 7200, "progress_at": now0, "acts": [{"at": now0 - 7200, "kind": "wake", "to": who}], "raised_at": 0.0}
opts = RUN.Opts(mode="on", raise_after=60, dry_run=True)
quiet(lambda: RUN.raise_due(at._hooks().next_report_all(None), now0, st, opts))
raising = {p.split()[0] for p in opts.plan if "would raise" in p}
check("4 an item of a silent or unknown session is not raised as stalled, an idle one's is", "a2" in raising and not raising & {"a3", "a4"} and opts.unread == {"vm-silent", "vm-unknown"}, (opts.plan, opts.unread))

# ================================================================ 5. the dry reading
stalled(); put(5, "vm-idle", act=15, **untaken("vm-idle"))
_cfg.CFG["audit"]["balance"] = False
_cfg.CFG["audit"]["enabled"] = False
before = snapshot_files()
(got, whole), err = quiet(lambda: dry_reading.read(now0))
text = "\n".join(got)
check("5 every step is read", whole, got)
check("5 it counts busy, idle and unknown sessions", "busy 2, idle 2, unknown 2; 6 on a VM" in text, text)
check("5 it shows the moves and wakes with the audit and the balancer off", "would move (untaken) from vm-idle" in text and "would wake vm-idle" in text, text)
check("5 nothing is moved from or woken in a silent or unknown session", not re.search(r"(from|wake) vm-(silent|unknown)", text), text)
after = snapshot_files()
check("5 nothing is written and nothing sent", after == before and sent == [], ([k for k in set(before) | set(after) if before.get(k) != after.get(k)], sent))

# ================================================================ 6. the other wakes
_cfg.CFG["audit"]["enabled"] = True
def quiet_for_hours(): return {"last_activity": {"at": now0 - 90 * MIN, "kind": "update", "what": "wrote a line"}}
def told_to(): return sorted(to for to, _t in sent)
wipe()
for i, who in enumerate(("vm-silent", "vm-unknown", "vm-idle", "home-build"), 1): put(i, who, **quiet_for_hours())
woke, err = quiet(lambda: at._stale_wake_tick(now0))
check("6 the stale wake skips an unread VM mover and wakes the others", woke == ["a3", "a4"] and told_to() == ["home-build", "vm-idle"] and "stale_wake" not in meta_(1) and "stale_wake" not in meta_(2), (woke, sent, err))
check("6 one line names the unread movers", err.count("left alone, the VM reports no readable state: vm-silent, vm-unknown") == 1, err)
sent.clear(); report(activity={"vm-unknown": "idle"})
woke, err = quiet(lambda: at._stale_wake_tick(now0))
check("6 it is woken once it reads", woke == ["a2"] and told_to() == ["vm-unknown"], (woke, sent, err))

wipe(); put(1, "vm-idle", act=5)
for i, who in ((2, "vm-unknown"), (3, "home-build")): put(i, who, act=5, next=f"{who}: do the thing, folded into {NR.shown('a1')}")
was_letter = _cfg.CFG["github"]["issues_letter"]
_cfg.CFG["github"]["issues_letter"] = "a"      # an id a line names is read in the issues letter's ids, and this fixture's items are a<n>
told, err = quiet(lambda: at._folded_tell_tick(now0))
_cfg.CFG["github"]["issues_letter"] = was_letter
check("6 the folded tell skips an unread VM mover", told == ["a3"] and told_to() == ["home-build"] and "folded_tell" not in meta_(2), (told, sent, err))

from stackshot.health import stale_wait_wake as SW
_cfg.CFG.setdefault("health", {})["mode"] = "on"
SEAMS.usable = lambda who: True
SW._parked.flagged = lambda *a, **k: [("a1", "its wait has ended"), ("a2", "its wait has ended")]
wipe(); put(1, "vm-unknown"); put(2, "home-build")
woke, err = quiet(lambda: SW.check("probe", now0))
check("6 the stale-wait wake skips an unread VM mover", woke == ["a2"] and told_to() == ["home-build"], (woke, sent, err))
sent.clear(); report(activity={"vm-unknown": "idle"})
woke, err = quiet(lambda: SW.check("probe", now0))
check("6 and tells it once it reads", woke == ["a1"] and told_to() == ["vm-unknown"], (woke, sent, err))
sent.clear(); report()
quiet(lambda: SW.check("probe", now0)); report(activity={"vm-unknown": "idle"})
woke, err = quiet(lambda: SW.check("probe", now0))
check("6 a mover told before it went unread is not told twice", woke == [] and sent == [], (woke, sent, err))

# ================================================================ 7. the front passes: the owner's typing in a VM is not known
import threading
def woken(gid, owner, note, tag="wake", result=None):
    sent.append((owner, note))
    if result is not None: result.update(ok=True, why="")
    th = threading.Thread(target=lambda: None); th.start()
    return th
at._telling.tell_woken = woken
U["vm-idle"] = "00000000-0000-4000-8000-000000000002"
(T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a"} for n, u in U.items()}))
def is_front(who, project): return who in ("home-main", "vm-idle")
for label, age in (("no stamp", None), ("a fresh stamp", 0.0), ("an old stamp", 86400.0)):
    for tick in (at._front_handon_tick, at._front_pickup_tick):
        wipe(); put(1, "vm-idle"); put(2, "vm-idle"); put(3, "home-main")
        (T / "state/front-pickup.json").unlink(missing_ok=True)
        folder = at._ab.prompts_dir(); folder.mkdir(parents=True, exist_ok=True)
        (folder / U["vm-idle"]).unlink(missing_ok=True)
        if age is not None: (folder / U["vm-idle"]).write_text(f"{now0 - age}\n")
        got, err = quiet(lambda tick=tick: tick(now0, front=is_front))
        what = f"7 {tick.__name__}, {label}"
        check(f"{what}: nothing is handed on or started for the VM agent", (meta_(1).get("mover"), meta_(2).get("mover")) == ("vm-idle", "vm-idle") and not {"a1", "a2"} & set(got) and all(to != "vm-idle" for to, _t in sent), (got, sent, err))
        check(f"{what}: the agent on no VM goes on", got == ["a3"], (got, sent, err))
        check(f"{what}: one line names the VM agent", err.count("typing in a VM is not reported: vm-idle") == 1, err)
        said: list[str] = []
        quiet(lambda tick=tick, said=said: tick(now0, front=is_front, dry=said))
        check(f"{what}: the dry reading says it too", sum("typing in a VM is not reported: vm-idle" in line for line in said) == 1, said)

from stackshot.fleet import vm_sessions as VM
# one agent placed by its key alone, one by its ownership record alone (on a machine only the report names): the record that places it is then cut short
keys, owners, stored = (T / "state" / n for n in ("agent-keys.json", "owners.json", "session-state.json"))
report()
doc = json.loads(stored.read_text()); doc["machines"]["vm-three"] = {"written": now0, "received": now0, "sessions": {}}
stored.write_text(json.dumps(doc))
keys.write_text(json.dumps({"keys": {"vm-keyed": {"vm_token": "x", "machine": "vm-one"}}}))
owners.write_text(json.dumps({"owners": {"vm-owned": {"state": "owned", "machine": "vm-three"}}}))
for who, record in (("vm-keyed", keys), ("vm-owned", stored)):
    whole = record.read_text()
    placed = VM.of(who, now0) is not None
    record.write_text(whole[:len(whole) // 2])
    try:
        lost = VM.of(who, now0) is None
        got, err = quiet(lambda who=who: at._owner_present_reader(now0)(who))
    finally:
        record.write_text(whole)
    check(f"7 {who}: with {record.name} cut short it is not taken as away", placed and lost and got is True and "not judged" in err, (placed, lost, got, err))
keys.unlink(); owners.unlink()

# a VM keyed to another board, whose member this board's claim disagrees with: no VM to a plain reading, never "away" to the front passes
far = T / "boards/other"
for d in ("store", "state"): (far / d).mkdir(parents=True)
(far / "stackshot.toml").write_text(f'[paths]\nstore = "{far / "store"}"\nstate = "{far / "state"}"\n[session_state]\nboards = ["other"]\n')
(far / "state/agent-keys.json").write_text(json.dumps({"keys": {"vm-far": {"vm_token": "x", "machine": "vm-four", "member": "someone-else"}}}))
had = _cfg.CFG.get("board_create")
_cfg.CFG["board_create"] = {"boards_dir": str(T / "boards")}
try:
    plain = VM.of("vm-far", now0)
    got, err = quiet(lambda: at._owner_present_reader(now0)("vm-far"))
finally:
    if had is None: del _cfg.CFG["board_create"]
    else: _cfg.CFG["board_create"] = had
check("7 a VM of another board whose claim disagrees is not taken as away, and is still no VM without strict", plain is None and got is True, (plain, got, err))

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
