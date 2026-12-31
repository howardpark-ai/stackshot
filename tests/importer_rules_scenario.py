"""Scenario test for who may import or use a part of the package: the import and name graph (tests/_import_graph.py), no import is executed, no server, no network.

tests/import_rules_scenario.py holds what one module may import. This suite holds the rules that name a target and say who may reach it, or that forbid a module
a set of functions, and the rules on how a module's code is written (what it raises, what it calls, what its strings say, the order it wires in).
A module that moves changes its path here and in no behavior suite.

    tests/run-suite importer_rules  -> exit 0 / 1"""
import ast, re, sys
from _import_graph import STACK, parse, modules, imports, imports_any, used, taken_from, names_file, literals, reads_off_loaded, process_calls, defined, strings, calls, span, mentions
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
ROSTER_NAMES = {"roster_build", "roster_held", "ROSTER", "other_roles_by_board"}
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
# the readers live in the first module and the tie imports them: taking one from either is the same read
READ_FROM = (("subagent_reader", {"subagent_reader", "_reader", "READER"}), ("subagent_tie", {"subagent_tie", "_tie", "TIE"}))
READS = {"running", "pending_tasks", "read_parent", "resumes", "interrupted"}
def tie_reads(tree, path):
    return sorted(set().union(*((READS & taken_from(tree, path, "stackshot.audit." + module)) | reads_off_loaded(tree, module, aliases, READS)
                                for module, aliases in READ_FROM)))

# ---- each way round a rule that must be caught, planted in a source of its own
def planted(rule, path, *sources):
    for source in sources:
        check(f"planted in {path} and caught: {source!r}", bool(rule(ast.parse(source), path)), rule.__name__)
planted(tie_reads, "stackshot/audit/fake.py", "from . import subagent_tie as _tie\n_tie.running()", "from ..audit import subagent_tie as _tie\n_tie.running()",
        "import stackshot.audit.subagent_tie\nstackshot.audit.subagent_tie.running()", "from stackshot import audit\naudit.subagent_tie.pending_tasks()")
planted(tie_reads, "stackshot/service/fake.py", "_tie = _hooks().audit_mod('subagent_tie')\n_tie.running()", "TIE = _hooks().audit_mod('subagent_tie')\nTIE.read_parent()",
        "_hooks().audit_mod('subagent_tie').interrupted()", "t = _hooks().audit_mod('subagent_tie')\nt.resumes()", "subagent_tie.pending_tasks()")
planted(tie_reads, "stackshot/audit/fake.py", "from .subagent_reader import running", "from . import subagent_reader\nsubagent_reader.read_parent()",
        "from ..audit import subagent_reader as r\nr.resumes()", "_hooks().audit_mod('subagent_reader').interrupted()")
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
missing = READS - defined(parse("stackshot/audit/subagent_reader.py"))
check("the reader module still defines the transcript readers the audit must not call", not missing, missing)
for module in ("audit/hourly", "audit/agent_state", "audit/busy_hold", "audit/hand_idle", "service/audit_ticks"):
    path = f"stackshot/{module}.py"
    bad = tie_reads(parse(path), path)
    check(f"{module}.py takes no transcript reader, from the reader module or through the tie: the audit only ties what the snapshot lists", not bad, bad)

# ---- imports that would close a cycle
def graph(path): return parse(path), path
for path, target, why in (("stackshot/web/board_home.py", "stackshot", "web/live imports it, so it takes no module of the package"),
                          ("stackshot/web/ui/releasing.py", "stackshot.audit", "it reads a release from core/: audit/ stays out of the cycle")):
    got = imports_any(*graph(path), (target,))
    check(f"{path.removeprefix('stackshot/')} imports nothing of {target}: {why}", not got, got)
planted(lambda t, p: imports_any(t, p, ("stackshot.audit",)), "stackshot/web/ui/releasing.py", "from ...audit import runner", "from stackshot import audit",
        "def f():\n    from stackshot.audit.runner import run", "importlib.import_module('stackshot.audit.runner')")
check("web/ui/releasing.py does read the release stage from core/", bool(imports_any(*graph("stackshot/web/ui/releasing.py"), ("stackshot.core.release_stage",))))
def names_provider(tree, path): return [n for n in imports(tree, path) if "provider" in n.split(".")]
got = names_provider(*graph("stackshot/frontdoor/infer.py"))      # provider imports infer, so the refusal texts both use live in infer
check("frontdoor/infer.py does not import provider, inside a function either", not got, got)
planted(names_provider, "stackshot/frontdoor/infer.py", "def f():\n    from . import provider", "from stackshot.frontdoor.provider import BOARD_PARAM")

# ---- the agent key store is not wired into anything else. `ast.dump` holds every name the code writes (a parameter and a keyword too) and every string (docstrings and byte strings);
# a string literal that holds the store's name inside a longer word is a use too (`by_name`), which the dump's whole-word match does not see
def names_store(tree, path): return reaches(tree, path, STORE, True) or bool(re.search(r"\bagent_key_store\b", ast.dump(tree)))
STORE = "stackshot.service.agent_key_store"
got = sorted(p for p, t in PACKAGE if p.split("/")[1] in ("web", "router", "service", "core", "model", "projects") and p.rsplit("/", 1)[-1] not in ("agent_key_store.py", "agent_keys.py")
             and names_store(t, p))
check("only service/agent_keys.py imports the agent key store", not got and reaches(*graph("stackshot/service/agent_keys.py"), STORE), got)
planted(names_store, "stackshot/service/fake.py", "def f(agent_key_store): pass", "f(agent_key_store=1)", "def f():\n    'uses agent_key_store'", "from . import agent_key_store", "p = b'agent_key_store'",
        "x = 'rmod_agent_key_store'")
def key_tool(tree, path): return ["agent_key"] * ("agent_key" in ast.dump(tree).replace("agent_keys", "")) + imports_any(tree, path, ("stackshot.tools.agent_keys",))
got = key_tool(*graph("stackshot/web/server.py"))
check("the tool server names neither the agent key store nor the operator's key tool", not got, got)
planted(key_tool, "stackshot/web/server.py", "from stackshot.service import agent_key_store", "from stackshot.tools import agent_keys", "x = 'agent_key'", "def f(agent_key): pass",
        "f(agent_key=1)", "def f():\n    'takes an agent_key'")

# ---- the delivery programs do not read the owner mark
# the dump writes a newline as `\n`, which dropping the backslashes glues to the word before it, so each string literal is read by its value too
def reads_mark(tree, path): return [w for s in (ast.dump(tree), *literals(tree)) for w in re.findall(r"\[for\b|for_owner|_owner_mark|FOR_OWNER", s.replace("\\", ""))]
for path in ("stackshot/fleet/push.py", "stackshot/fleet/inbox.py"):
    got = reads_mark(*graph(path))
    check(f"{path.removeprefix('stackshot/')} has no test of the owner mark (nothing there reads `[for ...]`)", not got, got)
planted(reads_mark, "stackshot/fleet/push.py", "re.match(r'\\[for [a-z]+\\]', t)", "t.startswith('[for ')", "def for_owner(t): pass", "x = FOR_OWNER", "f(for_owner=True)",
        "t.startswith(b'[for ')", "def f(for_owner=False): pass", "x = '[for\\n'")

# ---- the audit's notices to an agent are written in one place
def notices(tree): return sum(isinstance(n, ast.Attribute) and getattr(n.value, "id", None) == "_notice" for n in ast.walk(tree))
for module, want in (("audit_ticks", 10), ("runner", 1), ("pane_recovery", 1)):      # the sentences themselves are rendered by tests/rest_names_scenario.py (service/audit_notice.py)
    tree = parse(f"stackshot/service/{module}.py")
    check(f"service/{module}.py: {want} notice(s) come from audit_notice and none says it in its own words",
          notices(tree) == want and not any("nothing here is for" in s for s in strings(tree)), notices(tree))

# ---- retired wordings are in no string of the code that said them
def says(paths, phrases): return sorted((p, w) for p in paths for w in phrases for s in strings(parse(p)) if w in s)
got = says([f"stackshot/{m}.py" for m in ("projects/pages", "web/page_debts", "service/update", "service/update_close", "service/update_hooks", "service/update_tell", "service/create")],
           ("retry then", "not a broken mirror", "follows GitHub about every 5 minutes", "then retry this write", "you owe a project-page update", "refuses your next board write"))
check("no write path says the retry-later sentence about the copy's lag, or that a page debt refuses a write", not got, got)

# ---- the order the server wires itself in (web/wiring.py: the order it had in server.py before the move)
def wiring_step(st):
    v = st.value if isinstance(st, (ast.Expr, ast.Assign, ast.Return)) else None
    if isinstance(st, ast.Expr) and isinstance(v, ast.Call) and isinstance(v.func, ast.Attribute) and v.func.attr in ("install", "configure") and isinstance(v.func.value, ast.Name):
        return f"{v.func.attr} {v.func.value.id}"
    if isinstance(st, ast.Assign) and isinstance(st.targets[0], ast.Attribute) and isinstance(st.targets[0].value, ast.Name):
        return f"set {st.targets[0].value.id}.{st.targets[0].attr}"
    if isinstance(st, ast.Return) and isinstance(v, ast.Call) and ast.unparse(v.func) == "_app.build":
        return "build"
got = {fn.name: [w for w in map(wiring_step, fn.body) if w] for fn in parse("stackshot/web/wiring.py").body if isinstance(fn, ast.FunctionDef) and fn.name in ("install_early", "build", "install_late")}
want = {"install_early": ["install _writes", "set _gh.on_rekey", "set _gh.on_comment", "set _wt.FALLBACK_MOVER", "set _pages.LOCAL_ONLY", "configure _router_live", "configure _queued"],
        "build": ["build"],
        "install_late": ["set _ho.SERVER"] + [f"install {m}" for m in ("_item_read", "_telling", "_runner", "_wake_hooks", "_handoff_hooks", "_stall_hooks", "_checks_hooks", "_passes_hooks",
                                                                       "_foryou_hooks", "_save_hooks", "_create_svc", "_gates", "_update_svc")]}
check("the wiring runs its statements in this order: the write path's steps, the mirror's two hooks, the default mover, the page gate's, router's and queue's switches; the build; the hand-off clock's name and the tables, the item readers first and the update's last",
      list(got.items()) == list(want.items()), got)
steps = [c.func.attr for st in parse("stackshot/web/server.py").body if isinstance(st, (ast.Expr, ast.Assign)) and isinstance(c := st.value, ast.Call) and ast.unparse(c.func).startswith("_wiring.")
         and (isinstance(st, ast.Expr) or ast.unparse(st.targets[0]) == "mcp")]
check("... and the server calls the three steps once each, at the top of its module, in that order", steps == ["install_early", "build", "install_late"], steps)

# ---- the publisher moves the live tree only by a fast-forward, and leaves a brain's pages alone
tree = parse("stackshot/web/publish.py")
sync = span(tree, "_gitsync", "publish")
got = sorted(s for s in literals(sync) if s in ("rebase", "stash", "checkout", "reset", "switch") or "--autostash" in s)
check("publish.py _gitsync runs no rebase, stash, checkout or reset", not got, got)
def arguments(call): return [a.value if isinstance(a, ast.Constant) else ast.unparse(a) for a in call.args]
got = [a[a.index("--ff-only"):][:2] for a in map(arguments, calls(tree, "_git", "run")) if "--ff-only" in a]
check("every fast-forward the publisher runs says --no-autostash", got == [["--ff-only", "--no-autostash"]] * 2 and strings(tree).count("--ff-only") == 2, got)
got = [arguments(c) for c in calls(sync, "_git") if arguments(c)[:1] == ["merge"]]
check("the only step that moves the live tree is a fast-forward-only merge", got == [["merge", "--ff-only", "--no-autostash", "--quiet", "target"]] and {"merge-tree", "--write-tree", "commit-tree"} <= literals(sync), got)
pages, after = span(tree, "CommitFailed", "bump"), span(tree, "bump")
outside = ast.Module(body=[n for n in tree.body if n not in pages.body], type_ignores=[])
got = [(n.lineno, type(n.ctx).__name__) for n in ast.walk(outside) if isinstance(n, ast.Name) and n.id == "PAGES_REL"]
check("nothing outside the pages section names PAGES_REL beyond its own line", [c for _, c in got] == ["Store"], got)
got = [w for part in (sync, span(tree, "publish", "CommitFailed"), after) for w in literals(part) | used(part) if w.startswith("pages") or "_pages_on" in w]
check("publish(), _gitsync and the CLI never name pages/ or the switch", not got, got)
got = imports_any(tree, "stackshot/web/publish.py", ("threading.local",))
check("no threading.local in the publisher (the server's thread checks refuse one)", not got, got)

# ---- the board links route does not import the cookie guard: the guard imports it (their shared scope key is in web/auth/__init__.py)
def names_guard(tree, path): return [n for n in imports(tree, path) if "render_cookie" in n.split(".")]
got = names_guard(*graph("stackshot/web/routes/my_boards_links.py"))
check("routes/my_boards_links.py does not import web/auth/render_cookie.py, at the top or inside a function", not got, got)
planted(names_guard, "stackshot/web/routes/my_boards_links.py", "from stackshot.web.auth import render_cookie", "def f():\n    from ..auth import render_cookie as r")

# ---- the board's sign-in cookie is written in one place and deleted in one place: a new way to sign in or out goes through the two functions that end what the replaced sign-in opened
def cookie_writes(tree, path):
    def the_board(a): return getattr(a, "id", getattr(a, "attr", None)) == "_UI_COOKIE" or getattr(a, "value", None) == "stackshot_ui"
    hits = [c for c in calls(tree, "set_cookie", "delete_cookie") if any(map(the_board, c.args[:1] + [k.value for k in c.keywords if k.arg == "key"]))]
    return [(path, c.func.attr) for c in sorted(hits, key=lambda c: c.lineno)]
got = [w for rel, tree in PACKAGE for w in cookie_writes(tree, rel)]
check("the board's cookie is written in one place and deleted in one place", got == [("stackshot/web/auth/signin.py", "set_cookie"), ("stackshot/web/auth/signin.py", "delete_cookie")], got)
planted(cookie_writes, "stackshot/web/fake.py", "resp.set_cookie(_signin._UI_COOKIE, v)", "resp.delete_cookie('stackshot_ui', path='/')", "r.set_cookie(key=_UI_COOKIE, value=v)")

# ---- shadow.jsonl has no writer in the package
def names_shadow(tree, path): return mentions(tree, "shadow.jsonl")
got = [rel for rel, tree in PACKAGE if not rel.endswith("/groundskeeper.py") and names_shadow(tree, rel)]
check("shadow.jsonl has no writer in the package: no module but the groundskeeper names it (only the test harness tests/shadow_harness.py writes it)", not got, got)
planted(names_shadow, "stackshot/service/fake.py", "open(f'{x}/shadow.jsonl', 'a')", "P = 'shadow.jsonl'")

# ---- the tool's limit file and sign-in state: no code of this repo reads them. When one does, it must compare lane words by lanes.code, and this rule is edited with it
def names_lane_state(tree, path): return sorted(s for s in literals(tree) if re.search(r"lane-signin|salamander-limit|limit_file|\.seen$", s))
repo = [f.relative_to(STACK).as_posix() for f in STACK.rglob("*.py") if not {".git", ".claude", ".venv", "tests", "__pycache__"} & set(f.relative_to(STACK).parts)]
got = [(rel, s) for rel in sorted(repo) for s in names_lane_state(*graph(rel))]
check("no code of the repo names the limit file or the sign-in state", len(repo) > 20 and not got, (len(repo), got))
planted(names_lane_state, "stackshot/service/fake.py", "p = f'{x}/lane-signin.json'", "d['limit_file']", "p = base + '.seen'")

# ---- the relay's refusals: each is a `Refused` with a kind of its own
tree = parse("stackshot/service/messaging.py")
def bare_refusals(tree): return [n.lineno for n in ast.walk(tree) if isinstance(n, ast.Raise) and isinstance(n.exc, ast.Call) and getattr(n.exc.func, "attr", getattr(n.exc.func, "id", None)) == "ToolError"]
got = bare_refusals(tree)
check("every refusal site of the relay is a `Refused`: no bare ToolError is raised in service/messaging.py", not got, got)
kinds = [c.args[0].value for n in ast.walk(tree) if isinstance(n, (ast.Raise, ast.Return)) for c in [n.exc if isinstance(n, ast.Raise) else n.value]
         if isinstance(c, ast.Call) and getattr(c.func, "id", None) == "Refused" and c.args and isinstance(c.args[0], ast.Constant)]
check("... and no two sites share a kind", len(kinds) == len(set(kinds)) and len(kinds) >= 23, kinds)

# ---- the item words are imported by the renderers and import none of them back
def reads_text(tree, path): return imports_any(tree, path, ("stackshot.web.ui.render_text",))
got = reads_text(*graph("stackshot/web/ui/item_words.py"))
check("ui/item_words.py does not import ui/render_text.py", not got, got)
planted(reads_text, "stackshot/web/ui/item_words.py", "import stackshot.web.ui.render_text", "from stackshot.web.ui import render_text", "from . import render_text",
        "def f():\n    from .render_text import esc", "importlib.import_module('stackshot.web.ui.render_text')")

# ---- the recycle pass asks the board's own tests whether an item waits on a recycle
called = lambda path: {ast.unparse(c.func) for c in calls(parse(path), "rmod_recycle_due", "rmod_held_only_for_recycle", "recycle_due", "held_only_for_recycle")}
got = called("stackshot/service/recycle.py")
check("service/recycle.py asks the two tests the wiring hands it", {"_hooks().rmod_recycle_due", "_hooks().rmod_held_only_for_recycle"} <= got, got)
got = called("stackshot/web/wiring.py")
check("... and the wiring hands it the board's own two", {"_rmod.recycle_due", "_rmod.held_only_for_recycle"} <= got, got)

# ---- the project-activity read only reads
def writes_in(tree):
    code = ast.Module(body=[n for n in tree.body if not (isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant))], type_ignores=[])
    return re.findall(r"\b(?:_writes|save\(|\.record\(|record_auto|publish|subprocess|\.write_text|write_bytes|os\.replace|open\([^)]*[\"']w)", ast.unparse(code))
got = writes_in(parse("stackshot/service/project_activity.py"))
check("service/project_activity.py only reads: no save, no routing record, no publish, no push, no subprocess", not got, got)
for source in ("_writes.save(x)", "store.record(x)", "import subprocess", "p.write_text('a')", "open(p, 'w')", "os.replace(a, b)"):
    check(f"a write is caught: {source!r}", bool(writes_in(ast.parse(source))), source)

# ---- the module's own words
got = says(["stackshot/core/config.py"], ("its author's write is, whole, one plain sentence",))
check("core/config.py's help of [ask] leaves says the same as the docs", got, got)
WORDS = ("does not compare the quote with the step's words", "accepted trade-off")
got = says(["stackshot/service/step_settle.py"], WORDS)
check("service/step_settle.py says the server does not compare the quote with the step's words, and that it is the accepted trade-off", [w for _, w in got] == sorted(WORDS), got)
texts = strings(parse("stackshot/service/project_activity.py"))
got = [w for s in texts for w in re.findall(r"(?i)\bhp-\w+|\bsala\b|salamander|\bboard#\d+", s)]
check("service/project_activity.py's text names no machine and no fleet tool by product name", texts and not got, got)
check("service/project_activity.py's text has no Hangul", not any(re.search(r"[\u1100-\u11ff\u3130-\u318f\uac00-\ud7af]", s) for s in texts))

# ---- the config's help of [ask] leaves no longer says what the docs dropped
got = says(["stackshot/core/config.py"], ("the record shows it moot",))
check("core/config.py no longer says 'the record shows it moot'", not got, got)

# ---- a notice line is never built straight off a raw tagged subject (a stderr debug print is a developer's line, not a notice)
NOTICE_SITES = {
    "stackshot/service/telling.py": ('item', 'it', 'closed'),
    "stackshot/service/wakes.py": ('it',),
    "stackshot/service/handoff.py": ('item',),
    "stackshot/service/handoff_cold.py": ('item',),
    "stackshot/service/ladder.py": ('item',),
    "stackshot/service/stall.py": ('item',),
    "stackshot/service/watching.py": ('it',),
    "stackshot/service/audit_ticks.py": ('items[gid]',),
    "stackshot/service/pane_recovery.py": ('item',),
    "stackshot/service/github_events.py": ('item',),
    "stackshot/service/event_waits.py": ('it',),
}
def raw_subjects(tree, path):
    debug = {id(n) for p in calls(tree, "print") if any(k.arg == "file" and ast.unparse(k.value) == "sys.stderr" for k in p.keywords) for n in ast.walk(p)}
    reads = [ast.unparse(c) for c in calls(tree, "get") if id(c) not in debug]
    return [want for want in NOTICE_SITES.get(path, ()) if any(f"{want}.get('subject')" in r for r in reads)]
for rel in NOTICE_SITES:
    got = raw_subjects(*graph(rel))
    check(f"{rel} never builds a notice line straight off a raw tagged subject", not got, got)
planted(raw_subjects, "stackshot/service/telling.py", "f'{item.get(\"subject\")}'", "x = closed.get('subject')")

print(("ok" if not fails else "FAILED") + f": importer rules scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush()
sys.exit(1 if fails else 0)
