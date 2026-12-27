"""The package's import and name graph, read with the ast module: no import is executed. For the suites that hold architecture rules.

An import counts in every form: `import a.b`, `from a import b` (read as a.b), a relative one (resolved), and a literal __import__ or import_module.
Not seen: an import whose argument is not a literal string, and a name reached by getattr with a string. A comment or a docstring counts for nothing."""
import ast, pathlib
STACK = pathlib.Path(__file__).resolve().parent.parent


def parse(path):
    """the tree of a module; path is relative to the checkout"""
    return ast.parse((STACK / path).read_text(encoding="utf-8"))


def modules(folder="stackshot"):
    """[(path relative to the checkout, tree)] for every module under a folder"""
    return [(rel, parse(rel)) for rel in sorted(p.relative_to(STACK).as_posix() for p in (STACK / folder).rglob("*.py"))]


def imports(tree, path):
    """the dotted name of every import in a module's tree; `from a import b` gives a.b"""
    package = list(pathlib.PurePosixPath(path).parent.parts)
    out = []
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            out += [a.name for a in n.names]
        elif isinstance(n, ast.ImportFrom):
            base = ".".join(package[:len(package) - (n.level - 1)] + ([n.module] if n.module else [])) if n.level else n.module
            out += [f"{base}.{a.name}" for a in n.names]
        elif isinstance(n, ast.Call) and n.args and isinstance(n.args[0], ast.Constant) and isinstance(n.args[0].value, str) \
                and (getattr(n.func, "id", None) in ("__import__", "import_module") or getattr(n.func, "attr", None) == "import_module"):
            out.append(n.args[0].value)
    return out


def under(name, roots):
    """the name is one of the roots or sits inside one"""
    return any(name == r or name.startswith(r + ".") for r in roots)


def imports_any(tree, path, roots):
    """the imports of a module that are one of the roots or sit inside one"""
    return sorted({n for n in imports(tree, path) if under(n, roots)})


def used(tree):
    """every name a module's code reads or writes: a bare name, an attribute, and a name taken with `from ... import`"""
    return ({n.id for n in ast.walk(tree) if isinstance(n, ast.Name)} | {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
            | {a.name for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) for a in n.names})


def taken_from(tree, path, module):
    """the names a module takes from `module`: through `from module import x`, or as an attribute of the module under whatever alias it was imported"""
    package, _, leaf = module.rpartition(".")
    aliases = {a.asname or a.name for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module == package for a in n.names if a.name == leaf}
    aliases |= {a.asname for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names if a.name == module and a.asname}
    direct = {n[len(module) + 1:] for n in imports(tree, path) if n.startswith(module + ".")}
    return direct | {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id in aliases}


def process_calls(tree):
    """the names of os that start a process, wherever the tree uses one"""
    return sorted({n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == "os"
                   and (n.attr in ("system", "popen", "fork", "forkpty") or n.attr.startswith(("spawn", "posix_spawn", "exec")))})


def defined(tree):
    """the functions, classes and assigned names a module defines"""
    return ({n.name for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))}
            | {n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)})
