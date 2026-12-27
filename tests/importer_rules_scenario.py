"""Scenario test for who may import or use a part of the package: the import and name graph (tests/_import_graph.py), no import is executed, no server, no network.

tests/import_rules_scenario.py holds what one module may import. This suite holds the rules that name a target and say who may reach it, or that forbid a module
a set of functions. A module that moves changes its path here and in no behavior suite.

    tests/run-suite importer_rules  -> exit 0 / 1"""
import ast, sys
from _import_graph import parse, modules, imports, imports_any, used, taken_from, names_file, literals, reads_off_loaded, process_calls, defined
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
def reaches(tree, path, target, by_name=False):
    """the module imports or reaches the target; by_name: or its code or a string literal names the target's last part at all, however it got there"""
    last = target.rpartition(".")[2]
    return bool(imports_any(tree, path, (target,))) or (by_name and (last in used(tree) or any(last in s for s in literals(tree))))
def importers(target, by_name=False):
    return sorted(path for path, tree in PACKAGE if path != target.replace(".", "/") + ".py" and reaches(tree, path, target, by_name))
def still_defined(names):
    """a forbidden name that no module defines any more forbids nothing"""
    check(f"the names {', '.join(sorted(names))} are still defined in the package", names <= EVERY_NAME, sorted(names - EVERY_NAME))


# ---- the rules that name what one module may not reach
ROSTER_NAMES = {"roster_build", "ROSTER", "other_roles_by_board"}
def membership_reads(tree, path):
    return imports_any(tree, path, ("stackshot.core.roster",)) + sorted(ROSTER_NAMES & used(tree)) + names_file(tree, "roster.json")
WRITES = {"_save", "stackshot_update", "stackshot_create", "update_unlocked", "update_item"}
def router_writes(tree, path):
    return imports_any(tree, path, ("stackshot.service", "stackshot.web")) + sorted(WRITES & used(tree))
STARTS = {"agent_add", "agent_retire"}
PUSHERS = tuple(p[:-3].replace("/", ".") for p, _ in PACKAGE if "push" in p.rsplit("/", 1)[-1])
def want_acts(tree, path):
    said = sorted(n for n in used(tree) | literals(tree) if any(w in n for w in STARTS | {"push", "telling"}))
    return imports_any(tree, path, ("subprocess", "socket", "stackshot.service.telling") + PUSHERS) + said + process_calls(tree, path)
TIE = "stackshot.audit.subagent_tie"
READS = {"running", "pending_tasks", "read_parent", "resumes", "interrupted"}
def tie_reads(tree, path):
    return sorted((READS & taken_from(tree, path, TIE)) | reads_off_loaded(tree, "subagent_tie", {"subagent_tie", "_tie", "TIE"}, READS))

# ---- each way round a rule that must be caught, planted in a source of its own
def planted(rule, path, *sources):
    for source in sources:
        check(f"planted in {path} and caught: {source!r}", bool(rule(ast.parse(source), path)), rule.__name__)
planted(tie_reads, "stackshot/audit/fake.py", "from . import subagent_tie as _tie\n_tie.running()", "from ..audit import subagent_tie as _tie\n_tie.running()",
        "import stackshot.audit.subagent_tie\nstackshot.audit.subagent_tie.running()", "from stackshot import audit\naudit.subagent_tie.pending_tasks()")
planted(tie_reads, "stackshot/service/fake.py", "_tie = _hooks().audit_mod('subagent_tie')\n_tie.running()", "TIE = _hooks().audit_mod('subagent_tie')\nTIE.read_parent()",
        "_hooks().audit_mod('subagent_tie').interrupted()", "t = _hooks().audit_mod('subagent_tie')\nt.resumes()", "subagent_tie.pending_tasks()")
planted(membership_reads, "stackshot/service/fake.py", "p = 'state/roster.json'", "p = f'{x}/roster.json'", "import stackshot.core\nstackshot.core.roster.Roster()",
        "from stackshot import core\ncore.roster.Roster()")
planted(want_acts, "stackshot/service/fake.py", "import asyncio\nasyncio.create_subprocess_exec('a')", "from asyncio import create_subprocess_shell as run\nrun('a')",
        "from os import system\nsystem('a')", "from stackshot import tools\ntools.standby_push.run()", "from ..tools import standby_push",
        "from stackshot.service.catches import _telling", "from stackshot.service import catches\ncatches._telling.hold_notice()")
planted(want_acts, "stackshot/service/fake.py", "hooks().push_noted('a', 'b')", "audit._push('a', 'b')", "hooks().audit_mod('telling')", "x.telling_line()",
        "f(verb='agent_add')", "f(f'agent_retire {x}')")
def relay_use(tree, path): return reaches(tree, path, "stackshot.web.sala_relay", True)
planted(relay_use, "stackshot/service/fake.py", "from stackshot import web\nweb.sala_relay.x()", "from importlib import import_module\nimport_module('.sala_relay', 'stackshot.web')",
        "from .. import web as w\nw.sala_relay.x()", "uvicorn.run('stackshot.web.sala_relay:app')")
def howto_use(tree, path): return reaches(tree, path, "stackshot.model.step_howto", True)
planted(howto_use, "stackshot/service/fake.py", "from stackshot.web.ui import render_home\nrender_home.step_howto.x()",
        "from stackshot.web.ui import render_home\nrender_home._howto.x()", "from stackshot import model\nmodel.step_howto.x()", "m = f('stackshot.model.step_howto')")
planted(router_writes, "stackshot/router/fake.py", "from .. import service as s\ns.update.x()", "import stackshot\nstackshot.web.app.x()")
check("a docstring or a longer file name is no read of the file", not names_file(ast.parse("'state/roster.json'\ndef f():\n    'roster.json'\nq = 'old-roster.json'"), "roster.json"))


# ---- the roster: nothing decides membership by it
got = importers("stackshot.core.roster")
check("core/roster.py is imported only by board-create, the client's project lookup, the registry that publishes the roster and the hand-off's recipient lookup",
      got == ["stackshot/core/board_create.py", "stackshot/fleet/client.py", "stackshot/projects/project_registry.py", "stackshot/service/request_item.py"], got)
still_defined(ROSTER_NAMES)
got = sorted(path for path, tree in PACKAGE if ROSTER_NAMES & used(tree))
check("the roster's builder, its file and the other boards' roles are used only by the registry, the roster reader, the client verb's reader, the off-the-map check, the report and the agents backfill (a new reader is added here, in the same change)",
      got == ["stackshot/audit/page_agents.py", "stackshot/projects/project_registry.py", "stackshot/projects/roster_read.py", "stackshot/service/client_reads.py",
              "stackshot/tools/registry_agents_backfill.py", "stackshot/tools/registry_report.py"], got)
for module in ("anchors/anchors", "router/router_live", "service/audit_ticks"):
    path = f"stackshot/{module}.py"; tree = parse(path)
    bad = membership_reads(tree, path)
    check(f"{module}.py, a reader of membership, imports no core/roster.py and reads no roster.json", not bad, bad)

# ---- the sign-in relay
got = [p for p in importers("stackshot.web.sala_relay", True) if p != "stackshot/core/sala_app_config.py"]
check("the relay is mounted only by the sign-in and update pass-through, the browser sign-in start, the app's root calls and the sessions page's upload",
      got == ["stackshot/web/routes/app_passthrough.py", "stackshot/web/routes/app_root_calls.py", "stackshot/web/routes/app_signin_start.py", "stackshot/web/routes/sessions_proxy.py"], got)

# ---- the how-to bullets are drawn, never written
got = [p for p in importers("stackshot.model.step_howto", True) if p.startswith(("stackshot/service/", "stackshot/tools/"))]
check("no service or tool module imports model/step_howto.py: no write path can read it", not got, got)
check("... and the page that draws the bullets does", "stackshot/web/ui/render_home.py" in importers("stackshot.model.step_howto"), importers("stackshot.model.step_howto"))

# ---- the router writes no item
still_defined(WRITES)
for module in ("router/router", "router/router_live"):
    path = f"stackshot/{module}.py"; tree = parse(path)
    bad = router_writes(tree, path)
    check(f"{module}.py writes no item: it imports no service or web module and uses no save, update or create function", not bad, bad)

# ---- a background want is recorded, never acted on
path = "stackshot/service/background_want.py"; tree = parse(path)
still_defined(STARTS)
bad = want_acts(tree, path)
check("service/background_want.py starts and retires no agent: no process, no project verb for an agent, no push and no telling", not bad, bad)

# ---- the audit reads no transcript
missing = READS - defined(parse("stackshot/audit/subagent_tie.py"))
check("the tie still defines the transcript readers the audit must not call", not missing, missing)
for module in ("audit/hourly", "audit/agent_state", "audit/busy_hold", "audit/hand_idle", "service/audit_ticks"):
    path = f"stackshot/{module}.py"
    bad = tie_reads(parse(path), path)
    check(f"{module}.py takes no transcript reader from the tie: the audit only ties what the snapshot lists", not bad, bad)

print(("ok" if not fails else "FAILED") + f": importer rules scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush()
sys.exit(1 if fails else 0)
