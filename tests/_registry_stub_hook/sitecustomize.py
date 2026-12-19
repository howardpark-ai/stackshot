"""Installs tests/_registry_stub.py in every Python process of a run that has STACKSHOT_REGISTRY_STUB=1 in its environment, with this folder first on PYTHONPATH.

Python runs the first `sitecustomize` on sys.path after site has read the .pth files. Coverage starts from a .pth file of its own (a1_coverage.pth, which reads COVERAGE_PROCESS_START),
so it is not shadowed. The system's own sitecustomize (the distribution's crash hook) is, so this file runs the next one it finds on sys.path before it does its own work.
"""
import importlib.machinery, importlib.util, os, sys

_here = os.path.dirname(os.path.abspath(__file__))
_rest = [p for p in sys.path if os.path.abspath(p or ".") != _here]
_spec = importlib.machinery.PathFinder.find_spec("sitecustomize", _rest)
if _spec is not None and _spec.loader is not None:
    try:
        _spec.loader.exec_module(importlib.util.module_from_spec(_spec))
    except Exception:
        pass

if os.environ.get("STACKSHOT_REGISTRY_STUB") == "1":
    _path = os.path.join(os.path.dirname(_here), "_registry_stub.py")
    _s = importlib.util.spec_from_file_location("_registry_stub", _path)
    _m = importlib.util.module_from_spec(_s)
    sys.modules["_registry_stub"] = _m
    _s.loader.exec_module(_m)
    _m.install()
