"""Scenario test: every reader of the open steps takes them in the order of their lines in next, or says why the order does not matter. Source only, no server.

A step's number is its slot in the stored list and never moves (done=[n] depends on it), so an open step that an update lists again keeps its slot while a line written after it in next may hold a
lower one: the stored list is not the order the steps were written. `steps.view` returns the list as stored; a reader that takes "the first open step" or draws the open steps one by one from it reads
them in slot order and shows or acts on a different step than next, the page and `get` show first (the real case: an update sent A B C D, D already open in an old slot, and the home page's Your step
block, the audit and the pickup read D first). The one way to read the open steps in order is `steps.open_in_line_order` (or `steps.open_order` when the position is needed too).

This test reads the code of the server (stackshot/**/*.py and tools/*.py), finds every place that walks the open steps of a `view`, `view_rows` or `member_rows` result (a comprehension or a loop over it that
tests for an open step, directly or through a name bound to the result), and fails for one that is neither wrapped in open_in_line_order / open_order nor listed below as order-free. A new reader is therefore
a decision: use the helper, or add it to ORDER_FREE with the reason the order does not change what it does.

    tests/run-suite step_order_readers      → exit 0 / 1"""
import ast, os, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = ("stackshot", "tools")
WALKERS = {"view", "view_rows", "member_rows"}
ORDERED = {"open_in_line_order", "open_order"}
# Consumers that do not depend on the order of what they are given (a test for any/all, a count, a set, a sort of their own).
FREE_CALLS = {"any", "all", "sum", "len", "set", "frozenset", "min", "max", "sorted", "Counter"}
# file:function -> why the order does not matter there. Everything else that walks the open steps of a view uses the helper.
ORDER_FREE: dict[str, str] = {
    "stackshot/service/migrations.py:_close_marks_pass": "a closed item's list as stored: the positions it marks are all of them",
    "stackshot/service/merge_progress.py:_merge_tied": "the words of the open steps' tags joined as a bag to search for a pull request number",
    "stackshot/service/wait_gates.py:_machine_note": "the open steps' words searched as a bag for a machine name",
    "stackshot/service/wait_gates.py:_front_step_move": "finds one step by its exact text",
    "stackshot/service/proofs.py:proof_item": "the open positions are tested one by one, and every one that proves is taken",
    "stackshot/service/item_sync.py:_itemsync_step_write": "(position, key) pairs looked up by key, and counted",
    "stackshot/service/step_settle.py:settle": "finds one step by its first line",
    "stackshot/service/terminal_prompt.py:_terminal_open": "marks every open line that is a terminal question",
    "stackshot/service/update.py:update_unlocked": "collects the steps a call marks by their text, a set of marks",
    "stackshot/service/released.py:sweep_released": "the open steps' text scanned as a bag for references",
    "stackshot/audit/audit_run.py:suspects": "findings collected over every open step, and a test that some step is his",
    "stackshot/audit/audit_run.py:already_satisfied": "a test that some step cites an item",
    "stackshot/audit/busy_hold.py:work_prs": "a set of numbers",
    "stackshot/web/ui/releasing.py:step_prs": "a set of numbers",
    "stackshot/tools/page_agent_report.py:workers": "a set of names",
    "stackshot/waits/wait_end.py:item_gaps": "counts the open steps",
    "stackshot/waits/wait_loop.py:reads": "a bag of words the open steps wait on",
    "tools/scrub_step.py:line_table": "aligned with the stored list by position, on purpose",
}

fails: list[str] = []


def check(name: str, ok: bool, got: object = None) -> None:
    if not ok:
        fails.append(name)
        print(f"FAIL {name}" + (f": {str(got)[:30000]}" if got is not None else ""))


def calls_named(node: ast.AST, names: set[str]) -> bool:
    return any(isinstance(n, ast.Call) and (getattr(n.func, "attr", None) in names or getattr(n.func, "id", None) in names) for n in ast.walk(node))


def names_in(node: ast.AST) -> set[str]:
    return {n.id for n in ast.walk(node) if isinstance(n, ast.Name)}


def mentions_open(node: ast.AST) -> bool:
    for n in ast.walk(node):
        if isinstance(n, ast.Name) and n.id == "OPEN":
            return True
        if isinstance(n, ast.Attribute) and n.attr == "OPEN":
            return True
        if isinstance(n, ast.Constant) and n.value == "open":
            return True
    return False


def functions(tree: ast.AST):
    for n in ast.walk(tree):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            yield n


def sites(path: str) -> list[tuple[str, int]]:
    """(function name, line) of each walk of the open steps of a view result that is not ordered."""
    try:
        tree = ast.parse(open(path, encoding="utf-8").read())
    except SyntaxError:
        return []
    found: list[tuple[str, int]] = []
    for fn in functions(tree):
        bound: set[str] = set()
        for n in ast.walk(fn):
            if isinstance(n, ast.Assign) and calls_named(n.value, WALKERS) and not calls_named(n.value, ORDERED):
                for t in n.targets:
                    bound |= names_in(t) if isinstance(t, ast.Tuple) else ({t.id} if isinstance(t, ast.Name) else set())
        parents: dict[int, ast.AST] = {}
        for p in ast.walk(fn):
            for c in ast.iter_child_nodes(p):
                parents[id(c)] = p
        for n in ast.walk(fn):
            if isinstance(n, (ast.ListComp, ast.GeneratorExp)):
                gens = n.generators
                body: ast.AST = n
            elif isinstance(n, ast.For):
                gens = [n]
                body = n
            else:
                continue
            for g in gens:
                it = g.iter
                walks = (calls_named(it, WALKERS) or bool(names_in(it) & bound)) and not calls_named(it, ORDERED)
                if not walks:
                    continue
                if isinstance(n, ast.For):
                    open_test = mentions_open(n)
                else:
                    open_test = any(mentions_open(i) for i in g.ifs) or mentions_open(n.elt)
                if not open_test:
                    continue
                par = parents.get(id(n))
                if isinstance(n, ast.GeneratorExp) and isinstance(par, ast.Call) and getattr(par.func, "id", getattr(par.func, "attr", None)) in FREE_CALLS:
                    continue
                found.append((fn.name, n.lineno))
    return found


unlisted: list[str] = []
used: set[str] = set()
for top in SRC:
    for dp, _dn, fns in os.walk(os.path.join(ROOT, top)):
        for f in fns:
            if not f.endswith(".py"):
                continue
            path = os.path.join(dp, f)
            rel = os.path.relpath(path, ROOT)
            if rel == os.path.join("stackshot", "model", "steps.py"):
                continue
            for fname, line in sites(path):
                k = f"{rel}:{fname}"
                if k in ORDER_FREE:
                    used.add(k)
                else:
                    unlisted.append(f"{rel}:{line} in {fname}")
check("every walk of the open steps of a checklist view is in the order of their lines (steps.open_in_line_order) or listed as order-free with its reason",
      not unlisted, "\n  " + "\n  ".join(unlisted))
check("every order-free entry still names a walk of the open steps (a stale entry is removed)", set(ORDER_FREE) <= used, sorted(set(ORDER_FREE) - used))

# the detector itself: a walk of the stored list is found, a walk through the helper is not
src_bad = "def f(meta):\n    return [s for s in _steps.view(meta) if s['status'] == _steps.OPEN][0]\n"
src_bound = "def f(meta):\n    cl = _steps.view(meta)\n    for s in cl:\n        if s['status'] == _steps.OPEN:\n            return s\n"
src_good = "def f(meta):\n    return [s for s in _steps.open_in_line_order(_steps.view(meta))][0]\n"
src_free = "def f(meta):\n    return any(s['status'] == _steps.OPEN for s in _steps.view(meta))\n"
import tempfile
with tempfile.TemporaryDirectory(prefix="steporder-") as d:
    res = {}
    for name, src in (("bad", src_bad), ("bound", src_bound), ("good", src_good), ("free", src_free)):
        p = os.path.join(d, name + ".py")
        open(p, "w").write(src)
        res[name] = sites(p)
check("the scan finds a comprehension over view that tests for open", bool(res["bad"]), res)
check("the scan finds a loop over a name bound to view", bool(res["bound"]), res)
check("the scan passes a walk through open_in_line_order", not res["good"], res)
check("the scan passes any(...) over view", not res["free"], res)

print(("ok" if not fails else "FAILED") + f": step order readers scenario, {4 + 2} checks" + (f", {len(fails)} failed" if fails else ""))
sys.stdout.flush()
os._exit(1 if fails else 0)
