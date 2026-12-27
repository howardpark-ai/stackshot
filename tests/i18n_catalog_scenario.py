"""Scenario test for the English interface copy (stackshot/web/i18n_catalog.json) and its validator (tools/i18n_catalog_check.py).

Covers:
  * the real file: it parses, is an object of strings, is written the way the converter wrote it (UTF-8, 2-space indent, a trailing newline), and the validator finds nothing wrong with it
    against the real call sites in stackshot/;
  * the module stackshot.web.i18n_catalog still exposes CATALOG, equal to the file, and i18n.EN holds every key of it;
  * the built wheel (`uv build --wheel`, into a scratch folder) holds stackshot/web/i18n_catalog.json, byte for byte the file in the tree: the module reads it at import, so a wheel without it cannot start;
  * the validator, in a throwaway tree, refuses: a file that is not JSON, a key written twice, a top level that is not an object, a value that is not text, an unbalanced brace, a positional field, a field name that is not an
    identifier, a text whose fields differ from the ones a Python call or a page script (in a Python string or a .js file) passes (a missing, an extra and a renamed one); and lets through a call that spreads its fields or passes a variable.

    tests/run-suite i18n_catalog        → exit 0 / 1"""
import json, os, pathlib, shutil, subprocess, sys, zipfile

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, STACK); sys.path.insert(0, os.path.join(STACK, "tools"))
import _scratch
import i18n_catalog_check as chk
from stackshot.web import i18n, i18n_catalog

ran, fails = [], []
def check(name, ok, detail=""):
    ran.append(name)
    if not ok:
        fails.append(name); print(f"FAIL {name}: {detail}")

REAL = pathlib.Path(STACK, chk.CATALOG)
raw_text = REAL.read_text(encoding="utf-8")
raw = json.loads(raw_text)
check("the file is an object of strings", isinstance(raw, dict) and len(raw) > 800 and all(isinstance(k, str) and isinstance(v, str) for k, v in raw.items()))
check("the file is written as the converter writes it (2-space indent, UTF-8, trailing newline)", raw_text == json.dumps(raw, ensure_ascii=False, indent=2) + "\n")
check("the validator finds nothing wrong with the real tree", chk.check(pathlib.Path(STACK)) == [], chk.check(pathlib.Path(STACK))[:5])
check("the module still exposes CATALOG, equal to the file", i18n_catalog.CATALOG == raw and list(i18n_catalog.CATALOG) == list(raw))
check("the string table holds every key of the file", all(i18n.EN[k] == v for k, v in raw.items()))
sites = [c for p in chk.sources(pathlib.Path(STACK)) for c in chk.calls(p)]
check("the validator reads call sites in Python and in page scripts (it is not passing for lack of looking)", len(sites) > 300 and any(f for _k, f, _l in sites if f), len(sites))

tmp = _scratch.mkdtemp(prefix="i18ncat-"); T = pathlib.Path(tmp)
def tree(catalog, py="", name="mod.py"):
    root = T / "t"
    shutil.rmtree(root, ignore_errors=True)
    (root / "stackshot/web").mkdir(parents=True)
    (root / chk.CATALOG).write_text(catalog if isinstance(catalog, str) else json.dumps(catalog), encoding="utf-8")
    (root / "stackshot" / name).parent.mkdir(exist_ok=True)
    (root / "stackshot" / name).write_text(py, encoding="utf-8")
    return chk.check(root)

check("a clean tree passes", tree({"a.b": "Hi {who}", "c.d": "Plain"}, 't("a.b", who=1)\n_t("c.d")\ni18n.t("a.b", "ko", who=2)\n') == [])
check("a file that is not JSON is refused", any("cannot be read" in p for p in tree("{not json")))
check("a key written twice is refused, not read as the last one", any("written twice" in p and "a.b" in p for p in tree('{"a.b": "One", "c.d": "Two", "a.b": "Three"}')))
check("a top level that is not an object is refused", any("not an object" in p for p in tree("[1, 2]")))
check("a value that is not text is refused", any("not a string" in p for p in tree({"a.b": 3})))
check("an unbalanced brace is refused", any("a.b" in p and "plain template" in p for p in tree({"a.b": "Hi {who"})))
check("a positional field is refused", any("plain template" in p for p in tree({"a.b": "Hi {}"})))
check("a field that is not an identifier is refused", any("plain template" in p for p in tree({"a.b": "Hi {a.b} {c[0]}"})))
check("a format spec is refused", any("plain template" in p for p in tree({"a.b": "Hi {n:>4}"})))
check("a call that lacks a field the text has is refused", any("mod.py:1" in p and "a.b" in p for p in tree({"a.b": "Hi {who}"}, 't("a.b")\n')))
check("a call that passes a field the text lacks is refused", any("mod.py:1" in p for p in tree({"a.b": "Hi"}, 't("a.b", who=1)\n')))
check("a call that renames a field is refused", any("mod.py:1" in p for p in tree({"a.b": "Hi {who}"}, 'i18n.t("a.b", whom=1)\n')))
check("a page script call is read: a missing and a renamed field are refused", any("a.b" in p for p in tree({"a.b": "Hi {who}"}, "X = \"SST('a.b')\"\n")) and any("a.b" in p for p in tree({"a.b": "Hi {who}"}, "X = \"SST('a.b',{whom:r.x})\"\n")))
check("a page script call that passes the fields (shorthand, nested braces and strings in the values) passes",
      tree({"a.b": "Hi {who} {n}"}, "X = \"SST('a.b',{who:f({a:1,b:'}'}),n})\"\n") == [])
check("a page script kept as a .js file is read: a renamed field is refused at its line", any("static/p.js:2" in p and "a.b" in p for p in tree({"a.b": "Hi {who}"}, "var x;\nSST('a.b',{whom:r.x})\n", "static/p.js")))
check("a call that spreads its fields, or passes a variable, is not checked", tree({"a.b": "Hi {who}"}, 't("a.b", **d)\nX = "SST(\'a.b\',v)"\n') == [])
check("a key with no literal call site gets the template check only", tree({"a.b": "Hi {who}"}, 't(k, who=1)\n') == [])
check("the lang keyword is not a field", tree({"a.b": "Hi {who}"}, 't("a.b", lang="ko", who=1)\n') == [])

# the built wheel carries the file the module loads at import
whl_dir = T / "wheel"
built = subprocess.run(["uv", "build", "--wheel", "--out-dir", str(whl_dir), STACK], capture_output=True, text=True)
wheels = sorted(whl_dir.glob("*.whl"))
check("a wheel builds", built.returncode == 0 and len(wheels) == 1, (built.stdout + built.stderr)[-600:])
if wheels:
    member = "stackshot/web/i18n_catalog.json"
    with zipfile.ZipFile(wheels[0]) as z:
        check("the built wheel holds stackshot/web/i18n_catalog.json, the same bytes as the tree's", member in z.namelist() and z.read(member) == REAL.read_bytes(), [n for n in z.namelist() if "i18n" in n])

n_bad = len(fails)
print(f"{len(ran) - n_bad}/{len(ran)} checks passed")
sys.exit(1 if n_bad else 0)
