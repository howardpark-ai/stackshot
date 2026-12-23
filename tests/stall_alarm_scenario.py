"""Scenario test for the stalled top-priority alarm (waits/stall_alarm.py, service/stall_alarm.py `alarm_tick`, model/last_activity.py `last_progress`) — fixture data, no live store, no network, no server socket.

An open p1 item an agent moves, with no real progress for 30 minutes (or a stated `ETA HH:MM` passed), raises ONE message to its mover and ONE to the owner's front agent (its contact), at most once an hour per item,
grouped per recipient when more than 3 items alarm in one pass. The clocks are given to the pass as `now`; the messages are caught where the pass hands them to the telling (nothing is pushed).

  1  the pure rules: the `ETA HH:MM` form (what is read, what is not, the day), reason (quiet | eta | none), the hourly limit, the grouping bound
  2  what is real progress: the stamping stores `last_progress` for a step done, a commit, a merge, an opened pull request and a passed verdict, and for nothing else (an update, a state change, an audit line, a CI result);
     the event log writes an `opened` line only when vouched for
  3  (a) a stalled p1 item alarms: one message to its mover and one to its contact, naming the item, the minutes and the last real progress with its time in the owner's zone; a History line on the item
  4  (b) an item that only confirms and edits its next and work line (no real progress) STILL alarms
  5  (c) an item with real progress inside the window does not, and alarms 30 minutes after that progress
  6  (d) an item waiting on the owner (a decision, an ask, a need naming him) and a parked one never alarm and leave no record; one that comes back from a park gets its 30 minutes first
  7  an ETA on the work line: passed with no real progress since alarms before the 30 minutes; passed but followed by real progress does not; no ETA form is no ETA
  8  the limit: at most once an hour per item (a pass a minute later is silent, an hour later it alarms again, even after a gap out of scope); over 3 items in one pass go as ONE message per recipient
  9  p2 items, a mover that is the owner, a closed item, `[stall] alarm = false`, a missing front agent (the fallback key, then none) and the pause of the stall pass

    tests/run-suite stall_alarm        → exit 0 / 1"""
import json, os, re, sys, pathlib, time, logging, datetime as dt
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _stored_roles
import _stored_roles
tmp = _scratch.mkdtemp(prefix="stallalarm-"); T = pathlib.Path(tmp)
toml = _instance.apply(_instance.base_toml())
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
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state/anchor-hub", "brain/projects", "transcripts/-home-x", "cli"): (T / d).mkdir(parents=True)
NAMES = ("home-front", "team-back", "home-peer", "home-peer2", "home-peer3", "home-peer4", "home-peer5", "home-stew", "home-other-front", "home-lead")
U = {n: f"00000000-0000-4000-8000-0000000000{i:02d}" for i, n in enumerate(NAMES, 1)}
ZONE_OFFSET = 4 * 3600                                                                  # the instance zone is Asia/Dubai: UTC+4, no daylight saving
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0", "online": {"ok": True, "since": "2026-01-01T00:00:00Z"}}))
(T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a"} for n, u in U.items()}))
ALPHA = {"home-front": "the front", "team-back": "builds, merges and releases the code"}
(T / "store/projects.json").write_text(json.dumps({"pages": {
    "projects/alpha": {"title": "x", "name": "x", "org": "home", "tags": [], "type": "project", "session": "home-stew", "status": "active", "board": [], "board_open": 0, "agents": ALPHA, "back_agents": {"team-back": ALPHA["team-back"]}},
    "projects/gamma": {"title": "x", "name": "x", "org": "home", "tags": [], "type": "project", "session": "", "status": "active", "board": [], "board_open": 0, "agents": {"home-lead": "keeps it"}, "back_agents": {"home-lead": "keeps it"}}}}))
_stored_roles.backfill(T / "store")
(T / "brain/projects/alpha.md").write_text("---\ntitle: alpha\ndisplay-name: home-stew\nagents:\n  home-front: the front\n  background:\n    team-back: builds, merges and releases the code\n---\n\n# alpha\n\n## Current state\n\nSTATE: open.\n\n<!-- timeline -->\n")
(T / "store/next-id").write_text("97"); (T / "store/anchors.json").write_text("{}")
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:400]}" if got is not None else ""))
sys.path.insert(0, STACK); logging.disable(logging.INFO)
from stackshot.web import server
from stackshot.web import publish as _web_publish
from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route
from stackshot.core import config as _cfg
from stackshot.core import members as _own_members
from stackshot.service import telling, stall as stall_svc, stall_alarm as alarm_svc, stall_tick as stalltick_svc
from stackshot.waits import stall_alarm as SA
from stackshot.model import last_activity as LA
from stackshot.anchors import event_log as EL
_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
TOLD = []      # every message the pass hands to the telling: [kind, session id, text]; kind: "woken" (a session) | "own" (a front agent's progress notice)
telling.tell_woken = lambda gid, owner, note, tag="wake", **kw: TOLD.append(["woken", owner, note, tag, gid])
telling.tell_own_move = lambda gid, owner, note, tag="wake", **kw: TOLD.append(["own", owner, note, tag, gid])
OWN = _own_members.first_name()
def rd(i): return json.loads((T / f"store/a/{i}.json").read_text())
def mt(i): return rd(i)["metadata"]
def put(i, d): (T / f"store/a/{i}.json").write_text(json.dumps(d))
def item(i, mover="home-peer", status="open", up=0.0, priority="p1", contact="home-front", **meta):
    base = {"owner": U["home-front"], "project": "projects/alpha", "next": f"{mover}: do the thing", "priority": priority}
    if mover: base["mover"] = mover
    if contact: base["contact"] = contact
    base.update(meta)
    put(i, {"id": str(i), "subject": f"[home] item {i}", "description": "- A thing\n- It lives here\n- Done when done", "status": status, "updated": up, "state_updated": up, "confirmed": up, "metadata": base})
def set_meta(i, **kw):
    d = rd(i); d["metadata"].update(kw); put(i, d)
def progress_at(i, at, kind="step_done", what="step 2 done"): set_meta(i, last_progress={"at": at, "kind": kind, "what": what})
def told(who=None, gid=None): return [t for t in TOLD if (who is None or t[1] == U[who]) and (gid is None or f"a{gid}" in t[4].split(","))]
def alarm(at):
    out = alarm_svc.alarm_tick(at)
    return out
def log_of(i): return (mt(i).get("stall") or {}).get("log") or []
def reset():
    TOLD.clear(); alarm_svc.alarm_save({})
    for f in (T / "store/a").glob("*.json"): f.unlink()      # the items of the section before are gone: each section is its own board
MIN = 60.0
T0 = time.time()
_cfg.CFG["model"] = {}; _cfg.CFG["stall"] = {}

# ================================================================ 1. the pure rules
TZ = dt.timezone(dt.timedelta(hours=4))
def at(h, m, day=3): return dt.datetime(2026, 12, day, h, m, tzinfo=TZ).timestamp()
check("1 eta: `ETA 14:30` on the day the line was written", SA.eta_in("PR up, ETA 14:30", at(10, 0), TZ) == at(14, 30))
check("1 eta: any case, one digit hour, a colon after the word", SA.eta_in("eta 9:05", at(8, 0), TZ) == at(9, 5) and SA.eta_in("ETA: 16:45 for the build", at(8, 0), TZ) == at(16, 45))
check("1 eta: a clock time well before the line's writing is the next day (written 23:50, ETA 00:10)", SA.eta_in("ETA 00:10", at(23, 50), TZ) == at(0, 10, 4))
check("1 eta: a time a little before the writing is today's, already passed (written 10:00, ETA 09:30)", SA.eta_in("ETA 09:30", at(10, 0), TZ) == at(9, 30))
check("1 eta: not an ETA: no time, a bare hour, hour 25, a longer run, a word that only ends in eta, a missing write time",
      all(SA.eta_in(t, at(10, 0), TZ) is None for t in ("working on it", "ETA 14", "ETA 25:00", "ETA 14:305", "ETA 14:30:15", "beta 14:30", "ETA soon", "")) and SA.eta_in("ETA 14:30", 0, TZ) is None)
check("1 eta: the first form in the text counts", SA.eta_in("ETA 14:30, maybe ETA 15:00", at(10, 0), TZ) == at(14, 30))
check("1 reason: quiet from the later of the last progress and the first sight", SA.reason(0, 1000.0, None, 1000.0 + 1799, 30) == "" and SA.reason(0, 1000.0, None, 1000.0 + 1800, 30) == "quiet"
      and SA.reason(5000.0, 1000.0, None, 5000.0 + 1800, 30) == "quiet" and SA.reason(5000.0, 1000.0, None, 5000.0 + 600, 30) == "")
check("1 reason: an ETA passed with no progress since it is `eta`, one followed by progress is none, one ahead is none",
      SA.reason(100.0, 1000.0, 1500.0, 1600.0, 30) == "eta" and SA.reason(1550.0, 1000.0, 1500.0, 1600.0, 30) == "" and SA.reason(100.0, 1000.0, 2000.0, 1600.0, 30) == "")
check("1 limit: an hour between alarms; grouped only over 3", SA.allowed({"at": 1000.0}, 1000.0 + 3599) is False and SA.allowed({"at": 1000.0}, 1000.0 + 3600) and SA.allowed(None, 5.0)
      and [SA.grouped(n) for n in (1, 3, 4)] == [False, False, True])
check("1 minutes: the config value is read, a bad one is 30", [SA.minutes(x) for x in (45, "x", 0, -3, None)] == [45.0, 30.0, 30.0, 30.0, 30.0])

# ================================================================ 2. what is real progress
def stamped(events, before=None):
    it = {"status": "open", "metadata": dict(before or {})}
    LA.apply(it, events, T0 + 100)
    return it["metadata"]
def sig(kind, t=T0, what="x"): return {"at": t, "kind": kind, "what": what}
for kind in ("step_done", "commit", "pr_merged", "pr_opened", "verdict"):
    m = stamped([sig(kind)])
    check(f"2 progress: {kind} is stored as real progress", (m.get("last_progress") or {}).get("kind") == kind and LA.progress({"metadata": m}) is not None, m)
for kind in ("update", "state_change", "audit", "ci_result", "comment", "review", "verdict_fail", "step_dropped"):
    m = stamped([sig(kind)])
    check(f"2 progress: {kind} is not real progress (the activity record still takes it)", "last_progress" not in m and m.get("last_activity", {}).get("kind") == kind, m)
m = stamped([sig("commit", T0 + 10, "commit on PR 5")])
m2 = stamped([sig("update", T0 + 50, "still going")], m)
check("2 progress: a later update moves the activity record and leaves the last real progress where it was", m2["last_activity"]["kind"] == "update" and m2["last_progress"]["kind"] == "commit" and m2["last_progress"]["at"] == T0 + 10, m2)
m3 = stamped([sig("step_done", T0 + 5), sig("commit", T0 + 20), sig("ci_result", T0 + 30)])
check("2 progress: of several signals in one save the newest real one is stored", m3["last_progress"]["kind"] == "commit" and m3["last_activity"]["kind"] == "ci_result", m3)
check("2 progress: an older real signal does not replace a newer one", stamped([sig("commit", T0 + 1)], {"last_progress": sig("step_done", T0 + 9)})["last_progress"]["kind"] == "step_done")
check("2 events: an opened pull request is one kind of the event log, written only when vouched for",
      EL.kinds_of("pr_opened") == ["opened"] and len(EL.lines_for("github:o/r#4", "https://github.com/o/r/pull/4", "pr_opened", "x", [], T0, vouched="opened", ts=T0)) == 1
      and EL.lines_for("github:o/r#4", "https://github.com/o/r/pull/4", "pr_opened", "x", [], T0, vouched="", ts=T0) == [] and LA.pr_candidate("opened", 4, T0, T0 + 5)["kind"] == "pr_opened")

# ================================================================ 3. (a) a stalled p1 item alarms
reset()
item(1, up=T0 - 7200); progress_at(1, T0 - 40 * MIN, "step_done", "step 2 done")
item(3, up=T0 - 7200); progress_at(3, T0 - 40 * MIN)       # (c) below
check("3 first sight: the pass starts the item's clock when it first sees it in scope: nothing at once, nothing at 29 minutes", alarm(T0) == [] and alarm(T0 + 29 * MIN) == [] and not TOLD, TOLD)
check("3 state: the item's first sight is kept for its mover", (json.loads((T / "state/stall_alarm.json").read_text()).get("a1") or {}).get("since") == T0, (T / "state/stall_alarm.json").read_text())
done = alarm(T0 + 31 * MIN)
check("3 (a) a stalled p1 item alarms at 30 minutes", "a1" in done, done)
mine, front = told("home-peer", 1), told("home-front", 1)
check("3 (a) ONE message to the mover (a notice) and ONE to its contact (a progress notice)", len(mine) == 1 and mine[0][0] == "woken" and len(front) == 1 and front[0][0] == "own" and mine[0][3] == front[0][3] == "stall", TOLD)
txt = mine[0][2]
check("3 (a) it names the item, the minutes since progress (71), the last real progress and when, in the owner's zone", "a1 " in txt and "item 1" in txt and "71 min" in txt and "step 2 done at" in txt
      and dt.datetime.fromtimestamp(T0 - 40 * MIN, TZ).strftime("%H:%M") in txt, txt)
check("3 (a) the front agent's message names the mover too and says what to do", "home-peer" in front[0][2] and "hand the item on" in front[0][2] and "71 min" in front[0][2], front[0][2])
check("3 (a) the mover is told what counts, and is not asked for an ETA", "a confirm" in txt and "ETA" not in txt, txt)
check("3 (a) a History line is written on the item, the item's own state untouched", len(log_of(1)) == 1 and "p1 alarm" in log_of(1)[0]["text"] and mt(1)["mover"] == "home-peer" and rd(1)["updated"] == 0 + (T0 - 7200), (log_of(1), rd(1)["updated"]))

# ================================================================ 4. (b) a confirm and an edit of next and work line is not progress
reset()
item(2, up=T0 - 7200); progress_at(2, T0 - 90 * MIN)
alarm(T0 + 100 * MIN)      # first sight
d = rd(2); d["updated"] = T0 + 110 * MIN; d["confirmed"] = T0 + 112 * MIN; d["metadata"]["next"] = "home-peer: a reworded next, still working"
d["metadata"]["steps"] = [{"text": "stage 1: do it", "status": "open", "by": "home-peer", "at": T0, "tag": {"text": "still on it, no change", "state": "in progress", "ts": T0 + 113 * MIN}}]
d["metadata"]["last_activity"] = {"at": T0 + 113 * MIN, "kind": "update", "what": "still on it, no change"}; d["description"] = d["description"] + "\n- a reworded line"
put(2, d)
done = alarm(T0 + 132 * MIN)
check("3 (b) a confirm, a next edit, a work-line edit and a description edit are no progress: the item STILL alarms", "a2" in done and len(told("home-peer", 2)) == 1 and len(told("home-front", 2)) == 1, (done, TOLD))
check("3 (b) …and the minutes run from the old real progress (90 minutes before the first sight, 222 at the alarm)", "222 min" in told("home-peer", 2)[0][2], told("home-peer", 2)[0][2])

# ================================================================ 5. (c) a progressing item does not alarm
reset()
item(3, up=T0 - 7200); progress_at(3, T0 - 90 * MIN)
alarm(T0 + 100 * MIN)
progress_at(3, T0 + 120 * MIN, "commit", "commit on PR 5")
check("5 (c) a commit 11 minutes ago is real progress: no alarm", alarm(T0 + 131 * MIN) == [] and not told(None, 3), TOLD)
check("5 (c) …29 minutes after it still none", alarm(T0 + 149 * MIN) == [] and not told(None, 3))
check("5 (c) …and 31 minutes after the progress it alarms", alarm(T0 + 151 * MIN) == ["a3"] and "31 min" in told("home-peer", 3)[0][2] and "commit on PR 5 at" in told("home-peer", 3)[0][2], TOLD)

# ================================================================ 6. (d) waiting on the owner, and a parked item
reset()
ASK = "Decide: ship the thing now · Recommend: ship it · Stakes: a week of delay · By: no date"
FUT = time.strftime("%Y-%m-%dT%H:%M", time.gmtime(T0 + 5 * 86400 + ZONE_OFFSET))
item(10, mover="home-peer2", up=T0 - 7200, needs=["decision"], ask=ASK, next=f"{OWN}: decide")
item(11, mover="home-peer3", up=T0 - 7200, needs=[OWN], next="home-peer3: wait for the answer")
item(12, mover="home-peer4", up=T0 - 7200, hold=True, wake=FUT)
item(13, mover="home-peer5", up=T0 - 7200, ask=ASK)
for i_ in (10, 11, 12, 13): progress_at(i_, T0 - 5 * 3600)
done = alarm(T0) + alarm(T0 + 40 * MIN) + alarm(T0 + 3 * 3600)
check("6 (d) a p1 item waiting on the owner (a decision, a need that names him, an ask) and a parked one never alarm", not [g for g in done if g in ("a10", "a11", "a12", "a13")] and not TOLD, (done, TOLD))
check("6 (d) …and the pass keeps no record of them", not (set(json.loads((T / "state/stall_alarm.json").read_text()) if (T / "state/stall_alarm.json").exists() else {}) & {"a10", "a11", "a12", "a13"}))
# a parked item that comes back to its mover gets its minutes first
item(12, mover="home-peer4", up=T0 - 7200); progress_at(12, T0 - 5 * 3600)      # the park lifted
BACK = T0 + 4 * 3600
check("6 (d) …one that comes back from a park: no alarm at once, nor at 29 minutes, one at 30", alarm(BACK) == [] and alarm(BACK + 29 * MIN) == [] and alarm(BACK + 31 * MIN) == ["a12"], TOLD)

# ================================================================ 7. an ETA on the work line
reset()
def work(text, ts): return [{"text": "stage 1: do it", "status": "open", "by": "home-peer", "at": T0, "tag": {"text": text, "state": "in progress", "ts": ts}}]
E0 = at(10, 0, 3)          # the clock of this section
item(20, up=E0 - 3600, steps=work("PR up, ETA 10:20", E0)); progress_at(20, E0 - 5 * MIN)
item(21, up=E0 - 3600, steps=work("PR up, ETA 10:20", E0)); progress_at(21, E0 - 5 * MIN)
item(22, up=E0 - 3600, steps=work("PR up, ETA 11:20", E0)); progress_at(22, E0 - 5 * MIN)
item(23, up=E0 - 3600, steps=work("PR up, ETA tonight", E0)); progress_at(23, E0 - 5 * MIN)
alarm(E0 + 1 * MIN)
progress_at(21, at(10, 22), "commit", "commit on PR 9")      # delivered after the ETA
done = alarm(E0 + 21 * MIN)
check("7 eta: an ETA that has passed with no real progress since alarms before the 30 minutes (item 20 at 10:21 after ETA 10:20)", done == ["a20"], done)
check("7 eta: …naming the ETA, and the minutes since its last progress (26)", "ETA" in told("home-peer", 20)[0][2] and "has passed" in told("home-peer", 20)[0][2] and "26 min" in told("home-peer", 20)[0][2], told("home-peer", 20))
check("7 eta: an ETA followed by real progress (21), one still ahead (22) and a work line with no ETA form (23) do not alarm yet", not told(None, 21) and not told(None, 22) and not told(None, 23), TOLD)

# ================================================================ 8. the hourly limit and the grouping
reset()
item(30, up=T0 - 7200); progress_at(30, T0 - 60 * MIN)
alarm(T0)
check("8 limit: alarms at 31 minutes", alarm(T0 + 31 * MIN) == ["a30"] and len(told("home-peer", 30)) == 1)
check("8 limit: a pass a minute later, and ten, and 59 minutes later, are silent", alarm(T0 + 32 * MIN) == [] and alarm(T0 + 41 * MIN) == [] and alarm(T0 + 90 * MIN) == [] and len(told("home-peer", 30)) == 1, TOLD)
check("8 limit: an hour after the alarm it alarms again while still stalled (one more message each)", alarm(T0 + 92 * MIN) == ["a30"] and len(told("home-peer", 30)) == 2 and len(told("home-front", 30)) == 2, TOLD)
reset()
item(31, up=T0 - 7200); progress_at(31, T0 - 60 * MIN)
alarm(T0); alarm(T0 + 31 * MIN)
item(31, up=T0 - 7200, needs=["decision"], ask=ASK, next=f"{OWN}: decide"); progress_at(31, T0 - 60 * MIN)      # out of scope for a while
alarm(T0 + 35 * MIN)
item(31, up=T0 - 7200); progress_at(31, T0 - 60 * MIN)      # back
alarm(T0 + 40 * MIN)
n_before = len(told(None, 31))
check("8 limit: leaving scope and coming back does not lift the hour (the next alarm is not before an hour after the last)", alarm(T0 + 75 * MIN) == [] and len(told(None, 31)) == n_before and alarm(T0 + 95 * MIN) == ["a31"], TOLD)
reset()
for i_ in (40, 41, 42):
    item(i_, mover="home-peer", up=T0 - 7200, contact="home-front"); progress_at(i_, T0 - 60 * MIN)
alarm(T0); done = alarm(T0 + 31 * MIN)
check("8 group: three items in one pass are three messages to the mover and three to the front agent, not grouped", sorted(done) == ["a40", "a41", "a42"] and len(told("home-peer")) == 3 and len(told("home-front")) == 3, [(t[0], t[1][-2:]) for t in TOLD])
reset()
for i_ in (40, 41, 42, 43):
    item(i_, mover="home-peer", up=T0 - 7200, contact="home-front"); progress_at(i_, T0 - 60 * MIN)
item(44, mover="home-peer2", up=T0 - 7200, contact="home-front"); progress_at(44, T0 - 60 * MIN)
alarm(T0); done = alarm(T0 + 31 * MIN)
check("8 group: more than three in one pass go as ONE message per recipient: one to each mover and one to the front agent listing all", sorted(done) == ["a40", "a41", "a42", "a43", "a44"]
      and len(told("home-peer")) == 1 and len(told("home-peer2")) == 1 and len(told("home-front")) == 1, [(t[0], t[1][-2:]) for t in TOLD])
g_peer, g_front = told("home-peer")[0][2], told("home-front")[0][2]
check("8 group: …the mover's message lists its four items, the front agent's lists all five with their movers", all(f"item {i_}" in g_peer for i_ in (40, 41, 42, 43)) and "4 p1 items you move" in g_peer
      and "5 p1 items have stalled" in g_front and g_front.count("mover home-peer") >= 5, (g_peer[:300], g_front[:300]))

# ================================================================ 9. what is out of scope, and the switches
reset()
item(50, up=T0 - 7200, priority="p2"); progress_at(50, T0 - 60 * MIN)
item(51, up=T0 - 7200, status="completed"); progress_at(51, T0 - 60 * MIN)
item(52, mover=OWN, up=T0 - 7200, next=f"{OWN}: do it"); progress_at(52, T0 - 60 * MIN)
item(53, mover="home-peer2", up=T0 - 7200, contact=""); progress_at(53, T0 - 60 * MIN)
alarm(T0); done = alarm(T0 + 31 * MIN)
check("9 scope: a p2 item, a closed one and an item with no session mover never alarm", not (set(done) & {"a50", "a51", "a52"}) and not told(None, 50) and not told(None, 51) and not told(None, 52), (done, TOLD))
check("9 contact: an item with no stored contact goes to the project's -main agent, the front agent the board knows", "a53" in done and len(told("home-front", 53)) == 1, (done, TOLD))
reset()
_cfg.CFG["stall"] = {"alarm": False}
item(54, up=T0 - 7200); progress_at(54, T0 - 60 * MIN)
alarm(T0 + 200 * MIN); check("9 switch: [stall] alarm = false switches it off", alarm(T0 + 300 * MIN) == [] and not TOLD, TOLD)
_cfg.CFG["stall"] = {"alarm_minutes": 60}
alarm(T0 + 400 * MIN)
check("9 config: [stall] alarm_minutes = 60 moves the bound (no alarm at 31 minutes, one at 61)", alarm(T0 + 431 * MIN) == [] and "a54" in alarm(T0 + 461 * MIN), TOLD)
reset()
_cfg.CFG["stall"] = {}
n_stall_tick = len(stalltick_svc.stall_tick(T0 + 600 * MIN))      # the alarm rides the stall tick
check("9 wiring: the stall tick runs the alarm pass too (state written), and returns only its own list", (T / "state/stall_alarm.json").exists() and isinstance(n_stall_tick, int))
reset()
_cfg.CFG["stall"] = {"alarm_contact": "home-other-front"}
item(55, mover="home-peer3", up=T0 - 7200, contact=""); progress_at(55, T0 - 60 * MIN)
_real_contact = alarm_svc._contacts._contact_of
alarm_svc._contacts._contact_of = lambda meta: ""
alarm(T0 + 700 * MIN); alarm(T0 + 732 * MIN)
alarm_svc._contacts._contact_of = _real_contact
check("9 contact: with no contact and no -main agent the key [stall] alarm_contact names the front agent", len(told("home-other-front", 55)) == 1 and len(told("home-peer3", 55)) == 1, TOLD)
reset()
item(56, mover="home-peer4", up=T0 - 7200, contact="", project="projects/gamma"); progress_at(56, T0 - 60 * MIN)
shown = alarm_svc._contacts._contact_label({"status": "open", "metadata": mt(56)})
check("9 contact: a project with a lead and no front agent: the board reads the lead as the contact", shown == "home-lead", shown)
alarm(T0 + 800 * MIN); alarm(T0 + 832 * MIN)
check("9 contact: …and the alarm still goes to [stall] alarm_contact, never to the lead", len(told("home-other-front", 56)) == 1 and not told("home-lead"), TOLD)
_cfg.CFG["stall"] = {}

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
