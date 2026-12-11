"""Scenario test: the filing paths read the front agent of a project from the board roster (S2b of the board-boundaries migration), fixture data, no sala, no network, no server process.

  1  roster answers   the roster lists a front agent that the page lists do not: _front_keepers and _front_agents answer the roster's, a -main one first, no stderr line; a question is filed under it
  2  roster silent    the roster lists no front agent for the project: the page lists answer, with one `roster fallback: <reader> <key>` line (the reader's name)
  3  other board      the roster places the project on another board: never answered from the roster at hand; the page lists answer, the line ends `: other-board`
  4  surface agent    a project whose only roster front agent is a surface (slack) agent: no keeper from the roster (it is nobody's keeper of an item), fallback
  5  hub              a sub-page whose chain has a hub or a top-level page of its own: the roster does not say what a hub's front agents serve, so the page lists answer, the line ends `: hub`
  6  roster fault     the roster path raises: the page lists answer, the line ends with the exception class
  7  409 texts        a question on a project the roster and the page lists give no front agent and no lead: 409, the roster named, the fix `client.py post project-agent ... --front`, the old `under agents:` wording gone
  8  item-sync        item_sync's front (and its owner) is the roster's

    tests/run-suite front_roster   → exit 0 / 1"""
import json, logging, os, pathlib, re, socket, sys, time
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="frontroster-"); T = pathlib.Path(tmp)            # removed, and locked while this runs, by _scratch
toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
for d in ("store/a", "fleet/a", "state/anchor-hub", "brain/projects", "brain/infra", "secrets"): (T / d).mkdir(parents=True)
NAMES = ("lab-alpha-main", "lab-alpha-docs", "lab-alpha-engineer", "lab-delta-docs", "lab-delta-main", "lab-solo-builder", "lab-alpha-chat")
U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate(NAMES, 1)}
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a", "url": "", "seen": "x"} for n, u in U.items()}))
(T / "store/next-id").write_text("10"); (T / "store/anchors.json").write_text("{}")
def page(rel, front):
    q = T / "brain" / rel; q.parent.mkdir(parents=True, exist_ok=True); q.write_text("---\n" + front + "\n---\n\n# x\n", encoding="utf-8")
page("projects/alpha.md", "type: project\ntitle: Alpha\ndisplay-name: lab-alpha\nagents:\n  lab-alpha-main: talks to the member\n  lab-alpha-docs: keeps the docs\n  background:\n    lab-alpha-engineer: builds and merges\nstatus: active")
page("projects/alpha/sub.md", "type: project\ntitle: Sub")
page("projects/delta.md", "type: project\ntitle: Delta\ndisplay-name: lab-delta\nagents:\n  lab-delta-docs: keeps the docs\nstatus: active")
page("projects/zeta.md", "type: project\ntitle: Zeta\ndisplay-name: lab-zeta\nagents:\n  lab-zeta-docs: keeps the docs\n  lab-zeta-aaa: talks to the member\nstatus: active")       # the page lists docs before aaa (by name, aaa is first)
page("projects/eta.md", "type: project\ntitle: Eta\ndisplay-name: lab-eta\nagents:\n  lab-eta-docs: keeps the docs\n  lab-eta-main: talks to the member\n  lab-eta-aaa: keeps the notes\nstatus: active")
page("projects/gamma.md","type: project\ntitle: Gamma\ndisplay-name: lab-gamma\nstatus: active")
sys.path.insert(0, STACK); logging.disable(logging.INFO)
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))

from stackshot.projects import pages as p
p.cmd_registry(quiet=True)
from stackshot.web import server  # noqa: F401  — installs the item readers' hooks
from stackshot.core import roster as R
from stackshot.projects import roster_read as RD
from stackshot.service import item_read as IR
from stackshot.service import item_sync as ISY
from stackshot.service import store as _svcstore
from stackshot.web.routes import client_api as _rt_client
from stackshot.fleet import client
from stackshot.web import publish as _web_publish
from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route
_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
me = socket.gethostname(); client.mint(me)

DELTA, ALPHA = ("prj_%08x" % n for n in (0x2b000001, 0x2b000002))
def ag(front, surface=None): return {"front": front, "mandate_line": "x", **({"surface": surface} if surface else {})}
def roster(record, board="lab-home", others=None):
    pages = {k: {"agents": {}, "back_agents": {}} for k in ("projects/alpha", "projects/delta", "projects/gamma", "projects/alpha/sub", "projects/zeta", "projects/eta")}
    return R.build_roster(board, record, pages, others or {})
REC_DELTA = {DELTA: {"name": "lab-delta", "page": "projects/delta", "agents": {"lab-delta-main": ag(True), "lab-delta-docs": ag(False)}}}
REC_SURFACE = {DELTA: {"name": "lab-delta", "page": "projects/delta", "agents": {"lab-alpha-chat": ag(True, "slack")}}}
REC_SUB = {ALPHA: {"name": "lab-alpha", "page": "projects/alpha/sub", "agents": {"lab-delta-main": ag(True)}}}
lines = []
RD.emit = lines.append
def with_roster(ros):
    RD.load_roster = lambda: ros
def take(): got = list(lines); del lines[:]; return got

# ---- 1. the roster answers, over the page lists
page_delta = IR._hub_sessions("projects/delta")[3]
check("1: the page lists give lab-delta-docs for projects/delta (the fixture's premise: the roster says another)", page_delta == ["lab-delta-docs"], page_delta)
with_roster(roster(REC_DELTA)); take()
got = IR._front_keepers("projects/delta", "lab-reader")
check("1: _front_keepers answers the roster's front agent, not the page's, and writes no line", got == ["lab-delta-main"] and take() == [], got)
check("1: _front_agents is the roster's list for item-sync's reader", IR._front_agents("projects/delta", "item_sync") == ["lab-delta-main"] and take() == [])
rec = roster({**REC_DELTA, DELTA: {**REC_DELTA[DELTA], "agents": {"lab-delta-docs": ag(True), "lab-delta-main": ag(True)}}}); with_roster(rec)
check("1: a -main agent comes first whatever the roster's order", IR._front_keepers("projects/delta") == ["lab-delta-main", "lab-delta-docs"])
take()

# ---- 2. the roster is silent: the page lists answer, one line
with_roster(roster({})); take()
got = IR._front_keepers("projects/alpha", "lab-reader")
check("2: no roster front agent: the page lists' answer (-main first)", got == ["lab-alpha-main", "lab-alpha-docs"], got)
check("2: …and exactly one line, `roster fallback: <reader> <key>`", take() == ["roster fallback: lab-reader projects/alpha"])

# ---- 3. a project of another board is never answered from the roster at hand
others = {"lab-other": {"lab-other-front": {"role": "front", "project": "projects/delta"}}}
ros = roster({}, others=others)
check("3: the fixture's premise: the roster places projects/delta on the other board and lists its front agent there", ros.board_of_project("projects/delta") == "lab-other" and ros.front_of_project("projects/delta") == ("lab-other-front",), (ros.board_of_project("projects/delta"), ros.front_of_project("projects/delta")))
with_roster(ros); take()
got = IR._front_keepers("projects/delta", "lab-reader")
check("3: the other board's answer is not taken: the page lists answer", got == ["lab-delta-docs"], got)
check("3: …and the line names the case", take() == ["roster fallback: lab-reader projects/delta: other-board"])

# ---- 4. a surface agent keeps no item
with_roster(roster(REC_SURFACE)); take()
got = IR._front_keepers("projects/delta", "lab-reader")
check("4: a roster whose only front agent is a surface agent gives no keeper: the page lists answer", got == ["lab-delta-docs"], got)
check("4: …with the line", take() == ["roster fallback: lab-reader projects/delta"])

# ---- 5. a sub-page with a hub: the roster cannot say what the hub's front agents serve
with_roster(roster(REC_SUB)); take()
got = IR._front_keepers("projects/alpha/sub", "lab-reader")
check("5: a sub-page keeps the page lists' answer (its own, its top-level page's and its hub's front agents)", got == ["lab-alpha-main", "lab-alpha-docs"], got)
check("5: …with the line naming the hub case", take() == ["roster fallback: lab-reader projects/alpha/sub: hub"])

# ---- 6. a roster that cannot be read
def boom(): raise RuntimeError("no roster")
RD.load_roster = boom; take()
got = IR._front_keepers("projects/alpha", "lab-reader")
check("6: a roster fault costs the caller nothing: the page lists answer", got == ["lab-alpha-main", "lab-alpha-docs"], got)
check("6: …and the line ends with the exception class", take() == ["roster fallback: lab-reader projects/alpha: RuntimeError"])

# ---- 7. the 409 text of the question route
def q(project, **kw):
    b = {"project": project, "ask": "Decide: whether to cut the retry to three · Recommend: yes · Stakes: the run waits an hour either way · By: Fri Mar 13th", "text": "The run failed twice.\nCut the retry?",
         "sender": "q-script", "options": [{"label": "Cut", "line": "Cut it.", "recommended": True}, {"label": "Keep", "line": "Keep it.", "recommended": False}],
         "subject": "[home] Cut the retry?", "request_id": "fr-%d" % time.monotonic_ns(), **kw}
    return _rt_client._client_post(me, "question", b)
with_roster(roster({})); take()
st, e = q("gamma")
txt = str(e.get("error"))
check("7: no front agent in the roster, none on the page, no lead: 409", st == 409, (st, e))
check("7: …the text names the roster and the project, and the fix that exists (post project-agent --front)", "no front agent is listed and no lead is known for projects/gamma" in txt and "the board's roster, or the project's page where the roster does not answer" in txt and 'client.py post project-agent <project> <name> --role <role> --front --mandate "<one line>"' in txt, txt)
check("7: …the old wording is gone", "under `agents:`" not in txt and "lists itself first" not in txt, txt)
check("7: …the fallback line was written for the reader `question`", "roster fallback: question projects/gamma" in take())
with_roster(roster(REC_DELTA)); take()
st, e = q("delta")
said = take()      # this roster stores no builder, so the filing's builder lookups fall back and say so; no lookup of the front does
check("1: a question on a project whose page lists lab-delta-docs is filed under the roster's lab-delta-main", st == 200 and e.get("owner") == "lab-delta-main" and set(said) <= {"roster fallback: router_builder projects/delta"}, (st, e, said))
st, e = q("alpha")
said = take()      # the filing reaches other roster readers too (the contact, the front), each with its own line
check("2: a question on a project the roster is silent on is filed under the page's -main agent", st == 200 and e.get("owner") == "lab-alpha-main" and said.count("roster fallback: question projects/alpha") == 1 and all(x.startswith("roster fallback: ") and x.endswith(" projects/alpha") for x in said), (st, e, said))

# ---- 8. item-sync's front agents and owner
with_roster(roster(REC_DELTA)); take()
from stackshot.core import members as _members
mv = _members.first().name
texts = {"project": "projects/delta", "subject": "Sync the thing", "step": "look at it", "mover": mv, "then": "lab-delta-main"}
plan, err = ISY._itemsync_plan(texts)
check("8: item-sync's plan takes the roster's front agent as a valid `then` and as the owner (the page lists name lab-delta-docs)", err is None and plan.get("owner") == "lab-delta-main", (plan, err))
plan, err = ISY._itemsync_plan({**texts, "then": "lab-delta-docs"})
check("8: …and the page's own front agent is no longer a valid `then` once the roster lists another", err is not None and err[0] == 400, (plan, err))
with_roster(roster({})); take()
plan, err = ISY._itemsync_plan({**texts, "project": "projects/gamma"})
check("8: no front agent in the roster or on the page: 409 naming the roster and the fix", err is not None and err[0] == 409 and "no front agent is listed for projects/gamma in the board's roster, or the project's page where the roster does not answer" in err[1]["error"]
      and "post project-agent <project> <name> --role <role> --front" in err[1]["error"] and "under `agents:`" not in err[1]["error"], err)
check("8: …the line names the reader item_sync", take() == ["roster fallback: item_sync projects/gamma"])
# the owner among several front agents: a -main one first, else the first the PAGE's `agents` list names (not the roster's order, which is by name)
ZETA, ETA = ("prj_%08x" % n for n in (0x2b000003, 0x2b000004))
REC_ORDER = {ZETA: {"name": "lab-zeta", "page": "projects/zeta", "agents": {"lab-zeta-aaa": ag(True), "lab-zeta-docs": ag(True)}},
             ETA: {"name": "lab-eta", "page": "projects/eta", "agents": {"lab-eta-aaa": ag(True), "lab-eta-docs": ag(True), "lab-eta-main": ag(True)}}}
for how, ros in (("roster", roster(REC_ORDER)), ("page lists", roster({}))):
    with_roster(ros); take()
    owners = {k: ISY._itemsync_plan({**texts, "project": f"projects/{k}", "then": f"lab-{k}-docs"})[0].get("owner") for k in ("zeta", "eta")}
    check(f"8: owner by the {how}: no front named -main: the first the page's list names, not the first by name; one named -main (listed second): it goes first", owners == {"zeta": "lab-zeta-docs", "eta": "lab-eta-main"}, owners)
# an agent that is both a roster front agent and a background agent on the page is named once in the `then` refusal
with_roster(roster(REC_DELTA)); take()
_real_hub = IR._hub_sessions
def _both(project):
    h = list(_real_hub(project)); h[2] = ["lab-delta-main", "lab-delta-bg"]
    return tuple(h)
IR._hub_sessions = _both
try:
    plan, err = ISY._itemsync_plan({**texts, "then": "lab-nobody"})
finally:
    IR._hub_sessions = _real_hub
names = (err[1]["error"].split("(its agents map): ", 1)[1].split(", ")) if err and err[0] == 400 else []
check("8: an agent both a front and a background agent is named once in the `then` refusal", names == sorted(set(names)) and names.count("lab-delta-main") == 1 and "lab-delta-bg" in names, (names, err))
take()

# ---- 9. caller_pass: the item that asks the owner about a pending key goes to the roster's front agent, and its fallback line names it
from stackshot.service import caller_pass as CP
with_roster(roster(REC_DELTA)); take()
got = CP._front_and_rec("projects/delta")
check("9: caller_pass takes the roster's front agent (the page lists name lab-delta-docs), with no line", got is not None and got[1] == ["lab-delta-main"] and take() == [], got)
with_roster(roster({})); take()
got = CP._front_and_rec("projects/alpha")
check("9: roster silent: the page lists answer, and the line names `caller_pass`, not `front_keepers`", got is not None and got[1] == ["lab-alpha-main", "lab-alpha-docs"] and take() == ["roster fallback: caller_pass projects/alpha"], got)
got = CP._front_and_rec("projects/gamma")
check("9: no front agent in the roster or on the page: nothing to file under (None), the line names `caller_pass`", got is None and take() == ["roster fallback: caller_pass projects/gamma"], got)

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
