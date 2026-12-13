"""Scenario test for session names (Sun Dec 13th 2026) — the source of stackshot/ read with the ast module, nothing executed, no server, no network.

A session has one permanent id; its NAME changes (a rename keeps the old one as an alias). Code that finds, compares or keys a session by its name
breaks on the day of a rename. The approved resolvers are the registry (stackshot/fleet/sessions_registry.py: resolve, names_of, same, display_name)
and anchors.canonical / anchors.same_session. This suite reads every stackshot/**/*.py and flags two shapes of a raw name compare:

  R1 name-compare   an `==`, `!=`, `in` or `not in` where one side is a session row's name (`X.get("name")`, `X["name"]` or `X.name`) and the other
                    side is a session-ish value (a name or call that mentions session, agent, sender, owner, recipient, who, me, caller, peer or target)
  R2 case-compare   a compare where one side is `.casefold()` or `.lower()` of a value named like session, agent, sender, owner, recipient or who,
                    the other side not a literal or an ALL_CAPS constant (a keyword test such as `who.lower() == LOG_ONLY` is no name compare)

The registry file and the two resolver functions in anchors.py are exempt: they are the resolvers. Anything else is in ALLOWED_TODAY, keyed by
(file, enclosing function qualname, rule) with the reason it is safe, or "fix pending" with the pattern and the change that removes it. An entry whose
hit is gone fails (the list only shrinks). A new hit fails with what to do: resolve through the registry and compare permanent ids, never names.
There are no inline markers: a line cannot excuse itself.
Not seen: a name that reaches the compare through a plain variable (`n = row["name"]; n == session`), and a session id built from a format.

    tests/run-suite session_names    → exit 0 / 1"""
import ast, os, pathlib, re, sys
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR)
fails = []; ran = []
def check(name, ok, detail=""):
    ran.append(name)
    if not ok: fails.append(name); print(f"FAIL {name}\n     {str(detail)[:1500]}")

RULES = ("R1", "R2")
EXEMPT_FILES = ("stackshot/fleet/sessions_registry.py",)      # the registry itself
EXEMPT_FUNCS = (("stackshot/anchors/anchors.py", "canonical"), ("stackshot/anchors/anchors.py", "same_session"))      # the anchors resolvers
SESSIONISH = re.compile(r"session|agent|sender|owner|recipient|\bwho\b|\bme\b|caller|peer|target", re.I)
CASEVAR = re.compile(r"session|agent|sender|owner|recipient|\bwho\b", re.I)
HOW = "resolve through the registry (fleet/sessions_registry: resolve, names_of, same, display_name or anchors.canonical / same_session) and compare permanent ids, never names"

def is_name_access(n):
    """X.get("name"), X["name"] or X.name on a variable or attribute chain"""
    if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "get" and n.args \
            and isinstance(n.args[0], ast.Constant) and n.args[0].value == "name" and isinstance(n.func.value, (ast.Name, ast.Attribute, ast.Subscript)):
        return True
    if isinstance(n, ast.Subscript) and isinstance(n.slice, ast.Constant) and n.slice.value == "name" and isinstance(n.value, (ast.Name, ast.Attribute)):
        return True
    return isinstance(n, ast.Attribute) and n.attr == "name" and isinstance(n.value, ast.Name)

def sessionish(n):
    return not isinstance(n, ast.Constant) and bool(SESSIONISH.search(ast.unparse(n)))

def case_of_session(n):
    """`.casefold()` or `.lower()` (after any strip/replace chain) of a value named like a session"""
    if not (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in ("casefold", "lower")):
        return False
    return not isinstance(n.func.value, ast.JoinedStr) and bool(CASEVAR.search(ast.unparse(n.func.value)))

def fixed(n):
    """a literal or an ALL_CAPS constant: a compare against it is a keyword test, not a session against a session"""
    return isinstance(n, ast.Constant) or (isinstance(n, ast.Name) and n.id.isupper()) or (isinstance(n, ast.Attribute) and n.attr.isupper())

def hits_of(src, path):
    """[(file, enclosing function qualname, rule, line)] for the raw name compares in a source"""
    if path in EXEMPT_FILES: return []
    tree = ast.parse(src); out = []
    def walk(node, scope):
        for ch in ast.iter_child_nodes(node):
            if isinstance(ch, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                walk(ch, scope + [ch.name]); continue
            if isinstance(ch, ast.Compare):
                q = ".".join(scope) or "<module>"
                if (path, q) not in EXEMPT_FUNCS and not any((path, ".".join(scope[:i])) in EXEMPT_FUNCS for i in range(1, len(scope) + 1)):
                    sides = [ch.left, *ch.comparators]
                    for op, a, b in zip(ch.ops, sides, sides[1:]):
                        if isinstance(op, (ast.Eq, ast.NotEq, ast.In, ast.NotIn)):
                            if (is_name_access(a) and sessionish(b)) or (is_name_access(b) and sessionish(a)): out.append((path, q, "R1", ch.lineno))
                            if (case_of_session(a) and not fixed(b)) or (case_of_session(b) and not fixed(a)): out.append((path, q, "R2", ch.lineno))
            walk(ch, scope)
    walk(tree, [])
    return out

# ---- the checker itself: a raw name compare is found, a resolver's use is not
BAD = ("def pick(rows, session):\n    return [r for r in rows if r.get('name') == session]\n"
       "class K:\n    def other(self, sender, row):\n        return sender.lower() == row.name.lower() or row['name'] != sender\n"
       "def lower(owner, x):\n    return owner.casefold() in x\n")
GOOD = ("from stackshot.fleet import sessions_registry as sr\n"
        "def pick(rows, session):\n    return [r for r in rows if sr.same(r.get('name'), session)]\n"
        "def label(row):\n    return row.get('name') == 'main' or row['name'] == 'x'\n")
bad = hits_of(BAD, "stackshot/x.py")
check("the checker flags a name compare against a session value (R1, with a class method's qualname) and a case compare of a session value (R2)",
      {(q, r) for _, q, r, _ in bad} == {("pick", "R1"), ("K.other", "R1"), ("K.other", "R2"), ("lower", "R2")}, bad)
good = hits_of(GOOD, "stackshot/x.py")
check("the checker lets a registry call and a compare of a name against a plain literal be", not good, good)
check("... and the exempt resolver (anchors.canonical) and the registry file are skipped", not hits_of(GOOD, "stackshot/fleet/sessions_registry.py")
      and not hits_of("def canonical(session):\n    return session.lower() == row.name\n", "stackshot/anchors/anchors.py"), "")

# What is in the tree today: (file, enclosing function qualname, rule) → (reason, the change that removes it)
ALLOWED_TODAY = {}

# ---- the tree
found = {}; nfiles = 0
for p in sorted(pathlib.Path(STACK, "stackshot").rglob("*.py")):
    rel = p.relative_to(STACK).as_posix(); nfiles += 1
    for f, q, r, line in hits_of(p.read_text(encoding="utf-8"), rel): found.setdefault((f, q, r), []).append(line)
if "--list" in sys.argv:      # the hits with their lines, to fill ALLOWED_TODAY
    for p in sorted(pathlib.Path(STACK, "stackshot").rglob("*.py")):
        rel = p.relative_to(STACK).as_posix(); lines = p.read_text(encoding="utf-8").split("\n")
        for f, q, r, line in hits_of("\n".join(lines), rel): print(f"{f}:{q} {r} {line}: {lines[line - 1].strip()[:170]}")
    sys.exit(0)
check("the scan reads the whole package: over 150 files", nfiles > 150, nfiles)
new = {k: v for k, v in found.items() if k not in ALLOWED_TODAY}
check(f"no new raw name compare of a session: {HOW}", not new, {f"{k[0]}:{k[1]} {k[2]}": v for k, v in new.items()})
stale = sorted(k for k in ALLOWED_TODAY if k not in found)
check("ALLOWED_TODAY lists only hits that still exist: an entry whose hit is gone is deleted (the list only shrinks)", not stale, stale)
check("every ALLOWED_TODAY entry names a known rule, a reason and the change that removes it", all(k[2] in RULES and len(v) == 2 and all(v) for k, v in ALLOWED_TODAY.items()),
      [k for k, v in ALLOWED_TODAY.items() if k[2] not in RULES or len(v) != 2 or not all(v)])

print(("ok" if not fails else "FAILED") + f": session names scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush()
sys.exit(1 if fails else 0)
