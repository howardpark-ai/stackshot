"""Scenario test for test items (create's test=true, model/test_item.py), fixture data, no live store, no network, no server socket.

A test item is a throwaway item of a proof or test run. It
  * is on no list, count, sheet, brief or search a person or a session's brief shows: the store's reader core/store.py `items()` (and service/store.py `_items()`)
    leaves it out, and the readers that used to read the store raw read through it (the client sheets and checks, the hand-off brief's counts, the guard and
    unexplained-holds reports, the fleet's open owners, a project's open items); tests/test_item_readers_scenario.py fences the rest;
  * asks nothing of a person, now or later: create and update refuse, with the one text (ASK_REFUSAL), an ask, needs=decision, a due date, a next step for a
    person, a person as mover, and a wait that comes to a person when it ends (a relay wait, an outside party's); "none" is no due date; a person as then
    beside an agent's mover is dropped, as on every item; a close always passes;
  * stays readable and writable by id, and makes no GitHub issue (no id from GitHub at create, no job on a save, not in the mirror's open items).

    tests/run-suite test_item  -> exit 0 / 1"""
import json, logging, os, pathlib, re, sys, time
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
sys.path.insert(0, STACK)
tmp = _scratch.mkdtemp(prefix="testitem-"); T = pathlib.Path(tmp)
toml = _instance.apply(_instance.base_toml(), owner=True)
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/no-such-root", "{tmp}/transcripts"]', toml); assert n == 1   # never the host's transcripts
toml, n = re.subn(r"(?m)^require_marks = true", "require_marks = false", toml); assert n == 1
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "store/g", "fleet/a", "brain/projects", "transcripts/-home-x"): (T / d).mkdir(parents=True)
NAMES = ("home-owner", "home-stew", "team-back", "home-front", "home-other", "home-gone")
U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate(NAMES, 1)}
now0 = time.time(); DAY = 86400.0
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a"} for n, u in U.items()}))
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project",
                                                                                "session": "home-stew", "status": "active", "board": [], "board_open": 0,
                                                                                "agents": {"home-front": "the front", "team-back": "the back", "home-other": "the other", "home-gone": "the third"},
                                                                                "back_agents": {"team-back": "the back", "home-other": "the other", "home-gone": "the third"}}}}))
(T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\ndisplay-name: home-stew\nagents:\n  home-front: the front\n  background:\n    team-back: the back\n    home-other: the other\n    home-gone: the third\n---\n\n# Alpha\n")
(T / "store/next-id").write_text("900"); (T / "store/anchors.json").write_text("{}")
DESC = "- Goal: A thing\n- It lives here\n- Done when done"
def item(i, status="open", subject=None, test=False, **meta):
    su = now0 - 10 * DAY
    m = {"owner": U["home-front"], "project": "projects/alpha", "next": "home-front: do the thing", **meta}
    if test: m["test"] = True
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": subject or f"[home] item {i}", "description": DESC, "status": status,
                                                     "updated": su, "state_updated": su, "confirmed": su, "metadata": m}))
def raw(gid): return next(T.glob(f"store/{gid[0]}/{gid[1:]}.json")).read_text()
def rd(gid): return json.loads(raw(gid))
def files(): return sorted(str(p.relative_to(T)) for p in T.glob("store/?/*.json"))
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))
logging.disable(logging.INFO)
from stackshot.web import server  # noqa: F401  — installs the hooks the write path reads
from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route, create as _wt_create, update as _wt_update, get as _wt_get, notes as _wt_notes, complete as _wt_complete
from stackshot.web import publish as _web_publish, page_debts as _web_page_debts
from stackshot.service import telling, writes, handoff, client_reads as client_reads_svc, store as _svc_store
from stackshot.core import store as _cstore, members as _members
from stackshot.fleet import clients as _clients
from stackshot.github import ghsync
from stackshot.model import model, test_item
from stackshot.projects import project_archive
_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
_web_page_debts._owing_note = lambda debtor: ""
telling.tell_woken = lambda gid, owner, note, tag="wake": None
ZONE_OFFSET = 4 * 3600      # the instance zone is Asia/Dubai: UTC+4
day = lambda n: time.strftime("%Y-%m-%d", time.gmtime(now0 + n * DAY + ZONE_OFFSET))
OWN = model.item_person().name
BACK = "team-back"
ASK = "Decide: ship the thing now · Recommend: yes · Stakes: a week of delay · By: no date"
REFUSED = "a test item asks nothing of a person"
check("0 the owner is a member (the person every refusal below protects)", _members.is_member(OWN), OWN)

def cr(**kw):
    r = _wt_create.stackshot_create(subject=kw.pop("subject", "[home] a proof run's item"), description=DESC, project="projects/alpha", sender="home-front", **kw)
    n = re.search(r"created [a-z]?(\d+)", r or "").group(1)
    return next(T.glob(f"store/*/{n}.json")).parent.name + n
def refusal(f):
    try: f(); return None
    except Exception as e: return str(e)

# ---------------------------------------------------------------- 1. the accessor
item(1, subject="[home] normal zebraword"); item(2, subject="[home] test zebraword", test=True); item(3, subject="[home] normal plain")
got = [g for g, _p, _it in _cstore.items()]
check("1 core items() leaves a test item out; include_test=True reads it too", "a1" in got and "a3" in got and "a2" not in got and "a2" in [g for g, _p, _it in _cstore.items(include_test=True)], got)
check("1 …mentions= parses only the files holding the text, and still leaves the test item out", [g for g, _p, _it in _cstore.items(mentions="zebraword")] == ["a1"]
      and sorted(g for g, _p, _it in _cstore.items(mentions="zebraword", include_test=True)) == ["a1", "a2"])
check("1 service _items() is the same set, read through", [g for g, _p, _it in _svc_store._items()] == got and all(isinstance(it, dict) for _g, _p, it in _svc_store._items()))
check("1 …and a read by id still finds the test item", _svc_store._load("a2")["metadata"]["test"] is True)
for i in (1, 2, 3): (T / f"store/a/{i}.json").unlink()

# ---------------------------------------------------------------- 2. create: what a test item may carry, and what it may not
tg = cr(test=True, next="home-front: begin the proof", request_id="rid-t1")
check("2 a test item with a session's step is made, flagged", rd(tg)["metadata"].get("test") is True, rd(tg)["metadata"])
_tg = rd(tg); _with = lambda due: {**_tg, "metadata": {**_tg["metadata"], "due": due}}
check("2 the rule reads due=\"none\" as no due date (a real date still asks)", not test_item.asks_a_person(_with("none")) and not test_item.asks_a_person(_with(" None "))
      and test_item.asks_a_person(_with(day(5))))
out_t = refusal(lambda: cr(test=True, next="home-front: check it", due="none", request_id="rid-t-none"))
out_n = refusal(lambda: cr(next="home-front: check it", due="none", request_id="rid-n-none"))
check("2 …so a test item's create with due=\"none\" never gets the test refusal: it gets what a normal item's create gets (create's own date gate)",
      (out_t is None or REFUSED not in out_t) and (out_t is None) == (out_n is None) and (out_t or "").replace("rid-t-none", "") == (out_n or "").replace("rid-n-none", ""), (out_t, out_n))
item(80, subject="[home] the item it waits on")
t_wait = cr(test=True, needs=[BACK], after=["a80"], next=f"{BACK}: pick it up when a80 closes", request_id="rid-t-wait")
check("2 a wait a session picks up (an item wait, then a session) is allowed", rd(t_wait)["metadata"].get("test") is True, rd(t_wait)["metadata"])
before = files()
for what, kw in (("a relay wait with an ask-by day", dict(needs=["external"], wait_kind="relay", wait_event="the vendor's reply", ask_by=day(5), next="external: the vendor replies")),
                 ("an outside party's wait (it comes to the owner on its end day)", dict(needs=["external"], wait_event="the vendor sends the file", next="external: the vendor sends the file")),
                 ("an ask", dict(ask=ASK, needs=["decision"], next=f"{OWN}: decide it")),
                 ("a due date", dict(due=day(5), next="home-front: begin"))):
    out = refusal(lambda: cr(test=True, request_id="rid-x-" + what[:10], **kw))
    check(f"2 a create of a test item with {what} is refused ({REFUSED}), and nothing is stored", out is not None and REFUSED in out and files() == before, (out, sorted(set(files()) - set(before))))
made = {}
out = refusal(lambda: made.update(g=cr(test=True, then=OWN, next="home-front: begin", request_id="rid-x-then")))
then_t = rd(made["g"])["metadata"].get("then") if "g" in made else None
check("2 the owner as then on a create is never stored: refused, or dropped as every write drops a then beside an agent's mover (it stands only while he moves the item)",
      (out is not None and REFUSED in out) or (out is None and not _members.is_member(model.norm_who(then_t))), (out, then_t))

# ---------------------------------------------------------------- 3. update: the same rule, the same text; an update by id passes
raw0 = raw(tg)
for what, kw in (("an ask", dict(ask=ASK)), ("needs=decision", dict(needs=["decision"])), ("a due date", dict(due=day(5))), ("the owner as mover", dict(mover=OWN)),
                 ("a relay wait", dict(needs=["external"], wait_kind="relay", wait_event="the vendor's reply", ask_by=day(5), next="external: the vendor replies"))):
    out = refusal(lambda: _wt_update.stackshot_update(tg, sender="home-front", **kw))
    check(f"3 an update that gives a test item {what} is refused with create's text, and the file is unchanged", out is not None and REFUSED in out and raw(tg) == raw0, out)
out = refusal(lambda: _wt_update.stackshot_update(tg, sender="home-front", next=f"{OWN}: look at it"))
check("3 an update that gives a test item a next step for the owner is refused and the file is unchanged (under an agent's state the owner-step gate, which refuses that line on every item, answers first)",
      out is not None and (REFUSED in out or f"{OWN}'s step" in out) and raw(tg) == raw0, out)
out = refusal(lambda: _wt_update.stackshot_update(tg, sender="home-front", then=OWN))
check("3 the owner as then on an update is never stored: refused, or dropped as every write drops a then beside an agent's mover",
      (out is not None and REFUSED in out) or (out is None and not _members.is_member(model.norm_who(rd(tg)["metadata"].get("then")))), (out, rd(tg)["metadata"].get("then")))
out = refusal(lambda: _wt_update.stackshot_update(tg, sender="home-front", next="home-front: the second step of the proof"))
check("3 an ordinary update by id passes, and the item stays a test item", out is None and "the second step of the proof" in rd(tg)["metadata"].get("next", "") and rd(tg)["metadata"].get("test") is True, out)
out = refusal(lambda: _wt_update.stackshot_update(tg, sender="home-front", due="none"))
check("3 due=\"none\" on an update passes", out is None, out)
check("3 get reads the test item by id", "the second step of the proof" in _wt_get.stackshot_get(tg))
item(81, subject="[home] a normal item"); out = refusal(lambda: _wt_update.stackshot_update("a81", sender="home-front", due=day(5)))
check("3 …a normal item still takes a due date", out is None and rd("a81")["metadata"].get("due") == day(5), out)
item(82, subject="[home] a stored test item with his words", test=True, said=[{"tag": "Acked-by", "quote": "go ahead", "msg": "m1", "session": "s1"}])
out = refusal(lambda: _wt_complete.stackshot_complete("a82", outcome="done", reason="the proof run ended", description="- The proof run ended", sender="home-front"))
check("3 a close of a test item always passes, one stored with his words too (a closed item asks nothing)", out is None and rd("a82")["status"] == "completed" and rd("a82")["metadata"].get("test") is True, out)

# ---------------------------------------------------------------- 4. the readers: sheets, checks, brief counts, reports, owners, projects
for p in T.glob("store/?/*.json"): p.unlink()
item(10, subject="[home] normal sheetword", contact="home-front", mover="home-front"); item(11, subject="[home] test sheetword", test=True, contact="home-front", mover="home-front")
_, _, body = client_reads_svc._client_items("home-front")
check("4 the items sheet of a session (client_reads `_client_items`) lists its normal item and not its test item", "normal sheetword" in body and "test sheetword" not in body, body[:600])
_, _, body = client_reads_svc._client_involved("home-front")
check("4 the involved sheet (client_reads `_client_involved`) lists the normal item and not the test item", "normal sheetword" in body and "test sheetword" not in body, body[:600])

real_ho = {k: getattr(handoff, k) for k in ("handoff_on", "handoff_paused", "handoff_env")}
real_hm = {k: getattr(handoff._ho, k) for k in ("plan", "gone_unrecorded", "brief_lines", "record_of")}
try:
    handoff.handoff_on = handoff.handoff_paused = lambda: True; handoff.handoff_env = lambda now: None
    handoff._ho.plan = lambda items, env: list(items); handoff._ho.gone_unrecorded = lambda items, env: list(items)
    handoff._ho.record_of = lambda it: True; handoff._ho.brief_lines = lambda items, *a: [f"record {g}" for g in sorted(items)]
    hb = handoff.handoff_brief()
finally:
    for k, v in real_ho.items(): setattr(handoff, k, v)
    for k, v in real_hm.items(): setattr(handoff._ho, k, v)
check("4 the hand-off brief's lines, its mover-gone count and its paused-clock count read only the normal item", "record a10" in hb and "a11" not in hb and "mover gone: 1 item " in hb and ": 1 item would fire now" in hb, hb)

seen = {}
real_report = _wt_notes._mg.report
try:
    _wt_notes._mg.report = lambda items, ctx, **kw: (seen.update(items), real_report(items, ctx, **kw))[1]
    _wt_notes._GUARD_REPORT.update(at=0.0, rep=None); _wt_notes._model_report(max_age=0)
finally:
    _wt_notes._mg.report = real_report; _wt_notes._GUARD_REPORT.update(at=0.0, rep=None)
check("4 the guard report (the brief's guard-count line) reads the normal item and not the test item", "a10" in seen and "a11" not in seen, sorted(seen))

item(12, subject="[home] normal parked", hold=True); item(13, subject="[home] test parked", hold=True, test=True)
held = [r["gid"] for r in _wt_notes._holds_unexplained()]
check("4 the unexplained-holds report lists a normal bare hold and not a test item's", "a12" in held and "a13" not in held, held)
check("4 …and its text does not name the test item", "test parked" not in _wt_notes._holds_report())

item(14, subject="[home] test owned", test=True, owner="zz-test-only-owner")
own = _clients._open_owners() or set()
check("4 the fleet's open owners (a gone session stays listed for them) hold the normal items' owner and not a test item's", U["home-front"] in own and "zz-test-only-owner" not in own, sorted(own))
oi = project_archive.open_items_by_key(["projects/alpha"])
check("4 a project's open items (the archive's check) hold no test item", "a10" in oi["projects/alpha"] and not {"a11", "a13", "a14"} & set(oi["projects/alpha"]), oi)

# ---------------------------------------------------------------- 5. GitHub: no issue, no job, not in the mirror
calls = []
real = {k: getattr(ghsync, k) for k in ("enabled", "on_change", "issue_ids", "allocate")}
try:
    ghsync.enabled = lambda: True
    ghsync.on_change = lambda gid, before, it, background=False: calls.append(("on_change", gid))
    writes.save("a11", rd("a11")); writes.save("a10", rd("a10"))
    check("5 a save of a test item queues no GitHub job; a normal item's save does", ("on_change", "a10") in calls and ("on_change", "a11") not in calls, calls)
    ghsync.issue_ids = lambda: True
    ghsync.allocate = lambda *a, **k: (calls.append(("allocate",)), (_ for _ in ()).throw(RuntimeError("no GitHub in this suite")))[1]
    calls.clear(); g5 = cr(test=True, next="home-front: begin", request_id="rid-t-gh")
    check("5 with issue ids on, a test item's create asks GitHub for no number: it takes the store's own id", ("allocate",) not in calls and rd(g5)["metadata"].get("test") is True and ("on_change", g5) not in calls, (calls, g5))
finally:
    for k, v in real.items(): setattr(ghsync, k, v)
mirror = [g for g, _p, _it in ghsync.open_items(T / "store")]
check("5 the mirror's open items hold no test item", "a10" in mirror and not {"a11", "a13", "a14"} & set(mirror), mirror)

check("6 the refusal text is one, shared by create and update", test_item.ASK_REFUSAL.startswith("Refused: " + REFUSED))

print(("ok" if not fails else "FAILED") + f": test item scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)
