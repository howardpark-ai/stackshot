"""Scenario test for the language of the kept home rows (stackshot/web/home_rows.py `read`): the rows are drawn in the language of the request that draws them and kept for CACHE_SECONDS, so the
copy kept for one language must never be handed to a request that reads another. The all-boards page (web/all_boards.py) asks for the board's own rows in the signed-in person's language, and the
front door's read (routes/door_home.py) asks for the same viewer's rows in the language of its own request; before the copy was kept per language as well, whichever drew first in a 5 s window
decided the Done chip's words (and every other word of the rows) for the other: a Korean page showed `Done`.

  1  the same viewer read in English and then in Korean, inside the cache time: each gets its own language's words, and a second read in each is the kept copy (drawn once per language)
  2  the other order (Korean first) gives the same
  3  a viewer's copy and another viewer's copy stay apart, and `clear()` drops every language's copy

    tests/run-suite home_rows_lang      -> exit 0 / 1"""
import json, os, re, sys, pathlib
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="home-rows-lang-"); T = pathlib.Path(tmp)
toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml = _instance.set_person(toml, "ada")
assert re.search(r"(?m)^# locale_dir = ", toml), "the example config has no locale_dir line to turn on"
toml = re.sub(r'(?m)^# locale_dir = "[^"]*"', f'locale_dir = "{tmp}/locales"', toml, count=1)
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "locales").mkdir()
KO_DONE = chr(0xC644) + chr(0xB8CC)      # the Korean word for Done, written by code point: no file of the repository holds a Hangul letter
(T / "locales/ko.json").write_text(json.dumps({"home.step_done": KO_DONE}, ensure_ascii=True), encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off"); os.environ.pop("STACKSHOT_URL", None)
sys.path.insert(0, STACK)

from stackshot.web import home_rows as _rows, i18n as _i18n

ran, fails = [], []
def check(name, cond, got=None):
    ran.append(name)
    if not cond:
        fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:600]}" if got is not None else ""), flush=True)

drawn = []
def fake_draw(viewer, page=1):
    """What `_draw` does with the language: the Done chip's words are the request's, here and now."""
    drawn.append((viewer, _i18n.current()))
    return {"v": _rows.VERSION, "chip": _i18n.t("home.step_done"), "viewer": viewer}
_rows._draw = fake_draw

def read(viewer, lang):
    with _i18n.use(lang):
        return _rows.read(viewer)

check("0 the Korean catalog loads, so the check below is about the cache and not a missing catalog", _i18n.t("home.step_done", "ko") == KO_DONE and _i18n.t("home.step_done", "en") == "Done", _i18n.t("home.step_done", "ko"))

# 1 English first, then Korean, inside the cache time
_rows.clear(); drawn.clear()
en1, ko1 = read("", "en"), read("", "ko")
check("1 English then Korean: the English read says Done", en1["chip"] == "Done", en1)
check("1 English then Korean: the Korean read is not the English copy", ko1["chip"] == KO_DONE, ko1)
en2, ko2 = read("", "en"), read("", "ko")
check("1 a second read in each language is its kept copy (no new draw)", en2 is en1 and ko2 is ko1 and len(drawn) == 2, drawn)

# 2 Korean first
_rows.clear(); drawn.clear()
ko3, en3 = read("", "ko"), read("", "en")
check("2 Korean then English: each reads its own words", (ko3["chip"], en3["chip"]) == (KO_DONE, "Done"), (ko3, en3))

# 3 viewers stay apart; clear drops every language's copy
_rows.clear(); drawn.clear()
a_en, b_en, a_ko = read("ada", "en"), read("bea", "en"), read("ada", "ko")
check("3 each viewer and language has its own copy", (a_en["viewer"], b_en["viewer"], a_ko["viewer"], a_en["chip"], a_ko["chip"]) == ("ada", "bea", "ada", "Done", KO_DONE), (a_en, b_en, a_ko))
_rows.clear(); drawn.clear()
read("ada", "en"); read("ada", "ko")
check("3 clear() drops each language's copy: the next reads draw again", len(drawn) == 2, drawn)

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
