"""Scenario test for the one description of an item's fields (stackshot/model/schema.py and item.py) — made-up items in a temp store, no live store, no network.

  1  stored items of every shape read as stored: the same keys, absent staying absent and empty staying empty, unknown keys kept, the file not rewritten; the two older forms the store already
     reads through (the retired status on_hold, the one-word needs and the `agent` key) read as they did
  2  meta_of, is_open and is_completed on every shape of an item
  3  every metadata key that model/ and service/ read or write by name is declared in Metadata
  4  every field has a generation and a description, the table in docs/item-model.md is the schema's, and the pair of needs kinds is written once in the package

    tests/run-suite item_schema        → exit 0 / 1"""
import ast, collections, copy, json, os, pathlib, sys

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK); sys.path.insert(0, os.path.join(STACK, "tools"))
import _scratch, _instance, _env

tmp = _scratch.mkdtemp(prefix="itemschema-")
_env.write(tmp, _instance.apply(_instance.base_toml()))

from stackshot.model import schema
from stackshot.model.item import is_completed, is_open, meta_of
from stackshot.service import store as svc

fails = []


def check(name, cond, got=None):
    print(("ok   " if cond else "FAIL ") + name + ("" if cond or got is None else f": {got!r}"))
    if not cond:
        fails.append(name)


# ---- 1: reading
base = {"subject": "s", "description": "- d", "status": "open", "updated": 1.5}
AS_STORED = {
    "no metadata key": {**base},
    "metadata null": {**base, "metadata": None},
    "metadata empty": {**base, "metadata": {}},
    "empty values": {**base, "metadata": {"needs": [], "next": "", "after": [], "ask": "", "hold": False}},
    "legacy waits": {**base, "metadata": {"wake": "2099-01-02", "ask_by": "2099-01-01", "hold": True, "hold_set": {"at": 1.0, "by": "x"}}},
    "legacy state": {**base, "metadata": {"state": "verifying", "party": "a vendor", "chase": "2099-01-01", "end": "2099-01-02", "proof": "p", "expected_by": "2099-01-01"}},
    "unknown key": {**base, "metadata": {"a_key_nobody_declared": {"x": [1]}}, "a_top_key_nobody_declared": 1},
    "closed": {**base, "status": "completed", "metadata": {"outcome": "done", "needs": ["decision"]}},
}
READ_AS = {
    "on hold status": ({**base, "status": "on_hold", "metadata": {"wake": "2099-01-02"}}, {**base, "metadata": {"wake": "2099-01-02", "hold": True}}),
    "needs as one word": ({**base, "metadata": {"needs": "decision"}}, {**base, "metadata": {"needs": ["decision"]}}),
    "linked agent": ({**base, "metadata": {"needs": ["external"], "agent": "kid"}}, {**base, "metadata": {"needs": ["external", "kid"]}}),
}
cases = [(name, stored, stored) for name, stored in AS_STORED.items()] + [(name, stored, read) for name, (stored, read) in READ_AS.items()]
for n, (name, stored, expected) in enumerate(cases, 1):
    path = svc._cstore.STORE / "a" / f"{n}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"id": str(n), **stored}), encoding="utf-8")
    before = path.read_bytes()
    got = svc._load(f"a{n}")
    check(f"1 {name}: read as expected", got == {"id": str(n), **copy.deepcopy(expected)}, got)
    check(f"1 {name}: the file is not rewritten", path.read_bytes() == before)

# ---- 2: the readers
m = {"next": "x"}
check("2 meta_of is the stored dict itself", meta_of({"metadata": m}) is m)
for name, item in (("absent", {}), ("null", {"metadata": None}), ("empty", {"metadata": {}})):
    before = copy.deepcopy(item)
    got = meta_of(item)
    got["x"] = 1
    check(f"2 meta_of, metadata {name}: an empty dict that is not attached to the item", item == before and got == {"x": 1}, (item, got))
for status, want in (("open", (True, False)), ("completed", (False, True)), ("on_hold", (False, False)), ("", (False, False)), (None, (False, False))):
    got = (is_open({"status": status}), is_completed({"status": status}))
    check(f"2 status {status!r}: open, completed", got == want, got)
check("2 no status key: neither", not is_open({}) and not is_completed({}))


# ---- 3: every key read by name is declared
def constant(node):
    return node.value if isinstance(node, ast.Constant) and isinstance(node.value, str) else None


def module_constants(tree):
    out = {}
    for n in tree.body:
        targets = n.targets if isinstance(n, ast.Assign) else [n.target] if isinstance(n, ast.AnnAssign) else []
        for t in targets:
            if isinstance(t, ast.Name) and constant(n.value) is not None:
                out[t.id] = n.value.value
            elif isinstance(t, ast.Tuple) and isinstance(n.value, ast.Tuple):
                out.update({a.id: b.value for a, b in zip(t.elts, n.value.elts, strict=False) if isinstance(a, ast.Name) and constant(b) is not None})
    return out


def is_meta(e, names):
    """Is this expression an item's metadata: a name bound to it, meta_of(…), x["metadata"], x.get("metadata"), or one of these `or` something."""
    if isinstance(e, ast.Name):
        return e.id in names
    if isinstance(e, ast.BoolOp):
        return is_meta(e.values[0], names)
    if isinstance(e, ast.Subscript):
        return constant(e.slice) == "metadata"
    if isinstance(e, ast.Call):
        f = e.func
        if isinstance(f, ast.Name) and f.id in ("meta_of", "item_meta_of"):
            return True
        if isinstance(f, ast.Name) and f.id == "dict" and e.args:
            return is_meta(e.args[0], names)
        return isinstance(f, ast.Attribute) and f.attr in ("get", "setdefault") and bool(e.args) and constant(e.args[0]) == "metadata"
    return False


def keys_read(tree, own, imported):
    """The metadata keys a module reads or writes by a literal or a constant, with a line each. `own` are its constants; `imported` maps an imported module's name to that module's."""
    out = {}

    def key_of(e):
        if constant(e) is not None:
            return e.value
        if isinstance(e, ast.Name):
            return own.get(e.id)
        if isinstance(e, ast.Attribute) and isinstance(e.value, ast.Name):
            return imported.get(e.value.id, {}).get(e.attr)
        return None

    for fn in (n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))):
        names = {a.arg for a in fn.args.args + fn.args.kwonlyargs if a.arg in ("meta", "metadata", "md")}
        for _ in (1, 2):
            names |= {n.targets[0].id for n in ast.walk(fn) if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name) and is_meta(n.value, names)}
        for n in ast.walk(fn):
            key = recv = None
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in ("get", "pop", "setdefault") and n.args:
                key, recv = key_of(n.args[0]), n.func.value
            elif isinstance(n, ast.Subscript):
                key, recv = key_of(n.slice), n.value
            if key and recv is not None and is_meta(recv, names):
                out.setdefault(key, n.lineno)
    return out


root = pathlib.Path(STACK)
trees = {".".join(p.relative_to(root).with_suffix("").parts): ast.parse(p.read_text(encoding="utf-8")) for p in sorted((root / "stackshot").rglob("*.py"))}
consts = {name: module_constants(t) for name, t in trees.items()}
used = collections.defaultdict(list)
for name, tree in trees.items():
    if name.split(".")[1] not in ("model", "service"):
        continue
    own, imported = dict(consts[name]), {}
    for n in ast.walk(tree):
        if isinstance(n, ast.ImportFrom) and n.module:
            for a in n.names:
                if f"{n.module}.{a.name}" in consts:
                    imported[a.asname or a.name] = consts[f"{n.module}.{a.name}"]
                elif a.name in consts.get(n.module, {}):
                    own[a.asname or a.name] = consts[n.module][a.name]
    for key, line in keys_read(tree, own, imported).items():
        used[key].append(f"{name}:{line}")

probe = ast.parse('def f(item):\n    meta = meta_of(item)\n    return meta.get("nxet"), item["metadata"][KEY], other.get("not_metadata")\n')
check("3 the reader of the sources sees a mistyped key and a constant, and nothing else", sorted(keys_read(probe, {"KEY": "k"}, {})) == ["k", "nxet"], keys_read(probe, {"KEY": "k"}, {}))
declared = {f.name for f in schema.fields(schema.Metadata)}
check("3 the sources were read (well over a hundred keys)", len(used) > 100, len(used))
undeclared = {k: v[:3] for k, v in used.items() if k not in declared}
check("3 every metadata key of model/ and service/ is declared in stackshot/model/schema.py", not undeclared, undeclared)

# ---- 4: the declarations
for cls in (schema.Item, schema.Metadata):
    bad = [f.name for f in schema.fields(cls) if not isinstance(f.generation, schema.Generation) or not f.about.strip()]
    check(f"4 {cls.__name__}: every field has a generation and a description", not bad, bad)

import item_fields

check("4 the table of fields in docs/item-model is the schema's (python3 tools/item_fields.py)", item_fields.main(["--check"]) == 0)
check("4 …and the page holds it", item_fields.render() in (root / "docs" / "item-model.md").read_text(encoding="utf-8"))
pairs = [f"{name}:{n.lineno}" for name, tree in trees.items() for n in ast.walk(tree)
         if isinstance(n, (ast.Tuple, ast.List, ast.Set)) and len(n.elts) == 2 and {constant(e) for e in n.elts} == set(schema.NEEDS_KINDS)]
check("4 the pair of needs kinds is written once, in the schema", [p.split(":")[0] for p in pairs] == ["stackshot.model.schema"], pairs)

print(("FAILED" if fails else "ok") + ": item schema scenario")
sys.exit(1 if fails else 0)
