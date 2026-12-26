#!/usr/bin/env python3
"""Does the fleet client still start on the oldest Python it promises (3.11), with the standard library alone, on Linux and Windows?

    python -I -S tools/client_probe.py

Compiles and imports every module the puller reloads from (puller._walk) and the roots below with theirs, then starts `client.py` with no
argument and `puller.py --list`, each in an empty home folder. tests.yml runs it (job `client-probe`).

A module that is reached only through an import inside a function may be the server's side of a guarded call, and need a package or a
Unix module a client machine does not have: that failure is printed and let through. Every module reached by module-level imports must import."""
import ast
import importlib
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
EXTRA = ("stackshot.projects.pages", "stackshot.fleet.connectors", "stackshot.fleet.job_drift", "stackshot.fleet.push")
UNIX_ONLY = ("fcntl", "grp", "pwd", "resource", "termios")


def exists(name):
    return os.path.isfile(os.path.join(ROOT, name))


def read(name):
    try:
        with open(os.path.join(ROOT, name), encoding="utf-8") as f:
            return f.read()
    except (OSError, ValueError):
        return None


def module(name):
    return name[:-3].replace("/", ".").removesuffix(".__init__")


class Outer(ast.NodeTransformer):
    """a module without the bodies of its functions: what importing it imports"""
    def visit_FunctionDef(self, node):
        node.body = [ast.Pass()]
        return node

    visit_AsyncFunctionDef = visit_FunctionDef


def at_import():
    """the files that module-level imports reach from the reload set and EXTRA"""
    from stackshot.fleet import puller
    todo = [*puller._RELOAD_FILES, *(f for d in EXTRA for f in puller._files_of(d, exists))]
    seen = set()
    while todo:
        name = todo.pop(0)
        if name not in seen and exists(name):
            seen.add(name)
            todo += [f for d in puller._imported(Outer().visit(ast.parse(read(name), name))) for f in puller._files_of(d, exists)]
    return seen


def closure():
    """(files, problems): the puller's reload set, then each root of EXTRA with what it imports"""
    from stackshot.fleet import puller
    files, bad = {}, []
    for name, _, problem in puller._walk(read, exists):
        files[name] = None
        if problem:
            bad.append(f"{name}: {problem}")
    todo = [f for d in EXTRA for f in puller._files_of(d, exists)]
    bad += [f"{d}: missing" for d in EXTRA if not exists(d.replace(".", "/") + ".py")]
    while todo:
        name = todo.pop(0)
        if name in files:
            continue
        files[name] = None
        try:
            tree = ast.parse(read(name), name)
            compile(tree, name, "exec")
        except (TypeError, ValueError, SyntaxError) as e:
            bad.append(f"{name}: {type(e).__name__}: {e}")
            continue
        todo += [f for d in sorted(puller._imported(tree)) for f in puller._files_of(d, exists)]
    return list(files), bad


def start(args, want, home):
    """run one client command in an empty home: "" when it exits `want` without a traceback, else what it said"""
    env = {k: v for k, v in os.environ.items() if not k.startswith(("STACKSHOT_", "XDG_"))}
    env.update(HOME=home, USERPROFILE=home, APPDATA=home, LOCALAPPDATA=home)
    r = subprocess.run([sys.executable, "-I", "-S", *args], cwd=home, env=env, capture_output=True, text=True, errors="replace", timeout=60)
    if r.returncode == want and "Traceback" not in r.stderr:
        return ""
    return f"{' '.join(args)}: exit {r.returncode}, wanted {want}\n{r.stdout[-2000:]}{r.stderr[-4000:]}"


def main():
    files, bad = closure()
    needed = set() if bad else at_import()   # a file that does not compile is already the finding
    for name in files:
        try:
            importlib.import_module(module(name))
        except Exception as e:  # noqa: BLE001  any failure to import is the finding
            missing = (e.name or "").split(".")[0] if isinstance(e, ModuleNotFoundError) else ""
            if name not in needed and missing and missing != "stackshot" and (missing in UNIX_ONLY or missing not in sys.stdlib_module_names):
                print(f"note: {module(name)} needs {missing}, and only a function imports it", flush=True)
                continue
            bad.append(f"import {module(name)}: {type(e).__name__}: {e}")
    with tempfile.TemporaryDirectory() as home:
        fleet = os.path.join(ROOT, "stackshot", "fleet")
        for args, want in (([os.path.join(fleet, "client.py")], 1),   # no argument: the usage line
                           ([os.path.join(fleet, "puller.py"), "--list", "--registry", home], 0)):
            bad += [p for p in [start(args, want, home)] if p]
    for p in bad:
        print(f"FAIL {p}", flush=True)
    print(f"client probe: Python {sys.version.split()[0]} on {sys.platform}, {len(files)} modules, {len(bad)} failure(s)")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
