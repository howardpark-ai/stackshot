"""tests/_refusal_sites.py: the places in the source that word a write refusal, read with `ast` (tests/refusal_golden_scenario.py).

In the folders AREAS, a site is one of these, and a string that is none of them is not listed and not held:
  raise    a `raise` of a refusal class (REFUSALS), or of any other class with a word
  helper   a call with a word to a function that refuses with the message it is given (`bad`, `_refuse`, `skip`: `_raisers` finds them)
  answer   a refusal answered without a raise: a status of STATUSES beside a word, or a word under the key "error" or "refused"
  refused  a string that starts "Refused", or a refusal class called with a word away from its raise
  words    what a refusal is built from, away from where it is given:
             a `return` with a word from a function whose name says it judges (JUDGES), or of a phrase from any other function whose result reaches a refusal (`_sources`)
             a phrase put into a local name that one of the above says, or that a judging function returns: assigned, looped over, appended (`_said_names`)
             what is passed to the guard collectors (`add("key", ...)`, `miss.append(...)`)
             a module constant whose name says it is refusal text (CONSTANTS), or a phrase in one that a refusal says

A phrase is two words or more. No raise, helper call, answer or judging return is left out for being short: "bad signature" and "forbidden" are listed as a paragraph is. So a code word, an
internal error or a content type that stands where a refusal's words stand is listed too.

Near a refusal and not listed: the key of a lookup and the format of a date (LOOKUPS: the "name" of `row.get("name")`); a lone word (a state, a key, a file name) in a local name, in a
constant, or returned by a function whose name does not say it judges; a phrase put into a local name of such a function; what a comparison or a lambda holds; what is only printed or logged;
and the constants named in ELSEWHERE.

A site's wording is its literal parts in source order with `{}` for each computed part, so it reads the same under every Python version."""
from __future__ import annotations

import ast
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent
# the folders (or single files) whose refusals answer a write: the board, a project page, the registry, a canvas or a file, and the answers of the audit's own run. The rest of audit/ and
# health/ word findings about stored items and refuse no write; frontdoor/, tools/ and cli.py are not read
AREAS = ("model", "service", "web", "projects", "registry", "waits", "anchors", "router", "fleet", "core", "github", "notify", "audit/audit.py")
REFUSALS = re.compile(r"(Error|Refused|Refusal)$")
CLASS = re.compile(r"^_*[A-Z]")
REFUSERS = re.compile(r"^_*(refused?|skip|call_depending|call_family)$")
OPENS = re.compile(r"\s*refused\b.*[ {]", re.I | re.S)
JUDGES = re.compile(r"(problem|refus|_why|why_|reason|(?<!de)fault|_gap$|_error$|_check$|^check_|_gate$|^gate_|^_?bad_|_complaint|_hint$)", re.I)
CONSTANTS = re.compile(r"(REFUS|_HINT|_WHY|_ERROR|_PROBLEM)")
STATUSES = frozenset({400, 401, 403, 404, 405, 408, 409, 410, 411, 413, 415, 422, 423, 429, 500, 502, 503, 504, 507})
STATUS_NAMES = frozenset({"BAD_REQUEST", "UNAUTHORIZED", "FORBIDDEN", "NOT_FOUND", "CONFLICT", "UNPROCESSABLE_ENTITY", "TOO_MANY_REQUESTS", "SERVICE_UNAVAILABLE"})
ANSWER_KEYS = frozenset({"error", "refused"})
MESSAGE_PARAMS = frozenset({"why", "msg", "message", "reason", "what", "text", "because"})
ELSEWHERE = frozenset({("waits/browser_wait.py", "FORM")})      # constants left out by name: the self_wait suite checks this text word for word
LOOKUPS = {"get": 1, "pop": 1, "getattr": 2, "encode": 2, "decode": 2, "strftime": 2}      # a call that looks a value up or formats it → how many of its first arguments are keys and formats, not words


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
        said = [node.func.value] if isinstance(node.func, ast.Attribute) else []
        return _group([*said, *node.args[LOOKUPS.get(_name(node.func), 0):], *(k.value for k in node.keywords)])
    if isinstance(node, (ast.GeneratorExp, ast.ListComp, ast.SetComp)):
        over = _group([g.iter for g in node.generators])
        return wording(node.elt) + (over if _has_words(over) else "")
    if isinstance(node, (ast.Tuple, ast.List, ast.Set)):
        return _group(node.elts)
    if isinstance(node, ast.Dict):
        return _group(node.values)
    if isinstance(node, (ast.Subscript, ast.Starred, ast.Await, ast.NamedExpr)):
        return wording(node.value)
    return "{}"


def _group(nodes: "list[ast.expr]") -> str:
    """The worded ones of several expressions, as one part."""
    parts = [p for p in (wording(n) for n in nodes) if _has_words(p)]
    return "{" + ",".join(parts) + "}" if parts else "{}"


def _inner(node: ast.AST) -> str:
    """A computed part of an f-string: `{}`, or the words it chooses between."""
    w = wording(node)
    return w if _has_words(w) and w != "{}" else "{}"


def _has_words(text: str) -> bool:
    return bool(re.search(r"[A-Za-z\uAC00-\uD7A3]{2,}", text))


def _phrase(text: str) -> bool:
    """Is it more than a lone word (a state, a key, a file name)?"""
    return _has_words(text) and " " in text.strip()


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
        if params and REFUSERS.search(f.name):
            out.add(f.name)
        for n in ast.walk(f):
            e = n.exc if isinstance(n, ast.Raise) else n.value if isinstance(n, ast.Return) else None
            if isinstance(e, ast.Call) and (isinstance(n, ast.Raise) or REFUSALS.search(_name(e.func))):
                said = _parts(e)
            elif isinstance(e, ast.Call) and CLASS.search(_name(e.func)):
                said = e.args
            elif isinstance(n, ast.Return) and e is not None:
                said = [v for d in ast.walk(e) if isinstance(d, ast.Dict) for k, v in zip(d.keys, d.values, strict=True) if isinstance(k, ast.Constant) and k.value in ANSWER_KEYS]
            else:
                continue
            if any(isinstance(x, ast.Name) and x.id in params for v in said for x in ast.walk(v)):
                out.add(f.name)
    return out


def _said(nodes: "list[ast.expr]") -> str:
    """The worded ones among these expressions."""
    return " | ".join(w for w in (wording(a) for a in nodes) if _has_words(w))


def _parts(node: "ast.Call | ast.Tuple") -> "list[ast.expr]":
    """The arguments of a call, by position and by name, or the parts of a tuple."""
    return [*node.args, *(k.value for k in node.keywords)] if isinstance(node, ast.Call) else node.elts


def _is_status(node: ast.AST) -> bool:
    if isinstance(node, ast.IfExp):
        return _is_status(node.body) or _is_status(node.orelse)
    return isinstance(node, ast.Constant) and type(node.value) is int and node.value in STATUSES or isinstance(node, ast.Attribute) and node.attr in STATUS_NAMES


def _answer(node: ast.AST) -> str:
    """The words of a refusal answered without a raise, or ""."""
    if isinstance(node, ast.Dict):
        return _said([v for k, v in zip(node.keys, node.values, strict=True) if isinstance(k, ast.Constant) and k.value in ANSWER_KEYS])
    if isinstance(node, (ast.Call, ast.Tuple)):
        parts = _parts(node)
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
        return _parts(n.exc)
    if isinstance(n, ast.Dict):
        return [v for k, v in zip(n.keys, n.values, strict=True) if isinstance(k, ast.Constant) and k.value in ANSWER_KEYS]
    if isinstance(n, (ast.Call, ast.Tuple)):
        parts = _parts(n)
        if isinstance(n, ast.Call) and _name(n.func) in raisers or any(_is_status(x) for x in parts):
            return parts
    return []


def _put(n: ast.AST) -> "tuple[list[ast.expr], ast.expr | None]":
    """The targets a statement puts a value into, and the value: an assignment, a loop, an append or an extend."""
    if isinstance(n, (ast.Assign, ast.AnnAssign, ast.AugAssign, ast.NamedExpr)):
        return (n.targets if isinstance(n, ast.Assign) else [n.target]), n.value
    if isinstance(n, ast.For):
        return [n.target], n.iter
    if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in ("append", "extend") and isinstance(n.func.value, ast.Name) and n.args:
        return [n.func.value], n.args[0]
    return [], None


def _names(nodes: "list[ast.expr]") -> "set[str]":
    return {x.id for n in nodes for x in ast.walk(n) if isinstance(x, ast.Name)}


def _said_names(f: "ast.FunctionDef | ast.AsyncFunctionDef", raisers: "set[str]") -> "set[str]":
    """The local names a function refuses with (or returns, where it judges), and the names their words are put together from."""
    nodes, judges = list(ast.walk(f)), JUDGES.search(f.name)
    out = set().union(*(_names(_refused_with(n, raisers)) for n in nodes), *(_names([n.value]) for n in nodes if judges and isinstance(n, (ast.Return, ast.Yield)) and n.value is not None))
    puts = [(_names(to), _names([value])) for to, value in map(_put, nodes) if value is not None and _has_words(wording(value))]
    while new := set().union(*(value for to, value in puts if to & out)) - out:
        out |= new
    return out


def _sources(trees: "list[ast.Module]", raisers: "set[str]") -> "set[str]":
    """The functions whose result reaches a refusal, and the functions those return (one call further): what they return is refusal words."""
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


def _sites_in(path: str, tree: ast.Module, raisers: "set[str]", sources: "set[str]", constants: "set[str]") -> "list[Site]":
    out: list[Site] = []

    def add(node: ast.AST, scope: "list[str]", kind: str, words: str) -> None:
        out.append(Site(path, ".".join(scope) or "<module>", kind, words, node.lineno, node.end_lineno or node.lineno))

    def feeds(scope: "list[str]", words: str) -> bool:
        """Is what this function returns or collects a part of a refusal?"""
        return bool(scope) and (_has_words(words) if JUDGES.search(scope[-1]) or scope[0] == "check" else scope[-1] in sources and _phrase(words))

    def walk(node: ast.AST, scope: "list[str]", names: "set[str]") -> None:
        for ch in ast.iter_child_nodes(node):
            if isinstance(ch, ast.ClassDef):
                walk(ch, scope + [ch.name], names)
                continue
            if isinstance(ch, (ast.FunctionDef, ast.AsyncFunctionDef)):
                walk(ch, scope + [ch.name], names | _said_names(ch, raisers))
                continue
            if isinstance(ch, ast.Raise) and isinstance(ch.exc, ast.Call) and (REFUSALS.search(_name(ch.exc.func)) or _said(_parts(ch.exc))):
                add(ch, scope, "raise", " | ".join(wording(a) for a in _parts(ch.exc)))
                continue
            if isinstance(ch, ast.Call) and REFUSALS.search(_name(ch.func)) and _said(_parts(ch)):
                add(ch, scope, "refused", " | ".join(wording(a) for a in _parts(ch)))
                continue
            if isinstance(ch, (ast.Constant, ast.JoinedStr, ast.BinOp)) and OPENS.match(wording(ch)) and not isinstance(node, ast.Expr):
                add(ch, scope, "refused", wording(ch))
                continue
            if isinstance(ch, ast.Call) and _name(ch.func) in raisers and _said(_parts(ch)):
                add(ch, scope, "helper", " | ".join(wording(a) for a in _parts(ch)))
                continue
            if _answer(ch):
                add(ch, scope, "answer", _answer(ch))
                continue
            if isinstance(ch, (ast.Return, ast.Yield)) and ch.value is not None and feeds(scope, wording(ch.value)) and not OPENS.match(wording(ch.value)):
                add(ch, scope, "words", wording(ch.value))
                continue
            if isinstance(ch, ast.Call) and isinstance(ch.func, (ast.Name, ast.Attribute)) and _name(ch.func) in ("add", "append") and ch.args and path.startswith(("model/", "waits/")):
                said = _said(ch.args)
                if feeds(scope, said):
                    add(ch, scope, "words", said)
                    continue
            if not scope and isinstance(ch, (ast.Assign, ast.AnnAssign)):
                targets = ch.targets if isinstance(ch, ast.Assign) else [ch.target]
                w = wording(ch.value)
                if any((path, _name(t)) in ELSEWHERE for t in targets):
                    continue
                if any(CONSTANTS.search(_name(t)) and _has_words(w) or _name(t) in constants and _phrase(w) for t in targets):
                    add(ch, scope, "words", w)
                    continue
            to, value = _put(ch)
            if value is not None and _names(to) & names and _phrase(wording(value)):
                add(value, scope, "words", wording(value))
                if not isinstance(ch, ast.For):
                    continue
                ch = ast.Module(body=[*ch.body, *ch.orelse], type_ignores=[])
            walk(ch, scope, names)

    walk(tree, [], set())
    return out


def sites(root: pathlib.Path = ROOT) -> "list[Site]":
    """Every refusal site of the package, in path and source order."""
    found = [p for a in (root / "stackshot" / area for area in AREAS) for p in ([a] if a.suffix == ".py" else sorted(a.rglob("*.py")))]
    trees = {p.relative_to(root / "stackshot").as_posix(): ast.parse(p.read_text(encoding="utf-8")) for p in found}
    raisers = set().union(*(_raisers(t) for t in trees.values()))
    sources = _sources(list(trees.values()), raisers)
    constants = {n for t in trees.values() for f in ast.walk(t) if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)) for n in _said_names(f, raisers) if n.isupper()}
    out: list[Site] = []
    for path, tree in trees.items():
        out += _sites_in(path, tree, raisers, sources, constants)
    return sorted(out, key=lambda s: (s.path, s.first))
