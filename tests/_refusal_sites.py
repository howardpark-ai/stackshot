"""tests/_refusal_sites.py: every place in the source that words a write refusal, read with `ast` (tests/refusal_golden_scenario.py).

A site is one of:
  raise    a `raise` of a refusal class (REFUSALS), or of any other class with a sentence
  helper   a call with a sentence to a function that refuses with the message it is given (`bad`, `_refuse`, `_refused`: `_raisers` finds them)
  answer   a refusal answered without a raise: a 4xx status beside a sentence, or a sentence under the key "error" or "refused"
  refused  a string that starts "Refused", or a `Refused(...)` / `HisStepRefusal(...)` call
  words    a sentence a refusal is built from, written away from the raise: a `return` of a sentence from a function whose name says it judges (JUDGES) or whose result reaches a
           raise (`_sources`), a sentence passed to the guard collectors (`add("key", ...)`, `miss.append(...)`), or a module constant whose name says it is refusal text (CONSTANTS)

A worded error is taken whatever its class, so a new refusal class cannot go unlisted; a few internal errors are listed with the refusals.

A rule table is a module-level tuple of functions named `..._RULES`, run by one function of the module. A site in one of its rules is keyed as that function's, so moving a rule
and its wording out into a table changes no key.

A site's wording is its literal parts in source order with `{}` for each computed part, so it reads the same under every Python version."""
from __future__ import annotations

import ast
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent
# the folders whose refusals answer a write: the board, a project page, the registry, a canvas or a file (audit/ and health/ word findings about stored items: they refuse no write)
AREAS = ("model", "service", "web", "projects", "registry", "waits", "anchors", "router", "fleet", "core", "github", "notify")
REFUSALS = frozenset({"ToolError", "Refused", "CreateError", "HisStepRefusal", "RuleRefused", "JobError", "InviteError", "StepError", "AddressError", "HoldRefused", "FileError",
                      "EventWaitError", "NextFormError", "BrainServerError", "CopyError", "ProofError"})
BUILDERS = frozenset({"Refused", "HisStepRefusal"})
JUDGES = re.compile(r"(problem|refus|_why|why_|reason|_fault|fault_|_gap$|_error$|_check$|^check_|_gate$|^gate_|^_?bad_|_complaint|_hint$)", re.I)
CONSTANTS = re.compile(r"(REFUS|_HINT|_WHY|_ERROR|_PROBLEM)")
ERRORS = re.compile(r"(^_*[A-Z]|Error$)")
STATUSES = frozenset({400, 401, 403, 404, 405, 409, 411, 413, 415, 422, 423, 429, 503})
STATUS_NAMES = frozenset({"BAD_REQUEST", "UNAUTHORIZED", "FORBIDDEN", "NOT_FOUND", "CONFLICT", "UNPROCESSABLE_ENTITY", "TOO_MANY_REQUESTS", "SERVICE_UNAVAILABLE"})
ANSWER_KEYS = frozenset({"error", "refused"})
MESSAGE_PARAMS = frozenset({"why", "msg", "message", "reason", "what", "text"})


def _name(f: ast.AST) -> str:
    return f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else ""


def wording(node: "ast.AST | None") -> str:
    """The literal parts of an expression in source order, `{}` for each part computed at run time."""
    if node is None:
        return ""
    if isinstance(node, ast.Constant):
        return node.value if isinstance(node.value, str) else "{}"
    if isinstance(node, ast.JoinedStr):
        return "".join(wording(v) if isinstance(v, ast.Constant) else _inner(v.value) for v in node.values)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return wording(node.left) + wording(node.right)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mod):
        return wording(node.left) + wording(node.right)
    if isinstance(node, ast.IfExp):
        return "{" + wording(node.body) + "|" + wording(node.orelse) + "}"
    if isinstance(node, ast.BoolOp):
        return "{" + "|".join(wording(v) for v in node.values) + "}"
    if isinstance(node, ast.Call):
        parts = [wording(a) for a in node.args] + [wording(k.value) for k in node.keywords]
        if isinstance(node.func, ast.Attribute) and isinstance(node.func.value, (ast.Constant, ast.JoinedStr)):
            parts.insert(0, wording(node.func.value))
        parts = [p for p in parts if _has_words(p)]
        return "{" + ",".join(parts) + "}" if parts else "{}"
    if isinstance(node, (ast.GeneratorExp, ast.ListComp)):
        return wording(node.elt)
    if isinstance(node, (ast.Tuple, ast.List)):
        parts = [p for p in (wording(e) for e in node.elts) if _has_words(p)]
        return "{" + ",".join(parts) + "}" if parts else "{}"
    return "{}"


def _inner(node: ast.AST) -> str:
    """A computed part of an f-string: `{}`, or the words it chooses between."""
    w = wording(node)
    return w if _has_words(w) and w != "{}" else "{}"


def _has_words(text: str) -> bool:
    return bool(re.search(r"[A-Za-z\uAC00-\uD7A3]{2,}", text))


def _sentence(text: str) -> bool:
    """Is it a sentence a person reads (words with spaces), not a key, a code word or a format?"""
    return len(re.findall(r"[A-Za-z]{2,}", text)) >= 4 and " " in text.strip()


class Site:
    __slots__ = ("path", "scope", "kind", "words", "first", "last")

    def __init__(self, path: str, scope: str, kind: str, words: str, first: int, last: int) -> None:
        self.path, self.scope, self.kind, self.words, self.first, self.last = path, scope, kind, words, first, last

    @property
    def key(self) -> str:
        return f"{self.path}::{self.scope}::{self.words}"


def _raisers(tree: ast.Module) -> "set[str]":
    """The functions of a module that refuse with a message parameter (they raise or return an error, or an answer under "error"): a call of one words a refusal."""
    out: set[str] = set()
    for f in ast.walk(tree):
        if not isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        a = f.args
        params = MESSAGE_PARAMS & {x.arg for x in a.posonlyargs + a.args + a.kwonlyargs}
        for n in ast.walk(f):
            e = n.exc if isinstance(n, ast.Raise) else n.value if isinstance(n, ast.Return) else None
            if isinstance(e, ast.Call) and ERRORS.search(_name(e.func)):
                said = e.args
            elif isinstance(n, ast.Return) and e is not None:
                said = [v for d in ast.walk(e) if isinstance(d, ast.Dict) for k, v in zip(d.keys, d.values) if isinstance(k, ast.Constant) and k.value in ANSWER_KEYS]
            else:
                continue
            if any(isinstance(x, ast.Name) and x.id in params for v in said for x in ast.walk(v)):
                out.add(f.name)
    return out


def _said(nodes: "list[ast.expr]") -> str:
    """The sentences among these expressions."""
    return " | ".join(w for w in (wording(a) for a in nodes) if _sentence(w))


def _is_status(node: ast.AST) -> bool:
    return isinstance(node, ast.Constant) and type(node.value) is int and node.value in STATUSES or isinstance(node, ast.Attribute) and node.attr in STATUS_NAMES


def _answer(node: ast.AST) -> str:
    """The sentence of a refusal answered without a raise, or ""."""
    if isinstance(node, ast.Dict):
        return _said([v for k, v in zip(node.keys, node.values) if isinstance(k, ast.Constant) and k.value in ANSWER_KEYS])
    if isinstance(node, (ast.Call, ast.Tuple)):
        parts = [*node.args, *(k.value for k in node.keywords)] if isinstance(node, ast.Call) else node.elts
        if any(_is_status(x) for x in parts):
            return _said(parts)
    return ""


def _made(nodes: "list[ast.AST]") -> "dict[str, set[str]]":
    """For each local name of a function, the functions whose results go into it: assigned, looped over, appended or extended."""
    made: dict[str, set[str]] = {}
    for n in nodes:
        if isinstance(n, (ast.Assign, ast.AnnAssign, ast.AugAssign, ast.NamedExpr, ast.For)):
            value = n.iter if isinstance(n, ast.For) else n.value
            targets = n.targets if isinstance(n, ast.Assign) else [n.target]
            for x in (x for t in targets for x in ast.walk(t) if isinstance(x, ast.Name)):
                made.setdefault(x.id, set()).update(_reached([value], made) if value is not None else ())
        elif isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in ("append", "extend") and isinstance(n.func.value, ast.Name):
            made.setdefault(n.func.value.id, set()).update(_reached(n.args, made))
    return made


def _reached(nodes: "list[ast.expr]", made: "dict[str, set[str]]") -> "set[str]":
    """The functions whose results are in these expressions, straight or through a local name."""
    out: set[str] = set()
    for node in nodes:
        for x in ast.walk(node):
            if isinstance(x, ast.Call):
                out.add(_name(x.func))
            elif isinstance(x, ast.Name):
                out |= made.get(x.id, set())
    return out - {""}


def _refused_with(n: ast.AST, raisers: "set[str]") -> "list[ast.expr]":
    """What this node refuses with: the arguments of a raise, of a raiser or of a 4xx answer, and the values under "error" or "refused"."""
    if isinstance(n, ast.Raise) and isinstance(n.exc, ast.Call):
        return n.exc.args
    if isinstance(n, ast.Dict):
        return [v for k, v in zip(n.keys, n.values) if isinstance(k, ast.Constant) and k.value in ANSWER_KEYS]
    if isinstance(n, (ast.Call, ast.Tuple)):
        parts = [*n.args, *(k.value for k in n.keywords)] if isinstance(n, ast.Call) else n.elts
        if isinstance(n, ast.Call) and _name(n.func) in raisers or any(_is_status(x) for x in parts):
            return parts
    return []


def _sources(trees: "list[ast.Module]", raisers: "set[str]") -> "set[str]":
    """The functions whose result reaches a refusal, and the functions those return (one call further): their sentences are refusal words."""
    out: set[str] = set()
    returns: dict[str, set[str]] = {}
    for f in (f for t in trees for f in ast.walk(t) if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef))):
        nodes = list(ast.walk(f))
        made = _made(nodes)
        for n in nodes:
            said = _refused_with(n, raisers)
            if said:
                out |= _reached(said, made)
            if isinstance(n, ast.Return) and n.value is not None:
                returns.setdefault(f.name, set()).update(_reached([n.value], made))
    return out.union(*(returns.get(name, set()) for name in out))


def _rule_owners(tree: ast.Module) -> "dict[str, str]":
    """For each rule of a module's `..._RULES` tables, the one function that reads the table."""
    functions = {f.name: f for f in tree.body if isinstance(f, ast.FunctionDef)}
    out: dict[str, str] = {}
    for n in tree.body:
        if not (isinstance(n, ast.Assign) and isinstance(n.value, ast.Tuple) and all(isinstance(e, ast.Name) and e.id in functions for e in n.value.elts)):
            continue
        for table in (t.id for t in n.targets if isinstance(t, ast.Name) and t.id.endswith("_RULES")):
            owners = [name for name, f in functions.items() if any(isinstance(x, ast.Name) and x.id == table for x in ast.walk(f))]
            if len(owners) != 1:
                raise ValueError(f"the rule table {table} must be read by exactly one function, not {owners}")
            out.update((e.id, owners[0]) for e in n.value.elts)
    return out


def _sites_in(path: str, tree: ast.Module, raisers: "set[str]", sources: "set[str]") -> "list[Site]":
    out: list[Site] = []
    owners = _rule_owners(tree)

    def add(node: ast.AST, scope: "list[str]", kind: str, words: str) -> None:
        out.append(Site(path, ".".join(scope) or "<module>", kind, words, node.lineno, node.end_lineno or node.lineno))

    def walk(node: ast.AST, scope: "list[str]") -> None:
        for ch in ast.iter_child_nodes(node):
            if isinstance(ch, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                walk(ch, scope + [ch.name if scope else owners.get(ch.name, ch.name)])
                continue
            if isinstance(ch, ast.Raise) and isinstance(ch.exc, ast.Call) and (_name(ch.exc.func) in REFUSALS or _said(ch.exc.args)):
                add(ch, scope, "raise", " | ".join(wording(a) for a in ch.exc.args))
                continue
            if isinstance(ch, ast.Call) and _name(ch.func) in BUILDERS:
                add(ch, scope, "refused", " | ".join(wording(a) for a in ch.args))
                continue
            if isinstance(ch, (ast.Constant, ast.JoinedStr, ast.BinOp)) and wording(ch).startswith("Refused") and not isinstance(node, ast.Expr):
                add(ch, scope, "refused", wording(ch))
                continue
            if isinstance(ch, ast.Call) and _name(ch.func) in raisers and _said(ch.args):
                add(ch, scope, "helper", " | ".join(wording(a) for a in ch.args))
                continue
            if _answer(ch):
                add(ch, scope, "answer", _answer(ch))
                continue
            if scope and isinstance(ch, ast.Return) and ch.value is not None and (JUDGES.search(scope[-1]) or scope[-1] in sources) and _sentence(wording(ch.value)) and not wording(ch.value).startswith("Refused"):
                add(ch, scope, "words", wording(ch.value))
                continue
            if isinstance(ch, ast.Call) and isinstance(ch.func, (ast.Name, ast.Attribute)) and _name(ch.func) in ("add", "append") and ch.args and path.startswith(("model/", "waits/")):
                said = " | ".join(w for w in (wording(a) for a in ch.args) if _sentence(w))
                if said and scope and (JUDGES.search(scope[-1]) or scope[-1] in sources or scope[0] == "check"):
                    add(ch, scope, "words", said)
                    continue
            if not scope and isinstance(ch, (ast.Assign, ast.AnnAssign)):
                targets = ch.targets if isinstance(ch, ast.Assign) else [ch.target]
                if any(CONSTANTS.search(_name(t)) for t in targets) and ch.value is not None and _sentence(wording(ch.value)):
                    add(ch, scope, "words", wording(ch.value))
                    continue
            walk(ch, scope)

    walk(tree, [])
    return out


def sites(root: pathlib.Path = ROOT) -> "list[Site]":
    """Every refusal site of the package, in path and source order."""
    trees = {p.relative_to(root / "stackshot").as_posix(): ast.parse(p.read_text(encoding="utf-8")) for area in AREAS for p in sorted((root / "stackshot" / area).rglob("*.py"))}
    raisers = set().union(*(_raisers(t) for t in trees.values()))
    sources = _sources(list(trees.values()), raisers)
    out: list[Site] = []
    for path, tree in trees.items():
        out += _sites_in(path, tree, raisers, sources)
    return sorted(out, key=lambda s: (s.path, s.first))
