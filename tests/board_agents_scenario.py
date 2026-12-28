"""Scenario test for a board whose front and back agents are members with no project (core/board_fields.py `front` and `back`). Fixture data, no live store, no network.

Covers: roles (anchors.session_roles and file_roles) and the roster for the pair; the builder, lead, background agent and contact of a project that lists no agent; a `keeper:` line naming the back agent; the front counting
as a front agent of any project; the message gate's pass to the back agent; the cold call's candidates; the Projects page showing the pair once; a board with neither field behaving as before.

    tests/run-suite board_agents        → exit 0 / 1"""
import json, logging, os, pathlib, sys
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _stored_roles, _env
tmp = _scratch.mkdtemp(prefix="boardagents-"); T = pathlib.Path(tmp)
_env.write(tmp, _instance.apply(_instance.base_toml()), prefixes=True, transcripts=("transcripts",))
os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
for d in ("store/a", "fleet/a", "state/cache", "brain/projects", "secrets"): (T / d).mkdir(parents=True)
FM, FB = "home-fore-main", "home-fore-builder"          # fore lists its own front agent and builder
FRT, BCK = "home-board-front", "home-board-back"        # the board's pair: no project lists them
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({f"00000000-0000-4000-8000-0000000000{i:02d}": {"name": n, "machine": "a", "url": "", "seen": "x"} for i, n in enumerate((FM, FB, FRT, BCK), 1)}))
(T / "store/next-id").write_text("40"); (T / "store/anchors.json").write_text("{}")
def page(key, extra=""):
    (T / f"brain/{key}.md").write_text(f"---\ntype: project\ntitle: {key[9:].title()}\n{extra}status: active\n---\n\n# x\n", encoding="utf-8")
page("projects/fore", f"agents:\n  {FM}: talks to the owner about fore\n  background:\n    {FB}: builds fore\n")
page("projects/bare", f"keeper: {BCK}\n")
page("projects/solo", "agents:\n  home-solo-main: talks to the owner about solo\n")      # front-only: a front agent and no builder
sys.path.insert(0, STACK); logging.disable(logging.INFO)
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))

from stackshot.web import server, wiring  # noqa: F401  (installs the hooks)
from stackshot.projects import pages, project_verbs as pv
from stackshot.anchors import anchors
from stackshot.service import admission, gates, handoff_cold, messaging
from stackshot.model import holders
from stackshot.waits import builderless
from stackshot.web.ui import render
_stored_roles.follow(pages, T / "store", T / "brain")
pages.cmd_registry(quiet=True)

def state():
    pages.cmd_registry(quiet=True)
    return anchors.session_roles(), anchors.registry()

# ---- 1. neither field set: as before
roles, reg = state()
check("1: with no field set the pair has no role", FRT not in roles and BCK not in roles, sorted(roles))
check("1: a project that lists no agent has no builder", anchors.builder_of("projects/bare") == [] and anchors.front_only("projects/bare"))
tab = render.Board(f"{tmp}/store").projects_table()
check("1: the Projects page has no board agents row", "Board agents" not in tab, tab[:400])

# ---- 2. the pair on no project
pv.board_set("front", FRT, by="cli"); pv.board_set("back", BCK, by="cli")
roles, reg = state()
for who, role in ((FRT, "front"), (BCK, "back")):
    r = roles.get(who) or {}
    check(f"2: {role} has its role with no project", (r.get("role"), r.get("project"), r.get("board_agent")) == (role, "", True), r)
    check(f"2: roles.json carries it too ({role})", (anchors.file_roles().get(who) or {}).get("board_agent") is True, anchors.file_roles().get(who))
ros = anchors._roster()
check("2: the roster lists both on the board with no project", all(n in ros.entries and ros.entries[n].projects == () for n in (FRT, BCK)) and ros.entries[FRT].front and not ros.entries[BCK].front, sorted(ros.entries))
check("2: a project that lists no agent has the back agent as builder, lead and background agent", (anchors.builder_of("projects/bare"), anchors.background_agent("projects/bare"), anchors.background_lead("projects/bare")) == ([BCK], BCK, BCK),
      (anchors.builder_of("projects/bare"), anchors.background_agent("projects/bare"), anchors.background_lead("projects/bare")))
offered = lambda project: sorted(a["name"] for a in handoff_cold.handoff_agents(project))
check("2: the cold call may hand an item of a project that lists no agent to the board's back agent, never to the front", offered("projects/bare") == [BCK], offered("projects/bare"))
check("2: the cold call offers a project with its own agents only those, and a key with no page none", (offered("projects/fore"), offered("projects/nope")) == ([FB], []), (offered("projects/fore"), offered("projects/nope")))
check("2: a project with its own agents keeps its own builder", anchors.builder_of("projects/fore") == [FB], anchors.builder_of("projects/fore"))
check("2: the contact of a project with no front is the board's front", anchors.contact_main("projects/bare") == FRT, anchors.contact_main("projects/bare"))
check("2: a `keeper:` line naming the back agent stands", (reg.get("projects/bare") or {}).get("session") == BCK and not (reg.get("projects/bare") or {}).get("keeper_problems"), reg.get("projects/bare"))
check("2: the front is a front agent of any project", builderless.front_of(roles[FRT], "projects/bare") and builderless.front_of(roles[FRT], "projects/fore") and admission._front(FRT, "projects/fore"))
check("2: the back agent is a front agent of none", not builderless.front_of(roles[BCK], "projects/bare"))
check("2: the front's background agent is the board's back agent", messaging.background_of("") == BCK)
got = messaging._gate_front(FRT, "the build is broken, look at it", {}, sender=FB)
check("2: a message to the front that is not for the person goes to the back agent", getattr(got, "to", "") == BCK, got)
check("2: a message to the back agent is delivered as sent", messaging._gate_front(BCK, "the build is broken, look at it", {}, sender=FB) is None)
tab = render.Board(f"{tmp}/store").projects_table()
check("2: the Projects page shows each of the pair once, under Board agents", "Board agents" in tab and tab.count(FRT) >= 1 and tab.index("Board agents") < tab.index(FRT) < tab.index("projects/bare"), tab[:900])

check("2: a key with no page gets no stand-in", (anchors.builder_of("projects/nope"), anchors.background_agent("projects/nope"), anchors.background_lead("projects/nope")) == ([], "", "") and not anchors.stood_in("projects/nope"),
      (anchors.builder_of("projects/nope"), anchors.background_agent("projects/nope"), anchors.background_lead("projects/nope")))
check("2: the board's two agents are listed senders: each may name a front agent of a front-only project", all(holders._front_handover_ok(n, "home-solo-main", "projects/solo") for n in (FRT, BCK)))

# ---- 2b. `front` set and `back` unset: the front named as mover or then is a front agent like a listed one, and every text names "the board"
pv.board_set("back", "", by="cli")
roles, reg = state()
for field in ("mover", "then"):
    got, note, _fx = gates.fix_front_mover(field, FRT, BCK, "projects/fore", "", None)
    check(f"2b: {field}= the board's front on a project with a builder gives the builder, and the note names the board", got == FB and f"{FRT} is a user-facing agent of the board and" in note, (got, note))
def refused(sender):
    try:
        return gates.fix_front_mover("mover", FRT, sender, "projects/bare", "", None)[1]
    except Exception as exc:  # noqa: BLE001
        return str(exc)
why = refused("home-nobody")
check("2b: the refusal on a project with no builder names the board", f"{FRT}, a front agent of the board, for an item of projects/bare" in why, why)
note = refused(FM)
check("2b: the kept note on a project with no builder reads as before", f"{FRT} is a front agent of the project" in note, note)

# ---- 3. the pair still listed on a project: drawn once all the same
page("projects/desk", f"agents:\n  {FRT}: runs the desk\n  background:\n    {BCK}: does its work\n")
pv.board_set("back", BCK, by="cli")
_stored_roles.write(T / "store", {"projects/desk": {FRT: "front", BCK: "builder"}})
roles, reg = state()
check("3: a listed pair keeps the project its page and record give it", roles[FRT]["project"] == "projects/desk" and "board_agent" not in roles[FRT], roles.get(FRT))
check("3: a back agent still listed on a project is offered for that project's items only", (handoff_cold.handoff_agents("projects/bare"), [a["name"] for a in handoff_cold.handoff_agents("projects/desk")]) == ([], [BCK]),
      (handoff_cold.handoff_agents("projects/bare"), handoff_cold.handoff_agents("projects/desk")))
board = render.Board(f"{tmp}/store")
check("3: the project's row leaves the pair out", board.project_agents("projects/desk") == (False, []), board.project_agents("projects/desk"))

print(f"{len(ran) - len(fails)}/{len(ran)} passed")
sys.exit(1 if fails else 0)
