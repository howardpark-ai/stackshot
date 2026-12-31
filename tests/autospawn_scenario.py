"""Scenario test for the server's auto-spawn of a scoped engineer (waits/autospawn.py, service/autospawn.py `autospawn_tick`) — fixture data, a fake sala that exits the code a test sets, no live store, no network.

An open p1/p2 item its project's lead moves, with no real progress for 60 minutes while the lead holds more than 6 STARTED items on every board (a started item: hand_idle.started_reason), gets ONE `sala op spawn`
request in sala's own auto-spawn shape (`--auto --item <board>#N`), under the caps (3 engineers per project, 9 in all); [autospawn] enabled (default false) switches the whole pass on.

  1  the pure rules: the exit-code table, idle, busy, the caps, the retry rule
  2  the off switch: off by default, nothing asked, written or recorded; the runner holds the pass
  3  the trigger: fires once with the item as <board>#N, the log line; a confirm-only item still triggers; a commit is real progress; the scope
  4  busy is MORE than 6 started items, counted over every board; an item not started is not counted
  4b the counts the server shows: per builder the started items, the cap, the engineers asked and running (the line and the status)
  5  the caps: a refusal sends ONE message to the escalation agent, the cap frees when the item closes
  6  sala's exit codes 2, 10, 11, 12, 13, 14, 15, the other codes, a stuck call, a missing sala and the `sala` setting; the exact argv of the request
  6b the verifier's notes: a pending spawn counts toward the caps, per_pass, a save per request, an option-like key refused
  7  the alarm is unchanged
  8  an engineer with no live session after 30 minutes gives up its place; a live one, a young one and one whose liveness cannot be read keep it

    tests/run-suite autospawn        → exit 0 / 1"""
import json, os, re, shutil, sys, pathlib, time, logging, datetime as dt
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _stored_roles, _env
import _stored_roles
tmp = _scratch.mkdtemp(prefix="autospawn-"); T = pathlib.Path(tmp)
toml = _instance.apply(_instance.base_toml())
_env.write(tmp, toml, prefixes=True, transcripts=("no-such-root", "transcripts"), person=True, require_marks=False)
for d in ("store/a", "fleet/a", "state/anchor-hub", "brain/projects", "transcripts/-home-x", "cli"): (T / d).mkdir(parents=True)
NAMES = ("home-front", "team-back", "home-peer", "home-peer2", "home-peer3", "home-peer4", "home-peer5", "home-stew", "home-other-front", "home-desk", "team-desk")
U = {n: f"00000000-0000-4000-8000-0000000000{i:02d}" for i, n in enumerate(NAMES, 1)}
ZONE_OFFSET = 4 * 3600                                                                  # the instance zone is Asia/Dubai: UTC+4, no daylight saving
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0", "online": {"ok": True, "since": "2026-01-01T00:00:00Z"}}))
# team-back-eng1 is the engineer the fake sala names: it came up, so it keeps its place (section 8 has the starts that did not)
(T / "fleet/a/sessions.json").write_text(json.dumps({**{u: {"name": n, "machine": "a"} for n, u in U.items()}, "00000000-0000-4000-8000-000000000098": {"name": "team-back-eng1", "machine": "a"}}))
DESK = "builds and releases the desk tools"
ALPHA = {"home-front": "the front", "team-back": "builds, merges and releases the code"}
(T / "store/projects.json").write_text(json.dumps({"pages": {
    "projects/alpha": {"title": "x", "name": "x", "org": "home", "tags": [], "type": "project", "session": "home-stew", "status": "active", "board": [], "board_open": 0, "agents": ALPHA, "back_agents": {"team-back": ALPHA["team-back"]}},
    "projects/ops-desk": {"title": "desk", "name": "desk", "org": "home", "tags": [], "type": "project", "session": "home-desk", "status": "active", "board": [], "board_open": 0, "agents": {"home-desk": "the desk"}, "back_agents": {}},
    "projects/build-desk": {"title": "bd", "name": "bd", "org": "home", "tags": [], "type": "project", "session": "home-desk", "status": "active", "board": [], "board_open": 0, "agents": {"home-desk": "the desk", "team-desk": DESK}, "back_agents": {"team-desk": DESK}}}}))
_stored_roles.backfill((T / "store/projects.json").parent)
(T / "brain/projects/alpha.md").write_text("---\ntitle: alpha\ndisplay-name: home-stew\nagents:\n  home-front: the front\n  background:\n    team-back: builds, merges and releases the code\n---\n\n# alpha\n\n## Current state\n\nSTATE: open.\n\n<!-- timeline -->\n")
(T / "brain/projects/ops-desk.md").write_text("---\ntitle: desk\ndisplay-name: home-desk\nagents:\n  home-desk: the desk\n---\n\n# desk\n\n## Current state\n\nSTATE: open.\n\n<!-- timeline -->\n")
(T / "brain/projects/build-desk.md").write_text(f"---\ntitle: bd\ndisplay-name: home-desk\nagents:\n  home-desk: the desk\n  background:\n    team-desk: {DESK}\n---\n\n# bd\n\n## Current state\n\nSTATE: open.\n\n<!-- timeline -->\n")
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
from stackshot.service import telling, stall as stall_svc, stall_alarm as alarm_svc, stall_tick as stalltick_svc, autospawn as auto_svc, runner as runner_svc
from stackshot.waits import stall_alarm as SA, autospawn as AS
BD = "demo-dev"; auto_svc._gh.id_prefix = lambda: BD       # the board's name as shown on it: the N of `<board>#N` is the item's number
SALA_ARGS = "op spawn --auto --item {item} --project {project} --lead {lead} --from stackshot-auto"
from stackshot.model import last_activity as LA
from stackshot.anchors import event_log as EL
from stackshot.anchors import anchors as _anc
_env.no_publish()
TOLD = []      # every message the pass hands to the telling: [kind, session id, text]; kind: "woken" (a session) | "own" (a front agent's progress notice)
REAL_TELL_WOKEN = telling.tell_woken
def _stand_in(kind):
    def tell(gid, owner, note, tag="wake", result=None, **kw):
        TOLD.append([kind, owner, note, tag, gid])
        if result is not None: result.update(ok=True, why="")
    return tell
telling.tell_woken, telling.tell_own_move = _stand_in("woken"), _stand_in("own")
OWN = _own_members.first_name()
def rd(i): return json.loads((T / f"store/a/{i}.json").read_text())
def mt(i): return rd(i)["metadata"]
def put(i, d): (T / f"store/a/{i}.json").write_text(json.dumps(d))
def item(i, mover="home-peer", status="open", up=0.0, priority="p1", contact="home-front", started=False, **meta):
    base = {"owner": U["home-front"], "project": "projects/alpha", "next": f"{mover}: do the thing", "priority": priority}
    if mover: base["mover"] = mover
    if contact: base["contact"] = contact
    if started and mover: base["handoff"] = {"to": mover, "at": T0 - 9000, "delivered_at": T0 - 9000, "taken_at": T0 - 8000}      # the mover took the hand-off: the item is STARTED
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


# ---- the fake sala: exits the code in $SALA_CODE_FILE (default 0), writes its argv to $SALA_LOG, prints one JSON object on a 0
FAKE = T / "fake-sala"
FAKE.write_text('#!/bin/sh\nprintf "%s\\n" "$*" >> "$SALA_LOG"\nc=0; [ -f "$SALA_CODE_FILE" ] && c=$(cat "$SALA_CODE_FILE")\n'
                '[ "$c" = hang ] && exec sleep 3\n'
                '[ "$c" = queued ] && { echo "queued op 1-2: salamander spawn team-back-2 --project projects/alpha --role back — from stackshot-auto"; exit 0; }\n'
                '[ "$c" = 0 ] && echo \'{"name": "team-back-eng1", "lane": "team-back"}\'\nexit "$c"\n')
FAKE.chmod(0o755)
os.environ.update(STACKSHOT_SALA=str(FAKE), SALA_LOG=str(T / "sala.log"), SALA_CODE_FILE=str(T / "sala.code"))
def code(c): (T / "sala.code").write_text(str(c))
def calls(): return (T / "sala.log").read_text().splitlines() if (T / "sala.log").exists() else []
def logged(): return [json.loads(x) for x in (T / "state/autospawn.log").read_text().splitlines()] if (T / "state/autospawn.log").exists() else []
def events(): return [l["event"] for l in logged()]
def desk_told(): return [t for t in TOLD if t[1] == U["team-desk"]]

OTHER = T / "boards/other"; (OTHER / "store/b").mkdir(parents=True); (OTHER / "state").mkdir()
(OTHER / "stackshot.toml").write_text(f'[paths]\nstore = "{OTHER}/store"\nstate = "{OTHER}/state"\n')
def other_item(i, mover="team-back", priority="p1", status="open", started=True):
    meta = {"mover": mover, "priority": priority}
    if started: meta["handoff"] = {"to": mover, "at": T0 - 9000, "delivered_at": T0 - 9000, "taken_at": T0 - 8000}
    (OTHER / f"store/b/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] other {i}", "status": status, "metadata": meta}))
def other_clear():
    for f in (OTHER / "store/b").glob("*.json"): f.unlink()

_cfg.CFG["board_create"] = {"boards_dir": str(T / "boards")}
LEAD = "team-back"
ASK = "Decide: ship the thing now · Recommend: ship it · Stakes: a week of delay · By: no date"
def board(n_items=7, idle=(1,), prio="p1", started=None):
    """a board whose lead holds n_items open items, all started unless `started` lists the ones that are; the `idle` ones have their last real progress 90 minutes before T0, the rest wait on the owner (open and counted, never asked for)"""
    reset(); other_clear()
    for f in ("sala.log", "sala.code", "state/autospawn.log", "state/autospawn.json"):
        if (T / f).exists(): (T / f).unlink()
    for i in range(1, n_items + 1):
        waits = {} if i in idle else {"needs": ["decision"], "ask": ASK, "next": f"{OWN}: decide"}
        item(i, mover=LEAD, up=T0 - 7200, priority=prio if i == 1 else "p2", started=started is None or i in started, **waits)
        progress_at(i, T0 - 90 * MIN)
def on(**kw): _cfg.CFG["autospawn"] = {"enabled": True, "escalate_project": "projects/build-desk", **kw}
def tick(at): return auto_svc.autospawn_tick(T0 + at * MIN)

# ================================================================ 1. the pure rules
check("1 outcome: sala's codes 0, 2, 10..15 are the table (13, 14, 15 are `refused` and asked again in an hour, 2 never), a timeout is a stuck call, anything else is `failed`",
      [AS.outcome(c).kind for c in (0, 2, 10, 11, 12, 13, 14, 15, 1, 3, 16, 17, 99, 127, None)] == ["spawned", "refused", "door_off", "cap_reached", "exists", "refused", "refused", "refused", "failed", "failed", "failed", "failed", "failed", "failed", "pending"]
      and [AS.outcome(c).retry for c in (2, 13, 14, 15, 11, 10, 1, None)] == [None, AS.GAP, AS.GAP, AS.GAP, AS.GAP, AS.GAP, AS.GAP, AS.PENDING_RETRY]
      and [AS.outcome(c).escalate for c in (2, 11, 13, 14, 15, 10, 1, 12, None)] == [True, True, True, True, True, False, False, False, False] and AS.outcome(12).active and AS.STUCK not in range(256))
check("1 idle: counted from the later of the last progress and the first sight", AS.idle(0, 1000.0, 1000.0 + 3599, 60) is False and AS.idle(0, 1000.0, 1000.0 + 3600, 60)
      and AS.idle(9000.0, 1000.0, 9000.0 + 600, 60) is False and AS.idle(0, 0, 5000.0, 60) is False)
check("1 busy: MORE than the bound", [AS.busy(n, 6) for n in (6, 7)] == [False, True])
check("1 defaults: more than 6 started items, 3 engineers a project, 9 in all (3 projects can each reach their cap)", (_cfg.AUTOSPAWN_BUSY_OVER.default, _cfg.AUTOSPAWN_PER_PROJECT.default, _cfg.AUTOSPAWN_TOTAL.default) == (6, 3, 9) and _cfg.AUTOSPAWN_TOTAL.default >= 3 * _cfg.AUTOSPAWN_PER_PROJECT.default, None)
check("1 caps: the project's own first, then the total, else none", AS.cap_hit(1, 1, 1, 4) != "" and "project" in AS.cap_hit(1, 1, 1, 4) and "total" in AS.cap_hit(0, 4, 1, 4) and AS.cap_hit(0, 3, 1, 4) == "")
check("1 due: an active item never, a 2 never, a 10 after an hour, a 13 after an hour, a stuck call after five minutes and only twice",
      not AS.due({"active": True, "code": 0, "at": 0}, 1e9) and not AS.due({"code": 2, "at": 0}, 1e9) and not AS.due({"code": 13, "at": 0}, 3599) and AS.due({"code": 13, "at": 0}, 3600) and not AS.due({"code": 10, "at": 0}, 3599) and AS.due({"code": 10, "at": 0}, 3600)
      and not AS.due({"code": AS.STUCK, "at": 0, "tries": 1}, 299) and AS.due({"code": AS.STUCK, "at": 0, "tries": 1}, 300) and not AS.due({"code": AS.STUCK, "at": 0, "tries": 2}, 1e9) and AS.due(None, 0))

# ================================================================ 2. the off switch: off is the default and spawns nothing
board()
_cfg.CFG["autospawn"] = {}
check("2 off by default: no setting, no request, no log, no state, however long the item idles", tick(0) == [] and tick(300) == [] and not calls() and not logged() and not (T / "state/autospawn.json").exists(), calls())
_cfg.CFG["autospawn"] = {"enabled": False}
check("2 off: `enabled = false` spawns nothing", tick(600) == [] and not calls() and not (T / "state/autospawn.json").exists())
_cfg.CFG["autospawn"] = {"enabled": "yes"}
check("2 off: only a real true switches it on", tick(700) == [] and not calls())
check("2 wiring: the runner's minute set holds the pass", "autospawn_tick" in [t.name for t in runner_svc.ticks()])

# ================================================================ 3. the trigger fires once, with the item as <board>#N
board(); on(); code(0)
check("3 first sight starts the clock: nothing at once, nothing at 59 minutes", tick(0) == [] and tick(59) == [] and not calls(), calls())
out = tick(61)
check("3 an idle p1 item of a busy lead is asked for at 60 minutes: ONE request, in sala's own shape: the exact argv, the item as <board>#N", out == ["a1"] and len(calls()) == 1
      and calls()[0] == SALA_ARGS.format(item=f"{BD}#1", project="projects/alpha", lead=LEAD), calls())
check("3 …no flag sala's door does not take, and never the owner's words", not any(f in calls()[0].split() for f in ("--kind", "--reason", "--role", "--words", "--name", "--mandate", "--lane")) and OWN not in calls()[0])
check("3 the log line names the item, the lead, the engineer, the lane and the time", len(logged()) == 1 and logged()[0]["event"] == "spawn" and logged()[0]["item"] == "a1" and logged()[0]["lead"] == LEAD
      and logged()[0]["name"] == "team-back-eng1" and logged()[0]["lane"] == "team-back" and logged()[0]["code"] == 0 and logged()[0]["at"] == T0 + 61 * MIN and logged()[0]["when"], logged())
check("3 it fires once: later passes ask nothing more and write nothing", tick(62) == [] and tick(300) == [] and len(calls()) == 1 and len(logged()) == 1, calls())
check("3 the pass writes nothing on the item and tells nobody", rd(1)["updated"] == T0 - 7200 and not TOLD, TOLD)
check("3 the other items of the lead (progress ahead) were not asked about", all("a%d" % i not in " ".join(calls()) for i in range(2, 8)))

# a confirm, a next edit and a work-line edit are not progress: the item STILL triggers
board(); on(); code(0)
tick(0)
d = rd(1); d["updated"] = T0 + 30 * MIN; d["confirmed"] = T0 + 31 * MIN; d["metadata"]["next"] = f"{LEAD}: a reworded next"
d["metadata"]["steps"] = [{"text": "stage 1: do it", "status": "open", "by": LEAD, "at": T0, "tag": {"text": "still on it", "state": "in progress", "ts": T0 + 32 * MIN}}]
d["metadata"]["last_activity"] = {"at": T0 + 32 * MIN, "kind": "update", "what": "still on it"}; put(1, d)
check("3 a confirm-only item still triggers (the clock is the real progress, not the confirm)", tick(61) == ["a1"] and len(calls()) == 1, calls())
board(); on(); code(0)
tick(0); progress_at(1, T0 + 40 * MIN, "commit", "commit on PR 5")
check("3 a commit is real progress: no request 61 minutes after the first sight, one 60 minutes after the commit", tick(61) == [] and not calls() and tick(101) == ["a1"], calls())

# scope: only the lead's own p1/p2 items, in scope
board(12); on(); code(0)
item(1, mover="home-peer", up=T0 - 7200); progress_at(1, T0 - 90 * MIN)
item(2, mover=LEAD, up=T0 - 7200, priority="p3"); progress_at(2, T0 - 90 * MIN)
item(3, mover=LEAD, up=T0 - 7200, needs=["decision"], ask="Decide: x · Recommend: y · Stakes: z · By: no date", next=f"{OWN}: decide"); progress_at(3, T0 - 90 * MIN)
item(4, mover=LEAD, up=T0 - 7200, status="closed"); progress_at(4, T0 - 90 * MIN)
tick(0)
check("3 scope: an item its project's lead does not move, a p3, an item waiting on the owner and a closed one are never asked for", tick(120) == [] and not calls(), calls())

# ================================================================ 4. busy means MORE than 6 STARTED items, over every board
board(6); on(); code(0); tick(0)
check("4 a lead with exactly 6 started items is not busy", tick(61) == [] and not calls(), calls())
board(7); on(); code(0); tick(0)
check("4 a lead with 7 started items is busy", tick(61) == ["a1"], calls())
board(7, started=range(1, 7)); on(); code(0); tick(0)
check("4 an item the lead has not started is not counted: 7 held, 6 started is not busy", tick(61) == [] and not calls(), calls())
board(9, started=range(1, 7)); on(); code(0); tick(0)
check("4 …nine held, six started: still not busy", tick(61) == [] and not calls(), calls())
board(3); on(); code(0); other_item(1); other_item(2); other_item(3); tick(0)
check("4 the count is over every board: 3 here and 3 on another board is 6, not busy", tick(61) == [] and not calls(), calls())
other_item(4)
check("4 …and 3 + 4 is 7: busy", tick(122) == ["a1"], calls())
board(3); on(); code(0); other_item(1); other_item(2); other_item(3, priority="p3"); other_item(4, status="closed"); other_item(5, mover="home-peer"); other_item(6, started=False); tick(0)
check("4 a closed item, another mover's item and an item not started on the other board do not count", tick(61) == [] and not calls(), calls())
other_item(7)
check("4 …a started p3 does count: 3 here, 2 and a p3 there is 6, not busy; a seventh started item is busy", (tick(122) == ["a1"]) and len(calls()) == 1, calls())
board(7, started=()); on(); code(0)
for i in range(1, 8): set_meta(i, next=f"{LEAD}: do the thing", steps=[{"text": f"{LEAD}: do the thing", "status": "open", "by": "", "at": 0, "tag": {"text": "coding", "state": "in progress", "ts": T0 - 95 * MIN}}])
tick(0)
check("4 a step in progress is started too (the one reading of hand_idle.started_reason)", tick(61) == ["a1"], calls())

# ================================================================ 4b. the counts the server shows
board(7); on(per_project=3, total=9); code(0); tick(0); tick(61)
rows = auto_svc.counts()
check("4b counts: the lead holds 7 started items, the cap is 6, one engineer is running, none is asked and waits", len(rows) == 1 and rows[0]["builder"] == LEAD and rows[0]["started"] == 7 and rows[0]["cap"] == 6 and rows[0]["running"] == 1 and rows[0]["asked"] == 0, rows)
line = auto_svc.counts_line(rows[0])
check("4b the line is one line of key=value words a session can read", line == f"autospawn builder={LEAD} started=7 cap=6 asked=0 running=1 per_project=3 total=9" and "\n" not in line, line)
st = auto_svc.status()
check("4b status: enabled, the lines and the rows", st["enabled"] is True and st["lines"] == [line] and st["builders"] == rows, st)
board(7, idle=(1, 2)); on(sala_timeout=0.5); code("hang"); tick(0); tick(61)
check("4b an engineer asked for and still pending shows as asked, not running", [(r["asked"], r["running"]) for r in auto_svc.counts()] == [(2, 0)], auto_svc.counts())
board(5); on(); tick(0)
check("4b a builder under the cap shows its started items and no engineers", [(r["builder"], r["started"], r["asked"], r["running"]) for r in auto_svc.counts()] == [(LEAD, 5, 0, 0)], auto_svc.counts())
_cfg.CFG["autospawn"] = {}
check("4b off: the status says so and lists nothing", auto_svc.status() == {"enabled": False, "lines": [], "builders": []}, auto_svc.status())

# ================================================================ 5. the caps: checked by the server before any request
board(8, idle=(1, 2)); on(per_project=1); code(0)
tick(0); out = tick(61)
check("5 two idle items of one project: the first is asked for, the second is over the per-project cap: ONE request", out == ["a1"] and len(calls()) == 1 and f"--item {BD}#1 " in calls()[0] + " ", (out, calls()))
check("5 …and the lead of projects/build-desk gets ONE message naming the item and the cap, none to its front agent or to the lead of the item's project", len(desk_told()) == 1 and "a2" in desk_told()[0][2] and "cap 1 per project" in desk_told()[0][2] and not told(LEAD) and not told("home-desk"), TOLD)
check("5 …and the log says cap_reached", events() == ["spawn", "cap_reached"] and logged()[1]["item"] == "a2", logged())
tick(70); tick(120)
check("5 the message is not repeated while the cap holds", len(desk_told()) == 1 and len(calls()) == 1 and len(logged()) == 2, (TOLD, calls()))
d = rd(1); d["status"] = "closed"; put(1, d)
check("5 when the engineer's item closes the cap frees: the capped item is asked for once its hour has passed", tick(200) == ["a2"] and len(calls()) == 2 and f"--item {BD}#2 " in calls()[1] + " ", calls())

board(idle=(1, 2)); on(per_project=9, total=1); code(0)
tick(0); out = tick(61)
check("5 the total cap: one request, the second item is refused with the total in the escalation message", out == ["a1"] and len(calls()) == 1 and len(desk_told()) == 1 and "cap 1 in total" in desk_told()[0][2], (out, TOLD))

board(7, idle=(1, 2, 3, 4)); on(per_pass=9); code(0); tick(0); out = tick(61)
check("5 the default per-project cap is 3: three of four idle items are asked for, the fourth is told as over `cap 3 per project`", out == ["a1", "a2", "a3"] and len(calls()) == 3 and len(desk_told()) == 1 and "a4" in desk_told()[0][2] and "cap 3 per project" in desk_told()[0][2], (out, TOLD))
board(7, idle=(1, 2, 3, 4)); on(per_pass=9, per_project=9, total=2); code(0); tick(0); out = tick(61)
check("5 the total cap: two requests with total 2", out == ["a1", "a2"] and len(calls()) == 2 and any("cap 2 in total" in t[2] for t in desk_told()), (out, TOLD))

# with no escalation project the lead of the item's own project is told: a background agent, never a front one
board(idle=(1, 2)); on(per_project=1, escalate_project=""); code(0); tick(0); tick(61)
check("5 with no [autospawn] escalate_project set the lead of the item's project gets ONE message, its front agent none", [t[1] for t in TOLD] == [U[LEAD]] and "a2" in TOLD[0][2] and events() == ["spawn", "cap_reached"], (TOLD, events()))
# a project with a front agent and no lead: nobody is told, the front agent least of all
board(idle=(1, 2)); on(per_project=1, escalate_project="projects/ops-desk"); code(0); tick(0); tick(61)
check("5 a project with a front agent and no lead: the front agent is not told, the log says the message is unsent", not TOLD and events() == ["spawn", "escalation_unsent", "cap_reached"], (TOLD, events()))
def said(i): return json.loads((T / "state/autospawn.json").read_text())["items"][f"a{i}"].get("told", False)
check("5 …the message that was not sent is not marked told, and its log line names the item", not said(2) and [l["item"] for l in logged() if l["event"] == "escalation_unsent"] == ["a2"], logged())
on(per_project=1); tick(70)
check("5 …within the hour it is not tried again", not TOLD, TOLD)
tick(122)
check("5 …an hour on, with an agent to tell, ONE message is sent and marked", len(desk_told()) == 1 and "a2" in desk_told()[0][2] and said(2), (TOLD, logged()))
tick(190)
check("5 …and not again", len(desk_told()) == 1, TOLD)

board(idle=(1, 2)); on(per_project=1); code(0); tick(0)
_sent = alarm_svc._send
def _boom(*a, **kw): raise RuntimeError("no road")
alarm_svc._send = _boom
try: tick(61)
finally: alarm_svc._send = _sent
check("5 a send that fails is not marked told and leaves a log line", not said(2) and "escalation_unsent" in events() and not TOLD, (TOLD, logged()))
tick(122)
check("5 …and is sent an hour on", len(desk_told()) == 1 and said(2), TOLD)

board(); on(escalate_project="projects/ops-desk"); code(13); tick(0); tick(61)
check("5 a sala refusal with nobody to tell is not marked told either", not said(1) and events() == ["refused", "escalation_unsent"], (said(1), events()))
on(); tick(122)
check("5 …and the hourly retry sends it once", len(desk_told()) == 1 and said(1), (TOLD, events()))

# the roster's lead is its stored `lead`, else its `builder`: the report follows it, never the builder mandate wording would pick
_holder = _anc._role_holder
def roster(**stored):
    def holder(project, role, worded, reader, gone=None):
        if project != "projects/build-desk": return _holder(project, role, worded, reader, gone=gone)
        got = stored.get("lead") or stored.get("builder") if role == "lead" else stored.get("builder")     # Roster.lead_of / builder_of
        return [got] if got else worded()
    _anc._role_holder = holder
for label, stored, want in (("a lead and a builder stored: the lead", {"lead": "home-peer", "builder": "team-back"}, "home-peer"),
                            ("only a lead stored: the lead, not the builder by mandate wording", {"lead": "home-peer"}, "home-peer"),
                            ("only a builder stored: the builder", {"builder": "team-back"}, "team-back")):
    board(idle=(1, 2)); on(per_project=1); code(0); tick(0); roster(**stored)
    try: tick(61)
    finally: _anc._role_holder = _holder
    check(f"5 {label} is told", [t[1] for t in TOLD] == [U[want]] and said(2), TOLD)

# delivery, through the real telling: a report that was not pushed is not told, whatever record the item then carries
PUSHED = T / "push.log"; PUSH_SAYS = T / "push.says"
(T / "fake-push.py").write_text(f"import pathlib, sys\npathlib.Path({str(PUSHED)!r}).open('a').write(sys.argv[-2] + chr(10))\nprint(pathlib.Path({str(PUSH_SAYS)!r}).read_text())\n")
_route, _push, _stood_in = telling._wake_route.route, telling.PUSH, telling.tell_woken
telling.tell_woken, telling.PUSH = REAL_TELL_WOKEN, [sys.executable, str(T / "fake-push.py")]
def pushed(): return PUSHED.read_text().splitlines() if PUSHED.exists() else []
def unsent(): return [l["why"] for l in logged() if l["event"] == "escalation_unsent"]
Route = telling._wake_route.Route
try:
    for label, route, says, want, pushes in (
            ("the lead asleep and nobody awake", lambda g, o, t, p: Route("", ["lead: asleep"], True), "delivered", "no one on the fallback order", 0),
            ("a failed push", lambda g, o, t, p: Route(o, [], True), "not delivered: no pane", "not delivered: no pane", 1),
            ("a stand-in that just had another line about the item", lambda g, o, t, p: Route(U["home-peer"], ["lead: asleep"], False), "delivered", "another line", 0)):
        board(idle=(1, 2)); on(per_project=1); code(0); PUSHED.unlink(missing_ok=True); PUSH_SAYS.write_text(says)
        telling._wake_route.route = route
        tick(0); tick(61)
        check(f"5 {label}: the report is not marked told and the log says why", not said(2) and len(unsent()) == 1 and want in unsent()[0] and len(pushed()) == pushes, (unsent(), pushed()))
        telling._wake_route.route = lambda g, o, t, p: Route(o, [], True)
        PUSH_SAYS.write_text("queued"); PUSHED.unlink(missing_ok=True); tick(122)
        check(f"5 …{label}: an hour on it is sent and marked told", said(2) and pushed() == [U["team-desk"]] and len(unsent()) == 1, (unsent(), pushed()))
finally:
    telling._wake_route.route, telling.PUSH, telling.tell_woken = _route, _push, _stood_in

# ================================================================ 6. sala's exit codes (the fake sala)
def run_code(c, ticks):
    board(); on(); code(c); tick(0)
    for t in ticks: tick(t)
run_code(10, [61])
check("6 exit 10 (the door is off) fails closed: one request, one log line, no message, nothing recorded as spawned", len(calls()) == 1 and events() == ["door_off"] and not desk_told() and not json.loads((T / "state/autospawn.json").read_text())["items"]["a1"]["active"], (calls(), logged()))
tick(75)
check("6 …not asked again within the hour", len(calls()) == 1)
tick(125)
check("6 …asked again an hour on, the log line not repeated while the answer is the same", len(calls()) == 2 and events() == ["door_off"], (calls(), events()))
code(0); out = tick(190)
check("6 …and spawns when the door is on", out == ["a1"] and events() == ["door_off", "spawn"], (out, events()))
run_code(11, [61])
check("6 exit 11 (cap reached): one message to the escalation agent, a log line, asked again an hour on without a second message", len(desk_told()) == 1 and events() == ["cap_reached"] and (tick(125), len(calls()) == 2 and len(desk_told()) == 1)[1], (TOLD, events()))
run_code(2, [61])
check("6 exit 2 (a wrong shape: a defect of our own request): a log line `refused`, one message to the escalation agent, never asked again", len(desk_told()) == 1 and events() == ["refused"] and (tick(300), tick(900), len(calls()) == 1)[2], (TOLD, calls()))
run_code(12, [61])
st = json.loads((T / "state/autospawn.json").read_text())["items"]["a1"]
check("6 exit 12 (sala has an engineer on the item already): recorded as active (`exists`), never asked again, no message", st["active"] and events() == ["exists"] and len(calls()) == 1 and (tick(300), len(calls()) == 1)[1] and not desk_told(), (st, events()))
for c_ in (13, 14, 15):
    run_code(c_, [61])
    check(f"6 exit {c_} (sala cannot place the engineer): ONE message, a `refused` log line, not asked within the hour, asked again an hour on without a second message",
          len(desk_told()) == 1 and events() == ["refused"] and len(calls()) == 1 and (tick(125), len(calls()) == 2 and len(desk_told()) == 1 and events() == ["refused"])[1], (c_, TOLD, calls(), events()))
for c_ in (1, 3, 99, 16, 17):
    run_code(c_, [61])
    check(f"6 exit {c_} (the spawn verb's own refusal or an unknown code): `failed`, no message, asked again in an hour", events() == ["failed"] and not desk_told() and len(calls()) == 1 and (tick(125), len(calls()) == 2)[1], (c_, events(), calls()))
_cfg.CFG["autospawn"] = {"enabled": True, "sala_timeout": 0.5}; board(); on(sala_timeout=0.5); code("hang"); tick(0)
check("6 a request that does not end in sala_timeout is a stuck one (STUCK, none of sala's codes): asked once more after five minutes, not before", tick(61) == [] and json.loads((T / "state/autospawn.json").read_text())["items"]["a1"]["code"] == AS.STUCK
      and len(calls()) == 1 and (tick(63), len(calls()) == 1)[1] and (tick(67), len(calls()) == 2)[1], calls())
tick(300); tick(900)
check("6 …a second stuck answer is ONE message to the escalation agent and no third request", len(calls()) == 2 and len(desk_told()) == 1 and events() == ["pending", "pending"], (calls(), TOLD, events()))
board(); on(); code(15); tick(0)
tick(61); tick(67)
check("6 a sala exit 15 is NOT a stuck call: no five-minute retry", len(calls()) == 1, calls())
board(); on(); os.environ["STACKSHOT_SALA"] = str(T / "no-such-sala"); tick(0)
check("6 a sala that cannot be started is a `failed` log line, no message", tick(61) == [] and events() == ["failed"] and not desk_told(), logged())
os.environ["STACKSHOT_SALA"] = str(FAKE)
board(); on(sala=str(FAKE)); os.environ["STACKSHOT_SALA"] = str(T / "no-such-sala"); code(0); tick(0)
check("6 [autospawn] sala names the command, before the environment", tick(61) == ["a1"], calls())
os.environ["STACKSHOT_SALA"] = str(FAKE)

# ================================================================ 6b. the verifier's notes: pending counts, a per-pass limit, a save per request, an option-like key
board(idle=(1, 2)); on(per_project=1, sala_timeout=0.5); code("hang"); tick(0); tick(61)
check("6b a spawn still pending (a stuck call) counts toward the cap: the second item is over the per-project cap, ONE request", len(calls()) == 1 and "cap 1 per project" in (desk_told() or [[0, 0, ""]])[0][2], (calls(), TOLD))
tick(67)
check("6b …and the pending item's own retry is not blocked by its own count", len(calls()) == 2 and f"--item {BD}#1 " in calls()[1] + " ", calls())
d = rd(1); d["status"] = "closed"; put(1, d); tick(70)
check("6b …a pending engineer whose item closed stops counting", not json.loads((T / "state/autospawn.json").read_text())["items"].get("a1"))

board(idle=(1, 2, 3)); on(per_project=9, total=9, per_pass=2); code(0); tick(0)
check("6b a pass raises at most per_pass requests", tick(61) == ["a1", "a2"] and len(calls()) == 2, calls())
check("6b …the item left over is asked for in the next pass", tick(62) == ["a3"] and len(calls()) == 3, calls())

board(idle=(1, 2)); on(per_project=9, total=9, per_pass=9); code(0); tick(0)
SAVES = []; _save = auto_svc.save
auto_svc.save = lambda d: (SAVES.append(sorted(d["items"])), _save(d))[1]
try: tick(61)
finally: auto_svc.save = _save
check("6b the state is saved after each request, not once at the end of the pass", SAVES[0] == ["a1"] and SAVES[1] == ["a1", "a2"], SAVES)

board(); on(); code(0)
before = len(calls())
check("6b a project key, lead or item id that starts with `-` is refused before the command line: no request",
      all(auto_svc.ask_sala(g, p_, l, b_) == (2, {}) for g, p_, l, b_ in (("a1", "--evil", LEAD, BD), ("a1", "projects/alpha", "-x", BD), ("-a1", "projects/alpha", LEAD, BD), ("a1", "projects/alpha", LEAD, "-b"), ("a1", "projects/alpha", LEAD, ""), ("ax", "projects/alpha", LEAD, BD))) and len(calls()) == before, calls())
check("6b …an ordinary key still goes through", auto_svc.ask_sala("a1", "projects/alpha", LEAD, BD)[0] == 0 and len(calls()) == before + 1, calls())

# ================================================================ 7. a release with the switch off changes nothing for a board that never set it
board(); _cfg.CFG["autospawn"] = {}
alarm(T0 + 100 * MIN)
check("7 the stalled-item alarm is unchanged and still runs with auto-spawn off", not calls() and (T / "state/stall_alarm.json").exists())

# ================================================================ 8. a queued start that never came up gives its place back
SESS, MACH = T / "fleet/a/sessions.json", T / "fleet/a/machine.json"
BASE_SESS, BASE_MACH = SESS.read_text(), MACH.read_text()
def iso(at): return dt.datetime.fromtimestamp(T0 + at * MIN, dt.timezone.utc).isoformat()
def session(name, **kw): SESS.write_text(json.dumps({**json.loads(BASE_SESS), "00000000-0000-4000-8000-000000000099": {"name": name, "machine": "a", **kw}}))
def rec(i): return json.loads((T / "state/autospawn.json").read_text())["items"].get(f"a{i}")
def start(how="queued"):
    SESS.write_text(BASE_SESS); MACH.write_text(BASE_MACH)
    board(idle=(1, 2)); on(per_project=1); code(how); tick(0); tick(61)
def running(): return sum(r["running"] for r in auto_svc.counts())

start()
check("8 the engineer's name is read from sala's own queued line", rec(1).get("name") == "team-back-2", rec(1))
tick(90)
check("8 younger than 30 minutes with no session yet: still counted", rec(1)["active"] and running() == 1, rec(1))
tick(91)
check("8 30 minutes and no session: it stops counting, is marked so and logged", not rec(1)["active"] and rec(1).get("ended") == "no_session" and running() == 0 and events() == ["spawn", "cap_reached", "no_session"], (rec(1), events()))
out = tick(122)
check("8 ...so the next idle item gets the place, and the dead start is not asked again", out == ["a2"] and len(calls()) == 2 and f"--item {BD}#2 " in calls()[1] + " ", (out, calls()))
d = rd(1); d["status"] = "closed"; put(1, d); tick(123)
check("8 ...and its record goes when the item closes", rec(1) is None, rec(1))

for label, row in (("a live session", {}), ("a sleeping session", {"gone": iso(0), "sleeping": iso(0)}), ("a session gone a moment ago (a relaunch)", {"gone": iso(115)})):
    start(); session("team-back-2", **row); tick(122)
    check(f"8 {label} keeps its place", rec(1)["active"] and running() == 1 and len(calls()) == 1, (rec(1), calls()))
start(); session("team-back-2", gone=iso(65)); tick(122)
check("8 a session long gone does not", not rec(1)["active"], rec(1))

def torn(): (T / "fleet/c").mkdir(exist_ok=True); (T / "fleet/c/sessions.json").write_text("{")
def offline(): MACH.write_text(json.dumps({**json.loads(BASE_MACH), "online": {"ok": False, "since": iso(0)}}))
def no_lead(): SESS.write_text(json.dumps({u: r for u, r in json.loads(BASE_SESS).items() if r["name"] != LEAD}))
def no_rows(): SESS.unlink()
for label, spoil in (("a machine's sessions file is torn", torn), ("the lead's machine is not checking in", offline), ("the lead has no row", no_lead), ("the sessions file is missing", no_rows)):
    start(); spoil(); tick(122)
    check(f"8 liveness cannot be read ({label}): still counted", rec(1)["active"] and len(calls()) == 1, (rec(1), calls()))
    shutil.rmtree(T / "fleet/c", ignore_errors=True)      # an empty machine folder still reads as an unread sessions file
def unname():
    """The first record as it was saved before the engineer's name was read."""
    d = json.loads((T / "state/autospawn.json").read_text()); d["items"]["a1"].pop("name", None); (T / "state/autospawn.json").write_text(json.dumps(d))
start(0); unname(); tick(90)
check("8 a record with no engineer name, younger than 30 minutes: still counted", rec(1)["active"] and running() == 1, rec(1))
tick(91)
check("8 ...after 30 minutes it stops counting, by the same rule and log", not rec(1)["active"] and rec(1).get("ended") == "no_session" and running() == 0 and events() == ["spawn", "cap_reached", "no_session"], (rec(1), events()))
tick(122)
check("8 ...and its item is not asked about again", len(calls()) == 2 and f"--item {BD}#2 " in calls()[1] + " ", calls())
start(0); unname(); offline(); tick(122)
check("8 a record with no engineer name, the lead's machine not checking in: still counted", rec(1)["active"] and len(calls()) == 1, (rec(1), calls()))
SESS.write_text(BASE_SESS); MACH.write_text(BASE_MACH)

# ================================================================ 9. [vm_jobs] sala: no spawn; the board's back session is told each wanted lead once
_real_ask, _real_back, _real_tell = auto_svc._vmjobs.ask, auto_svc._bf.get, telling.tell_woken
JOBS = []
auto_svc._vmjobs.ask = lambda *a: (JOBS.append(a), ("timeout", {}, ""))[1]
auto_svc._bf.get = lambda name: "team-desk" if name == "back" else ""
_cfg.CFG["vm_jobs"] = {"sala": True}
board(); on(per_project=0, total=0); tick(0); tick(61); tick(130); tick(4000)
r = rec(1)
check("9 no job and no sala call, never stuck, counted against no cap", not JOBS and not calls() and r["code"] == AS.HANDED and not AS.live(r), (JOBS, calls(), r))
text = desk_told()[0][2] if desk_told() else ""
check("9 the back session is told once, naming project, item and lead", len(desk_told()) == 1 and "projects/alpha" in text and "a1" in text and f"wanted lead {LEAD}" in text, desk_told())
def unsent(gid, owner, note, tag="wake", result=None, **kw): result.update(ok=False, why="no pane")
board(); on(); tick(0); telling.tell_woken = unsent; tick(61)
check("9 a message that fails is logged and not counted as sent", "handover_unsent" in events() and rec(1)["code"] != AS.HANDED, (events(), rec(1)))
telling.tell_woken = _real_tell; tick(62); early = len(desk_told()); tick(130); tick(4000)
check("9 ...it is tried again in an hour until it goes", early == 0 and len(desk_told()) == 1 and rec(1)["code"] == AS.HANDED, (early, desk_told(), rec(1)))
auto_svc._vmjobs.ask, auto_svc._bf.get = _real_ask, _real_back; _cfg.CFG["vm_jobs"] = {}

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
