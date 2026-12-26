"""The list of commands the server sends to the agents' box (docs/agents-box.md, "Every command line the server sends there") against the code: each call site of `agentbox.argv` and
`agentbox.run` has its row, so a key limited to that list is not left behind by a new call. Reads files only.

    tests/run-suite agents_box_commands        → exit 0 / 1"""
import ast, collections, os, pathlib, re, sys

STACK = pathlib.Path(os.path.dirname(os.path.abspath(__file__))).parent
fails = []
def check(name, cond, got=None):
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {got}" if got is not None else ""), flush=True)

ALIASES = {"_ab", "agentbox", "_agentbox"}
sites = collections.Counter()
for path in sorted((STACK / "stackshot").rglob("*.py")):
    rel = path.relative_to(STACK).as_posix()
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "stackshot.core":
            strange = [a.asname or a.name for a in node.names if a.name == "agentbox" and (a.asname or a.name) not in ALIASES]
            check(f"{rel}: agentbox is imported under a name this suite looks for", not strange, strange)
        if isinstance(node, ast.ImportFrom) and node.module == "stackshot.core.agentbox":
            check(f"{rel}: argv and run are not imported bare", not [a.name for a in node.names if a.name in ("argv", "run")])
        if not isinstance(node, ast.Call): continue
        f = node.func
        if rel == "stackshot/core/agentbox.py":
            if isinstance(f, ast.Name) and f.id == "run": sites[rel] += 1
        elif isinstance(f, ast.Attribute) and f.attr in ("argv", "run") and isinstance(f.value, ast.Name) and f.value.id in ALIASES:
            sites[rel] += 1

doc = (STACK / "docs/agents-box.md").read_text(encoding="utf-8")
section = doc.split("## Every command line the server sends there", 1)[-1].split("\n## ", 1)[0]
listed = collections.Counter(re.findall(r"(?m)^\| `(stackshot/[^`]+\.py)` \|", section))
check("the table has a row for each call site, and none for a call that is gone", listed == sites, {"in the code": dict(sites), "in the table": dict(listed)})
reader = re.search(r'run\(\["python3", "-c", "([^"]+)"\]', (STACK / "stackshot/core/agentbox.py").read_text(encoding="utf-8"))
check("the reader's command line is in the table as the code sends it", reader and f"python3 -c '{reader[1]}'" in section)

print(f"agents_box_commands: {'FAILED: ' + str(fails) if fails else 'passed'}")
sys.exit(1 if fails else 0)
