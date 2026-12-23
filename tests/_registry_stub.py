"""tests/_registry_stub.py: an uncached replacement for `anchors.registry`, for the suites that only read this board's page registry and project record.

The real `registry()` (stackshot/anchors/anchors.py) builds the page registry from store/projects.json, lays the project record over it (project_registry.apply), then lays the other boards' agents
(`_lay_other_boards`), and keeps the result by file stamp (`_fc.derived`). A suite that has no other board needs neither of the last two. The stub returns `LiveRegistry(<the "pages" of projects.json, the project record laid over them>)` (the record is where a project's agents are):
no other board, no cache. The type stays LiveRegistry, so a front lookup still takes it for the live registry. A file that cannot be read gives {}, as the real one does.

    install()      swap the stub in. If stackshot.anchors.anchors is not imported yet, the swap waits for its import (a module that is imported first reads its config, and a suite sets the config
                   before it imports stackshot); it is made as that module finishes loading, before any importer sees it.
    uninstall()    put the real function back, and drop a swap that still waits.
    installed()    True while the stub is in.

Both are safe to call twice. A suite whose subject is the real chain (the other boards, the cache) does not install it.

With STACKSHOT_REGISTRY_STUB_LOG=<file> in the environment each call of the stub appends one byte to that file, so a run can count its calls.

The hook that installs it in a whole run is tests/_registry_stub_hook/sitecustomize.py (see there).
"""
import importlib.abc, importlib.machinery, json, os, sys

TARGET = "stackshot.anchors.anchors"
_real = None              # the real registry(), kept while the stub is in
_finder = None            # the finder that waits for the import of TARGET


def _stub_registry():
    A = sys.modules[TARGET]
    log = os.environ.get("STACKSHOT_REGISTRY_STUB_LOG")
    if log:                          # a run that wants to know the stub was used: one byte per call, appended to this file (every process of the run adds to it)
        with open(log, "ab") as f:
            f.write(b".")
    try:
        with open(A.REGISTRY, encoding="utf-8") as f:
            return A.LiveRegistry(A._pr.apply(json.load(f).get("pages", {}) or {}))
    except Exception:
        return {}


def _swap(mod):
    global _real
    if mod.registry is not _stub_registry:
        _real = mod.registry
        mod.registry = _stub_registry


class _Loader(importlib.abc.Loader):
    def __init__(self, inner):
        self.inner = inner

    def create_module(self, spec):
        return self.inner.create_module(spec)

    def exec_module(self, module):
        self.inner.exec_module(module)
        if _finder is not None:          # uninstall() came in before the import finished: nothing to swap
            _swap(module)


class _Finder(importlib.abc.MetaPathFinder):
    def find_spec(self, name, path=None, target=None):
        if name != TARGET:
            return None
        spec = importlib.machinery.PathFinder.find_spec(name, path)
        if spec is not None and spec.loader is not None:
            spec.loader = _Loader(spec.loader)
        return spec


def install():
    global _finder
    mod = sys.modules.get(TARGET)
    if mod is not None:
        _swap(mod)
    elif _finder is None:
        _finder = _Finder()
        sys.meta_path.insert(0, _finder)


def uninstall():
    global _finder, _real
    if _finder is not None:
        if _finder in sys.meta_path:
            sys.meta_path.remove(_finder)
        _finder = None
    mod = sys.modules.get(TARGET)
    if mod is not None and _real is not None:
        mod.registry = _real
    _real = None


def installed():
    mod = sys.modules.get(TARGET)
    return mod is not None and mod.registry is _stub_registry
