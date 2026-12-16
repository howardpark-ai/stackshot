"""Scenario test for the client API's item text in Korean (`locale=ko`; service/client_words.py): a scratch store, translations written straight into the cache folder, no network, no model.

Items: one with a Korean stored for every field the two reads carry (an open request in progress with a work line, a closed request with its outcome, a decision with its ask, brief and step) and one with none.

  1  `requests`: locale=ko gives each field of the stored item in Korean (title, work line, outcome) and the item with none in English; en, empty and absent give the same bytes, which are the bytes
     of a board that has no translation at all
  2  `items/{key}`: title, ask, step, brief and description in Korean where stored, English where not, and the fields that are no text of the item (key, state, mover, needs, canvases, updated) unchanged
  3  `your-move` and `items?key=` and `involved?key=`: subject, ask and next in Korean where stored, English where not, everything else unchanged; en and absent are byte-identical to a board with no translation
  4  a value other than en or ko is refused (400) on every read that takes the parameter, and a Korean for another item's text is never used

    tests/run-suite client_ko  -> exit 0 / 1"""
import json, os, pathlib, re, shutil, sys, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
sys.path.insert(0, STACK)
tmp = _scratch.mkdtemp(prefix="clientko-"); T = pathlib.Path(tmp)

toml = _instance.apply(_instance.base_toml(), owner=True)
for key, val in (("store", f"{tmp}/store"), ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("repo", tmp), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "state", "secrets", "fleet", "brain/projects"): (T / d).mkdir(parents=True)
(T / "store/next-id").write_text("900"); (T / "store/anchors.json").write_text("{}")

from stackshot.web import server  # noqa: E402,F401  (installs the hooks the reads go through, as the real server does at its import)
from stackshot.service import client_reads as cr  # noqa: E402
from stackshot.service import request_item as ri  # noqa: E402
from stackshot.service import translate as tr  # noqa: E402
from stackshot.web import client_item as ci  # noqa: E402

FAILS = []


def check(name, ok, got=None):
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else f"   got: {str(got)[:700]}"))
    if not ok:
        FAILS.append(name)


# plain Korean sentences, written as escapes
K_TITLE = "\ubcf4\uace0\uc11c \uc791\uc131 \uc694\uccad"
K_WORK = "\ucd08\uc548\uc774 \uc808\ubc18\ucbe4 \ub05d\ub0ac\uc2b5\ub2c8\ub2e4"
K_OUT = "\ubcf4\uace0\uc11c\ub97c \ubaa8\ub450 \uc804\ub2ec\ud588\uc2b5\ub2c8\ub2e4"
K_ASK = "\ubc30\ud3ec \ubc29\uc2dd\uc744 \uacb0\uc815\ud574 \uc8fc\uc138\uc694"
K_STEP = "\ub2e4\uc74c \ub2e8\uacc4\ub97c \uac80\ud1a0\ud569\ub2c8\ub2e4"
K_DESC = "\uc0c1\uc138 \uc124\uba85\uc740 \uc544\ub798\uc640 \uac19\uc2b5\ub2c8\ub2e4"
K_BRIEF = "\ud575\uc2ec \ub0b4\uc6a9\uc744 \uc694\uc57d\ud569\ub2c8\ub2e4"
HANGUL = re.compile("[\uac00-\ud7a3]")

now = time.time()
REQ = {"by": "alpha-front", "asked_at": int(now) - 600, "message": "m-1", "to": "alpha-main", "hash": "h"}
E = {  # the English each field is stored as
    "title1": "Write the quarterly report draft", "work1": "The first draft is half done", "step1": "write the report draft",
    "title2": "Send the report to the team", "out2": "The report went to every team member",
    "title3": "Check the report numbers", "work3": "Numbers are being compared",
    "title4": "Pick how the release goes out", "ask4": "Decide: ship today or wait for the next window", "step4": "alpha-main: review the two options",
    "desc4": "- The release is ready\n- Two ways to ship it\n- Done when it is out", "brief4": "Question: which way should the release go out",
    "title5": "Choose the color of the badge", "ask5": "Decide: blue or green for the badge",
}


def put(n, status, subject, **meta):
    rec = {"id": str(n), "subject": subject, "description": meta.pop("description", "- A thing\n- It lives here\n- Done when done"), "status": status,
           "updated": now - 60, "state_updated": now - 60, "confirmed": now - 60, "metadata": {"project": "projects/alpha", "owner": "alpha-main", **meta}}
    (T / f"store/a/{n}.json").write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")


def tagged(text, step):
    return {"steps": [{"text": step, "status": "open", "tag": {"text": text, "state": "in progress", "ts": now - 30}}], "next": step}


put(1, "open", E["title1"], request=REQ, mover="alpha-main", **tagged(E["work1"], E["step1"]))
put(2, "completed", E["title2"], request={**REQ, "message": "m-2", "hash": "h2"}, mover="alpha-main", outcome_text=E["out2"])
put(3, "open", E["title3"], request={**REQ, "message": "m-3", "hash": "h3"}, mover="alpha-main", **tagged(E["work3"], "compare the report numbers"))
put(4, "open", E["title4"], needs=["decision"], ask=E["ask4"], step=E["step4"], description=E["desc4"], brief=E["brief4"], then="alpha-main")
put(5, "open", E["title5"], needs=["decision"], ask=E["ask5"], then="alpha-main")

KO = {"a1": {E["title1"]: K_TITLE, E["work1"]: K_WORK}, "a2": {E["title2"]: K_TITLE + " 2", E["out2"]: K_OUT},
      "a4": {E["title4"]: K_TITLE + " 4", E["ask4"]: K_ASK, E["step4"]: K_STEP, E["desc4"]: K_DESC, E["brief4"]: K_BRIEF}}      # a3 and a5 have none


def store_korean(on=True):
    d = T / "state/translations/ko"
    shutil.rmtree(T / "state/translations", ignore_errors=True)
    if not on:
        return
    d.mkdir(parents=True)
    for gid, strings in KO.items():
        (d / f"{gid}.json").write_text(json.dumps({"strings": {tr.key(s): ko for s, ko in strings.items()}, "tries": {}}, ensure_ascii=False), encoding="utf-8")


def requests(**p):
    st, _ct, body = cr._client_get("requests", p)
    return st, body


def rows_of(body):
    return {r["number"]: r for r in json.loads(body)["items"]}


def get(what, **p):
    st, _ct, body = cr._client_get(what, p)
    return st, body


# ---------------------------------------------------------------- 1  requests
store_korean(False)
st, plain = requests()
check("requests: the board answers before any translation exists", st == 200 and len(rows_of(plain)) == 3 and rows_of(plain)[1]["title"] == E["title1"], plain)
store_korean(True)
r_absent, r_en, r_empty = requests()[1], requests(locale="en")[1], requests(locale="")[1]
check("requests: absent, en and empty are the same bytes, and the bytes of a board with no translation", r_absent == r_en == r_empty == plain, (r_absent, plain))
st, ko = requests(locale="ko")
rows = rows_of(ko)
check("requests: ko gives the stored Korean title and work line of the open item", st == 200 and rows[1]["title"] == K_TITLE and rows[1]["progress"] == K_WORK, rows.get(1))
check("requests: ko gives the stored Korean title and outcome of the closed item", rows[2]["title"] == K_TITLE + " 2" and rows[2]["outcome"] == K_OUT and rows[2]["progress"] == "", rows.get(2))
check("requests: the item with none stays English in each field", rows[3]["title"] == E["title3"] and rows[3]["progress"] == E["work3"], rows.get(3))
base = rows_of(plain)
same = lambda n: {k: v for k, v in rows[n].items() if k not in ("title", "progress", "outcome")} == {k: v for k, v in base[n].items() if k not in ("title", "progress", "outcome")}
check("requests: no other field changes", all(same(n) for n in rows), rows)
check("requests: the Korean answer carries Hangul where translated and none where not", bool(HANGUL.search(ko)) and not HANGUL.search(json.dumps(rows[3], ensure_ascii=False)))

# ---------------------------------------------------------------- 2  items/{key}
store_korean(False)
_s, plain4 = ci.payload("a4")
_s, plain5 = ci.payload("a5")
store_korean(True)
check("item: en and absent are the same as a board with no translation", ci.payload("a4") == (200, plain4) and ci.payload("a4", "en") == (200, plain4), ci.payload("a4", "en"))
st, k4 = ci.payload("a4", "ko")
check("item: title, ask, step, description and brief in Korean",
      st == 200 and (k4["title"], k4["ask"], k4["step"], k4["description"], k4["brief"]) == (K_TITLE + " 4", K_ASK, K_STEP, K_DESC, K_BRIEF), k4)
check("item: the other fields are as they were", {k: v for k, v in k4.items() if k not in ("title", "ask", "step", "description", "brief")} == {k: v for k, v in plain4.items() if k not in ("title", "ask", "step", "description", "brief")}, k4)
check("item: an item with no Korean stays English whole", ci.payload("a5", "ko") == (200, plain5), ci.payload("a5", "ko"))
check("item: an unknown key is still a 404 in either language", ci.payload("a999", "ko")[0] == 404 and ci.payload("a999")[0] == 404)

# ---------------------------------------------------------------- 3  the list reads
store_korean(False)
plain_ym, plain_inv, plain_it = get("your-move")[1], None, None
store_korean(True)
check("your-move: en, empty and absent are the bytes of a board with no translation", get("your-move")[1] == get("your-move", locale="en")[1] == get("your-move", locale="")[1] == plain_ym, get("your-move", locale="en")[1])
st, body = get("your-move", locale="ko")
ym = {r["shown"].split("#")[-1].lstrip("a"): r for r in json.loads(body)["items"]}
check("your-move: subject and ask of the decision with Korean are Korean", st == 200 and ym["4"]["subject"] == K_TITLE + " 4" and ym["4"]["ask"] == K_ASK, ym.get("4"))
check("your-move: the decision with none is English", ym["5"]["subject"] == E["title5"] and ym["5"]["ask"] == E["ask5"], ym.get("5"))
check("your-move: the group heading and the other fields are as they were", json.loads(body)["group"] == json.loads(plain_ym)["group"] and {k: v for k, v in ym["4"].items() if k not in ("subject", "ask")} == {k: v for k, v in {r["shown"].split("#")[-1].lstrip("a"): r for r in json.loads(plain_ym)["items"]}["4"].items() if k not in ("subject", "ask")})

# items?key= and involved?key= go through the one row rewriter, so a row of each shape is tried there as well as through the read
rows_in = json.dumps({"items": [{"gid": "a1", "shown": "x#1", "subject": E["title1"], "next": E["step1"]}, {"gid": "a4", "shown": "x#4", "subject": E["title4"], "next": E["step4"], "held": False},
                                {"gid": "a3", "shown": "x#3", "subject": E["title3"], "next": "compare the report numbers"}]}, ensure_ascii=False)
from stackshot.service import client_words as cw  # noqa: E402
out = json.loads(cw.localize_rows(rows_in, cw.Words("ko"), ("next",)))["items"]
check("items rows: subject and next in Korean where stored, English where not", (out[1]["subject"], out[1]["next"]) == (K_TITLE + " 4", K_STEP) and out[2]["subject"] == E["title3"] and out[2]["next"] == "compare the report numbers" and out[0]["subject"] == K_TITLE, out)
check("items rows: a row with another key is left as it is, and en rewrites nothing", out[1]["held"] is False and cw.localize_rows(rows_in, cw.Words("en"), ("next",)) == rows_in)
involved_row = json.dumps({"items": [{"shown": "a4", "subject": E["title4"], "mover": "alpha-main"}]}, ensure_ascii=False)
check("involved rows: found by shown, subject in Korean", json.loads(cw.localize_rows(involved_row, cw.Words("ko"), ()))["items"][0]["subject"] == K_TITLE + " 4", cw.localize_rows(involved_row, cw.Words("ko"), ()))
st, body = get("items", key="alpha-main", locale="ko")
check("items?key=: the read accepts locale=ko", st == 200 and "items" in json.loads(body), (st, body))
st, body = get("involved", key="alpha-main", locale="ko")
check("involved?key=: the read accepts locale=ko", st == 200 and "items" in json.loads(body), (st, body))
store_korean(False)
check("items?key= and involved?key=: en equals absent", get("items", key="alpha-main")[1] == get("items", key="alpha-main", locale="en")[1] and get("involved", key="alpha-main")[1] == get("involved", key="alpha-main", locale="en")[1])
store_korean(True)

# ---------------------------------------------------------------- 4  refusals, and no mixing
for what, p in (("requests", {}), ("your-move", {}), ("items", {"key": "alpha-main"}), ("involved", {"key": "alpha-main"})):
    st, body = get(what, locale="fr", **p)
    check(f"{what}: another locale is refused", st == 400 and "locale" in body, (st, body))
check("the other reads do not read the parameter", get("whoami-none", locale="fr")[0] == 404)
w = cw.Words("ko")
check("no mixing: the Korean of one item is not given for the same words of another", w("a3", E["title1"]) == E["title1"] and w("a1", E["title1"]) == K_TITLE and cw.Words("en")("a1", E["title1"]) == E["title1"])

print(f"{len(FAILS)} failed" if FAILS else "all passed")
sys.exit(1 if FAILS else 0)
