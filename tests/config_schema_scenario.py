"""Report on how far the settings are declared once (config.SETTINGS for the config file, SCHEMA of tools/release_config.py for release.toml).

Report only: the three lists are printed and never fail the suite. It fails only when its own readers stop seeing what they are built to see. No server, no network.
  - [table] key pairs the code reads with two literal words through config.get() and that no declaration holds. A read through a helper or a variable word is not seen.
  - declared settings that no code names.
  - release.toml keys of the schema that release.sh never names outside a comment.

    tests/run-suite config_schema  -> exit 0 / 1"""
import ast, os, re, sys, pathlib
SCR = os.path.dirname(os.path.abspath(__file__)); ROOT = pathlib.Path(SCR).parent; sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "tools")); sys.path.insert(0, SCR)
import _scratch, _env, _instance

_env.write(_scratch.mkdtemp(prefix="configschema-"), _instance.apply(_instance.base_toml()))
from stackshot.core import config as C  # noqa: E402
import release_config  # noqa: E402

CONFIG = "stackshot/core/config.py"
fails = []; n = [0]
def check(name, cond, got=None):
    n[0] += 1
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))


def literal_reads(source, is_config=False):
    """The (table, key) pairs a module asks config.get() for in literal words; in config.py itself the bare get() counts."""
    tree = ast.parse(source)
    modules = {a.asname or a.name for x in ast.walk(tree) if isinstance(x, ast.ImportFrom) and (x.module or "").split(".")[-1] in ("core", "") for a in x.names if a.name == "config"}
    found = set()
    for x in ast.walk(tree):
        if not isinstance(x, ast.Call):
            continue
        f = x.func
        through_module = isinstance(f, ast.Attribute) and f.attr == "get" and isinstance(f.value, ast.Name) and f.value.id in modules
        if not (through_module or (is_config and isinstance(f, ast.Name) and f.id == "get")):
            continue
        words = [a.value for a in x.args[:2] if isinstance(a, ast.Constant) and isinstance(a.value, str)]
        if len(words) == 2:
            found.add((words[0], words[1]))
    return found


def names_used(source):
    """Every name and attribute a module mentions, the SETTINGS list itself left out (being listed there is not being read)."""
    tree = ast.parse(source)
    body = [s for s in tree.body if not (isinstance(s, ast.AnnAssign) and isinstance(s.target, ast.Name) and s.target.id == "SETTINGS")]
    return {x.id if isinstance(x, ast.Name) else x.attr for s in body for x in ast.walk(s)
            if isinstance(x, ast.Attribute) or (isinstance(x, ast.Name) and isinstance(x.ctx, ast.Load))}


def named_in_shell(source, key):
    """Whether a shell script names section.key outside its comment lines (a sed or grep pattern writes the dot escaped)."""
    code = "\n".join(line for line in source.splitlines() if not line.lstrip().startswith("#")).replace("\\.", ".")
    return re.search(rf"(?<![\w.]){re.escape(key)}(?!\w)", code) is not None


# --- the readers see what they are built to see
sample = 'from ..core import config as _c\n_c.get("a", "b")\n_c.get("a", key)\nother.get("c", "d")\nget("e", "f")\n'
check("reads: a literal pair through the config module, and nothing else", literal_reads(sample) == {("a", "b")}, literal_reads(sample))
check("reads: the bare get() counts in config.py alone", literal_reads(sample, is_config=True) == {("a", "b"), ("e", "f")}, literal_reads(sample, is_config=True))
listed = "X = 1\nY = 2\nSETTINGS: tuple = (X, Y)\nX.value()\n"
check("names: being in SETTINGS is not a use", "X" in names_used(listed) and "Y" not in names_used(listed), names_used(listed))
shell = '# a.gone\ncfg_of a.used\ngrep \'^a\\.escaped=\'\n'
check("shell: a comment does not name a key, an escaped dot does", [named_in_shell(shell, k) for k in ("a.used", "a.escaped", "a.gone", "a.use")] == [True, True, False, False])

# --- the report
sources = {str(p.relative_to(ROOT)): p.read_text(encoding="utf-8") for top in ("stackshot", "tools") for p in sorted((ROOT / top).rglob("*.py"))}
read = {pair for name, src in sources.items() for pair in literal_reads(src, is_config=name == CONFIG)}
declared = {(s.table, s.key) for s in C.SETTINGS}
check("the tree's reads are seen (the reader found some in config.py)", len(literal_reads(sources[CONFIG], is_config=True)) > 0)

undeclared = sorted(read - declared)
print(f"report: {len(undeclared)} keys read in literal words and not declared")
for table in sorted({t for t, _ in undeclared}):
    print(f"  [{table}] {', '.join(k for t, k in undeclared if t == table)}")

used = set().union(*(names_used(src) for src in sources.values()))
holders = {}   # (table, key) -> the module names that hold its declaration: its own, or the tuple it sits in
for name, value in vars(C).items():
    for s in value if isinstance(value, tuple) else (value,):
        if isinstance(s, C.Setting) and name != "SETTINGS":
            holders.setdefault((s.table, s.key), set()).add(name)
unused = sorted(pair for pair in declared if not holders.get(pair, set()) & used)
print(f"report: {len(unused)} declared settings no code names: {', '.join(f'[{t}] {k}' for t, k in unused) or 'none'}")

release_sh = (ROOT / "release.sh").read_text(encoding="utf-8")
schema = [f"{section}.{key}" for section, key, _kind, _default in release_config.SCHEMA]
unnamed = [k for k in schema if not named_in_shell(release_sh, k)]
print(f"report: {len(unnamed)} of {len(schema)} release.toml keys release.sh never names: {', '.join(unnamed) or 'none'}")

print(f"{n[0] - len(fails)}/{n[0]} checks passed")
sys.exit(1 if fails else 0)
