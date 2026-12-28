"""Scenario test for what single modules may import: the import graph read with the ast module, no import is executed, no server, no network.

tests/layers_scenario.py holds the direction between the layers of the whole package. This suite holds the narrower rules of one module or a few: what a module
must never import, the exact list another may, and where its imports are written. A module that moves changes its path here and in no behavior suite.
An import counts in every form: `import a.b`, `from a import b` (read as a.b), a relative one (resolved), and a literal __import__ or import_module.
Not seen: an import whose argument is not a literal string, and a name reached by attribute from a module that imported it.

    tests/run-suite import_rules  -> exit 0 / 1"""
import ast, os, pathlib, sys
STACK = pathlib.Path(__file__).resolve().parent.parent
fails = []; ran = []
def check(name, ok, detail=""):
    ran.append(name)
    if not ok: fails.append(name); print(f"FAIL {name}\n     {str(detail)[:900]}")


def imports(tree, path):
    """[(dotted name, the module of its statement, inside a function)] for every import in a module's tree; path is relative to the checkout.
    `from a import b` gives the name a.b and the statement's module a; `import a.b` gives a.b for both."""
    package = list(pathlib.PurePosixPath(path).parent.parts)
    in_function = {id(n) for fn in ast.walk(tree) if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)) for n in ast.walk(fn)}
    out = []
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            found = [(a.name, a.name) for a in n.names]
        elif isinstance(n, ast.ImportFrom):
            base = ".".join(package[:len(package) - (n.level - 1)] + ([n.module] if n.module else [])) if n.level else n.module
            found = [(f"{base}.{a.name}", base) for a in n.names]
        elif isinstance(n, ast.Call) and n.args and isinstance(n.args[0], ast.Constant) and isinstance(n.args[0].value, str) \
                and (getattr(n.func, "id", None) in ("__import__", "import_module") or getattr(n.func, "attr", None) == "import_module"):
            found = [(n.args[0].value, n.args[0].value)]
        else:
            continue
        out += [(name, module, id(n) in in_function) for name, module in found]
    return out


def under(name, roots):
    """the name is one of the roots or sits inside one"""
    return any(name == r or name.startswith(r + ".") for r in roots)


def process_calls(tree):
    """the names of os that start a process, wherever the tree uses one (os is imported for other things, so the import does not tell)"""
    return sorted({n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == "os"
                   and (n.attr in ("system", "popen", "fork", "forkpty") or n.attr.startswith(("spawn", "posix_spawn", "exec")))})


def parse(path):
    return ast.parse((STACK / path).read_text(encoding="utf-8"))


def read(module):
    path = f"stackshot/{module}.py"
    return imports(parse(path), path)


# ---- the reader itself, on a source of its own
fake = ast.parse("import os, a.b as c\nfrom stackshot import web\nfrom . import peer\nfrom ..audit.report import f\n\ndef g():\n    import subprocess\n"
                 "    x = __import__('socket')\n    y = importlib.import_module('http.client')\n    os.system('x'); os.execvp('x', []); os.path.join('a')\n")
got = imports(fake, "stackshot/service/fake.py")
check("the reader gives every import form its full name", sorted(n for n, _, _ in got) == sorted(
      ["os", "a.b", "stackshot.web", "stackshot.service.peer", "stackshot.audit.report.f", "subprocess", "socket", "http.client"]), got)
check("... and marks the ones inside a function", sorted(n for n, _, nested in got if nested) == ["http.client", "socket", "subprocess"], got)
check("... and finds the os calls that start a process, not the other uses of os", process_calls(fake) == ["execvp", "system"], process_calls(fake))
check("a name counts under a root only at a dot", under("stackshot.web.page", ("stackshot.web",)) and not under("stackshot.webhook", ("stackshot.web",)))

# ---- imports are written at the top
for module in ("service/gates", "service/telling"):
    nested = [n for n, _, inside in read(module) if inside]
    check(f"{module}.py imports nothing inside a function: every import is at the top", not nested, nested)

# ---- the modules moved out of service/update.py never import it back
for module in ("service/update_hooks", "service/update_close", "service/update_waits", "service/update_notes", "service/update_reply_notes", "service/update_input", "service/update_attached", "service/update_ask_checks", "service/update_tell", "service/update_wait_store"):
    bad = [n for n, _, _ in read(module) if under(n, ("stackshot.service.update",))]
    check(f"{module}.py never imports service/update.py, which imports it", not bad, bad)

# ---- the page renderers read the `/` shell's addresses from my_boards_links, never the module that draws that page with them
bad = sorted((path.name, n) for path in (STACK / "stackshot/web/ui").glob("*.py") for n, _, _ in read(f"web/ui/{path.stem}")
             if under(n, ("stackshot.web.routes.my_boards",)))
check("no module of web/ui/ imports web/routes/my_boards.py, which draws with them", not bad, bad)

# ---- the groundskeeper pass runs no model and starts no process
found = {n for n, _, _ in read("anchors/groundskeeper")}
bad = sorted(n for n in found if under(n, ("subprocess", "urllib", "http", "requests", "anthropic", "shlex", "socket", "stackshot.audit",
                                           "stackshot.router.router", "stackshot.router.router_live", "stackshot.service")))
check("anchors/groundskeeper.py imports no process or model client: no subprocess, no http client, no router, audit or service module", not bad, bad)
own = sorted(n for n in found if under(n, ("stackshot",)))
check("... and of the package only the sweep, the anchors store, the core, the registry and the routing log",
      own == ["stackshot.anchors.anchor_sweep", "stackshot.anchors.anchors", "stackshot.core.config", "stackshot.core.readonly", "stackshot.core.xlock",
              "stackshot.fleet.inbox", "stackshot.fleet.sessions_registry", "stackshot.router.routing"], own)

# ---- readers that start no process and open no connection
for module in ("audit/agent_state", "audit/subagent_tie", "service/agent_state"):
    bad = [n for n, _, _ in read(module) if under(n, ("subprocess", "socket", "paramiko", "pty"))] + [f"os.{c}" for c in process_calls(parse(f"stackshot/{module}.py"))]
    check(f"{module}.py imports no process, socket or ssh module and starts no process through os", not bad, bad)
for module in ("service/machines_list", "service/machines_panel"):
    bad = [n for n, _, _ in read(module) if under(n, ("subprocess", "socket", "urllib", "http", "requests", "paramiko"))]
    check(f"{module}.py imports no process, socket or network module", not bad, bad)

# ---- what a module may import
top = sorted({n for n, _, inside in read("web/minute") if not inside and under(n, ("stackshot",))})
check("web/minute.py imports of the package, at the top, only paths and core: the server is imported inside `run`, after the refusals, so a refused start touches nothing",
      top and all(under(n, ("stackshot.paths", "stackshot.core")) for n in top), top)
found = sorted(n for n, _, _ in read("web/ui/colortool"))
check("web/ui/colortool.py imports only json, pathlib, the package's path helper and the board's address helper (ui.under)",
      found == ["json", "pathlib.Path", "stackshot.paths", "stackshot.web.ui.under"], found)
found = sorted({module for _, module, _ in read("audit/busy_hold")})
check("audit/busy_hold.py reads nothing from GitHub and starts no process: it imports only the audit's own readers, the model helpers, the config and the standard library's re",
      found == ["__future__", "re", "stackshot.audit", "stackshot.core", "stackshot.model", "typing"], found)

print(("ok" if not fails else "FAILED") + f": import rules scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush()
sys.exit(1 if fails else 0)
