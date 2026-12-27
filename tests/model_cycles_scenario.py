"""Scenario test: the modules of stackshot/model/ depend on each other in one direction only. The import graph is read with the ast module, function-body imports included;
no import is executed, no server, no network. Only imports of one model module by another are edges: a path that leaves model/ and comes back is not seen here.

Run: tests/run-suite model_cycles"""
import ast
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
fails: list = []
ran: list = []


def check(name, ok, detail=""):
    ran.append(name)
    if not ok:
        fails.append(name)
        print(f"FAIL {name}: {detail}")


PKG = "stackshot.model"


def imports_of(source, names):
    """The model modules (of `names`) that this source of a model module imports, anywhere in it."""
    out = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            out.update(a.name[len(PKG) + 1:].split(".")[0] for a in node.names if a.name.startswith(PKG + "."))
        elif isinstance(node, ast.ImportFrom):
            base = ".".join(x for x in (PKG if node.level == 1 else "stackshot" if node.level == 2 else "", node.module or "") if x)
            if base == PKG:
                out.update(a.name for a in node.names)
            elif base.startswith(PKG + "."):
                out.add(base[len(PKG) + 1:].split(".")[0])
    return out & names


def cycle(graph):
    """One import cycle of the graph as a list of modules (first == last), or [] when there is none."""
    done: set = set()

    def walk(at, path):
        if at in path:
            return path[path.index(at):] + [at]
        if at in done:
            return []
        for to in sorted(graph[at] - {at}):
            found = walk(to, path + [at])
            if found:
                return found
        done.add(at)
        return []

    for start in sorted(graph):
        found = walk(start, [])
        if found:
            return found
    return []


files = {p.stem: p for p in (ROOT / "stackshot" / "model").glob("*.py") if p.stem != "__init__"}
graph = {m: imports_of(p.read_text(encoding="utf-8"), set(files)) for m, p in files.items()}

FORMS = {"a", "b", "c"}
check("the reader sees every form of a sibling import",
      imports_of("from stackshot.model import a as _a\ndef f():\n    from .b import x\nimport stackshot.model.c\nfrom stackshot.core import a\n", FORMS) == FORMS)
check("a planted cycle is found, a chain is not",
      cycle({"a": {"b"}, "b": {"c"}, "c": {"a"}}) == ["a", "b", "c", "a"] and cycle({"a": {"b", "c"}, "b": {"c"}, "c": set()}) == [])
check("model/ has modules that import each other's names (the reader is not empty)", sum(map(len, graph.values())) > 20, sum(map(len, graph.values())))
found = cycle(graph)
check("no import cycle among the modules of stackshot/model/", not found, " -> ".join(found))

print(("ok" if not fails else "FAILED") + f": model_cycles scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else ""))
sys.exit(1 if fails else 0)
