"""Scenario test for statefile.read_object: a state file read as a JSON object, None for one that gives none, and the file left as it was.
A scratch folder; no live store, no network, no server.

    tests/run-suite read_object        → exit 0 / 1"""
import json, os, pathlib, sys

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR); sys.path.insert(0, STACK)
import _scratch

from stackshot.core import statefile

fails = []; ran = []
def check(name, ok, detail=""):
    ran.append(name)
    if not ok: fails.append(name); print(f"FAIL {name}\n     {str(detail)[:900]}")

def raised(f):
    """the exception `f()` raised, None when it returned"""
    try: f()
    except BaseException as e: return e
    return None

T = pathlib.Path(_scratch.mkdtemp(prefix="read-object-"))
p = T / "record.json"
def names(): return sorted(x.name for x in T.iterdir())

check("no file reads as None and makes none", statefile.read_object(p) is None and names() == [], names())
p.write_text(json.dumps({"a": "é"}, ensure_ascii=False), encoding="utf-8")
check("an object is returned, read as utf-8", statefile.read_object(p) == {"a": "é"}, statefile.read_object(p))
p.write_text("{}", encoding="utf-8")
check("an empty object is an object, not None", statefile.read_object(p) == {}, statefile.read_object(p))
for label, raw in (("a list", b"[1]"), ("a number", b"1"), ("null", b"null"), ("a torn file", b"{"), ("an empty file", b""), ("not utf-8", b"\xff"), ("a byte-order mark", b"\xef\xbb\xbf{}")):
    p.write_bytes(raw)
    got = statefile.read_object(p)
    check(f"{label} reads as None and the file stays as it was", got is None and p.read_bytes() == raw and names() == ["record.json"], (got, names()))
p.unlink(); p.mkdir()
check("a file that cannot be read reads as None", statefile.read_object(p) is None)
p.rmdir()
p.write_text("[" * 200000, encoding="utf-8")
e = raised(lambda: statefile.read_object(p))
check("nesting deeper than the parser goes raises, as json.loads does", isinstance(e, RecursionError), e)

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
