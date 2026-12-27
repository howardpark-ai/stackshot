"""tests/_refusal_mutants.py: shows that the write guard cases (tests/_refusal_cases_rules.py) hold every condition of the rules. Run by hand:

    tests/run-suite refusal_golden --mutants [part of a change's name …]

`check` and `refusal` of stackshot/model/model_guards.py, and every function of that file they reach, are changed in one place at a time, in memory, and the cases run against their golden file each time.
The changes: a test (`if`, a ternary, `while`, the filter of a comprehension) always true, or always false; one side of an `and` / `or` dropped; a comparison moved by one (`>` to `>=`) or turned round
(`==` to `!=`); one member dropped from a literal list a value is looked up in, or from a table in TABLES; a `not` dropped; a `break` or `continue` dropped; a limit in LIMITS one lower or one higher.
A change the cases do not notice is printed and the run ends 1, unless EQUIVALENT names it with the reason that it changes no verdict.

Not changed: a literal default (the `""` of `x or ""`), the inside of a regular expression, and the modules the guards call."""
from __future__ import annotations

import ast
import collections
import contextlib
import os
import signal
import sys
from typing import Any, Callable, Iterator

from stackshot.model import model_guards as mg

ROOTS = ("check", "refusal")
LIMITS = ("DESC_PARA_MAX", "DESC_BLOCK_MAX", "_NEG_WINDOW", "_DEFER_REACH", "_AFTER_ID_REACH")
TABLES = ("STATE_FIELDS", "NOT_ACTORS", "ALARM", "_PRECISE", "_DOING_WAIT", "_BROAD", "_ASIDE_ONLY")
SHIFT = {ast.Gt: ast.GtE, ast.GtE: ast.Gt, ast.Lt: ast.LtE, ast.LtE: ast.Lt}
TURN = {ast.Gt: ast.LtE, ast.GtE: ast.Lt, ast.Lt: ast.GtE, ast.LtE: ast.Gt, ast.Eq: ast.NotEq, ast.NotEq: ast.Eq, ast.In: ast.NotIn, ast.NotIn: ast.In, ast.Is: ast.IsNot, ast.IsNot: ast.Is}
SECONDS = 90      # a change that never ends fails the suite too
MISSED, NOTICED, BROKEN = 0, 10, 20      # what a run of the cases says with its exit code; BROKEN: the changed source does not load, or the run itself failed

EQUIVALENT = {name: why for why, names in {
    "an empty text, line or quote holds nothing the next step could find": (
        "filler_in: ln.strip() and is_filler(_line_content(ln)) -> without ln.strip()",
        "wait_lines: not line or line.startswith('(') or _forms.MARK_RX.sub('', line).startswith('(') -> without not line",
        "wait_lines: own_step and _os.same_line(line, own_step) -> without own_step",
        "work_wait: not line -> always false", "work_wait: continue -> pass",
        "deferral_refs: not line or line.startswith('(') or _forms.MARK_RX.sub('', line).startswith('(') -> without not line",
        "description_units: cur -> always true", "description_units: u -> always true",
        "next_openers: not raw.strip() or raw[:1] in (' ', '\\t') -> without not raw.strip()",
        "has_wait_words: bool(q.strip()) and (_wt.park_words(q) or bool(_words_rx().search(q))) -> without bool(q.strip())",
        "_alarm_words: text and _sets(w, fname) -> without text", "_placeholders: text and _sets(w, fname) -> without text",
        "_thick_description: w.item.get('description') and _sets(w, 'description') -> without w.item.get('description')",
        "_set_lines: text and _sets(w, 'next') -> without text", "_his_command_lines: scoped -> always true", "_new_next: w.next_ and _sets(w, 'next') -> without w.next_", "_unwaited_line: w.named_open is None or not text -> without not text",
        "_work_wait_line: w.work_text and w.model is not None and (w.model.state == _model.ALIVE) and _sets(w, 'work') -> without w.work_text",
        "check: quote and has_wait_words(quote) -> without quote"),
    "the list marker is optional in MARK_RX, so the test after it finds the bracket too": (
        "wait_lines: not line or line.startswith('(') or _forms.MARK_RX.sub('', line).startswith('(') -> without line.startswith('(')",
        "deferral_refs: not line or line.startswith('(') or _forms.MARK_RX.sub('', line).startswith('(') -> without line.startswith('(')"),
    "neither a line in brackets nor an empty one opens with a name, so the last branch leaves it out": (
        "owner_next_lines: not c or c.startswith('(') -> always false", "owner_next_lines: not c or c.startswith('(') -> without not c",
        "owner_next_lines: not c or c.startswith('(') -> without c.startswith('(')", "owner_next_lines: continue -> pass (4)"),
    "the table of the kill words gives every other word back as it is": (
        "alarm_in: stem == 'kill' and low != 'kill' -> always true", "alarm_in: stem == 'kill' and low != 'kill' -> without stem == 'kill'", "alarm_in: stem == 'kill' and low != 'kill' -> without low != 'kill'"),
    "a second match of one pattern gives the same name": ("wait_lines: break -> pass (2)",),
    "with no word configured the pattern built is the plain one": ("_doing_wait: not extra -> always false",),
    "check drops an empty list, and an id named twice": ("deferral_refs: refs -> always true", "deferral_refs: ref not in refs -> always true"),
    "the pattern of an id takes every digit": ("deferral_refs: re.match('\\\\d', seg[:1]) -> always false", "deferral_refs: continue -> pass (3)"),
    "no stored id is empty": ("unwaited_deferrals: str(x).strip() -> always true",),
    "an indented line with no bullet above it goes on the paragraph either way": ("description_units: cur_bullet and raw[:1] in (' ', '\\t') -> without cur_bullet",),
    "check gives a set, and asks about a line only when it names no one or a label": (
        "owner_next_lines: nm and roster and (nm.group('name').casefold() in roster) and (nm.group('name').casefold() not in owners) -> without roster",
        "line_hint: m and not_actor(m.group('name')) -> without not_actor(m.group('name'))"),
    "check asks it of an alive item only": ("owner_mover_gap: mod.state != _model.ALIVE or not _members.is_member(mod.mover) -> without mod.state != _model.ALIVE",),
    "model.derive notes this conflict, as the first, exactly when a stored mover is an agent and the state is his": (
        *(f"check: clash and mod.mover_explicit and (not _members.is_member(mod.mover)) and _model.owner_state(m, mod.today) -> without {x}"
          for x in ("clash", "mod.mover_explicit", "not _members.is_member(mod.mover)", "_model.owner_state(m, mod.today)")),
        "check: c.startswith('mover=') -> always true"),
    "an open item is alive or waiting, and a waiting one has its wait": tuple(
        f"check: mod.state == _model.WAITING and mod.wait is not None -> {x}" for x in ("always true", "without mod.state == _model.WAITING", "without mod.wait is not None")),
    "of the kinds only decision is asked for": ("check: x.lower() in _states._KINDS -> always true",),
    "one session is refused only beside decision": ("check: 'decision' in kinds and len(movers) == 1 -> without 'decision' in kinds",),
    "model.derive reads a stored until with no kind as a wait on a time": ("check: until_wait or _wt.stored_until(m) -> without _wt.stored_until(m)",),
    "model.derive gives a relay no backstop, and every other wait its until or wake as one": ("check: w.kind != 'relay' -> always true", "check: w.kind == 'relay' -> always true"),
    "an alive item whose state is not his has the state doing": ("owner_mover_gap: mod.today or 'doing' -> without mod.today",),
    "a name holds no slash": ("NOT_ACTORS: without 'n/a'",),
    "no session has an empty name": ("Ctx.roster: n -> always true", "Ctx.background_of: n and n in roles and (roles[n].get('role') == 'back') -> without n"),
}.items() for name in names}

Change = tuple[str, Callable[[], None]]


def functions(tree: ast.Module) -> dict[str, ast.FunctionDef]:
    """The functions of the module that ROOTS reach, by name; a method as `Ctx.<name>`."""
    known = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}
    for c in tree.body:
        if isinstance(c, ast.ClassDef) and c.name == "Ctx":
            known |= {f"Ctx.{n.name}": n for n in c.body if isinstance(n, ast.FunctionDef)}
    found: dict[str, ast.FunctionDef] = {}
    todo = [*ROOTS, "Ctx.__init__"]
    while todo:
        name = todo.pop()
        if name in found or name not in known:
            continue
        found[name] = known[name]
        for n in ast.walk(known[name]):
            if isinstance(n, ast.Name):
                todo.append(n.id)
            elif isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id in ("ctx", "self"):
                todo.append(f"Ctx.{n.attr}")
    return {k: found[k] for k in known if k in found}


def _literal(n: ast.AST) -> bool:
    return isinstance(n, ast.Constant) or (isinstance(n, (ast.Tuple, ast.List, ast.Dict)) and not ast.unparse(n).strip("()[]{}"))


def _slots(node: ast.AST) -> Iterator[tuple[ast.AST, Callable[[Any], None]]]:
    """Each child of a node, with what puts another in its place."""
    for field, value in ast.iter_fields(node):
        if isinstance(value, ast.AST):
            yield value, lambda new, field=field: setattr(node, field, new)
        elif isinstance(value, list):
            for i, v in enumerate(value):
                if isinstance(v, ast.AST):
                    yield v, lambda new, value=value, i=i: value.__setitem__(i, new)


def _of(node: ast.AST, put: Callable[[Any], None], is_test: bool, loop: bool) -> Iterator[Change]:
    said = ast.unparse(node)
    if is_test:
        if not loop:
            yield f"{said} -> always true", lambda: put(ast.Constant(True))
        yield f"{said} -> always false", lambda: put(ast.Constant(False))
    if isinstance(node, ast.BoolOp):
        for i, v in enumerate(node.values):
            if not _literal(v):
                rest = [x for j, x in enumerate(node.values) if j != i]
                yield f"{said} -> without {ast.unparse(v)}", lambda rest=rest: put(rest[0] if len(rest) == 1 else ast.BoolOp(node.op, rest))
    elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        yield f"{said} -> without not", lambda: put(node.operand)
    elif isinstance(node, ast.Compare) and len(node.ops) == 1:
        op, right = type(node.ops[0]), node.comparators[0]
        for table in (SHIFT, TURN):
            if op in table:
                new = ast.Compare(node.left, [table[op]()], node.comparators)
                yield f"{said} -> {ast.unparse(new)}", lambda new=new: put(new)
        if op in (ast.In, ast.NotIn) and isinstance(right, (ast.Tuple, ast.List, ast.Set)):
            for i, v in enumerate(right.elts):
                yield f"{said} -> without {ast.unparse(v)}", lambda i=i: right.elts.pop(i)
    elif isinstance(node, (ast.Break, ast.Continue)):
        yield f"{said} -> pass", lambda: put(ast.Pass())


def changes(tree: ast.Module) -> list[Change]:
    out: list[Change] = []
    seen: collections.Counter[str] = collections.Counter()

    def note(where: str, what: str, do: Callable[[], None]) -> None:
        name = f"{where}: {what}"
        seen[name] += 1
        out.append((name + (f" ({seen[name]})" if seen[name] > 1 else ""), do))

    for where, fn in functions(tree).items():
        for node in ast.walk(fn):
            tests = [*node.ifs] if isinstance(node, ast.comprehension) else [node.test] if isinstance(node, (ast.If, ast.IfExp, ast.While)) else []
            for child, put in _slots(node):
                for what, do in _of(child, put, any(child is t for t in tests), isinstance(node, ast.While)):
                    note(where, what, do)
    for node in tree.body:
        target = node.target if isinstance(node, ast.AnnAssign) else node.targets[0] if isinstance(node, ast.Assign) else None
        name = target.id if isinstance(target, ast.Name) else ""
        if name in LIMITS:
            for by in (-1, 1):
                note(name, f"{node.value.value} -> {node.value.value + by}", lambda v=node.value, by=by: setattr(v, "value", v.value + by))
        if name in TABLES:
            held = node.value.args[0] if isinstance(node.value, ast.Call) else node.value
            for i, v in enumerate(held.keys if isinstance(held, ast.Dict) else held.elts):
                label = ast.unparse(v.elts[0] if isinstance(v, ast.Tuple) else v)
                note(name, f"without {label}", lambda held=held, i=i: [x.pop(i) for x in ([held.keys, held.values] if isinstance(held, ast.Dict) else [held.elts])])
    return out


def _run(tree: ast.Module, do: Callable[[], None], cases: Callable[[], Any], gold: dict[str, Any]) -> int:
    """In a process of its own: make the change, load the module's source over the loaded one, run the cases, compare. Its exit code: NOTICED or MISSED."""
    signal.alarm(SECONDS)
    with open(os.devnull, "w", encoding="utf-8") as null, contextlib.redirect_stdout(null), contextlib.redirect_stderr(null):
        do()
        exec(compile(ast.fix_missing_locations(tree), mg.__file__, "exec"), mg.__dict__)      # the module's own source
        rec = cases()
    return MISSED if not rec.failed and rec.cases == gold else NOTICED


def main(cases: Callable[[], Any], gold: dict[str, Any], only: list[str]) -> int:
    with open(mg.__file__, encoding="utf-8") as f:
        tree = ast.parse(f.read())
    queue: list[Change] = [("no change", lambda: None), *((n, do) for n, do in changes(tree) if not only or any(o in n for o in only))]
    names = [n for n, _ in queue]
    running: dict[int, str] = {}
    result: dict[str, str] = {}
    sys.stdout.flush()
    while queue or running:
        while queue and len(running) < (os.cpu_count() or 2):
            name, do = queue.pop(0)
            pid = os.fork()
            if not pid:
                code = BROKEN
                try:
                    code = _run(tree, do, cases, gold)
                finally:
                    os._exit(code)
            running[pid] = name
        pid, status = os.wait()
        result[running.pop(pid)] = ("fails (never ends)" if os.WIFSIGNALED(status) and os.WTERMSIG(status) == signal.SIGALRM
                                    else {NOTICED: "fails", MISSED: "NOT NOTICED"}.get(os.waitstatus_to_exitcode(status), "BROKEN"))
    if result.pop("no change") != "NOT NOTICED":
        print("FAIL the cases do not match their golden file with nothing changed: run the suite first")
        return 1
    for n in names[1:]:
        if result[n] == "NOT NOTICED" and n in EQUIVALENT:
            result[n] = "no verdict changes"
        print(f"{result[n]}  {n}")
    stale = [n for n in EQUIVALENT if result.get(n, "" if only else "gone") not in ("", "no verdict changes")]
    for n in stale:
        print(f"STALE  {n}: named as changing no verdict, and it is noticed or no longer there")
    count = collections.Counter(result.values())
    print(f"refusal_golden --mutants: {len(result)} changes: " + ", ".join(f"{k} {n}" for k, n in sorted(count.items())))
    return 1 if stale or count["NOT NOTICED"] or count["BROKEN"] else 0
