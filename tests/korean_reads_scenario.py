"""Scenario test for the item text that the client API's For you, holds, answer and search reads give a Korean reader (`locale=ko`; service/client_words.py) and that the board's For you list shows one: a scratch store,
translations written straight into the cache folder, no network, no model.

  1  `for-you`: the item's own words inside a row's line (its title, an ask) in Korean where stored, English where not; the words around them, the ids and every other field as they were; en, empty and absent are the
     same bytes as a board with no translation; a row with no item is left alone; another value is 400
  2  `holds`: the item's title in each line in Korean where stored; en and absent unchanged; another value is 400
  3  `answer`: the text and the step an answer quotes in Korean where stored; the kind, the option's label (what a script matches), the time unchanged; another value is 400
  4  `search`: subject and line in Korean where stored, the matching and the order as they were; an item with none stays English; another value is 400
  5  the board's For you list in a Korean page shows the same words, and in an English page the stored line

    tests/run-suite korean_reads  -> exit 0 / 1"""
import json, os, pathlib, re, shutil, sys, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
sys.path.insert(0, STACK)
tmp = _scratch.mkdtemp(prefix="koreanreads-"); T = pathlib.Path(tmp)

toml = _instance.apply(_instance.base_toml(), owner=True)
for key, val in (("store", f"{tmp}/store"), ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("repo", tmp), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "state", "secrets", "fleet", "brain/projects"): (T / d).mkdir(parents=True)
(T / "store/next-id").write_text("900"); (T / "store/anchors.json").write_text("{}")

from stackshot.web import server  # noqa: E402,F401  (installs the hooks the reads go through, as the real server does at its import)
from stackshot.github import ghsync as gh  # noqa: E402
from stackshot.service import client_reads as cr  # noqa: E402
from stackshot.service import foryou as fy  # noqa: E402
from stackshot.service import translate as tr  # noqa: E402
from stackshot.web import client_search as cs  # noqa: E402
from stackshot.web import i18n  # noqa: E402
from stackshot.web.tools import notes  # noqa: E402

FAILS = []


def check(name, ok, got=None):
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else f"   got: {str(got)[:700]}"))
    if not ok:
        FAILS.append(name)


def ko(n):      # a Korean text built from code points, so that no file holds Hangul
    return "".join(chr(0xAC00 + (n * 37 + i * 91) % 11000) for i in range(6)) + " " + "".join(chr(0xAC00 + (n * 53 + i * 17) % 11000) for i in range(4))


now = time.time()
E = {"title4": "Pick how the release goes out", "ask4": "Decide: ship today or wait for the next window", "step4": "review the two options",
     "title5": "Choose the color of the badge", "ask5": "Decide: blue or green for the badge",
     "desc4": "The release is ready\nTwo ways to ship it\nDone when it is out", "said4": "Ship it today please", "said5": "Use the blue one",
     "title6": "Fix", "title7": "Done", "title8": "Run"}      # short titles: under 12 characters, so the translator is never asked for them but its cache can hold them
K = {k: ko(i) for i, k in enumerate(E)}
K["desc4"] = "\n".join(ko(40 + i) for i in range(3))
HANGUL = re.compile("[\uac00-\ud7a3]")


def put(n, subject, **meta):
    rec = {"id": str(n), "subject": subject, "description": meta.pop("description", "A thing\nIt lives here\nDone when done"), "status": "open",
           "updated": now - 60, "state_updated": now - 60, "confirmed": now - 60, "metadata": {"project": "projects/alpha", "owner": "alpha-main", **meta}}
    (T / f"store/a/{n}.json").write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")


put(4, E["title4"], needs=["decision"], ask=E["ask4"], step=E["step4"], description=E["desc4"], then="alpha-main",
    answers=[{"ts": now - 30, "kind": "decision", "choice": "A", "text": E["said4"], "step": E["step4"], "via": "board"}])
put(6, E["title6"]); put(7, E["title7"]); put(8, E["title8"])
LONG_EN = "Lead " + "filler words " * 30 + "zebra crossing ahead"      # the matching word sits far into a line that the search cuts to a window
LONG_KO = ko(60) + " " + ko(61) * 30 + " zebra " + ko(62)
DESC9 = "First\n" + LONG_EN
put(9, "Crossing", description=DESC9)
put(5, E["title5"], needs=["decision"], ask=E["ask5"], then="alpha-main", answers=[{"ts": now - 20, "kind": "decision", "choice": "B", "text": E["said5"], "via": "board"}])

KO = {"a4": {E["title4"]: K["title4"], E["ask4"]: K["ask4"], E["step4"]: K["step4"], E["desc4"]: K["desc4"], E["said4"]: K["said4"]},      # a5 has none
      "a6": {E["title6"]: K["title6"]}, "a7": {E["title7"]: K["title7"]}, "a8": {E["title8"]: K["title8"]},
      "a9": {DESC9: ko(59) + "\n" + LONG_KO}}


def store_korean(on=True):
    shutil.rmtree(T / "state/translations", ignore_errors=True)
    if not on:
        return
    d = T / "state/translations/ko"
    d.mkdir(parents=True)
    for gid, strings in KO.items():
        (d / f"{gid}.json").write_text(json.dumps({"strings": {tr.key(s): v for s, v in strings.items()}, "tries": {}}, ensure_ascii=False), encoding="utf-8")


def get(what, **p):
    st, _ct, body = cr._client_get(what, p)
    return st, body


# ---------------------------------------------------------------- 1  for-you
fy.add(key="k1", kind="closed", gid="a4", item=gh.shown("a4"), what=f"closed by alpha-main (done): {E['title4']}", ts=now - 50)
fy.add(key="k2", kind="decision", gid="a4", item=gh.shown("a4"), what="needs your decision: " + E["ask4"], ts=now - 40)
fy.add(key="k3", kind="decision", gid="a5", item=gh.shown("a5"), what="needs your decision: " + E["ask5"], ts=now - 30)
fy.add(key="k4", kind="due", what="something with no item at all", ts=now - 20)
store_korean(False)
_s, plain = get("for-you")
store_korean(True)
check("for-you: en, empty and absent are the bytes of a board with no translation", get("for-you")[1] == get("for-you", locale="en")[1] == get("for-you", locale="")[1] == plain, get("for-you", locale="en")[1])
st, body = get("for-you", locale="ko")
rows = {r["id"]: r for r in json.loads(body)["rows"]}
base = {r["id"]: r for r in json.loads(plain)["rows"]}
by_kind = {r["kind"] + ":" + r["item"]: r for r in rows.values()}
closed = by_kind["closed:" + gh.shown("a4")]
check("for-you: the title inside the line is Korean and the words around it stay", st == 200 and closed["what"] == f"closed by alpha-main (done): {K['title4']}", closed)
check("for-you: the ask inside the line is Korean", by_kind["decision:" + gh.shown("a4")]["what"] == "needs your decision: " + K["ask4"], by_kind)
check("for-you: an item with none stays English", by_kind["decision:" + gh.shown("a5")]["what"] == "needs your decision: " + E["ask5"], by_kind)
check("for-you: a row with no item is left alone", rows[max(rows)]["what"] == "something with no item at all" or any(r["what"] == "something with no item at all" for r in rows.values()), rows)
check("for-you: no other field changes", all({k: v for k, v in rows[i].items() if k != "what"} == {k: v for k, v in base[i].items() if k != "what"} for i in rows), rows)
st, body = get("for-you", locale="fr")
check("for-you: another locale is refused", st == 400 and "locale" in body, (st, body))

# a short title is swapped where the line shows the title, never inside the words the server wrote around it
fy.add(key="k6", kind="closed", gid="a6", item=gh.shown("a6"), what=f"closed by Fixer-main (done): {E['title6']}", ts=now - 10)
fy.add(key="k7", kind="closed", gid="a7", item=gh.shown("a7"), what=f"closed by alpha-main (done): {E['title7']} \u2014 {E['title7']} by hand", ts=now - 9)
fy.add(key="k8", kind="reopened", gid="a8", item=gh.shown("a8"), what=f"reopened by Runner-main: {E['title8']}", ts=now - 8)
rows_ko = {r["item"]: r["what"] for r in json.loads(get("for-you", locale="ko")[1])["rows"]}
check("for-you: a short title is Korean where the line shows it, not inside the word of the server's own text", rows_ko[gh.shown("a6")] == f"closed by Fixer-main (done): {K['title6']}", rows_ko)
check("for-you: a title that the line says twice is swapped where it is the title only", rows_ko[gh.shown("a7")] == f"closed by alpha-main (done): {K['title7']} \u2014 {E['title7']} by hand", rows_ko)
check("for-you: a short title after the words of the reopen line", rows_ko[gh.shown("a8")] == f"reopened by Runner-main: {K['title8']}", rows_ko)

# ---------------------------------------------------------------- 2  holds
notes._holds_unexplained = lambda: [{"gid": "a4", "owner": "alpha-main", "wake": "", "by": "", "at": 0, "subject": "alpha \u00b7 " + E["title4"]},
                                    {"gid": "a5", "owner": "alpha-main", "wake": "", "by": "", "at": 0, "subject": E["title5"]}]
store_korean(False)
_s, plain_h = get("holds")
store_korean(True)
check("holds: en and absent are the bytes of a board with no translation", get("holds")[1] == get("holds", locale="en")[1] == plain_h and E["title4"] in plain_h, plain_h)
st, body = get("holds", locale="ko")
lines = body.splitlines()
check("holds: the title is Korean where stored, the group before it and the rest of the line stay", st == 200 and lines[1].endswith("alpha \u00b7 " + K["title4"]) and lines[1].startswith(gh.shown("a4") + " \u00b7 mover alpha-main"), lines)
check("holds: an item with none stays English", lines[2].endswith(E["title5"]), lines)
check("holds: another locale is refused", get("holds", locale="fr")[0] == 400)

# ---------------------------------------------------------------- 3  answer
store_korean(False)
_s, plain_a = get("answer", key="a4")
store_korean(True)
check("answer: en and absent are the bytes of a board with no translation", get("answer", key="a4")[1] == get("answer", key="a4", locale="en")[1] == plain_a and E["said4"] in plain_a, plain_a)
st, body = get("answer", key="a4", locale="ko")
kind, choice, text = body.rstrip("\n").split("\t")[:3]
check("answer: the text is Korean, the kind and the option's label are as stored", st == 200 and (kind, choice, text) == ("decision", "A", K["said4"]), body)
check("answer: the time field is as it was", body.rstrip("\n").split("\t")[3:] == plain_a.rstrip("\n").split("\t")[3:], body)
check("answer: an item with none stays English", get("answer", key="a5", locale="ko")[1] == get("answer", key="a5")[1] and E["said5"] in get("answer", key="a5", locale="ko")[1])
check("answer: another locale is refused, an unknown key is still 404", get("answer", key="a4", locale="fr")[0] == 400 and get("answer", key="a999", locale="ko")[0] == 404)

# ---------------------------------------------------------------- 4  search
store_korean(False)
_s, plain_s = cs.payload({"q": "ship"})
store_korean(True)
check("search: en, empty and absent are the answer of a board with no translation", cs.payload({"q": "ship"}) == cs.payload({"q": "ship", "locale": "en"}) == cs.payload({"q": "ship", "locale": ""}) == (200, plain_s) and plain_s["total"] == 1, plain_s)
st, ks = cs.payload({"q": "ship", "locale": "ko"})
hit = ks["items"][0] if st == 200 and ks["items"] else {}
check("search: the subject and the matching line are Korean", hit.get("subject") == K["title4"] and hit.get("line") == K["desc4"].splitlines()[1], ks)
check("search: the matching, the count and the other fields are as they were", st == 200 and ks["total"] == plain_s["total"] and ks["query"] == plain_s["query"] and {k: v for k, v in hit.items() if k not in ("subject", "line")} == {k: v for k, v in plain_s["items"][0].items() if k not in ("subject", "line")}, ks)
st, k2 = cs.payload({"q": "badge", "locale": "ko"})
check("search: an item with none stays English", st == 200 and k2["items"][0]["subject"] == E["title5"] and k2["items"][0]["line"] == cs.payload({"q": "badge"})[1]["items"][0]["line"], k2)
st, kz = cs.payload({"q": "zebra", "locale": "ko"})
check("search: the Korean line is cut around the word that matched, as the English one is", st == 200 and kz["items"] and "zebra" in kz["items"][0]["line"] and kz["items"][0]["line"].startswith("\u2026"), kz)
st, subj_only = cs.payload({"q": "release", "locale": "ko"})
check("search: a match in the subject alone gives the Korean subject as the line, or a Korean line", st == 200 and HANGUL.search(subj_only["items"][0]["line"]) is not None, subj_only)
st, body = cs.payload({"q": "ship", "locale": "fr"})
check("search: another locale is refused", st == 400 and "locale" in str(body), (st, body))

# ---------------------------------------------------------------- 5  the board's For you list
from stackshot.web.ui import render as _rmod  # noqa: E402
board = _rmod.Board(str(T / "store"))
with i18n.use("ko"):
    page_ko = board.for_you_html()
page_en = board.for_you_html()
check("board: a Korean page shows the Korean title inside the row's line", K["title4"] in page_ko and E["title4"] not in page_ko, page_ko[:600])
check("board: an English page shows the line as stored", E["title4"] in page_en and not HANGUL.search(page_en), page_en[:600])

shutil.rmtree(T / "state/translations", ignore_errors=True)
print(f"{len(FAILS)} failed" if FAILS else "all passed")
sys.exit(1 if FAILS else 0)
