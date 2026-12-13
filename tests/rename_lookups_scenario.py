"""Scenario test: one session is registered, then renamed, and every place that finds a session by name finds the same session after the rename; fixture data, no live store, no network, no
server process (the real registry code paths, in-process, on a temporary config; the sala registry is a fixture file in a temporary directory, never the host's).

The session keeps its permanent id through the rename, and the name it had is kept as an alias. Each group below asks the same question of one place that looks a session up by a name: is
the session found under the OLD name, under the NEW name and under its id, and is a session that only shares an old name left alone?

  1  notice delivery     push.resolve finds the live pane by the new name and by the old one; the old name another live session holds now finds no pane of the renamed one
  2  the hub             anchors.session_hubs lists the project hub for the new name, the old name and the id, whether the page lists the old or the new name
  3  hold and release    a hold file written under the old name is honoured by push.paused and by inbox.take; a hold made under the old name and released under the new name (or the id) is cleared
  4  the project record  the registry's rename (clients.register, follow_session_rename) and the agent_rename verb move the agent's record entry, its keeper mark and its page line to the new name
  5  the message log     an item mover and a message sender written under the old name resolve to the renamed session (retired_recipient._sender_session, gone_why, messaging._idset)

    tests/run-suite rename_lookups       → exit 0 / 1"""
import json, logging, os, pathlib, re, sys, time
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="renametest-"); T = pathlib.Path(tmp)            # removed, and locked while this runs, by _scratch
toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = ""', f'session_links = "{tmp}/sala"', 1); assert f'session_links = "{tmp}/sala"' in toml   # the fixture registry, never the host's sala store
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet", PUSH_INBOX_WAIT="0.05", ANCHOR_PUSH_SOURCE="msg")
for k in ("STACKSHOT_URL", "CLAUDE_CODE_SESSION_ID", "ANCHOR_PUSH_FORCE"): os.environ.pop(k, None)
for d in ("store/a", "fleet/a", "state/anchor-hub", "brain/projects", "brain/infra", "sala/a", "secrets", "touch"): (T / d).mkdir(parents=True)
(T / "store/next-id").write_text("10"); (T / "store/anchors.json").write_text("{}")

sys.path.insert(0, STACK); logging.disable(logging.INFO)
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))

def uid(n): return f"00000000-0000-4000-8000-{n:012d}"
PERM, PERM_B, PERM_C = uid(101), uid(102), uid(103)          # the session that is renamed, a bystander, a session that takes the old name
TR, TR_B, TR_C = uid(201), uid(202), uid(203)                # their transcript ids
OLD, NEW, BYS = "rn-desk-old", "rn-desk-new", "rn-bystander"
REGF = T / "sala/a/session-registry.json"
def reg_row(sid, name, aliases=(), tr=(), state="live"):
    return {"id": sid, "name": name, "aliases": list(aliases), "project": None, "project_key": None, "role": None, "lane": "max", "model": "opus", "effort": "medium", "pane": name, "cwd": "/work/example",
            "state": state, "created": "2026-10-21T21:00:00Z", "retired_at": None, "transcripts": [{"id": t, "machine": "a", "at": "2026-10-21T21:00:00Z"} for t in tr]}
def put_registry(*rows):
    REGF.write_text(json.dumps({"schema": 1, "machine": "a", "written": "2026-10-22T07:00:00Z", "sessions": {r["id"]: r for r in rows}}))
    os.utime(REGF, ns=(time.time_ns() + put_registry.n * 10**9,) * 2); put_registry.n += 1; sr.reset()
put_registry.n = 1

from stackshot.fleet import sessions_registry as sr; sr.TTL = 0          # a look at the directory on every call: the test rewrites the registry at once
from stackshot.fleet import push, inbox, inbox_holds as ih, clients as CL, retired_recipient as rr
from stackshot.anchors import anchors as A
from stackshot.service import messaging as _messaging
from stackshot.service import projects as psvc
from stackshot.web import server  # noqa: F401  — installs the server's hooks (the registry's rename callback among them)
from stackshot.projects import pages as p
from stackshot.projects import project_verbs as pv
from stackshot.router import page_debt

# the session as it is registered: named OLD, one pane on this box under that name, and a bystander that is never renamed
put_registry(reg_row(PERM, OLD, tr=[TR]), reg_row(PERM_B, BYS, tr=[TR_B]))
check("setup: the registry resolves the session by name, id and transcript", all(sr.resolve(x) == PERM for x in (OLD, PERM, TR)) and sr.resolve(BYS) == PERM_B)
panes = T / "panes"; panes.mkdir(); push.REG = str(panes)
def put_pane(tag, name, sid):
    (T / f"{tag}.sock").write_text("")
    (panes / f"{tag}.json").write_text(json.dumps({"name": name, "sessionId": sid, "pid": os.getpid(), "messagingSocketPath": str(T / f"{tag}.sock"), "updatedAt": 5}))
    return str(T / f"{tag}.sock")
SOCK, SOCK_B = put_pane("desk", OLD, TR), put_pane("bys", BYS, TR_B)
check("before the rename: the pane is found by its name, the bystander's by its own", push.resolve(OLD) == SOCK and push.resolve(BYS) == SOCK_B and push.resolve(NEW) == "")

# ---- the rename: the pane's name changes, the registry keeps the old name as an alias, and the fleet's client registry sees the new name
(panes / "desk.json").write_text(json.dumps({"name": NEW, "sessionId": TR, "pid": os.getpid(), "messagingSocketPath": SOCK, "updatedAt": 6}))
put_registry(reg_row(PERM, NEW, aliases=[OLD], tr=[TR]), reg_row(PERM_B, BYS, tr=[TR_B]))
check("the rename: the registry keeps the session's id, takes the new name and keeps the old one as an alias", sr.resolve(NEW) == PERM and sr.resolve(OLD) == PERM and sr.display_name(OLD) == NEW and OLD in sr.names_of(NEW))

# ---- 1. notice delivery
check("1 push.resolve: the new name finds the pane", push.resolve(NEW) == SOCK, push.resolve(NEW))
check("1 push.resolve: the old name finds the same pane", push.resolve(OLD) == SOCK, push.resolve(OLD))
check("1 push.resolve: the session id finds it, and the bystander still finds its own pane", push.resolve(PERM) == SOCK and push.resolve(BYS) == SOCK_B, (push.resolve(PERM), push.resolve(BYS)))
put_registry(reg_row(PERM, NEW, aliases=[OLD], tr=[TR]), reg_row(PERM_B, BYS, tr=[TR_B]), reg_row(PERM_C, OLD, aliases=[], tr=[TR_C]))
SOCK_C = put_pane("taker", OLD, TR_C)
check("1 push.resolve: an old name another live session holds now finds that session's pane, and the renamed session is found by its new name",
      push.resolve(OLD) == SOCK_C and push.resolve(NEW) == SOCK, (push.resolve(OLD), push.resolve(NEW)))
(panes / "taker.json").unlink()
put_registry(reg_row(PERM, NEW, aliases=[OLD], tr=[TR]), reg_row(PERM_B, BYS, tr=[TR_B]))

# ---- 2. the hub
HUB, NM = "projects/rn", {}
check("2 session_hubs: a page that still lists the agent under its old name gives the hub for the new name, the old name and the id",
      all(A.session_hubs(n, {HUB: {"agents": {OLD: {}}}}, NM) == [HUB] for n in (NEW, OLD, PERM)), [A.session_hubs(n, {HUB: {"agents": {OLD: {}}}}, NM) for n in (NEW, OLD, PERM)])
check("2 session_hubs: a page that lists the new name gives the hub for the old name and the new one",
      all(A.session_hubs(n, {HUB: {"agents": {NEW: {}}}}, NM) == [HUB] for n in (NEW, OLD)), [A.session_hubs(n, {HUB: {"agents": {NEW: {}}}}, NM) for n in (NEW, OLD)])
check("2 session_hubs: a page that lists only the bystander gives the renamed session no hub, and a page that lists the renamed one gives the bystander none",
      A.session_hubs(NEW, {HUB: {"agents": {BYS: {}}}}, NM) == [] and A.session_hubs(BYS, {HUB: {"agents": {OLD: {}}}}, NM) == [])
put_registry(reg_row(PERM, NEW, aliases=[OLD], tr=[TR]), reg_row(PERM_C, OLD, tr=[TR_C]))
check("2 session_hubs: an old name another live session holds now is that session's, not the renamed one's",
      A.session_hubs(NEW, {HUB: {"agents": {OLD: {}}}}, NM) == [] and A.session_hubs(OLD, {HUB: {"agents": {OLD: {}}}}, NM) == [HUB])
put_registry(reg_row(PERM, NEW, aliases=[OLD], tr=[TR]), reg_row(PERM_B, BYS, tr=[TR_B]))

# ---- 3. hold and release
FLAGS = inbox.FLAGS; held, held_api = FLAGS / "held-msg.txt", FLAGS / "held-api-msg.txt"
live = {TR: NEW}
for f in (held, held_api): f.write_text("", encoding="utf-8")
iid = inbox.put(NEW, "a line for the renamed session", "msg", sender="tester")
held.write_text(OLD + "\n", encoding="utf-8")
check("3 push.paused: a hold file written under the old name holds the renamed session, and no other", push.paused(NEW) and push.paused(OLD) and not push.paused(BYS), (push.paused(NEW), push.paused(OLD), push.paused(BYS)))
check("3 inbox.take: …and holds its queued line", inbox.take(live, only_src="msg", now=time.time()) == [])
held.write_text("", encoding="utf-8")
ih.hold([OLD], ["msg"])
check("3 inbox_holds.hold: a hold made through the API under the old name holds the renamed session", push.paused(NEW) and OLD in held_api.read_text() and not push.paused(BYS), held_api.read_text())
rel = ih.release([NEW], ["msg"])
check("3 inbox_holds.release: a release by the new name clears the line that lists only the old name", rel["released"]["msg"] == [OLD] and not push.paused(NEW) and OLD not in held_api.read_text(), (rel, held_api.read_text()))
ih.hold([OLD], ["msg"]); rel = ih.release([PERM], ["msg"])
check("3 inbox_holds.release: a release by the id clears it too", rel["released"]["msg"] == [OLD] and not push.paused(NEW), rel)
ih.hold([OLD], ["msg"]); rel = ih.release([OLD], ["msg"])
check("3 inbox_holds.release: a release by the old name itself clears it", rel["released"]["msg"] == [OLD] and not push.paused(NEW), rel)
check("3 inbox.take: with the hold gone the queued line is offered to the pane", [t["session"] for t in inbox.take(live, only_src="msg", now=time.time())] == [TR])
inbox.ack([iid])
put_registry(reg_row(PERM, NEW, aliases=[OLD], tr=[TR]), reg_row(PERM_C, OLD, tr=[TR_C])); held.write_text(OLD + "\n", encoding="utf-8")
check("3 push.paused: an old name another live session holds now holds that session, not the renamed one", not push.paused(NEW) and push.paused(OLD), (push.paused(NEW), push.paused(OLD)))
held.write_text("", encoding="utf-8")
put_registry(reg_row(PERM, NEW, aliases=[OLD], tr=[TR]), reg_row(PERM_B, BYS, tr=[TR_B]))

# ---- 4. the project record: the registry's rename and the agent_rename verb
REC = T / "store/project-record.json"
PID, PID_O = "prj_%08x" % 0x2e0000c0, "prj_%08x" % 0x2e0000c1
FRONT0, FRONT1, BUILD, OTHER = "rn-proj-main", "rn-proj-lead", "rn-proj-hand", "rn-other-main"
def page(key, front, back):
    q = T / "brain" / (key + ".md"); q.parent.mkdir(parents=True, exist_ok=True)
    q.write_text("---\n" + "\n".join(["type: project", f"title: {key}", "status: active", "agents:", *[f"  {n}: talks to the member" for n in front], "  background:", *[f"    {n}: builds it" for n in back]]) + "\n---\n\n# x\n", encoding="utf-8")
def rec(): return json.loads(REC.read_text(encoding="utf-8"))
def proj_world(front):
    page("projects/rnp", [front], [BUILD]); page("projects/rno", [OTHER], [])
    REC.write_text(json.dumps({"projects_schema": 1, "ids": {PID: "projects/rnp", PID_O: "projects/rno"}, "projects": {
        PID: {"name": "rn-proj", "page": "projects/rnp", "agents": {front: {"front": True, "mandate_line": "talks to the member", "keeper": True}, BUILD: {"front": False, "mandate_line": "builds it", "role": "builder"}}},
        PID_O: {"name": "rn-other", "page": "projects/rno", "agents": {OTHER: {"front": True, "mandate_line": "talks"}}}}}), encoding="utf-8")
    p.cmd_registry(quiet=True)
IOP = page_debt.PlainIO(); psvc.PAGE_IO = IOP
M, U, UB = "box-rn", "8a000000-0000-4000-8000-0000000000a1", "8b000000-0000-4000-8000-0000000000b1"
def reg_client(uuid, name): return CL.register(M, {"uuid": uuid, "name": name, "name_source": "user"})
rd = lambda: (T / "brain/projects/rnp.md").read_text(encoding="utf-8")
proj_world(FRONT0); reg_client(U, FRONT0); reg_client(UB, BUILD)
reg_client(U, FRONT1); ag = rec()["projects"][PID]["agents"]
check("4 registry rename: the agent's record entry, its front flag, its mandate and its keeper mark move to the new name, and the other agent stays",
      FRONT0 not in ag and ag.get(FRONT1, {}).get("keeper") is True and ag[FRONT1].get("front") is True and ag[FRONT1].get("mandate_line", "").startswith("talks to the member") and BUILD in ag, ag)
check("4 registry rename: the page's agents map follows, and another project's agent is as it was", "  " + FRONT1 + ":" in rd() and FRONT0 + ":" not in rd() and OTHER in rec()["projects"][PID_O]["agents"], rd())
proj_world(FRONT0); r = pv.agent_rename(PID, FRONT0, FRONT1, io=IOP); ag = rec()["projects"][PID]["agents"]
check("4 agent_rename verb: the same move through the verb: entry, keeper mark and page line, with the keeper reported", r["result"] == "renamed" and r.get("keeper") == {"from": FRONT0, "to": FRONT1} and ag.get(FRONT1, {}).get("keeper") is True and FRONT0 not in ag and "  " + FRONT1 + ":" in rd(), (r, ag))
r2 = pv.agent_rename(PID, FRONT0, FRONT1, io=IOP)
check("4 agent_rename verb: said again it is already renamed and nothing moves", r2["result"] == "already renamed" and rec()["projects"][PID]["agents"] == ag, r2)
# the hub follows the project record's rename too: the page lists the new name, and the old name and the id still find the hub
put_registry(reg_row(PERM, FRONT1, aliases=[FRONT0], tr=[TR]), reg_row(PERM_B, BYS, tr=[TR_B]))
check("4 session_hubs: after the page followed the rename, the old name and the new name give the same hub", A.session_hubs(FRONT0, {HUB: {"agents": {FRONT1: {}}}}, NM) == A.session_hubs(FRONT1, {HUB: {"agents": {FRONT1: {}}}}, NM) == [HUB])
put_registry(reg_row(PERM, NEW, aliases=[OLD], tr=[TR]), reg_row(PERM_B, BYS, tr=[TR_B]))

# ---- 5. an item mover and a message sender written under the old name
def hb(name, gone=None):
    return {"name": name, "machine": "a", "url": "", "seen": "x", **({"gone": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - gone))} if gone else {})}
view = ({TR: hb(NEW), uid(230): hb(OLD, 7200)}, {})           # the session runs under its new name; the stale heartbeat row of the old name is long gone
check("5 retired_recipient._sender_session: a sender label with the old name stands for the running renamed session", rr._sender_session(OLD, view) == NEW, rr._sender_session(OLD, view))
check("5 retired_recipient._sender_session: the new name stands for itself", rr._sender_session(NEW, view) == NEW)
check("5 retired_recipient._sender_session: …and a label with a person's script name stands for no session", rr._sender_session("deploy-script", view) == "")
check("5 retired_recipient.gone_why: a line for the old name is a renamed session's, not a pane gone", rr.gone_why(OLD, view=view) == f"an old name of {NEW}", rr.gone_why(OLD, view=view))
check("5 messaging._idset: the spellings of the session in the message log hold the new name, the old name and the id, from either",
      {NEW, OLD} <= _messaging._idset(NEW, {}) and {NEW, OLD} <= _messaging._idset(OLD, {}) and PERM.casefold() in _messaging._idset(OLD, {}), (_messaging._idset(NEW, {}), _messaging._idset(OLD, {})))
check("5 messaging._idset: the bystander's spellings hold none of the renamed session's", not ({NEW, OLD} & _messaging._idset(BYS, {})))
put_registry(reg_row(PERM, NEW, aliases=[OLD], tr=[TR]), reg_row(PERM_C, OLD, tr=[TR_C]))
view_c = ({TR: hb(NEW), TR_C: hb(OLD)}, {})
check("5 an old name another live session holds now is that session's: not in the renamed session's spellings, and not its sender", OLD not in _messaging._idset(NEW, {}) and rr._sender_session(OLD, view_c) == OLD, (_messaging._idset(NEW, {}), rr._sender_session(OLD, view_c)))
put_registry(reg_row(PERM, NEW, aliases=[OLD], tr=[TR]), reg_row(PERM_B, BYS, tr=[TR_B]))

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed" if not fails else f"{len(fails)} check(s) failed")
sys.exit(1 if fails else 0)
