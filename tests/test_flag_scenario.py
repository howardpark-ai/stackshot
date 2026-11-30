"""Scenario test for the `test` flag of an item (create's `test` parameter, metadata.test, core/store.is_test) — fixture data, no live store, no network.

An item a proof or a live check makes is created with test=true. It still exists and is read by its id, and `client.py get test-items` lists it; no list a person reads shows it. Each reader class
is proved with a normal item beside it (the normal item is present, and unchanged by the flag's existence):

  1  create         test=true stores metadata.test; no parameter stores nothing; an update keeps the flag and has no parameter to change it; the question route files a test item too
  2  home           the home page's lists and header counts (the two board renderers), Your move, `get your-move` and `get items` leave it out
  3  brief, board.md  the brief tool's full list and the board's markdown leave it out
  4  For you, Landed  a save makes no For you row and no Landed record for it (a normal one makes both); the due-date pass makes no row for it
  5  Slack          the urgent post of a due decision goes out for the normal item only
  6  audit, store   the audit's loaders (next_report.load_all, wait_loops.read_raw), the anchors' item list, a project's open-item count, the GitHub move and the store's file list leave it out; the explicit list and the read by id still have it
  7  GitHub         the save of a test item queues no mirror job

    tests/run-suite test_flag        -> exit 0 / 1"""
import datetime as dt, inspect, json, os, pathlib, re, sys, time, logging
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="testflag-"); T = pathlib.Path(tmp)
toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml   # never the host's fleet store
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/transcripts"]', toml); assert n == 1   # never the host's transcripts
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/s", "fleet/a", "state/anchor-hub", "state/site", "brain/projects"): (T / d).mkdir(parents=True)
MAIN, BUILD = "home-delta-main", "home-delta-builder"
U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate((MAIN, BUILD), 1)}
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a", "url": "", "seen": "x"} for n, u in U.items()}))
page = lambda **kw: {"title": "T", "name": "T", "org": "home", "tags": [], "type": "project", "session": "", "status": "active", "board": [], "board_open": 0, **kw}
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/delta": page(title="Delta", name="Delta", agents={MAIN: "talks to the owner about the delta project", BUILD: "builds it"},
                                                                                       back_agents={BUILD: "builds it"})}}))
(T / "store/next-id").write_text("40"); (T / "store/anchors.json").write_text("{}")
sys.path.insert(0, STACK); logging.disable(logging.INFO)
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))
def rd(g):
    g = str(g)
    return json.loads((T / f"store/{g[0]}/{g[1:]}.json").read_text())

from stackshot.web import server
from stackshot.core import config as _cfg, instance as _core_instance, store as cstore
from stackshot.core import members as _own_members
from stackshot.github import ghsync as _gh
from stackshot.service import client_reads as client_reads_svc, foryou as fy, foryou_events as fyev, landed as ld, question as _question_svc
from stackshot.web import publish as _web_publish, page_debts as _web_page_debts, render as rmod
from stackshot.web.ui import render as uirender
from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route, create as _wt_create, update as _wt_update, complete as _wt_complete, brief as _wt_brief, get as _wt_get
from stackshot.service import telling
from stackshot.anchors import anchors as _anc
from stackshot.audit import wait_loops as _wl
from stackshot.tools import next_report as _nr
_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
_web_page_debts._owing_note = lambda debtor: ""
telling.tell_woken = lambda *a, **k: None
jobs = []                                                   # the GitHub mirror's jobs: recorded, never queued
class _MirrorOn:
    """The save's view of the GitHub module with the mirror on: every call goes to the real module, except that a change is recorded instead of queued."""
    enabled = staticmethod(lambda: True)
    on_change = staticmethod(lambda gid, before, after, background=False: jobs.append(gid))
    def __getattr__(self, name): return getattr(_gh, name)
from stackshot.service import writes as _writes
_writes._gh = _MirrorOn()
posted = []                                                 # the Slack posts of urgent rows: recorded, never sent
fyev._foryou_slack = lambda row: posted.append(str(row.get("gid") or row.get("item") or row))
DESC = "- Goal: A thing\n- It lives here\n- Done when done"
OWNER = _own_members.first_name()
TODAY = dt.datetime.now(_cfg.tz()).date().isoformat()
ASK = "Decide: whether to ship the export · Recommend: Yes · Stakes: a week · By: no date"

def mk(**kw):
    base = dict(subject="[home] a thing", description=DESC, project="projects/delta", sender=BUILD, mover=BUILD, next=f"{BUILD}: build it")
    base.update(kw)
    r = _wt_create.stackshot_create(**base)
    assert r.startswith("created"), r
    return gid_of(r.split()[1])
def gid_of(token): return token if not token.startswith("board#") else cstore.LETTER + token.split("#")[-1]
def num(g): return g[1:]
def shown(g): return _gh.shown(g)
def has(text, g): return re.search(rf"{re.escape(shown(g))}(?!\d)", text) is not None

# ---- fixtures: a normal and a test item of each kind, made through the tool
ND = mk(subject="[home] normal decision", mover="", next="", needs=["decision"], ask=ASK, then=BUILD, due=TODAY)
NA = mk(subject="[home] normal agent work")
TD = mk(subject="[home] test decision", mover="", next="", needs=["decision"], ask=ASK, then=BUILD, due=TODAY, test=True)
TA = mk(subject="[home] test agent work", test=True)

# ---- 1. create
check("1 test=true is stored with the item", rd(TD)["metadata"].get("test") is True and rd(TA)["metadata"].get("test") is True, rd(TA)["metadata"])
check("1 …no parameter stores nothing: a normal item has no such key", "test" not in rd(ND)["metadata"] and "test" not in rd(NA)["metadata"], rd(NA)["metadata"])
check("1 …test=false is the same as none", "test" not in rd(mk(subject="[home] explicit false", test=False))["metadata"])
_wt_update.stackshot_update(item_id=TA, sender=BUILD, priority="p2")
check("1 an update keeps the flag, and the update tool has no parameter to change it", rd(TA)["metadata"].get("test") is True and "test" not in inspect.signature(_wt_update.stackshot_update).parameters)
check("1 the create tool and its text carry the parameter", "test" in inspect.signature(_wt_create.stackshot_create).parameters)
st, body = _question_svc._question("a", {"project": "projects/delta", "ask": ASK, "text": "Should the export ship?", "subject": "[home] test question", "request_id": "q-1", "sender": "proof", "test": True})
QT = gid_of(body["item"]) if st == 200 else ""
st2, body2 = _question_svc._question("a", {"project": "projects/delta", "ask": ASK, "text": "Should the export ship?", "subject": "[home] normal question", "request_id": "q-2", "sender": "proof"})
QN = gid_of(body2["item"]) if st2 == 200 else ""
check("1 the question route files a test item with test, and a normal one without", st == 200 and rd(QT)["metadata"].get("test") is True and st2 == 200 and "test" not in rd(QN)["metadata"], (st, body, st2, body2))

# ---- 2. the home lists and counts
SUBJ_T = ("test decision", "test agent work", "test question")
SUBJ_N = ("normal decision", "normal agent work", "normal question")
for name, Board in (("ui", uirender.Board), ("web", rmod.Board)):
    b = Board(str(T / "store"))
    gids = {r["gid"] for r in b.rows} if hasattr(b, "rows") else set()
    check(f"2 the {name} board's rows hold the normal items and no test item", {ND, NA, QN} <= gids and not ({TD, TA, QT} & gids), sorted(gids))
    pairs = b.home_pairs()
    lists = {k: {r["gid"] for r, _m in v} for k, v in pairs.items()}
    check(f"2 the {name} board's three home lists hold the normal items and no test item", {ND, QN} <= lists["your-move"] and NA in lists["agents"]
          and not ({TD, TA, QT} & set().union(*lists.values())), lists)
html = uirender.Board(str(T / "store")).html()
check("2 the home page shows the normal items' subjects and no test item's", all(s in html for s in SUBJ_N) and not any(s in html for s in SUBJ_T))
CARD = r'<a class="hcard[^"]*" href="([^"]+)"[^>]*><b>(\d+)</b>'
cards = re.findall(CARD, html)
counts = {h: int(n) for h, n in cards}
import shutil
shutil.copytree(T / "store", T / "store_normal"); shutil.rmtree(T / "store_normal/.git", ignore_errors=True)
for g in (TD, TA, QT): (T / f"store_normal/{g[0]}/{num(g)}.json").unlink()
cards_n = re.findall(CARD, uirender.Board(str(T / "store_normal")).html())
check("2 the header counts equal those of a board that holds the normal items alone", cards == cards_n and counts.get("#your-move") == 2, (cards, cards_n))
st, _ct, jbody = client_reads_svc._client_get("your-move", {})
ym = json.dumps(json.loads(jbody)["items"])
check("2 `get your-move` has the normal decision and not the test one", st == 200 and has(ym, ND) and not has(ym, TD), ym[:300])
st, _ct, jbody = client_reads_svc._client_get("items", {"key": BUILD})
it = json.dumps(json.loads(jbody)["items"])
check("2 `get items` for the mover has the normal item and not the test one", st == 200 and has(it, NA) and not has(it, TA) and not has(it, TD), it[:300])

# ---- 3. the brief and board.md
brief = _wt_brief.stackshot_brief()
check("3 the brief lists the normal item in full and no test item", "normal agent work" in brief and "test agent work" not in brief and "test decision" not in brief, brief[:400])
md = uirender.Board(str(T / "store")).markdown()
md2 = rmod.Board(str(T / "store")).markdown()
check("3 board.md (both renderers) lists the normal items and no test item", all("normal decision" in m and "test decision" not in m and "test agent work" not in m for m in (md, md2)), (md[:300], md2[:300]))

# ---- 4. For you and Landed
rows = json.dumps(fy.payload(_gh.shown)["rows"])
check("4 the For you list has the normal decision's row and none for the test decision", has(rows, ND) and not has(rows, TD), rows[:400])
before = {r["gid"] for r in ld.records()}
_wt_complete.stackshot_complete(NA, outcome="done", reason="proved", description="- Goal: The thing works and is in use", sender=BUILD)
_wt_complete.stackshot_complete(TA, outcome="done", reason="proved", description="- Goal: The thing works and is in use", sender=BUILD)
landed = {r["gid"] for r in ld.records()} - before
check("4 a close by an agent lands the normal item and not the test item", landed == {NA}, landed)
fyev._FORYOU_LAST[0] = 0.0
made_rows = fyev._foryou_tick(time.time())
rows = json.dumps(fy.payload(_gh.shown)["rows"])
check("4 the due-date pass made a due row for the normal decision and none for the test one", ND in made_rows and TD not in made_rows and QT not in made_rows, (made_rows, rows[:300]))

# ---- 5. Slack
check("5 the urgent post went out for the normal decision alone", posted.count(ND) + posted.count(shown(ND)) >= 1 and not any(TD in str(p) or shown(TD) in str(p) for p in posted), posted)
posted.clear()
from stackshot.service import store as _svcstore
it_t = _svcstore._load(TD); it_n = _svcstore._load(ND)
check("5 an urgent row for a test item is refused at its source, and a normal one is made and posted", fyev._foryou_make(TD, it_t, "due", "due today", "x-t", urgent=True) is None and posted == []
      and fyev._foryou_make(ND, it_n, "due", "due today", "x-n", urgent=True) is not None and len(posted) == 1, posted)

# ---- 6. the audit's loaders, the store's list, the explicit list, the read by id
store = T / "store"
loaded = _nr.load_all(store)
check("6 the audit's loader (next_report.load_all) has the normal items and no test item", {ND, NA} <= set(loaded) and not ({TD, TA, QT} & set(loaded)), sorted(loaded))
raw, _by = _wl.read_raw(store)
check("6 the wait-loop pass's read has the normal items and no test item", {ND, NA} <= set(raw) and not ({TD, TA, QT} & set(raw)), sorted(raw))
check("6 the anchors' item list leaves the test items out", {ND, NA} <= {t["gid"] for t in _anc.items()} and not ({TD, TA, QT} & {t["gid"] for t in _anc.items()}))
from stackshot.projects import project_archive as _pa
open_n = set(_pa.open_items("projects/delta"))
check("6 a project's open-item count (the archive check) leaves the test items out", {ND, QN} <= open_n and not ({TD, TA, QT} & open_n), sorted(open_n))
from stackshot.github import ghsync as _ghs
moved = {g for g, _p, _it in _ghs.open_items(store)}
check("6 the move onto GitHub leaves the test items out", {ND, QN} <= moved and not ({TD, TA, QT} & moved), sorted(moved))
files = {g for g, _p in cstore._item_files()}; files_all = {g for g, _p in cstore._item_files(test=True)}
check("6 the store's file list leaves them out unless asked, and the id counter asks", {ND, NA} <= files and not ({TD, TA, QT} & files) and {TD, TA, QT, ND, NA} <= files_all)
st, _ct, jbody = client_reads_svc._client_get("test-items", {})
listed = json.loads(jbody)["items"]
check("6 `get test-items` lists the test items (open or closed) and no normal item", st == 200 and {i["shown"] for i in listed} == {shown(TD), shown(TA), shown(QT)}, listed)
check("6 a test item is still read by its id (the get tool, and the stored record)", "test decision" in _wt_get.stackshot_get(shown(TD)) and client_reads_svc._client_get("item-record", {"key": shown(TD)})[0] == 200)

# ---- 7. the GitHub mirror
check("7 the save of a normal item queued a mirror job and a test item's queued none", NA in jobs and ND in jobs and not ({TD, TA, QT} & set(jobs)), jobs)

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
