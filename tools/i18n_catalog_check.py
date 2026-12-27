#!/usr/bin/env python3
"""tools/i18n_catalog_check.py: the English interface copy (stackshot/web/i18n_catalog.json) is well formed, and each text keeps the `{name}` fields its call sites pass.

    python3 tools/i18n_catalog_check.py [REPO]      exit 0 clean, 1 with the problems printed, one per line

What it checks:
  * the file parses, its top level is an object, every key and every value is a string;
  * each value is a plain template: balanced braces, every field a plain identifier (no `{}`, `{a.b}`, `{a[0]}`, `{a!r}`, `{a:>4}`);
  * for a key some call passes by a literal (`t("key", name=...)`, `_t`, `i18n.t`, `_i18n.t` in Python, and `SST('key', {name: ...})` in the page scripts,
    whether held in Python strings or kept as `*.js` files under stackshot/), the value's fields are exactly the names that call passes. A call that spreads (`**fields`) or passes a non-literal object is not checked.
A key with no literal call site (it is built at run time, or read from a table) gets only the template check.
"""
from __future__ import annotations

import ast
import json
import re
import string
import sys
from pathlib import Path

CATALOG = "stackshot/web/i18n_catalog.json"
T_NAMES = {"t", "_t"}
T_ATTRS = {"t"}
T_OWNERS = {"i18n", "_i18n"}
SST = re.compile(r"""\bSST\(\s*(['"])([a-z0-9_.-]+)\1\s*([,)])""")


def template_fields(value: str) -> set[str] | None:
    """The field names of a plain template, or None when it is not one."""
    out: set[str] = set()
    try:
        for _lit, name, spec, conv in string.Formatter().parse(value):
            if name is None:
                continue
            if not name.isidentifier() or spec or conv:
                return None
            out.add(name)
    except ValueError:
        return None
    return out


def python_calls(path: Path) -> list[tuple[str, set[str] | None, int]]:
    """(key, fields passed or None when unknown, line) of each `t("key", ...)` call with a literal key in one Python file."""
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except (SyntaxError, UnicodeDecodeError):
        return []
    out = []
    for n in ast.walk(tree):
        if not isinstance(n, ast.Call) or not n.args:
            continue
        f = n.func
        is_t = (isinstance(f, ast.Name) and f.id in T_NAMES) or (isinstance(f, ast.Attribute) and f.attr in T_ATTRS and isinstance(f.value, ast.Name) and f.value.id in T_OWNERS)
        a0 = n.args[0]
        if not is_t or not (isinstance(a0, ast.Constant) and isinstance(a0.value, str)):
            continue
        spread = any(k.arg is None for k in n.keywords) or any(isinstance(a, ast.Starred) for a in n.args)
        out.append((a0.value, None if spread else {k.arg for k in n.keywords if k.arg != "lang"}, n.lineno))
    return out


def _skip_string(s: str, i: int) -> int:
    q = s[i]
    i += 1
    while i < len(s) and s[i] != q:
        i += 2 if s[i] == "\\" else 1
    return i


def object_keys(s: str, i: int) -> set[str] | None:
    """The top-level keys of the object literal that starts at s[i] == '{', or None when it is not a literal this can read."""
    keys: set[str] = set()
    depth = 0
    start = i + 1
    j = i
    parts: list[str] = []
    while j < len(s):
        c = s[j]
        if c in "'\"`":
            j = _skip_string(s, j)
        elif c in "([{":
            depth += 1
        elif c in ")]}":
            depth -= 1
            if depth == 0:
                parts.append(s[start:j])
                break
        elif c == "," and depth == 1:
            parts.append(s[start:j])
            start = j + 1
        j += 1
    else:
        return None
    for p in parts:
        p = p.strip()
        if not p:
            continue
        if p.startswith("..."):
            return None
        m = re.match(r"""(?:([A-Za-z_$][\w$]*)|'([^']*)'|"([^"]*)")\s*(?::|$|\()""", p)
        if not m:
            return None
        keys.add(next(g for g in m.groups() if g is not None))
    return keys


def script_calls(path: Path) -> list[tuple[str, set[str] | None, int]]:
    """(key, fields passed or None when unknown, line) of each `SST('key', {...})` in a file's text (a page script is a string in a Python file or a .js file of its own)."""
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return []
    out = []
    for m in SST.finditer(text):
        line = text.count("\n", 0, m.start()) + 1
        if m.group(3) == ")":
            out.append((m.group(2), set(), line))
            continue
        k = m.end()
        while k < len(text) and text[k] in " \t\n":
            k += 1
        out.append((m.group(2), object_keys(text, k) if k < len(text) and text[k] == "{" else None, line))
    return out


def sources(root: Path) -> list[Path]:
    """The files under stackshot/ that hold call sites: Python, and the page scripts kept as files."""
    return sorted(p for g in ("*.py", "*.js") for p in (root / "stackshot").rglob(g))


def calls(path: Path) -> list[tuple[str, set[str] | None, int]]:
    """The call sites of one source file: the page-script ones, and in a Python file its `t()` calls too."""
    return (python_calls(path) if path.suffix == ".py" else []) + script_calls(path)


def _no_repeats(pairs: list[tuple[str, object]]) -> dict[str, object]:
    """json's object hook that refuses a repeated key (a plain load keeps the last one and drops the rest unseen)."""
    seen: dict[str, object] = {}
    for k, v in pairs:
        if k in seen:
            raise ValueError(f"the key {k!r} is written twice")
        seen[k] = v
    return seen


def check(root: Path) -> list[str]:
    problems: list[str] = []
    p = root / CATALOG
    try:
        raw = json.loads(p.read_text(encoding="utf-8"), object_pairs_hook=_no_repeats)
    except (OSError, ValueError) as e:
        return [f"{CATALOG}: cannot be read as JSON ({e})"]
    if not isinstance(raw, dict):
        return [f"{CATALOG}: the top level is not an object"]
    fields: dict[str, set[str]] = {}
    for k, v in raw.items():
        if not isinstance(k, str) or not isinstance(v, str):
            problems.append(f"{CATALOG}: {k!r}: the value is not a string")
            continue
        f = template_fields(v)
        if f is None:
            problems.append(f"{CATALOG}: {k}: not a plain template (unbalanced brace, positional or non-identifier field, conversion or format spec)")
        else:
            fields[k] = f
    for path in sources(root):
        rel = path.relative_to(root).as_posix()
        for key, passed, line in calls(path):
            if key not in fields or passed is None:
                continue
            if passed != fields[key]:
                problems.append(f"{rel}:{line}: {key}: the text has fields {sorted(fields[key])}, the call passes {sorted(passed)}")
    return problems


def main(argv: list[str]) -> int:
    root = Path(argv[0]) if argv else Path(__file__).resolve().parent.parent
    problems = check(root)
    for line in problems:
        print(line)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
