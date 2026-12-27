"""Scenario test for a board whose front agent stands behind its door (the board's `back` field) - fixture data, no live store, no network, no server.

While the board's `back` field is set the board's front agent moves nothing and is told nothing: the project's lead, else the back session, stands in for it wherever the server picks a session. Three front agents are tried: one that is an
agent of another board (only the session registry knows it), one a page here lists, and one with no the board's `back` field, for which every answer stays as it was.

Covers:
  1. The scripts' alerts (`post job-failed`, `post job-gap`, `post item-open`) on a project with a lead that builds nothing, with no agent at all, on a page under such a project's hub, and on the front agent's own project: each is
     filed (never a 400 for the front agent as mover), its keeper of record is the front agent, its mover the lead or the back session, and the item says so; the mover is told once.
  2. Every function that names a session to tell or to move something: none names the front agent, on any project.
  3. What the paths behind them deliver: the page debts nobody wrote, an audit chase, a hand-off nobody took, with the back session alive and with it gone. The front agent's pane gets nothing.
  4. A create that names no mover is filed and its mover is never the front agent.
  5. A front agent that keeps its own project is not put above itself: a hand-off to it stays unclocked.
  6. The passes that write a mover themselves, past the write door: the hand-over of an item whose mover is gone, the return of a hand-off nobody took to its sender, a reroute by the board health check.
  7. A setting that names the front agent (`[fleet] operator_session`, `[audit] main`), the delivery script's own door, and the router while the back session is gone: what is for the front agent waits for the back session.
  8. The page registry is built with project-record entries laid over it, and the build ends, the front agent set as a name or as a page key.

    tests/run-suite front_behind_door   -> exit 0 / 1"""
import contextlib, io, json, logging, os, pathlib, re, signal, sys, threading, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _stored_roles, _env
import _stored_roles
tmp = _scratch.mkdtemp(prefix="frontbehind-"); T = pathlib.Path(tmp)
toml = _instance.apply(_instance.base_toml())
toml, n = re.subn(r'(?m)^session_links = "[^"]*"', f'session_links = "{tmp}/fleet"', toml); assert n == 1   # never the host's fleet store
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
for pat, rep in ((r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]'), (r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/transcripts"]')):
    toml, n = re.subn(pat, rep, toml); assert n == 1, pat
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet")
for name in ("STACKSHOT_URL", "CLAUDE_CODE_SESSION_ID"): os.environ.pop(name, None)
for d in ("store/a", "fleet/a", "state/cache", "brain/projects", "secrets", "transcripts", "cli"): (T / d).mkdir(parents=True)

FAR, CHIEF, BACK, LODGE, MAIN, BUILD, INN = "far-desk", "team-chief", "team-door", "home-lodge-desk", "home-delta-main", "home-delta-builder", "home-inn-main"
ID = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate((FAR, CHIEF, BACK, LODGE, MAIN, BUILD, INN), 1)}
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a", "url": "", "seen": "x"} for n, u in ID.items() if n != FAR}))
(T / "fleet/a/session-registry.json").write_text(json.dumps({"schema": 1, "machine": "a", "written": "2026-01-01T00:00:00Z", "sessions": {
    u: {"id": u, "name": n, "aliases": [], "state": "live", "created": "2026-01-01T00:00:00Z", "transcripts": []} for n, u in ID.items()}}))
(T / "store/next-id").write_text("40"); (T / "store/anchors.json").write_text("{}")
def page(key, agents="", hub=""):
    (T / f"brain/{key}.md").parent.mkdir(parents=True, exist_ok=True)
    (T / f"brain/{key}.md").write_text(f"---\ntype: project\ntitle: {key[9:].title()}\n" + (f"agents:\n{agents}\n" if agents else "") + (f"hub: {hub}\n" if hub else "") + "status: active\n---\n\n# x\n", encoding="utf-8")
page("projects/chief", f"  {CHIEF}: talks to the owner about everything\n  background:\n    {BACK}: works behind {CHIEF}")
page("projects/delta", f"  {MAIN}: talks to the owner\n  background:\n    {BUILD}: builds delta")
page("projects/inn", f"  {INN}: talks to the owner about the inn")          # a front-only project of another front agent
page("projects/lodge", f"  background:\n    {LODGE}: answers the front desk")   # a lead that builds nothing, no front agent, no keeper mark
page("projects/annex", hub="projects/lodge")                                    # no agent of its own: its hub's lead
page("projects/void")                                                           # no agent at all
page("projects/chief/notes")                                                     # a sub-page of the front agent's own project
KEYS = ("projects/chief", "projects/chief/notes", "projects/delta", "projects/inn", "projects/lodge", "projects/annex", "projects/void")

push_log = T / "push.log"
(T / "fakepush.py").write_text(f"import sys, json\na = sys.argv[1:]\nif a[:1] == ['--from']: a = a[2:]\nopen({str(push_log)!r}, 'a').write(json.dumps(a) + '\\n')\nprint('delivered → ' + a[0])\n", encoding="utf-8")
sys.path.insert(0, STACK); logging.disable(logging.INFO)
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))

from fastmcp.exceptions import ToolError
from stackshot.web import server, wiring  # noqa: F401  (installs the hooks)
from stackshot.web import publish as _web_publish, page_debts as _web_page_debts
from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route, create as _wt_create
from stackshot.anchors import anchors
from stackshot.audit import audit_run
from stackshot.core import config as cfg, filecache
import _door
from stackshot.health import route as health_route, seams as health_seams
from stackshot.fleet import sessions_registry as sr
from stackshot.model import model
from stackshot.projects import pages, project_verbs as pv
from stackshot.projects import project_registry as _pr
from stackshot.router import page_debt as router_page_debt, router, router_live
from stackshot.service import agents, fleet_events, handoff as handoff_svc, item_open, job_alert, job_gap, messaging, page_debt, pane_recovery, telling
from stackshot.tools import board_report
from stackshot.waits import handoff as H
_env.no_publish()
_web_page_debts._owing_note = lambda debtor: ""
telling.PUSH = [sys.executable, str(T / "fakepush.py")]
handoff_svc.CLI_SESSIONS = T / "cli"
_stored_roles.follow(pages, T / "store", T / "brain")
pages.cmd_registry(quiet=True)
_stored_roles.backfill(T / "store")

def pane(who, alive=True):
    """The CLI's own registry row of a pane on this box, which the presence test reads; `alive` False takes it away."""
    f = T / f"cli/{os.getpid()}-{who}.json"
    if not alive: f.unlink(missing_ok=True); return
    ms = int(time.time() * 1000)
    f.write_text(json.dumps({"pid": os.getpid(), "kind": "interactive", "sessionId": ID[who], "name": who, "status": "idle", "startedAt": ms - 7_200_000, "statusUpdatedAt": ms, "updatedAt": ms}))
for who_ in ID: pane(who_)
def settle(until=30):
    end = time.time() + until
    while time.time() < end and any(t is not threading.main_thread() and t.is_alive() for t in threading.enumerate()): time.sleep(0.02)
def pushes():
    settle()
    return [json.loads(x) for x in push_log.read_text(encoding="utf-8").splitlines()] if push_log.exists() else []
def fresh(): settle(); push_log.unlink(missing_ok=True)
def to(name): return [p for p in pushes() if p[0] in (name, ID[name])]
def front(agent, back=BACK):
    """This board's `[front] agent` setting and the `back` field of its record; "" leaves `back` out."""
    _door.front({"agent": agent, **({"back": back} if back else {})})
    telling.FALLBACK_CACHE.clear()      # the default mover is kept for some seconds: a live board never changes its front agent within them
def rd(g): return json.loads(next((T / "store").glob(f"?/{re.findall(r'[0-9]+', str(g))[-1]}.json")).read_text())
def who(g, key): return sr._session_label(str(rd(g)["metadata"].get(key) or ""))
def same(a, b): return anchors.same_session(a, b)
def listed(project): return anchors.registry()[anchors.pilot_root(project)].get("agents") or {}      # on a page that lists the front agent itself the router's ruling names it, and its delivery is what the door moves (tests/front_agent_door_scenario.py)

SEQ = iter(range(1, 1000))
cfg.CFG["job_gap"] = {**(cfg.CFG.get("job_gap") or {}), "repos": {f"acme/{k[9:]}": k for k in KEYS}}
def job_failed(project):
    """`client.py post job-failed` of a one-shot unit, whose item opens at the first failure (the grace period has its own suite: script_post_kinds)."""
    unit = f"mow-{next(SEQ)}.service"
    cfg.CFG["job_alert"] = {**(cfg.CFG.get("job_alert") or {}), "intervals": {unit: "once"}}
    return job_alert._jobalert_failed_post("a", {"unit": unit, "host": "testbox", "time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "project": project})
def gap(project):
    return job_gap._jobgap_post("testbox", {"action": "open", "timer": f"mow-{next(SEQ)}.timer", "code": "no-lane", "repo": f"acme/{project[9:]}"})
def opened(project):
    return item_open._itemopen_post("a", {"marker": f"chore:{next(SEQ)}", "project": project, "subject": "[home] Mow the green", "step": "a-gone-agent: mow it", "mover": "a-gone-agent", "description": "- Goal: a mown green\n- It lives here\n- Done when mown"})
def mk(project, **kw):
    try:
        return _wt_create.stackshot_create(**{"subject": f"[home] A piece of work {next(SEQ)}", "description": "- Goal: A thing\n- It lives here\n- Done when done", "project": project, "sender": BUILD, "next": f"{BUILD}: build the thing", **kw})
    except ToolError as e:
        return str(e)

# ---- 1. the scripts' alerts: each is filed, kept by the front agent and moved by the lead or the back session
LEAD_WORDS = "its lead"
def words(front_agent): return f"the back session of {front_agent}"
def filed(label, answer, keeper, mover, said):
    """The answer is 200, the item keeps `keeper` as its owner, `mover` moves it, its first step opens with that name, its description says who it is with, and the mover (no front agent) was told of it once and the front agent never. `said` None: the mover is the project's builder (the `back` agent of a project that lists no agent), so no line says who it is with."""
    status, d = answer
    if status != 200 or not d.get("item"):
        return check(f"{label}: filed, moved by {mover}", False, answer)
    it = rd(d["item"]); text = it["description"]
    check(f"{label}: filed, moved by {mover}", who(d["item"], "mover") == mover and who(d["item"], "owner") == keeper and same(str(it["metadata"].get("next") or "").split(": ")[0], mover), (d, it["metadata"]))
    check(f"{label}: the item says it is with {mover}, {said}", f"so this is with {mover}, {said}" in text if said else "so this is with" not in text, text)
    return None
for label, agent in (("another board's front agent", FAR), ("a front agent a page lists", CHIEF)):
    front(agent)
    for kind, post in (("job-failed", job_failed), ("job-gap", gap)):
        for project, mover, said in (("projects/lodge", LODGE, LEAD_WORDS), ("projects/annex", LODGE, LEAD_WORDS), ("projects/void", BACK, None)):      # void lists no agent: the back agent is its builder
            fresh(); got = post(project)
            filed(f"{label}, {kind} on {project}", got, agent, mover, said)
            check(f"{label}, {kind} on {project}: the mover is told once, the front agent nothing", len(to(mover)) == 1 and not to(agent), pushes())
    for project, mover, said in (("projects/annex", LODGE, LEAD_WORDS), ("projects/void", BACK, words(agent))):
        fresh(); got = opened(project)
        filed(f"{label}, item-open on {project}", got, agent, mover, said)
        check(f"{label}, item-open on {project}: the mover is told once, the front agent nothing", len(to(mover)) == 1 and not to(agent), pushes())
front(CHIEF)
for kind, post in (("job-failed", job_failed), ("job-gap", gap)):
    filed(f"{kind} on the front agent's own project, which lists no builder", post("projects/chief"), CHIEF, BACK, words(CHIEF))
front(CHIEF, back=INN)      # a back session that is a user-facing agent itself: the needs gate takes no such name, and the item is filed all the same
for kind, post in (("job-failed", job_failed), ("job-gap", gap), ("item-open", opened)):
    fresh(); got = post("projects/void")
    filed(f"a back session that is a user-facing agent, {kind} on projects/void", got, CHIEF, INN, words(CHIEF))
    check(f"a back session that is a user-facing agent, {kind}: it is named in no needs, as no user-facing agent is, and the front agent is told nothing", got[0] == 200 and not rd(got[1]["item"])["metadata"].get("needs") and not to(CHIEF), (got, pushes()))
# what another front agent, a builder and a board with no back session get is as before
filed("job-failed on a front-only project of another front agent: that agent keeps it", job_failed("projects/inn"), INN, INN, "its front agent")
filed("job-gap on a front-only project of another front agent: that agent keeps it", gap("projects/inn"), INN, INN, "its front agent")
for kind, post in (("job-failed", job_failed), ("job-gap", gap)):
    s, d = post("projects/delta")
    check(f"{kind} on a project with a builder: the builder moves it", s == 200 and who(d["item"], "mover") == BUILD and who(d["item"], "owner") == MAIN, (s, d))
front(CHIEF, back="")
for kind, post in (("job-failed", job_failed), ("job-gap", gap), ("item-open", opened)):
    for project in ("projects/annex", "projects/void"):
        filed(f"with no `back`, {kind} on {project}: the front agent moves it, as before", post(project), CHIEF, CHIEF, "its front agent")
front(FAR, back="")
for project, want in (("projects/lodge", 200), ("projects/void", 409)):
    s, d = job_failed(project)
    check(f"another board's front agent with no `back` counts for nothing: job-failed on {project} answers {want}, as before", s == want and (s != 200 or who(d["item"], "mover") == LODGE == who(d["item"], "owner")), (s, d))

# ---- 2. every function that names a session to tell or to move something
def picks(project):
    """{the function: the sessions it names for `project`}: the readers the notices, the chores, the audit's chases, the hand-off ladder and the default mover go through."""
    reg = anchors.registry(); cx = router.Context(); env = audit_run.Env()
    return {
        "anchors.fallback_main": [anchors.fallback_main(project)], "anchors.notice_name": [anchors.notice_name(project)], "anchors.chore_main": [anchors.chore_main(project)],
        "router_live.stand_in": [router_live.stand_in(project)], "router_live.stand_in_of": [router_live.stand_in_of(project, reg)],
        "telling.stand_in_keeper": [telling.stand_in_keeper(project)], "telling.page_keeper": [telling.page_keeper(project)], "telling.fallback_mover": [telling.fallback_mover(project)],
        "board_report.fallback_mover": [board_report.fallback_mover(project)], "agents._main_agent": [agents._main_agent(project)],
        "Context.contact": [cx.contact(project)], "Context.main_agent": [cx.main_agent(project)],
        "Env.owner_main_of": [env.owner_main_of(project)], "Env.main_of": [env.main_of(project)], "Env.main_named": [env.main_named(project)], "Env.chase_of": [env.chase_of(project)[0]],
        "pane_recovery._recovery_target": [pane_recovery._recovery_target(project, "")[0]], "fleet_events.wake_taker": [fleet_events.wake_taker(project)[0]], "fleet_events.fallback_taker": [fleet_events.fallback_taker(project)],
    }
cfg.CFG["audit"] = {**(cfg.CFG.get("audit") or {}), "main": ""}      # the operator's own setting names a session outright: not what is asked here
for label, agent in (("another board's front agent", FAR), ("a front agent a page lists", CHIEF)):
    front(agent)
    for project in KEYS:
        bad = {fn: names for fn, names in picks(project).items() if any(same(n, agent) for n in names) and not (fn.startswith("Context.") and agent in listed(project))}
        check(f"{label}: no function names it as the one to tell or to move something on {project}", not bad, bad)
    for project in ("projects/void", *(("projects/chief",) if agent == CHIEF else ())):
        got = picks(project)
        check(f"{label}: on {project} the notices, the chores and the default mover go to the back session", all(same(got[fn][0], BACK) for fn in ("anchors.fallback_main", "anchors.notice_name", "anchors.chore_main", "router_live.stand_in",
              "router_live.stand_in_of", "telling.stand_in_keeper", "telling.fallback_mover", "agents._main_agent", *(() if agent in listed(project) else ("Context.contact", "Context.main_agent")), "Env.owner_main_of", "Env.main_of", "Env.main_named", "Env.chase_of")), got)
    check(f"{label}: a project's own lead and own front agent stay named", all(same(anchors.chore_main(p), n) for p, n in (("projects/lodge", LODGE), ("projects/annex", LODGE), ("projects/inn", INN))) and same(anchors.fallback_main("projects/inn"), INN)
          and same(anchors.fallback_main("projects/delta"), MAIN), {p: (anchors.chore_main(p), anchors.fallback_main(p)) for p in KEYS})
    check(f"{label}: it is still the contact of a project with no front agent, which says who the front agent is", same(anchors.contact_main("projects/void"), agent) and same(anchors.sole_front(), agent), (anchors.contact_main("projects/void"), anchors.sole_front()))
front(CHIEF, back="")
was = {p: (anchors.fallback_main(p), router_live.stand_in(p)) for p in ("projects/chief", "projects/lodge", "projects/void")}
check("with no `back` the front agent is named as before", all(same(x, CHIEF) for v in was.values() for x in v), was)
# a keeper mark on the front agent
pv.keeper("projects/chief", CHIEF, apply=True, io=router_page_debt.PlainIO(), by="cli", run_dir=T / "undo"); pages.cmd_registry(quiet=True)
check("a page that marks the front agent as its keeper: with no `back` it is its keeper", same(telling.page_keeper("projects/chief"), CHIEF) and same(anchors.notice_name("projects/chief"), CHIEF), telling.page_keeper("projects/chief"))
front(CHIEF)
for project in ("projects/chief", "projects/chief/notes"):
    got = picks(project)
    check(f"…with `back` the back session stands in for it: no function names the front agent on {project}", not [fn for fn, names in got.items() if any(same(n, CHIEF) for n in names) and not fn.startswith("Context.")]
          and same(got["telling.page_keeper"][0], BACK) and same(telling.project_keeper(project), BACK), (got, telling.project_keeper(project)))
s, d = job_failed("projects/chief")
check("…and an alert of that page is filed and moved by the back session", s == 200 and who(d["item"], "mover") == BACK, (s, d))

# ---- 3. what those paths deliver, the back session alive and gone: either way the pick is the back session, which a line it cannot take waits for
def item(i, project, mover="", **meta):
    now = time.time()
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item {i}", "description": "- A thing\n- It lives here\n- Done when done", "status": "open", "updated": now - 3600, "state_updated": now - 3600,
                                                     "confirmed": now - 3600, "metadata": {"owner": BUILD, "project": project, "next": "the next step", **({"mover": mover} if mover else {}), **meta}}))
item(20, "projects/void", BUILD)
for label, agent in (("another board's front agent", FAR), ("a front agent a page lists", CHIEF)):
    front(agent)
    for state in ("alive", "gone"):
        rows = json.loads((T / "fleet/a/sessions.json").read_text()); full = json.dumps(rows)
        if state == "gone": rows.pop(ID[BACK]); (T / "fleet/a/sessions.json").write_text(json.dumps(rows)); pane(BACK, alive=False); sr.reset()
        try:
            fresh(); kept = page_debt.page_debt_fallback("projects/void", {BUILD: {"ts": time.time(), "item": "a20", "moved": True}}, [("a20", "changed (description)", BUILD)], "the call failed", time.time())
            check(f"{label}, the back session {state}: page updates nobody wrote go to the back session", same(kept, BACK) and len(to(BACK)) == 1 and not to(agent), (kept, pushes()))
            fresh(); chased, _mark = audit_run.Env().chase_of("projects/void")
            try: said = messaging._message(chased, "a20 has had no move for a day", "the-audit (a script on testbox)")
            except ToolError as e: said = str(e)
            check(f"{label}, the back session {state}: an audit chase never reaches the front agent", same(chased, BACK) and not to(agent), (chased, said, pushes()))
            fresh(); taker, *_rest = pane_recovery._recovery_target("projects/void", "")
            telling.tell_woken("a20", taker, "nobody took this hand-off", tag="handoff")
            check(f"{label}, the back session {state}: a hand-off nobody took never reaches the front agent", bool(taker) and not to(agent), (taker, pushes()))
        finally:
            (T / "fleet/a/sessions.json").write_text(full); pane(BACK); sr.reset()

# ---- 4. a create that names no mover
for label, agent in (("another board's front agent", FAR), ("a front agent a page lists", CHIEF)):
    front(agent)
    for project in ("projects/void", "projects/lodge"):
        r = mk(project); g = r.split()[1] if r.startswith("created") else ""
        moved = model.derive(rd(g)).mover if g else ""
        check(f"{label}: a create on {project} that names no mover is filed, and its mover is not the front agent", bool(g) and not same(moved, agent), (r, moved))
    item(21, "projects/void")
    check(f"{label}: an item nothing names a mover for is the back session's", same(model.derive(rd(21)).mover, BACK), model.derive(rd(21)).mover)

# ---- 5. a hand-off to the front agent that keeps its own project
item(30, "projects/inn", INN, handoff=H.new_record(INN, ID[INN], BUILD, time.time() - 3600, delivered_at=time.time() - 3500))
front(INN, back=BACK)
view = {**rd(30), "gid": "a30"}
check("a front agent that is its own project's -main agent has nobody above it, back session or not: a hand-off to it stays unclocked", handoff_svc.handoff_exempt(view, INN) and not handoff_svc.handoff_peer(view, INN), rd(30)["metadata"])

# ---- 6. the passes that write a mover themselves
cfg.CFG["audit"]["orphan_handover"] = "apply"
GONE = "home-gone-hand"          # a session with no pane and no row anywhere
def handed(i, project, **meta):
    """An item left with a session that is gone, handed over by the audit's pass: the row of its move, else the whole answer."""
    item(i, project, GONE, **meta); fresh()
    got = handoff_svc.orphan_handover(apply=True)
    return next((r for r in got["moved"] if r["id"].endswith(str(i))), None) or got
front(INN)
r = handed(31, "projects/inn")
check("the front agent's own project, an item whose mover is gone: the back session takes it and is told once, the front agent nothing", r.get("to") == BACK and who(31, "mover") == BACK and len(to(BACK)) == 1 and not to(INN), (r, rd(31)["metadata"], pushes()))
check("…and the item says whose place it takes", "the project's own back session " + BACK in str(r.get("why")) and INN in str(r.get("why")), r)
front(CHIEF)
r = handed(32, "projects/chief", wait_kind="relay", wait_event="the gardener calls", needs=["external"], until=time.strftime("%Y-%m-%d", time.gmtime(time.time() + 5 * 86400)))
check("…a waiting item is picked up by the back session when its wait ends, not by the front agent", r.get("to") == BACK and who(32, "mover") == BACK and not to(CHIEF), (r, rd(32)["metadata"], pushes()))
front(INN, back="")
r = handed(33, "projects/inn")
check("with no `back` the front agent takes it and is sent the one hand-off notice, as before", r.get("to") == INN and who(33, "mover") == INN and len(to(INN)) == 1, (r, rd(33)["metadata"], pushes()))
rows = json.loads((T / "fleet/a/sessions.json").read_text()); full = json.dumps(rows)
rows[ID[FAR]] = {"name": FAR, "machine": "a", "url": "", "seen": "x"}; (T / "fleet/a/sessions.json").write_text(json.dumps(rows)); sr.reset()      # one fleet, two boards: the other board's front agent has its pane in the same heartbeat
try:
    now = time.time()
    item(34, "projects/void", BUILD, handoff=H.new_record(BUILD, ID[BUILD], FAR, now - 3600, delivered_at=now - 3500))
    view = {**rd(34), "gid": "a34"}
    def after(): return H.next_step(view, H.record_of(view), BUILD, "nobody took it", handoff_svc.handoff_env(now), gid="a34", cold_ok=False)
    for back, want in ((BACK, "recover"), ("", "move")):
        front(FAR, back=back); st = after()
        check(f"a hand-off of another board's front agent that nobody took, `back` {back or 'not set'}: " + ("it does not go back to that agent" if back else "it goes back to its sender, as before"), st.kind == want and bool(st.to and same(st.to, FAR)) == (not back), st)
        rungs = [n for _rung, n in health_route.candidates(FAR, "", LODGE, "", health_seams.front)]
        check(f"the board health check, `back` {back or 'not set'}: " + ("that agent is no rung an item is rerouted to" if back else "a named operator is a rung, as before"), rungs == ([LODGE] if back else [FAR, LODGE]), rungs)
finally:
    (T / "fleet/a/sessions.json").write_text(full); sr.reset()

# ---- 7. a setting that names the front agent, the delivery script's own door, and the router while the back session is gone
from stackshot.waits import held
@contextlib.contextmanager
def retired(name):
    """The fleet's registry says `name` is retired, and it has no pane."""
    files = [T / "fleet/a/session-registry.json", T / "fleet/a/sessions.json"]; full = [f.read_text() for f in files]
    reg_, rows_ = map(json.loads, full); reg_["sessions"][ID[name]]["state"] = "retired"; rows_.pop(ID[name], None)
    for f, d_ in zip(files, (reg_, rows_)): f.write_text(json.dumps(d_))
    pane(name, alive=False); sr.reset()
    try: yield
    finally:
        for f, x in zip(files, full): f.write_text(x)
        pane(name); sr.reset()
@contextlib.contextmanager
def real_script(agent):
    """The server's sends go through the delivery script itself (fleet/push.py), run as it is with this board's `[front]` table in its settings; only its last step, the inbox, is the push log."""
    (T / "door.toml").write_text(re.sub(r"(?ms)^\[front\][^\n]*\n.*?(?=^\[|\Z)", "", toml) + f'\n[front]\nagent = "{agent}"\n', encoding="utf-8")
    _door.store(BACK)
    (T / "realpush.py").write_text(f"import json, sys\nsys.path.insert(0, {STACK!r})\nfrom stackshot.fleet import push\npush.inbox_serves = lambda name: True\n"
                                   f"def into(name, text, sender='', ref=''):\n    open({str(push_log)!r}, 'a').write(json.dumps([name, text]) + '\\n'); print('delivered → ' + name); return 0\n"
                                   "push.deliver_inbox = into\nsys.exit(push.main(sys.argv[1:]))\n", encoding="utf-8")
    was_, conf = telling.PUSH, os.environ["STACKSHOT_CONFIG"]
    telling.PUSH = [sys.executable, str(T / "realpush.py")]; os.environ["STACKSHOT_CONFIG"] = str(T / "door.toml")
    try: yield
    finally: telling.PUSH = was_; os.environ["STACKSHOT_CONFIG"] = conf
for n_, u_ in ID.items(): held.mark_client(u_, n_)
for label, agent in (("another board's front agent", FAR), ("a front agent a page lists", CHIEF)):
    front(agent); cfg.CFG["fleet"] = {**(cfg.CFG.get("fleet") or {}), "operator_session": agent}
    fresh()
    with retired(BUILD): telling.tell_woken("a20" if agent == FAR else "a21", BUILD, "it has had no move for a day", tag="stall"); got = pushes()      # an item each: one wake is not sent to the same taker twice within ten minutes
    check(f"{label} named by [fleet] operator_session: a wake its mover cannot take goes to the back session, not to that agent", len(to(BACK)) == 1 and not to(agent), got)
    fresh()
    with real_script(agent): fleet_events.inbox_flag_send(agent, "[stackshot] 2 lines wait in the inbox"); got = pushes()
    check(f"{label} named by [fleet] operator_session: a flag about waiting lines goes to the back session", len(to(BACK)) == 1 and not to(agent), got)
    taken = [fleet_events.fallback_taker("projects/void"), fleet_events.fallback_taker("projects/void", awake_only=True), fleet_events.fallback_taker(""), fleet_events.fleet_builder()]
    check(f"{label} named by [fleet] operator_session: the fallback taker is the back session, not that agent", all(same(x, BACK) for x in taken), taken)
    cfg.CFG["fleet"].pop("operator_session")
    if agent == CHIEF:
        cfg.CFG["audit"]["main"] = agent; fresh()
        told, _marked = audit_run.par_target({"page": "projects/void", "line": "agents", "name": "x"}, audit_run.Env())
        try: said = messaging._message(told, "a page lists an agent nobody runs", "the-audit (a script on testbox)")
        except ToolError as e: said = str(e)
        check(f"{label} named by [audit] main: the audit's line to it goes to the back session", same(told, agent) and len(to(BACK)) + held.count(BACK) == 1 and not to(agent) and not held.count(agent), (told, said, pushes()))
        cfg.CFG["audit"]["main"] = ""; held.take(BACK)
    for state, how in (("alive", contextlib.nullcontext()), ("gone", retired(BACK))):
        with how:
            cx = router.Context()
            check(f"{label}, the back session {state}: it is the contact of a project with no agent, so a line for the front agent waits for it", same(cx.contact("projects/void"), BACK), cx.contact("projects/void"))
            notice = {"id": f"n9{next(SEQ)}", "ts": time.time(), "kind": "message", "who": "the-audit (a script on testbox)", "text": "a decision is owed on the spare key"}
            fresh(); res = router_live._act(notice, "projects/void", "projects/void", {"id": notice["id"], "ruling": "passed", "target": "", "reason": "nothing fits", "for_owner": True, "source": "code", "rule": "x", "item": ""}, cx, {})
            check(f"{label}, the back session {state}: a notice that needs the owner and that nothing placed goes to it and is not archived", res.get("ruling") != "archived" and len(to(BACK)) + held.count(BACK) == 1 and not to(agent) and not held.count(agent), (res, pushes()))
        held.take(BACK)
front(CHIEF)
held.add(held.key_of(BACK), "person", "a person's words, held for the back session", sender="Dana", nid="p-1", whole=True)
with retired(BACK): moved = [router_live.rehome_person(router.Context(), {}) for _ in range(2)]
check("a person's line held for a back session that is gone waits for it: it is neither lost nor given to the front agent of its page", moved == [0, 0] and held.count(BACK) == 1 and not held.count(CHIEF), (moved, held.count(BACK), held.count(CHIEF)))
held.take(BACK)

# ---- 8. the registry is built with a project-record entry that changes a project's agents: each page's derived keeper is worked out INSIDE the build, so no pick on that path may build the registry again
class Stuck(BaseException):      # not an Exception: the build's own handlers would swallow one and go on
    pass
def stuck(*_a):
    raise Stuck
def lay(ents):
    """Give `projects/void` a builder and `projects/inn` a second agent on their entries, so the build reads those pages' keepers again."""
    for key, agents in (("projects/void", {BUILD: {"mandate_line": "builds the void"}}), ("projects/inn", {INN: {"role": "front"}, MAIN: {"role": "front"}})):
        mine = [e for e in ents.values() if _pr.page_key(e) == key]
        for e in mine or [ents.setdefault("prj_0000000" + str(len(ents) % 10), {"page": key})]:
            e["agents"] = agents
_pr.update(lay)
for label, agent in (("another board's front agent", FAR), ("a front agent a page lists", CHIEF), ("a front agent set as a page key", "projects/inn")):
    front(agent); filecache.drop(); err, old = io.StringIO(), signal.signal(signal.SIGALRM, stuck)
    signal.alarm(60)
    try:
        with contextlib.redirect_stderr(err): built = anchors.registry()
    except Stuck:
        built = {}
    finally:
        signal.alarm(0); signal.signal(signal.SIGALRM, old)
    said = err.getvalue()
    check(f"{label}: the registry is built with the record's entries laid over it, with no recursion", BUILD in (built.get("projects/void") or {}).get("back_agents", {}) and "RecursionError" not in said and "not laid over" not in said, (sorted((built.get("projects/void") or {}).get("back_agents", {})), said.count("RecursionError"), said[:300]))

settle()
print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.stdout.flush()
os._exit(1 if fails else 0)
