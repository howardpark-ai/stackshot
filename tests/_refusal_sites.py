"""tests/_refusal_sites.py: every place in the source that words a write refusal, read with `ast` (tests/refusal_golden_scenario.py).

A site is one of:
  raise    a `raise` of a refusal class (REFUSALS)
  refused  a string that starts "Refused", or a `Refused(...)` / `HisStepRefusal(...)` call
  words    a sentence a refusal is built from, written away from the raise: a `return` of a sentence from a function whose name says it judges (JUDGES), a sentence passed to the
           guard collectors (`add("key", ...)`, `miss.append(...)`), or a module constant whose name says it is refusal text (CONSTANTS)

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


def _sites_in(path: str, tree: ast.Module) -> "list[Site]":
    out: list[Site] = []

    def add(node: ast.AST, scope: "list[str]", kind: str, words: str) -> None:
        out.append(Site(path, ".".join(scope) or "<module>", kind, words, node.lineno, node.end_lineno or node.lineno))

    def walk(node: ast.AST, scope: "list[str]") -> None:
        for ch in ast.iter_child_nodes(node):
            if isinstance(ch, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                walk(ch, scope + [ch.name])
                continue
            if isinstance(ch, ast.Raise) and isinstance(ch.exc, ast.Call) and _name(ch.exc.func) in REFUSALS:
                add(ch, scope, "raise", " | ".join(wording(a) for a in ch.exc.args))
                continue
            if isinstance(ch, ast.Call) and _name(ch.func) in BUILDERS:
                add(ch, scope, "refused", " | ".join(wording(a) for a in ch.args))
                continue
            if isinstance(ch, (ast.Constant, ast.JoinedStr, ast.BinOp)) and wording(ch).startswith("Refused") and not isinstance(node, ast.Expr):
                add(ch, scope, "refused", wording(ch))
                continue
            if scope and isinstance(ch, ast.Return) and ch.value is not None and JUDGES.search(scope[-1]) and _sentence(wording(ch.value)) and not wording(ch.value).startswith("Refused"):
                add(ch, scope, "words", wording(ch.value))
                continue
            if isinstance(ch, ast.Call) and isinstance(ch.func, (ast.Name, ast.Attribute)) and _name(ch.func) in ("add", "append") and ch.args and path.startswith(("model/", "waits/")):
                said = " | ".join(w for w in (wording(a) for a in ch.args) if _sentence(w))
                if said and scope and JUDGES.search(scope[-1]) or said and scope and scope[0] == "check":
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
    out: list[Site] = []
    for area in AREAS:
        for p in sorted((root / "stackshot" / area).rglob("*.py")):
            out += _sites_in(p.relative_to(root / "stackshot").as_posix(), ast.parse(p.read_text(encoding="utf-8")))
    return sorted(out, key=lambda s: (s.path, s.first))
