"""Scenario test for sessions on a board's agents VM (stackshot/fleet/vm_sessions.py): when one is there, and where its lines go. Fixture data in a temporary folder with two boards; no live store, no
network, no server process, no real pane.

  1  a report counts only for a name the server's records put on that VM
  2  listed in a fresh report: live despite a retired mark, an old row of another machine or a transcript the index does not list; logged once
  3  gone only with a retired mark AND left out of a fresh report; anything else is "no report"
  4  the line goes to the session first (that VM's puller alone); not handed over in 15 minutes, one copy to today's taker, never worded as retired
  5  mover, hand-off, wake, message (a name with no row), anchor notice and the send itself follow the same rule
  6  from another board the line goes into the inbox of the board the VM is keyed to

    tests/run-suite vm_sessions        -> exit 0 / 1"""
import contextlib, io, json, logging, os, pathlib, sys, time
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _stored_roles, _env

tmp = _scratch.mkdtemp(prefix="vmsessions-"); T = pathlib.Path(tmp)
toml = _instance.apply(_instance.base_toml())
toml += f'''
[behind_frontdoor]
board_name = "testboard"
[board_create]
boards_dir = "{tmp}/boards"
[session_state]
boards = ["testboard"]
[session_state.vms]
"vm-up" = "vm-one"
"vm-quiet" = "vm-one"
"vm-done" = "vm-one"
"vm-back" = "vm-one"
"vm-new" = "vm-one"
[[members]]
name = "Pat"
emails = ["pat@example.org"]
[[members]]
name = "Rio"
emails = ["rio@example.org"]
'''
_env.write(tmp, toml, prefixes=True, sessions="sala")
os.environ.update(PUSH_INBOX_WAIT="0.05", ANCHOR_PUSH_SOURCE="msg")
for k in ("STACKSHOT_URL", "CLAUDE_CODE_SESSION_ID", "ANCHOR_PUSH_FORCE", "ANCHOR_PUSH_TAKER"): os.environ.pop(k, None)
for d in ("store/a", "fleet/a", "brain/projects", "sala/a", "secrets", "touch", "state/clients", "boards/other/store", "boards/other/state"): (T / d).mkdir(parents=True)

NOW = time.time()
def uid(n): return f"00000000-0000-4000-8000-{n:012d}"
def iso(ago): return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(NOW - ago))
old = lambda name: {"name": name, "machine": "a", "url": "", "seen": "x", "gone": iso(7200)}      # an old machine's record of a session that moved into the VM
(T / "fleet/a/sessions.json").write_text(json.dumps({uid(1): {"name": "home-beta", "machine": "a", "url": "", "seen": "x"}, uid(2): old("vm-up"), uid(3): old("vm-quiet"), uid(4): old("vm-done"), uid(5): old("vm-back")}))
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0", "online": {"ok": True, "since": iso(48)}}))
(T / "state/clients/state.json").write_text(json.dumps({"machines": {"vm-one": {"letter": "b", "fleet": "box-b"}, "vm-two": {"letter": "c", "fleet": "box-c"}}, "sessions": {}, "released": {}}))
def reg_row(sid, name, state, tr=()):
    return {"id": sid, "name": name, "aliases": [], "project": None, "project_key": None, "role": None, "lane": "max", "model": "opus", "effort": "medium", "pane": name, "cwd": "/work/example",
            "state": state, "created": "2026-10-21T21:00:00Z", "retired_at": None if state == "live" else "2026-10-22T01:00:00Z",
            "transcripts": [{"id": t, "machine": "a", "at": "2026-10-21T21:00:00Z", "why": "fresh"} for t in tr]}
(T / "sala/a/session-registry.json").write_text(json.dumps({"schema": 1, "machine": "a", "written": "2026-10-22T07:00:00Z", "sessions": {
    uid(104): reg_row(uid(104), "vm-done", "retired"), uid(105): reg_row(uid(105), "vm-back", "retired", tr=[uid(77)])}}))
page = {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project", "session": "home-beta", "status": "active", "board": [], "board_row": False, "updated": 1, "mirror": "https://example.invalid/a"}
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": page}}))
_stored_roles.backfill(T / "store")
(T / "store/next-id").write_text("10"); (T / "store/anchors.json").write_text("{}")

def reports(state, machines, age=0.0):
    at = time.time() - age
    (state / "session-state.json").write_text(json.dumps({"schema": 1, "machines": {m: {"written": at, "received": at, "sessions": {n: {} for n in names}} for m, names in machines.items()}}))
FAR = T / "boards/other"
(FAR / "stackshot.toml").write_text(f'[paths]\nstore = "{FAR}/store"\nstate = "{FAR}/state"\nsecrets = "{FAR}/secrets"\n[session_state]\nboards = ["other"]\n[session_state.vms]\n"vm-far" = "vm-two"\n"vm-theirs" = "vm-three"\n')
(FAR / "secrets").mkdir()
(FAR / "secrets/clients.json").write_text(json.dumps({"vm-three": {"member": "Rio"}}))      # another member's VM
HERE = {"vm-one": ["vm-up", "vm-back"], "vm-two": ["vm-done", "vm-stray"]}      # vm-two names vm-done, which the records put on vm-one, and a name no record holds
reports(T / "state", HERE)
reports(FAR / "state", {"vm-two": ["vm-far"], "vm-three": ["vm-theirs"]})

sys.path.insert(0, STACK); logging.disable(logging.INFO)
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))

from stackshot.fleet import inbox, push, retired_recipient as rr, sessions_registry as _sr, vm_sessions as vm
from stackshot.model import model_guards as mg
from stackshot.web import server      # noqa: F401  (installs the hooks)
from stackshot.service import fleet_events, handoff, messaging
from stackshot.core import config as _cfg
_env.no_publish()
_sr.TTL = 0

def lines(root=inbox.DIR):
    return [json.loads(p.read_text()) for p in sorted(root.glob("*/*.json"))]
def clear():
    for root in (inbox.DIR, FAR / "state/inbox"):
        for p in root.glob("*/*.json"): p.unlink()
    (T / "state" / vm.COPIES_FILE).unlink(missing_ok=True)
def send(name, text, sender="home-beta"):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf): rc = push.deliver(name, text, sender)
    return rc, buf.getvalue().strip()
got = []
def taker(name, text, sender):
    got.append((name, text)); return 0
def sweep(later=0.0):
    got.clear()
    return vm.sweep(time.time() + later, deliver=taker)

err = io.StringIO()
with contextlib.redirect_stderr(err):
    up = vm.of("vm-up"); vm.of("vm-up")
check("2: listed in a fresh report: live despite an old row of another machine", up and up.state == "live" and up.vm == "vm-one", up)
check("2: …logged once", err.getvalue().count("vm-up is live") == 1, err.getvalue())
check("2: listed despite a retired mark: live, and not retired to any reader", vm.of("vm-back").state == "live" and not _sr.retired("vm-back"), vm.of("vm-back"))
check("1: another VM's report changes nothing: vm-done, named by vm-two, is left out of its own VM's report", vm.of("vm-done").state == "gone", vm.of("vm-done"))
check("1: a name no record puts on a VM is no VM session, whatever a report says", vm.of("vm-stray") is None and vm.of("home-beta") is None)
check("3: left out but not retired: no report", vm.of("vm-quiet").state == "no_report", vm.of("vm-quiet"))
check("3: retired and left out: gone, and still retired", vm.of("vm-done").state == "gone" and _sr.retired("vm-done"))

ctx = mg.Ctx()
check("5: mover check: listed, no report and a name with no row can move an item", [ctx.mover_problem(n, "projects/alpha") for n in ("vm-up", "vm-back", "vm-quiet", "vm-new")] == ["", "", "", ""],
      [ctx.mover_problem(n, "projects/alpha") for n in ("vm-up", "vm-back", "vm-quiet", "vm-new")])
check("5: …a gone one cannot", ctx.mover_problem("vm-done", "projects/alpha") == "is a retired session", ctx.mover_problem("vm-done", "projects/alpha"))
check("5: hand-off: no pane reason for a VM session that is not gone", [handoff.handoff_taker_pane(n) for n in ("vm-up", "vm-back", "vm-quiet", "vm-new")] == ["", "", "", ""] and handoff.handoff_taker_pane("vm-done"))
check("5: the send does not divert it as retired", [rr.gone_why(n) for n in ("vm-up", "vm-quiet", "vm-new")] == ["", "", ""] and rr.gone_why("vm-done") != "")

clear()
rc, out = send("vm-up", "an answer for you")
it = lines()
check("4: the send goes to the inbox whatever the rows say, for that VM alone", rc == 1 and out == "inbox → vm-up" and len(it) == 1 and it[0]["vm"] == "vm-one" and it[0]["name"] == "vm-up", (rc, out, it))
check("4: …an old machine that still reports the name is not handed it", inbox.take({uid(2): "vm-up"}, taker="box-a") == [])
taken = inbox.take({uid(99): "vm-up"}, taker="vm-one")      # a transcript the index does not list
check("2: …the VM's puller is, under a transcript the index does not list", len(taken) == 1 and "an answer for you" in taken[0]["text"], taken)
inbox.ack(taken[0]["ids"])
check("4: no copy after hand-over", sweep(vm.COPY_AFTER + 1) == [] and got == [] and json.loads((T / "state" / vm.COPIES_FILE).read_text())["lines"] == {})

clear(); send("vm-quiet", "a wake for you")
check("4: no copy before 15 minutes", sweep(vm.COPY_AFTER - 60) == [] and got == [])
check("4: after 15 minutes today's taker has it too: the sender, with no project and no wake", sweep(vm.COPY_AFTER + 1) == ["vm-quiet"] and got[0][0] == "home-beta", got)
check("4: …it says since when, never retired or pane gone", "no report since " in got[0][1] and "a wake for you" in got[0][1] and "retired" not in got[0][1] and "pane" not in got[0][1], got)
check("4: …once, and the session's own line stays", sweep(vm.COPY_AFTER * 3) == [] and got == [] and len(lines()) == 1, got)
clear()
os.environ["ANCHOR_PUSH_TAKER"] = "home-gamma"; send("vm-quiet", "a wake for you"); os.environ.pop("ANCHOR_PUSH_TAKER")
check("4: a wake's copy goes to the taker it named", sweep(vm.COPY_AFTER + 1) == ["vm-quiet"] and got[0][0] == "home-gamma", got)
clear(); send("vm-up", "waits")
reports(T / "state", HERE, age=-vm.COPY_AFTER)      # the report as fresh at the time of the pass
check("4: a listed session keeps its line, with no copy", sweep(vm.COPY_AFTER + 1) == [] and got == [] and len(lines()) == 1, got)
reports(T / "state", HERE, age=3600)
check("3: an old report says nothing: a retired name is no report, not gone", vm.of("vm-done").state == "no_report" and ctx.mover_problem("vm-done", "") == "", vm.of("vm-done"))
check("4: …and the line that waited through it is copied then", sweep(vm.COPY_AFTER * 3) == ["vm-up"] and "retired" not in got[0][1], got)
reports(T / "state", HERE)

clear(); push.SRC = "hub"
rc, out = send("vm-new", "[anchor] a keeper notice", "anchor-hub")
check("5: an anchor or keeper notice to a name with no row goes to its VM's inbox", out == "inbox → vm-new" and lines()[0]["vm"] == "vm-one" and lines()[0]["src"] == "hub", (rc, out, lines()))
push.SRC = "msg"

clear()
reply = messaging._message("vm-new", "can you look at the export page", "home-beta")
check("5: the message tool takes a name with no row anywhere", [x["name"] for x in lines()] == ["vm-new"], (reply, lines()))
check("5: …and a VM sender can be replied to", messaging._reachable("vm-new", {}))

clear()
reply = messaging._message("vm-far", "from another board", "home-beta")
far = lines(FAR / "state/inbox")
check("6: a message from this board to a name with no row, on a VM of another board, is in that board's inbox", len(far) == 1 and far[0]["vm"] == "vm-two" and far[0]["cross"] and lines() == [], (reply, far, lines()))
clear()
board = "board" + "#"
send("vm-far", f"[stackshot] you have had no turn running for an hour on {board}5", "stackshot")
here, inbox.DIR = inbox.DIR, FAR / "state/inbox"
(FAR / "state/anchor-hub").mkdir(exist_ok=True)
taken = inbox.take({uid(50): "vm-far"}, taker="vm-two")
inbox.DIR = here
check("6: …that board hands it to the VM and screens none of it against its own items", len(taken) == 1 and "no turn running" in taken[0]["text"], taken)
check("6: …listed here for its copy", [x["name"] for x in json.loads((T / "state" / vm.COPIES_FILE).read_text())["lines"].values()] == ["vm-far"])
reports(FAR / "state", {"vm-two": []})
check("6: …the other board's report decides there too", vm.of("vm-far").state == "no_report", vm.of("vm-far"))

# a permanent id whose last transcript the index no longer holds: the line is still addressed by the name the VM knows
reports(T / "state", HERE); clear()
send(uid(105), "for your permanent id")
taken = inbox.take({uid(98): "vm-back"}, taker="vm-one")
check("4: a line addressed to a retired row's permanent id reaches the listed session", len(taken) == 1 and "permanent id" in taken[0]["text"], (lines(), taken))

# a copy goes nowhere it could wait unseen
reports(T / "state", HERE, age=3600); clear()
os.environ["ANCHOR_PUSH_TAKER"] = "vm-up"; send("vm-quiet", "a wake for you"); os.environ.pop("ANCHOR_PUSH_TAKER")
check("4: a taker on the silent VM is passed over for a receiver outside it", sweep(vm.COPY_AFTER + 1) == ["vm-quiet"] and [g[0] for g in got] == ["home-beta"], got)
clear(); send("vm-quiet", "from a neighbour", "vm-up")
check("4: …so is a sender there, and the line stays listed until someone outside can take it", sweep(vm.COPY_AFTER + 1) == [] and got == []
      and len(json.loads((T / "state" / vm.COPIES_FILE).read_text())["lines"]) == 1, got)
_cfg.CFG.setdefault("fleet", {})["operator_session"] = "vm-up"
reports(T / "state", {"vm-one": []})      # the VM reports, and lists neither: vm-done is gone, vm-up says nothing
taker_now, tried = fleet_events.wake_taker("", "vm-done")
check("5: a silent VM's session is no fallback for another's wake", taker_now != "vm-up" and any("no report" in t for t in tried), (taker_now, tried))
_cfg.CFG["fleet"].pop("operator_session")
reports(T / "state", HERE); clear()

# one member's line never reaches another member's VM
check("6: another board's VM does not take a name this board says is another member's", vm.of("vm-theirs") is None, vm.of("vm-theirs"))
send("vm-theirs", "for the first member")
check("6: …its inbox gets nothing", lines(FAR / "state/inbox") == [], lines(FAR / "state/inbox"))
(T / "state/agent-keys.json").write_text(json.dumps({"keys": {"vm-theirs": {"agent": "vm-theirs", "member": "Rio"}}}))
check("6: …and does when this board's records say it is that member's", vm.of("vm-theirs") and vm.of("vm-theirs").vm == "vm-three", vm.of("vm-theirs"))

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
