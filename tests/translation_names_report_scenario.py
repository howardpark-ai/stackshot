"""Scenario test for tools/translation_names_report.py: the read-only list of person-name candidates of open items and what their Korean text holds for each.

  1  a name that is gone from the Korean text is listed first, with its Korean sentence, and `latin_in_korean` false; a name that stays is listed with it true
  2  not names: sentence-start words, product words, a word of the glossary file, code, links, a closed item, a test item
  3  the names file's entry is marked `mapped`
  4  --json and the text form, --max caps the rows, the counts; a board that cannot be read does not stop the others; exit 0 always, nothing is written

    tests/run-suite translation_names_report  -> exit 0 / 1"""
import contextlib, io, json, os, pathlib, re, sys

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
sys.path.insert(0, STACK)
tmp = _scratch.mkdtemp(prefix="names-report-"); T = pathlib.Path(tmp)

toml = _instance.apply(_instance.base_toml())
for key, val in (("store", f"{tmp}/store"), ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_FLEET_DIR=f"{tmp}/fleet")
for d in ("store/a", "state/translations/ko", "secrets", "boards/broken"): (T / d).mkdir(parents=True)
(T / "boards/broken/stackshot.toml").write_text("not = [toml", encoding="utf-8")

from stackshot.core import config as cfg                     # noqa: E402
from stackshot.service import translate as tr                # noqa: E402
from stackshot.tools import translation_names_report as rep  # noqa: E402

FAILS = []


def check(name, ok, got=None):
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else f"   got: {got!r}"))
    if not ok:
        FAILS.append(name)


ALEX_KO = chr(0xC54C) + chr(0xB809) + chr(0xC2A4)
GUESS_KO = chr(0xC568) + chr(0xB9AD) + chr(0xC2A4)
SAM_KO_REST = chr(0xB2D8) + chr(0xC744)                      # filler Korean words around the names
KO = chr(0xBC88) + chr(0xC5ED)
GLOSS = T / "glossary.json"
NAMES = T / "names.json"
GLOSS.write_text(json.dumps({"avoid": [{"word": "Dispatcher", "hook": True, "regex": "Dispatcher", "use": ["Router"]}]}), encoding="utf-8")
NAMES.write_text(json.dumps({"Alex Example": ALEX_KO}), encoding="utf-8")
cfg.CFG["glossary"] = {"terms": str(GLOSS)}
cfg.CFG["translate"] = {"names_file": str(NAMES)}
cfg.CFG["board_create"] = {"boards_dir": str(T / "boards")}


def put(n, subject, description="", status="open", test=False):
    meta = {"test": True} if test else {}
    (T / "store/a" / f"{n}.json").write_text(json.dumps({"id": str(n), "subject": subject, "description": description, "status": status, "metadata": meta}), encoding="utf-8")


def korean(n, pairs):
    (T / "state/translations/ko" / f"a{n}.json").write_text(json.dumps({"strings": {tr.key(s): k for s, k in pairs}, "tries": {}}, ensure_ascii=False), encoding="utf-8")


S1 = "Alex Example asked Sam Sample to review the draft today."
S2 = "Please check Slack and the Dispatcher with Lee Person about `Hidden Name` and https://example.com/Some/Path now."
put(1, S1, S2)
korean(1, [(S1, f"{KO} {GUESS_KO} {KO} Sam Sample {KO}."), (S2, f"{KO} Lee Person {KO}.")])
put(2, "Closed Person fixed the sample bug quickly in the code.", status="completed")
korean(2, [("Closed Person fixed the sample bug quickly in the code.", KO)])
put(3, "Test Person only exists for a test of the store, nothing more.", test=True)
put(4, "Pat Nothing has no Korean text stored for this one item yet.")

out = io.StringIO()
with contextlib.redirect_stdout(out):
    rc = rep.main(["--json"])
res = json.loads(out.getvalue())
rows = res["rows"]
names = [r["name"] for r in rows]
check("report: exit 0, one JSON object with counts and rows", rc == 0 and set(res) == {"counts", "rows"}, res)
check("report: the candidates are the person names of the open item with Korean text", sorted(names) == ["Alex Example", "Lee Person", "Sam Sample"], names)
by = {r["name"]: r for r in rows}
check("report: a name gone from the Korean text is listed first, with latin_in_korean false and the Korean sentence", rows[0]["name"] == "Alex Example" and rows[0]["latin_in_korean"] is False and GUESS_KO in rows[0]["korean"], rows[:1])
check("report: a name that stays in the Korean text says so", by["Sam Sample"]["latin_in_korean"] is True and by["Lee Person"]["latin_in_korean"] is True)
check("report: the mapped name is marked", by["Alex Example"]["mapped"] is True and by["Sam Sample"]["mapped"] is False)
check("report: sentence-start words, product words, glossary words, code and links are no names; a closed, a test and an untranslated item add nothing",
      not any(w in " ".join(names) for w in ("Please", "Slack", "Dispatcher", "Hidden", "Some", "Closed", "Test", "Pat")), names)
c = res["counts"]
check("report: the counts", c["open_items"] == 2 and c["items_with_korean"] == 1 and c["candidates"] == 3 and c["latin_missing_in_korean"] == 1 and c["shown"] == 3 and c["boards"] == 1 and c["boards_unreadable"] == 1, c)
check("report: the row says the item, the subject and the English sentence", by["Alex Example"]["item"] == "a1" and by["Alex Example"]["board"] == "main" and by["Alex Example"]["subject"] == S1 and by["Alex Example"]["english"] == S1, by["Alex Example"])

out = io.StringIO()
with contextlib.redirect_stdout(out):
    rc = rep.main(["--max", "1"])
text = out.getvalue()
check("report: --max caps the rows, the counts still say how many there were, and the text form names the row", rc == 0 and text.count("  name: ") == 1 and "candidates=3" in text and "shown=1" in text and "latin still in the Korean: NO" in text, text)

before = sorted((str(p), p.read_bytes()) for p in T.rglob("*.json") if "boards" not in str(p))
with contextlib.redirect_stdout(io.StringIO()):
    rep.main([])
check("report: read only, nothing written", before == sorted((str(p), p.read_bytes()) for p in T.rglob("*.json") if "boards" not in str(p)))

cfg.CFG["paths"] = {}
out = io.StringIO()
with contextlib.redirect_stdout(out):
    rc = rep.main([])
check("report: a config it cannot use still exits 0, with one line", rc == 0 and out.getvalue().startswith("translation_names_report: cannot run"), out.getvalue())

print(f"{len(FAILS)} failed" if FAILS else "all passed")
sys.exit(1 if FAILS else 0)
