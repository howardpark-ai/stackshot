"""The package's import and name graph, read with the ast module: no import is executed. For the suites that hold architecture rules.

An import counts in every form: `import a.b`, `from a import b` (read as a.b), a relative one (resolved), and a literal __import__ or import_module
(its relative form too). A dotted chain read off an imported name (`web.sala_relay.x`, under whatever alias) counts, and a name a package module
imports and hands on (`catches._telling`) is followed to where it came from.
Not seen: an import whose argument is not a literal string, a name reached by getattr with a string, and a module first assigned to another name
(`t = some_module`, `t = import_module(...)`). A comment or a docstring counts for nothing."""
import ast, functools, pathlib, re
STACK = pathlib.Path(__file__).resolve().parent.parent


def parse(path):
    """the tree of a module; path is relative to the checkout"""
    return ast.parse((STACK / path).read_text(encoding="utf-8"))


@functools.cache
def modules(folder="stackshot"):
    """[(path relative to the checkout, tree)] for every module under a folder"""
    return [(rel, parse(rel)) for rel in sorted(p.relative_to(STACK).as_posix() for p in (STACK / folder).rglob("*.py"))]


def _absolute(path, level, module):
    """the dotted name a relative import of `level` dots means in the module at `path`"""
    package = list(pathlib.PurePosixPath(path).parent.parts)
    return ".".join(package[:len(package) - (level - 1)] + ([module] if module else []))


def imports(tree, path):
    """the dotted name of every import in a module's tree; `from a import b` gives a.b"""
    out = []
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            out += [a.name for a in n.names]
        elif isinstance(n, ast.ImportFrom):
            base = _absolute(path, n.level, n.module) if n.level else n.module
            out += [f"{base}.{a.name}" for a in n.names]
        elif isinstance(n, ast.Call) and n.args and isinstance(n.args[0], ast.Constant) and isinstance(n.args[0].value, str) \
                and (getattr(n.func, "id", None) in ("__import__", "import_module") or getattr(n.func, "attr", None) == "import_module"):
            name = n.args[0].value
            if name.startswith("."):
                package = (n.args[1:] + [k.value for k in n.keywords if k.arg == "package"] + [None])[0]
                if isinstance(package, ast.Constant):
                    package = str(package.value)
                elif getattr(package, "id", None) == "__package__":
                    package = _absolute(path, 1, None)
                else:
                    package = None
                if package:
                    level = len(name) - len(name.lstrip("."))
                    name = _absolute(package.replace(".", "/") + "/_.py", level, name[level:])
            out.append(name)
    return out


def bindings(tree, path):
    """{a name an import binds in the module: the dotted names it may stand for}"""
    out = {}
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            for a in n.names:
                out.setdefault(a.asname or a.name.split(".")[0], set()).add(a.name if a.asname else a.name.split(".")[0])
        elif isinstance(n, ast.ImportFrom):
            base = _absolute(path, n.level, n.module) if n.level else n.module
            for a in n.names:
                out.setdefault(a.asname or a.name, set()).add(f"{base}.{a.name}")
    return out


@functools.cache
def _handed_on():
    """{a package module's dotted name: its bindings}"""
    return {rel[:-3].replace("/", ".").removesuffix(".__init__"): bindings(tree, rel) for rel, tree in modules()}


@functools.cache
def refs(tree, path):
    """every dotted name the module's code refers to: its imports, the chains read off an imported name, and where a handed-on name came from"""
    bound = bindings(tree, path)
    todo = imports(tree, path)
    for n in ast.walk(tree):
        parts = []
        while isinstance(n, ast.Attribute):
            parts.append(n.attr); n = n.value
        if parts and isinstance(n, ast.Name):
            todo += [".".join([target] + parts[::-1]) for target in bound.get(n.id, ())]
    out = set()
    while todo:
        name = todo.pop()
        if name in out or name.count(".") > 12:
            continue
        out.add(name)
        parts = name.split(".")
        for i in range(1, len(parts)):
            todo += [".".join([target] + parts[i + 1:]) for target in _handed_on().get(".".join(parts[:i]), {}).get(parts[i], ())]
    return out


def under(name, roots):
    """the name is one of the roots or sits inside one"""
    return any(name == r or name.startswith(r + ".") for r in roots)


def imports_any(tree, path, roots):
    """what a module imports or reaches that is one of the roots or sits inside one"""
    return sorted(n for n in refs(tree, path) if under(n, roots))


def used(tree):
    """every name a module's code reads or writes: a bare name, an attribute, and a name taken with `from ... import`"""
    return ({n.id for n in ast.walk(tree) if isinstance(n, ast.Name)} | {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
            | {a.name for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) for a in n.names})


def taken_from(tree, path, module):
    """the names a module takes from `module`, however it reached the module"""
    return {n[len(module) + 1:].split(".")[0] for n in refs(tree, path) if n.startswith(module + ".")}


def literals(tree):
    """the string literals of a module's code (an f-string's parts too); a docstring is none"""
    docs = {id(n.value) for n in ast.walk(tree) if isinstance(n, ast.Expr)}
    return {n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs}


def names_file(tree, filename):
    """the string literals that are the file or a path ending in it"""
    return sorted(s for s in literals(tree) if s.rsplit("/", 1)[-1] == filename)


def reads_off_loaded(tree, module, aliases, names):
    """the `names` read off a module no import statement shows: off one of `aliases`, off an `audit_mod(module)` result, or off a name such a result was assigned to"""
    def loaded(n):
        return (isinstance(n, ast.Call) and getattr(n.func, "attr", getattr(n.func, "id", None)) == "audit_mod"
                and bool(n.args) and isinstance(n.args[0], ast.Constant) and n.args[0].value == module)
    held = set(aliases) | {t.id for n in ast.walk(tree) if isinstance(n, ast.Assign) and loaded(n.value) for t in n.targets if isinstance(t, ast.Name)}
    return {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute) and n.attr in names
            and (loaded(n.value) or getattr(n.value, "id", getattr(n.value, "attr", None)) in held)}


def process_calls(tree, path):
    """what a module uses of os, asyncio or an event loop that starts a process"""
    starts = r"os\.(system|popen|fork|forkpty|(spawn|posix_spawn|exec)\w*)|asyncio\.(\w+\.)*create_subprocess_(exec|shell)"
    return sorted({n for n in refs(tree, path) if re.fullmatch(starts, n)}
                  | (used(tree) & {"create_subprocess_exec", "create_subprocess_shell", "subprocess_exec", "subprocess_shell"}))


def defined(tree):
    """the functions, classes and assigned names a module defines"""
    return ({n.name for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))}
            | {n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)})


def strings(tree):
    """every string constant of a module, docstrings too (an f-string's parts each); a comment is none"""
    return [n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)]


def calls(tree, *names):
    """the calls of a function of one of these names, called bare or off anything"""
    return [n for n in ast.walk(tree) if isinstance(n, ast.Call) and getattr(n.func, "attr", getattr(n.func, "id", None)) in names]


def mentions(tree, text):
    """the text stands somewhere in a module's code: a name, an argument, a string; a comment is none"""
    return text in ast.dump(tree)


def read_off(tree, name):
    """the attributes a module reads off the name"""
    return {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == name}


def compared(tree, name):
    """the strings a name is compared to, by `==` or by `in` a written-out group"""
    out = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Compare) and isinstance(n.left, ast.Name) and n.left.id == name and isinstance(n.ops[0], (ast.Eq, ast.In)):
            out |= {c.value for c in ast.walk(n.comparators[0]) if isinstance(c, ast.Constant) and isinstance(c.value, str)}
    return out


def span(tree, first, stop=None):
    """the top statements of a module from the function or class `first` up to, not including, `stop` (None: to the end), as a module of their own"""
    at = {n.name: i for i, n in enumerate(tree.body) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))}
    return ast.Module(body=tree.body[at[first]:at[stop] if stop else None], type_ignores=[])
