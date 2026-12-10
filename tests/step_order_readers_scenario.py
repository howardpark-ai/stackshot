"""Scenario test: every reader of the open steps takes them in the order of their lines in next, or says why the order does not matter. Source only, no server.

A step's number is its slot in the stored list and never moves (done=[n] depends on it), so an open step that an update lists again keeps its slot while a line written after it in next may hold a
lower one: the stored list is not the order the steps were written. `steps.view` returns the list as stored; a reader that takes "the first open step", draws the open steps one by one, or asks which open
steps stand before another by stored position reads them in slot order and shows or acts on a different step than next, the page and `get` show first (the real case: an update sent A B C D, D already open
in an old slot, and the home page's Your step block, the audit and the pickup read D first). The one way to read the open steps in order is `steps.open_in_line_order` (or `steps.open_order` when the
position is needed too).

This test reads the code of the server (stackshot/**/*.py and tools/*.py) and finds, in every function, what reads a checklist by stored position:
  * a comprehension, loop or filter(lambda ...) over a checklist (the result of view, view_rows, member_rows, with_lines; a name or an attribute such as self.cl bound from one; a parameter named like one (view, steps, cl,
    checklist); or, whatever the parameter is called, one whose elements the function reads the status of and tests against OPEN / DONE / DROPPED, or hands to a steps function (open_order, apply, carry ...)) that tests the status of each step (== OPEN, != DONE and
    != DROPPED, `in` a set: any test that is not `== DONE` or `== DROPPED` alone) or compares the index it gets from enumerate;
  * a slice or an index of a checklist by a position that did not come from open_order (steps[:i], steps[i], steps[0], steps_old[j], self.cl[0], _steps.view(meta)[0]);
  * and the same inside any / all / sum / len / set / min / max / sorted when the walk carries a position (a slice, or the index of enumerate used); `next(...)` over open steps is always a "first open step".
A walk through open_in_line_order / open_order, and an index that came from open_order, is the answer. Anything else is a decision: use the helper, or list it in ORDER_FREE with how many such places the
function holds and why the order does not change what it does. A function whose count differs (a second walk added to a listed function) fails.

    tests/run-suite step_order_readers      → exit 0 / 1"""
import ast, os, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = ("stackshot", "tools")
WALKERS = {"view", "view_rows", "member_rows", "with_lines"}      # calls that give a checklist as stored (view's open steps also carry their line)
ORDERED = {"open_in_line_order", "open_order"}
POSITIONS = ORDERED | {"_open", "_same"}      # calls whose result is positions in line order (owner_steps: the open lines of his, found through open_order)
PARAMS = {"view", "steps", "cl", "checklist"}      # a parameter named like one is a checklist
STEP_FUNCS = ORDERED | {"with_lines", "carry", "drawn_order"}      # a parameter handed to one of these is a checklist, whatever it is called
STEP_FUNCS_OF_MODULE = {"resolve", "apply", "changes"}      # …and to these when they are called as the steps module's (steps.resolve), their names being common
STEPS_NAMES: set[str] = set()      # the names the file being read gives the steps module (import ... steps as _steps); set by sites() for each file
STEPS_FILE = [False]      # the file being read is the steps module itself
STEP_CONSTS = {"OPEN", "DONE", "DROPPED"}
# Consumers that do not depend on the order of what they are given (a test for any/all, a count, a set, a sort of their own), unless the walk carries a position.
FREE_CALLS = {"any", "all", "sum", "len", "set", "frozenset", "min", "max", "sorted", "Counter"}
# file:function -> (how many places in it read a checklist by stored position, why the order does not matter there). Everything else uses the helper.
ORDER_FREE: dict[str, tuple[int, str]] = {
    "stackshot/web/ui/panel_timeline.py:rows": (1, "takes the finished steps and the decisions only, from the list drawn_order sorted by when they were marked; an open step is never a row"),
    # a bag, a set, a count or a lookup by text: what is found does not depend on which open step comes first
    "stackshot/service/merge_progress.py:_merge_tied": (1, "the words of the open steps' tags joined as a bag to search for a pull request number"),
    "stackshot/service/item_sync.py:_itemsync_step_write": (1, "(position, key) pairs looked up by key, and counted"),
    "stackshot/service/wait_gates.py:_machine_note": (1, "the open steps' words searched as a bag for a machine name"),
    "stackshot/service/wait_gates.py:_front_step_move": (1, "checks that no other open step reads the same as the new words (any): the step itself is found through open_order"),
    "stackshot/model/step_ledger.py:_reads": (1, "checks with all() that view reads each step with the line it names: every step is tested, in no order"),
    "stackshot/service/step_settle.py:settle": (1, "finds one step by its first line"),
    "stackshot/service/terminal_prompt.py:_terminal_open": (1, "marks every open line that is a terminal question"),
    "stackshot/service/released.py:sweep_released": (1, "the open steps' text scanned as a bag for references"),
    "stackshot/service/proofs.py:proof_events": (1, "builds a set of (kind, number, key) the open steps wait on"),
    "stackshot/audit/audit_run.py:already_satisfied": (1, "a test that some step cites an item"),
    "stackshot/audit/busy_hold.py:work_prs": (1, "a set of numbers"),
    "stackshot/web/ui/releasing.py:step_prs": (1, "a set of numbers"),
    "stackshot/tools/page_agent_report.py:workers": (1, "a set of names"),
    "stackshot/waits/wait_end.py:item_gaps": (1, "counts the open steps"),
    "stackshot/service/gates.py:_open_step_keys": (1, "the keys of the open steps of the old and the new list are compared as stored: the slots of a list never reorder, so a different list means a step was done, dropped or added"),
    # a step taken by the number a caller gave: the number is the stored slot, which is what it names
    "stackshot/service/update.py:update_unlocked": (16, "each place indexes the stored list by a number the call gave (done, dropped, reword, a resolved reference) or by a key, or collects keys and marks as a set"),
    "stackshot/service/update_notes.py:_server_step_reworded": (2, "the step of a `reword` reference, resolved by its number"),
    "stackshot/service/proofs.py:step_proof_set": (2, "the steps of a step_proof reference, resolved by number or first line"),
    "stackshot/audit/audit_checks.py:check_step_handover": (1, "the number proof_gaps gave, which is the slot the message prints"),
    "stackshot/audit/audit_checks.py:covered_lines": (1, "the number a gap holds (its slot)"),
    "stackshot/service/migrations.py:_close_marks_pass": (2, "a closed item's list as stored: the positions it marks are all of them, and the slot is what is printed"),
    "stackshot/service/gates.py:gate_close_steps": (2, "the positions others_open gave, which are in the order of the lines in next, printed with their slots"),
    "tools/scrub_step.py:line_table": (1, "aligned with the stored list by position, on purpose"),
    # positions in a caller's order: the caller passes them in line order, and the callee marks, joins or stores each one
    "stackshot/model/owner_steps.py:_mark": (3, "marks the positions it is given, each in place: the order of marking changes nothing"),
    "stackshot/service/proofs.py:proof_hits": (3, "walks the positions the caller gives (proof_item: open_order) and fills a dict keyed by position"),
    "stackshot/service/step_settle.py:_quoted": (1, "quotes the positions it is given, which _leading took in line order"),
    # the first step the route filed, on purpose: the oldest stored line, written before the item kept records
    "stackshot/model/owner_steps.py:route_line": (1, "the first line stored, filed by the route before the item kept records of it: the oldest step on purpose"),
    "stackshot/service/item_sync.py:_itemsync_record": (1, "the first line stored, filed by the route before the item kept records of it: the oldest step on purpose"),
    # the enumerate index is the stored position open_before takes (it reads the line order itself)
    "stackshot/audit/front_step.py:month_count": (1, "i is the stored position open_before takes; it counts the steps before it in line order itself"),
    "stackshot/service/gates.py:gate_step_gap": (2, "proof_gaps reads the open steps in line order and gives the numbers (slots) of the steps it names; the step at a number is looked up by it"),
    # steps.py itself: the helpers that make the order, and the walks that map or look up every step in place
    "stackshot/model/steps.py:open_order": (3, "the helper itself: picks the open positions of the list given and sorts them by their lines"),
    "stackshot/model/steps.py:drawn_order": (2, "the order the page draws is made here: done and dropped by when they were marked, the open ones sorted by their lines"),
    "stackshot/model/steps.py:_line_up": (1, "makes the line positions: matches the open steps it is given (view_rows passes them as stored, the lines not yet known; apply passes them in line order) to the lines of next by their words, each line once"),
    "stackshot/model/steps.py:mark_open": (1, "marks every open step in place; the list keeps its order"),
    "stackshot/model/steps.py:stored": (1, "writes every step in its stored form in place; the list keeps its order"),
    "stackshot/model/steps.py:numbered": (1, "the done or dropped steps (only != open) in stored order as `get` lists them; the open ones take open_order on the line above"),
    "stackshot/model/steps.py:resolve_reword": (1, "the step at the number resolve gave, which is its slot"),
    "stackshot/model/steps.py:apply": (1, "the status lines of the open steps, kept by the step's words: a lookup, not a first or a next"),
    "stackshot/model/steps.py:changes": (3, "pairs each step before and after the write by its slot (a stored list never reorders) and lists the marks the way History does, in stored order"),
    "stackshot/model/steps.py:_by_place": (1, "`lines` is the positions of the steps that have a line, already sorted by their lines: the steps are read in line order there"),
    "stackshot/model/steps.py:_said": (4, "the steps with a line are read sorted by their lines; the walk back over the steps above is over the closed ones, which have no line and stand where they were stored"),
    "stackshot/model/steps.py:settle_members": (8, "settles each bare step in place by its own position, and finds what stood before by the step's words and status: nothing picks a first or a next"),
    "stackshot/model/steps.py:take": (1, "finds what stood before by the step's words: a lookup by words"),
    # a step taken by the number the plan or the call holds
    "stackshot/model/owner_steps.py:refuse_done": (5, "indexes the list by the numbers `done` gave, in the order the call gave them, and prints the number the call used"),
    "stackshot/service/wait_fixes.py:_wait_end_fix": (1, "the step at the number the plan holds (its slot), checked against the hash of its text"),
    # not a checklist
    "stackshot/service/handoff.py:handoff_exec": (1, "`steps` there is the plan of a hand-off run, not a checklist"),
    "stackshot/audit/audit_run.py:prompt": (1, "the last 14 stored steps of any status as history for a prompt, not the open steps"),
    "stackshot/web/ui/render_panel.py:panel_blocks": (2, "`view` there is the machine list, not a checklist"),
    "stackshot/fleet/retired_recipient.py:_sender_session": (1, "`view` there is the session index, not a checklist"),
    "stackshot/projects/pages.py:agent_listed": (2, "`view` there is a project's registry record, not a checklist"),
    "stackshot/projects/project_archive.py:verdict_record": (4, "`view` there is a project's registry record, not a checklist"),
}

fails: list[str] = []
ran: list[str] = []


def check(name: str, ok: bool, got: object = None) -> None:
    ran.append(name)
    if not ok:
        fails.append(name)
        print(f"FAIL {name}" + (f": {str(got)[:30000]}" if got is not None else ""))


def fname_of(f: ast.AST) -> str:
    return getattr(f, "attr", None) or getattr(f, "id", None) or ""


def calls_named(node: ast.AST, names: set[str]) -> bool:
    return any(isinstance(n, ast.Call) and fname_of(n.func) in names for n in ast.walk(node))


def names_in(node: ast.AST) -> set[str]:
    return {n.id for n in ast.walk(node) if isinstance(n, ast.Name)}


def key_of(n: ast.AST) -> str:
    """The name of a Name, or the dotted name of an attribute of one (self.cl); "" for anything else."""
    if isinstance(n, ast.Name):
        return n.id
    if isinstance(n, ast.Attribute) and isinstance(n.value, (ast.Name, ast.Attribute)):
        base = key_of(n.value)
        return f"{base}.{n.attr}" if base else ""
    return ""


def refs_in(node: ast.AST) -> set[str]:
    """The names and dotted attribute names a node reads (names_in, with self.cl as one name)."""
    return {k for n in ast.walk(node) if (k := key_of(n))}


def is_steps_call(n: ast.AST) -> bool:
    """A call of a function that takes a checklist: the helpers of this test's list, or resolve / apply / changes of the steps module."""
    if not isinstance(n, ast.Call):
        return False
    name = fname_of(n.func)
    if name in STEP_FUNCS:
        return True
    return name in STEP_FUNCS_OF_MODULE and ((isinstance(n.func, ast.Attribute) and key_of(n.func.value) in STEPS_NAMES) or (STEPS_FILE[0] and isinstance(n.func, ast.Name)))


def iter_roots(it: ast.AST) -> set[str]:
    """The names a loop or comprehension walks as the thing itself: `p`, `self.p`, `enumerate(p)`, `reversed(p)`, `zip(p, q)`, `p[1:]`; not `p.get(...)`, `p["steps"]` or `f(p)`."""
    if isinstance(it, ast.Call) and fname_of(it.func) in ("enumerate", "reversed", "list", "tuple", "sorted", "zip", "iter", "filter", "map"):
        return set().union(*[iter_roots(a) for a in it.args]) if it.args else set()
    if isinstance(it, ast.Subscript) and isinstance(it.slice, ast.Slice):
        return iter_roots(it.value)
    k = key_of(it)
    return {k} if k else set()


def strong_status(node: ast.AST) -> bool:
    """A status test against the constants of steps (OPEN, DONE, DROPPED, "done", "dropped"): what a step is tested with, an item's own status is not."""
    return any((isinstance(n, ast.Name) and n.id in STEP_CONSTS) or (isinstance(n, ast.Attribute) and n.attr in STEP_CONSTS) or (isinstance(n, ast.Constant) and n.value in ("done", "dropped")) for n in ast.walk(node))


def values_in(node: ast.AST) -> set[str]:
    """The names a node reads as values (not the names of the functions it calls)."""
    funcs = {id(n.func) for n in ast.walk(node) if isinstance(n, ast.Call)}
    return {n.id for n in ast.walk(node) if isinstance(n, ast.Name) and id(n) not in funcs}


def is_status(n: ast.AST) -> bool:
    """x["status"] or x.get("status")."""
    if isinstance(n, ast.Subscript):
        return isinstance(n.slice, ast.Constant) and n.slice.value == "status"
    return isinstance(n, ast.Call) and fname_of(n.func) == "get" and bool(n.args) and isinstance(n.args[0], ast.Constant) and n.args[0].value == "status"


def is_closed_const(n: ast.AST) -> bool:
    return (isinstance(n, ast.Name) and n.id in ("DONE", "DROPPED")) or (isinstance(n, ast.Attribute) and n.attr in ("DONE", "DROPPED")) or (isinstance(n, ast.Constant) and n.value in ("done", "dropped"))


def tests_status(node: ast.AST) -> bool:
    """Does the code test the status of a step as a way to pick the open ones: a mention of OPEN or "open", `!=` / `not in` a closed status, `in` anything, a comparison with a name or a set. `== DONE` alone picks done steps."""
    for n in ast.walk(node):
        if isinstance(n, ast.Name) and n.id == "OPEN":
            return True
        if isinstance(n, ast.Attribute) and n.attr == "OPEN":
            return True
        if isinstance(n, ast.Constant) and n.value == "open":
            return True
        if isinstance(n, ast.Compare) and (is_status(n.left) or any(is_status(c) for c in n.comparators)):
            for op, right in zip(n.ops, n.comparators):
                if isinstance(op, ast.Eq) and (is_closed_const(right) or is_closed_const(n.left)):
                    continue
                return True
    return False


def source_node(n: ast.AST) -> bool:
    """A node that gives a checklist: a call of view / view_rows / member_rows."""
    return isinstance(n, ast.Call) and fname_of(n.func) in WALKERS


def has_source(node: ast.AST) -> bool:
    return any(source_node(n) for n in ast.walk(node)) and not calls_named(node, ORDERED)


def own_nodes(fn: ast.AST):
    """The nodes of a function, not those of the functions defined inside it (they are read on their own)."""
    todo = list(ast.iter_child_nodes(fn))
    while todo:
        n = todo.pop()
        yield n
        if not isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            todo.extend(ast.iter_child_nodes(n))


def targets_of(t: ast.AST) -> set[str]:
    return names_in(t) if isinstance(t, (ast.Tuple, ast.List)) else ({t.id} if isinstance(t, ast.Name) else set())


def status_base(n: ast.AST) -> ast.AST | None:
    """For x["status"] / x.get("status"): x."""
    if not is_status(n):
        return None
    return n.value if isinstance(n, ast.Subscript) else n.func.value      # type: ignore[attr-defined]


def evidenced_params(fn: ast.AST, nodes: list[ast.AST]) -> set[str]:
    """The parameters of a function, whatever they are called, that it treats as a checklist: it reads the status of their elements (a loop variable of a walk over one, or one[i]["status"]) in a function that tests against OPEN / DONE / DROPPED,
    or hands one to a steps function (open_order, apply, carry ...)."""
    a = fn.args      # type: ignore[attr-defined]
    params = [x.arg for x in [*a.posonlyargs, *a.args, *a.kwonlyargs] if x.arg not in PARAMS and x.arg not in ("self", "cls")]
    out: set[str] = set()
    stepped = any(strong_status(n) for n in nodes if isinstance(n, (ast.Compare, ast.Name, ast.Attribute)))
    bases = [b for n in nodes if (b := status_base(n)) is not None]
    for p in params:
        if any(is_steps_call(n) and any(p in iter_roots(x) for x in [*n.args, *[k.value for k in n.keywords]]) for n in nodes):
            out.add(p)
            continue
        walked: set[str] = set()
        for n in nodes:
            if isinstance(n, ast.For) and p in iter_roots(n.iter):
                walked |= targets_of(n.target)
            elif isinstance(n, (ast.ListComp, ast.GeneratorExp, ast.SetComp, ast.DictComp)):
                for g in n.generators:
                    if p in iter_roots(g.iter):
                        walked |= targets_of(g.target)
            elif isinstance(n, ast.Call) and fname_of(n.func) == "filter" and len(n.args) == 2 and isinstance(n.args[0], ast.Lambda) and p in iter_roots(n.args[1]):
                walked |= {x.arg for x in n.args[0].args.args}
        if stepped and any((isinstance(b, ast.Name) and b.id in walked) or (isinstance(b, ast.Subscript) and key_of(b.value) == p) for b in bases):
            out.add(p)
    return out


def analyse(fn: ast.AST, inherited_lists: set[str], inherited_ordered: set[str]) -> tuple[list[int], set[str], set[str]]:
    """(the lines of the places of this function that read a checklist by stored position, its checklist names, its ordered-position names). The names a function inherits from the one it sits in count here."""
    nodes = list(own_nodes(fn))
    lists = set(inherited_lists)
    if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
        a = fn.args
        lists |= {x.arg for x in [*a.posonlyargs, *a.args, *a.kwonlyargs] if x.arg in PARAMS}
        inferred = evidenced_params(fn, nodes)
        lists |= inferred
    else:
        inferred = set()
    ordered = set(inherited_ordered)
    for _ in range(4):      # a name bound from a checklist, or from open_order / a name that holds positions in line order, through any chain of assignments and loops
        for n in nodes:
            if isinstance(n, ast.Assign):
                if has_source(n.value) and not isinstance(n.value, ast.Subscript) and not (isinstance(n.value, ast.Call) and fname_of(n.value.func) == "next"):      # one step taken from a checklist is no checklist
                    for t in n.targets:
                        lists |= targets_of(t)
                if calls_named(n.value, POSITIONS) or names_in(n.value) & ordered:
                    for t in n.targets:
                        ordered |= targets_of(t)
            elif isinstance(n, ast.For):
                if calls_named(n.iter, POSITIONS) or names_in(n.iter) & ordered:
                    ordered |= targets_of(n.target)
            elif isinstance(n, (ast.ListComp, ast.GeneratorExp, ast.SetComp, ast.DictComp)):
                for g in n.generators:
                    if calls_named(g.iter, POSITIONS) or names_in(g.iter) & ordered:
                        ordered |= targets_of(g.target)
    ordered -= lists
    parents: dict[int, ast.AST] = {}
    for p in [fn, *nodes]:
        for c in ast.iter_child_nodes(p):
            parents[id(c)] = p
    found: list[int] = []
    for n in nodes:
        if isinstance(n, (ast.ListComp, ast.GeneratorExp, ast.SetComp, ast.DictComp)):
            gens: list = [(g.iter, g.target) for g in n.generators]
            body = [n.elt if not isinstance(n, ast.DictComp) else n.value, *[i for g in n.generators for i in g.ifs]]
            whole = n
        elif isinstance(n, ast.For):
            gens = [(n.iter, n.target)]
            body = [*n.body]
            whole = n
        elif isinstance(n, ast.Call) and fname_of(n.func) == "filter" and len(n.args) == 2 and isinstance(n.args[0], ast.Lambda):      # filter(lambda s: ..., steps)
            lam = n.args[0]
            gens = [(n.args[1], ast.Name(id=lam.args.args[0].arg if lam.args.args else "_"))]
            body = [lam.body]
            whole = n
        elif isinstance(n, ast.Subscript) and isinstance(n.ctx, ast.Load) and (key_of(n.value) in lists or (isinstance(n.value, ast.Call) and fname_of(n.value.func) in ("view", "with_lines") and not calls_named(n.value, ORDERED))):
            if isinstance(n.slice, ast.Slice) or not (calls_named(n.slice, POSITIONS) or (values_in(n.slice) and values_in(n.slice) <= ordered)):
                found.append(n.lineno)      # a slice or an index of the stored list by a position that did not come from open_order
            continue
        else:
            continue
        for it, target in gens:
            if calls_named(it, ORDERED):
                continue
            walks = has_source(it) or bool(refs_in(it) & (lists - inferred)) or bool(iter_roots(it) & inferred)
            if not walks:
                continue
            idx = ""
            if isinstance(it, ast.Call) and fname_of(it.func) == "enumerate" and isinstance(target, ast.Tuple) and target.elts and isinstance(target.elts[0], ast.Name):
                idx = target.elts[0].id
            used = bool(idx) and any(idx in names_in(b) for b in body)      # the index of enumerate is read
            compared = bool(idx) and any(isinstance(c, (ast.Compare, ast.Subscript)) and idx in names_in(c) for b in body for c in ast.walk(b))
            open_test = any(tests_status(b) for b in body) or (isinstance(n, ast.For) and tests_status(n))
            if open_test and not has_source(it) and not (refs_in(it) & (lists - inferred)):      # a walk over a parameter found by what the function does with it: a test against the step constants decides, not an item's own "open"
                open_test = any(strong_status(b) for b in body) or (isinstance(n, ast.For) and strong_status(n))
            par = parents.get(id(whole))
            free = (isinstance(whole, ast.SetComp) or (isinstance(whole, (ast.GeneratorExp, ast.ListComp)) and isinstance(par, ast.Call) and fname_of(par.func) in FREE_CALLS)) and not used      # a set, or what is handed to a consumer of any order
            if (open_test and not free) or compared or (open_test and used):
                found.append(n.lineno)
                break
    return found, lists, ordered


def sites(path: str) -> dict[str, list[int]]:
    """{function name: how many places in it read a checklist by stored position} for one file (a nested function counts for itself)."""
    try:
        tree = ast.parse(open(path, encoding="utf-8").read())
    except SyntaxError:
        return {}
    out: dict[str, list[int]] = {}
    STEPS_NAMES.clear()
    STEPS_FILE[0] = os.path.basename(path) == "steps.py" and os.path.basename(os.path.dirname(path)) == "model"
    for n in ast.walk(tree):
        if isinstance(n, (ast.Import, ast.ImportFrom)):
            for a in n.names:
                if a.name.split(".")[-1] == "steps":
                    STEPS_NAMES.add(a.asname or a.name.split(".")[-1])
    attrs: set[str] = set()      # self.cl: an attribute bound from a checklist, or named like one, anywhere in the file
    for n in ast.walk(tree):
        if isinstance(n, (ast.Assign, ast.AnnAssign)) and n.value is not None:
            for t in n.targets if isinstance(n, ast.Assign) else [n.target]:
                if isinstance(t, ast.Attribute) and key_of(t) and (t.attr in PARAMS or (has_source(n.value) and not isinstance(n.value, ast.Subscript))):
                    attrs.add(key_of(t))

    def visit(node: ast.AST, lists: set[str], ordered: set[str]) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                n, ls, od = analyse(child, lists, ordered)
                if n:
                    out[child.name] = out.get(child.name, []) + n
                visit(child, ls, od)
            elif isinstance(child, ast.Lambda):
                visit(child, lists, ordered)
            else:
                visit(child, lists, ordered)
    visit(tree, attrs, set())
    return out


def scan_tree() -> tuple[list[str], dict[str, list[int]]]:
    """(the findings not covered by ORDER_FREE, {key: count} of what was found)."""
    unlisted: list[str] = []
    seen: dict[str, list[int]] = {}
    for top in SRC:
        for dp, _dn, fns in os.walk(os.path.join(ROOT, top)):
            for f in fns:
                if not f.endswith(".py"):
                    continue
                path = os.path.join(dp, f)
                rel = os.path.relpath(path, ROOT)
                for fname, n in sites(path).items():
                    k = f"{rel}:{fname}"
                    seen[k] = n
                    if k not in ORDER_FREE or ORDER_FREE[k][0] != len(n):
                        unlisted.append(f"{rel} in {fname}: {len(n)} place(s), lines {n}" + (f", listed for {ORDER_FREE[k][0]}" if k in ORDER_FREE else ""))
    return unlisted, seen


unlisted, seen = scan_tree()
check("every place that reads the open steps of a checklist by stored position is in the order of their lines (steps.open_in_line_order, open_order) or listed as order-free with its count and its reason",
      not unlisted, "\n  " + "\n  ".join(unlisted))
check("every order-free entry still names what it covers (a stale entry is removed)", set(ORDER_FREE) <= set(seen), sorted(set(ORDER_FREE) - set(seen)))

# the scan itself: shapes it must find (each fails the scan) and shapes it must pass. A mutant is the source of a function as a careless change would leave it.
MUTANTS = {
    "a comprehension over view that tests for open": "def f(meta):\n    return [s for s in _steps.view(meta) if s['status'] == _steps.OPEN][0]\n",
    "a loop over a name bound to view": "def f(meta):\n    cl = _steps.view(meta)\n    for s in cl:\n        if s['status'] == _steps.OPEN:\n            return s\n",
    "verifier mutant 1: a walk over a function parameter": "def f(steps):\n    return [s for s in steps if s['status'] == _steps.OPEN][0]\n",
    "verifier mutant 2: status != DONE and != DROPPED over enumerate(view)": ("def f(meta):\n    view = _steps.view(meta)\n"
        "    return [(i, s) for i, s in enumerate(view) if s['status'] != _steps.DONE and s['status'] != _steps.DROPPED][0]\n"),
    "verifier mutant 3: status in a constant over view": "OPENISH = {'open'}\ndef f(meta):\n    view = _steps.view(meta)\n    return [s for s in view if s['status'] in OPENISH][0]\n",
    "positional 1: the open_before of the first fix, a slice by stored position": ("def open_before(steps, i):\n"
        "    return any(s['status'] == _steps.OPEN and not _steps.is_bare(s['text']) for s in steps[:i])\n"),
    "positional 2: the other_after of the first fix, enumerate compared with a stored number": ("def f(view, pos, mover):\n"
        "    return any(i + 1 > pos and s['status'] == _steps.OPEN for i, s in enumerate(view))\n"),
    "an index by stored position": "def f(steps, i):\n    return steps[i]['text']\n",
    "the first element of a stored list": "def f(meta):\n    cl = _steps.view(meta)\n    return cl[0]\n",
    "next(...) over open steps": "def f(meta):\n    return next(s for s in _steps.view(meta) if s['status'] == _steps.OPEN)\n",
    "any(...) over open steps that carries the index of enumerate": "def f(view, k):\n    return any(i < k and s['status'] == _steps.OPEN for i, s in enumerate(view))\n",
    "enumerate compared with an index, no status test": "def f(view, k):\n    for i, s in enumerate(view):\n        if i == k:\n            return s\n",
    "blind spot: a parameter not named like a checklist (steps_old), slice by stored position": ("def f(steps_old, i):\n"
        "    return any(s['status'] == _steps.OPEN for s in steps_old[:i])\n"),
    "blind spot: a parameter not named like a checklist (steps_new), enumerate compared with a position": ("def f(steps_new, k):\n"
        "    return any(i < k and s['status'] == _steps.OPEN for i, s in enumerate(steps_new))\n"),
    "blind spot: a parameter not named like a checklist (rows), first open step": "def f(rows):\n    return [s for s in rows if s['status'] == _steps.OPEN][0]\n",
    "blind spot: a parameter not named like a checklist (old), walked back by index like carry": ("def f(old, i):\n"
        "    for j in range(i - 1, -1, -1):\n        if old[j]['status'] == _steps.OPEN:\n            return j\n"),
    "blind spot: a parameter not named like a checklist, handed to a steps function, then indexed": "def f(rows):\n    ix = _steps.open_order(rows)\n    return rows[0], ix\n",
    "blind spot: filter(lambda ...) over view": "def f(meta):\n    return next(iter(filter(lambda s: s['status'] == _steps.OPEN, _steps.view(meta))))\n",
    "blind spot: filter(lambda ...) over a parameter named steps": "def f(steps):\n    return list(filter(lambda s: s['status'] != _steps.DONE and s['status'] != _steps.DROPPED, steps))[0]\n",
    "blind spot: filter(lambda ...) over a parameter not named like a checklist (rows)": "def f(rows):\n    return list(filter(lambda s: s['status'] == _steps.OPEN, rows))[0]\n",
    "blind spot: a checklist kept on an attribute (self.cl)": ("class C:\n    def __init__(self, meta):\n        self.cl = _steps.view(meta)\n"
        "    def first(self):\n        return [s for s in self.cl if s['status'] == _steps.OPEN][0]\n"),
    "blind spot: an attribute (self.cl) indexed": "class C:\n    def __init__(self, meta):\n        self.cl = _steps.view(meta)\n    def first(self):\n        return self.cl[0]\n",
    "blind spot: direct index of the call, _steps.view(meta)[0]": "def f(meta):\n    return _steps.view(meta)[0]\n",
    "blind spot: direct slice of the call, _steps.view(meta)[:2]": "def f(meta):\n    return _steps.view(meta)[:2]\n",
    "a second walk in a function": "def f(meta):\n    a = [s for s in _steps.view(meta) if s['status'] == _steps.OPEN]\n    b = [s for s in _steps.view(meta) if s['status'] == _steps.OPEN]\n    return a, b\n",
    }
GOOD = {
    "a walk through open_in_line_order": "def f(meta):\n    return [s for s in _steps.open_in_line_order(_steps.view(meta))][0]\n",
    "any(...) over view": "def f(meta):\n    return any(s['status'] == _steps.OPEN for s in _steps.view(meta))\n",
    "len(...) of the open steps": "def f(view):\n    return len([s for s in view if s['status'] == _steps.OPEN])\n",
    "sum(...) over the open steps": "def f(view):\n    return sum(1 for s in view if s['status'] == _steps.OPEN)\n",
    "the done steps (== DONE alone)": "def f(view):\n    return [s for s in view if s['status'] == _steps.DONE]\n",
    "an index that came from open_order": "def f(view):\n    for i in _steps.open_order(view):\n        return view[i]\n",
    "an index kept through names from open_order": "def f(view):\n    order = _steps.open_order(view)\n    before = [n for n in order if n > 2]\n    return [view[n] for n in before]\n",
    "a parameter handed to open_order and indexed by what it gave": "def f(rows):\n    return [rows[i] for i in _steps.open_order(rows)]\n",
    "a parameter named like no checklist that holds items (an item's own open)": "def f(rows):\n    return [r for r in rows if r['status'] == 'open'][0]\n",
    "an attribute checklist through open_in_line_order": ("class C:\n    def __init__(self, meta):\n        self.cl = _steps.view(meta)\n"
        "    def first(self):\n        return _steps.open_in_line_order(self.cl)[0]\n"),
    "filter(lambda ...) over open_in_line_order": "def f(meta):\n    return list(filter(lambda s: s['status'] == _steps.OPEN, _steps.open_in_line_order(_steps.view(meta))))\n",
    "a list that is no checklist": "def f(items):\n    return [i for i in items if i['status'] == 'open'][0]\n",
}
with tempfile.TemporaryDirectory(prefix="steporder-") as d:
    def count_of(src: str) -> int:
        p = os.path.join(d, "probe.py")
        with open(p, "w", encoding="utf-8") as fh:
            fh.write(src)
        return sum(len(v) for v in sites(p).values())
    for name, src in MUTANTS.items():
        n = count_of(src)
        check(f"the scan finds {name}", n >= 1 if "second walk" not in name else n == 2, n)
    for name, src in GOOD.items():
        check(f"the scan passes {name}", count_of(src) == 0, count_of(src))
    # a second walk in a listed function does not hide behind the entry: the count is part of it
    two = "def f(meta):\n    a = [s for s in _steps.view(meta) if s['status'] == _steps.OPEN]\n    b = [s for s in _steps.view(meta) if s['status'] == _steps.OPEN]\n    return a, b\n"
    one = two.replace("    b = [s for s in _steps.view(meta) if s['status'] == _steps.OPEN]\n", "").replace("a, b", "a")
    check("an entry for one place does not cover a function that now holds two", count_of(one) == 1 and count_of(two) == 2 and count_of(one) != count_of(two))

print(("ok" if not fails else "FAILED") + f": step order readers scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else ""))
sys.stdout.flush()
os._exit(1 if fails else 0)
