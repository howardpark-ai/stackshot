"""Scenario test for who may import or use a part of the package: the import and name graph (tests/_import_graph.py), no import is executed, no server, no network.

tests/import_rules_scenario.py holds what one module may import. This suite holds the rules that name a target and say who may reach it, or that forbid a module
a set of functions. A module that moves changes its path here and in no behavior suite.

    tests/run-suite importer_rules  -> exit 0 / 1"""
import ast, sys
from _import_graph import parse, modules, imports, imports_any, used, taken_from, process_calls, defined
fails = []; ran = []
def check(name, ok, detail=""):
    ran.append(name)
    if not ok: fails.append(name); print(f"FAIL {name}\n     {str(detail)[:900]}")


# ---- the readers themselves, on a source of its own
fake = ast.parse("from stackshot.audit import subagent_tie as t\nfrom ..audit.subagent_tie import RUNNING_S\n# roster_build() in a comment\n"
                 "def f():\n    'calls update_item()'\n    t.running(); x.save_it()\n")
check("an import is read in its relative form too", "stackshot.audit.subagent_tie.RUNNING_S" in imports(fake, "stackshot/service/fake.py"), imports(fake, "stackshot/service/fake.py"))
check("what a module takes from another is found under its alias and by name", taken_from(fake, "stackshot/service/fake.py", "stackshot.audit.subagent_tie") == {"running", "RUNNING_S"},
      taken_from(fake, "stackshot/service/fake.py", "stackshot.audit.subagent_tie"))
check("a name in a comment or a docstring is not used by the code", "save_it" in used(fake) and not {"roster_build", "update_item"} & used(fake), used(fake))

PACKAGE = modules()
EVERY_NAME = set().union(*(defined(t) for _, t in PACKAGE))
def importers(target):
    return sorted(path for path, tree in PACKAGE if path != target.replace(".", "/") + ".py" and imports_any(tree, path, (target,)))
def still_defined(names):
    """a forbidden name that no module defines any more forbids nothing"""
    check(f"the names {', '.join(sorted(names))} are still defined in the package", names <= EVERY_NAME, sorted(names - EVERY_NAME))


# ---- the roster: nothing decides membership by it
got = importers("stackshot.core.roster")
check("core/roster.py is imported only by board-create, the client's project lookup, the registry that publishes the roster and the hand-off's recipient lookup",
      got == ["stackshot/core/board_create.py", "stackshot/fleet/client.py", "stackshot/projects/project_registry.py", "stackshot/service/request_item.py"], got)
ROSTER_NAMES = {"roster_build", "ROSTER", "other_roles_by_board"}
still_defined(ROSTER_NAMES)
got = sorted(path for path, tree in PACKAGE if ROSTER_NAMES & used(tree))
check("the roster's builder, its file and the other boards' roles are used only by the registry, the roster reader, the client verb's reader, the off-the-map check, the report and the agents backfill (a new reader is added here, in the same change)",
      got == ["stackshot/audit/page_agents.py", "stackshot/projects/project_registry.py", "stackshot/projects/roster_read.py", "stackshot/service/client_reads.py",
              "stackshot/tools/registry_agents_backfill.py", "stackshot/tools/registry_report.py"], got)
for module in ("anchors/anchors", "router/router_live", "service/audit_ticks"):
    path = f"stackshot/{module}.py"; tree = parse(path)
    bad = imports_any(tree, path, ("stackshot.core.roster",)) + sorted(ROSTER_NAMES & used(tree)) + [n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and n.value == "roster.json"]
    check(f"{module}.py, a reader of membership, imports no core/roster.py and reads no roster.json", not bad, bad)

# ---- the sign-in relay
got = [p for p in importers("stackshot.web.sala_relay") if p != "stackshot/core/sala_app_config.py"]
check("the relay is mounted only by the sign-in and update pass-through, the browser sign-in start, the app's root calls and the sessions page's upload",
      got == ["stackshot/web/routes/app_passthrough.py", "stackshot/web/routes/app_root_calls.py", "stackshot/web/routes/app_signin_start.py", "stackshot/web/routes/sessions_proxy.py"], got)

# ---- the how-to bullets are drawn, never written
got = [p for p in importers("stackshot.model.step_howto") if p.startswith(("stackshot/service/", "stackshot/tools/"))]
check("no service or tool module imports model/step_howto.py: no write path can read it", not got, got)
check("... and the page that draws the bullets does", "stackshot/web/ui/render_home.py" in importers("stackshot.model.step_howto"), importers("stackshot.model.step_howto"))

# ---- the router writes no item
WRITES = {"_save", "stackshot_update", "stackshot_create", "update_unlocked", "update_item"}
still_defined(WRITES)
for module in ("router/router", "router/router_live"):
    path = f"stackshot/{module}.py"; tree = parse(path)
    bad = imports_any(tree, path, ("stackshot.service", "stackshot.web")) + sorted(WRITES & used(tree))
    check(f"{module}.py writes no item: it imports no service or web module and uses no save, update or create function", not bad, bad)

# ---- a background want is recorded, never acted on
path = "stackshot/service/background_want.py"; tree = parse(path)
STARTS = {"agent_add", "agent_retire"}
still_defined(STARTS)
bad = imports_any(tree, path, ("subprocess", "socket", "stackshot.service.telling", "stackshot.fleet.push")) + sorted(STARTS & used(tree)) + [f"os.{c}" for c in process_calls(tree)]
check("service/background_want.py starts and retires no agent: no process, no project verb for an agent, no push and no telling", not bad, bad)

# ---- the audit reads no transcript
TIE = "stackshot.audit.subagent_tie"
READS = {"running", "pending_tasks", "read_parent", "resumes", "interrupted"}
missing = READS - defined(parse("stackshot/audit/subagent_tie.py"))
check("the tie still defines the transcript readers the audit must not call", not missing, missing)
for module in ("audit/hourly", "audit/agent_state", "audit/busy_hold", "audit/hand_idle", "service/audit_ticks"):
    path = f"stackshot/{module}.py"
    bad = sorted(READS & taken_from(parse(path), path, TIE))
    check(f"{module}.py takes no transcript reader from the tie: the audit only ties what the snapshot lists", not bad, bad)

print(("ok" if not fails else "FAILED") + f": importer rules scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush()
sys.exit(1 if fails else 0)
