"""Scenario test for the write side of the `until` date of a wait (stackshot/waits/until_write.py and the update / create paths in the server) — a scratch store and config, no port, no network, no model call.

A wait is one stored date, `until`, with an optional `wait_kind` beside it. The old parameters wake, ask_by and hold still work, as aliases that write `until` (and no old field); a write that gives a
kind and no date is never refused (it takes a date); the server clears `until` and `wait_kind` when the wait ends. The read side of `until` is held by the `until` part of tests/date_waits_scenario.py; this one holds the writers:

  1  aliases       wake, ask_by and hold(+wake) on update and ask_by on create store `until` and none of the old fields, and the reply names `until`; the `until` parameter stores it with no such note;
                   until=none drops it; after [model] wait_alias_until the old parameters are refused with the way out
  2  no date       a kind with no date (relay, anchor, item, event, time; update and create) is not refused: a date the item's own words give, else its due date or the date of the item it waits after,
                   else tomorrow, and the reply says which; a date held for another kind moves with the wait to the new kind
  3  wait ends     the wake pass, the release of an `after` link, a clear_wait write and the watchers' end_wait clear `until` and `wait_kind` together; an item that stores the old fields keeps its kind
  4  readers       the four readers that read the old fields only: the window note prints the date it stands for; clear_hold on an item that stores only until drops the wait it stood on (ask_by, the
                   post-wake mover, the watcher stamps) and clear_wake keeps a relay's until; the basis is read against the until; the backstop gap reads until (the wait_passes suite holds the write, in its wait_end part)
  6  old dates     a write that sets a new end date replaces what the item stored: a past ask_by with no wait_kind never wakes the item or hands it over in that write or later (after + until on a held item,
                   anchor wait + until), a hand-off write cannot leave an ask_by that nothing reads, and the guard with no end counts no ask_by without a wait_kind on a write that sets a wait

    tests/run-suite until_write        -> exit 0 / 1"""
import datetime as dt, json, logging, os, pathlib, re, sys, time
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _midnight
sys.path.insert(0, STACK); sys.path.insert(0, os.path.join(STACK, "tools"))
tmp = _scratch.mkdtemp(prefix="untilwrite-"); T = pathlib.Path(tmp)
toml = _instance.apply(pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8"))
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/no-such-root", "{tmp}/transcripts"]', toml); assert n == 1
toml, n = re.subn(r"(?m)^require_marks = true", "require_marks = false", toml); assert n == 1
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
(T / "home/.claude/sessions").mkdir(parents=True)
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", HOME=str(T / "home"), STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state/anchor-hub", "brain/projects", "transcripts/-home-x"): (T / d).mkdir(parents=True)
NAMES = ("home-owner", "home-stew", "team-back", "home-front", "home-other")
U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate(NAMES, 1)}
_midnight.wait_out("Asia/Dubai")      # a local midnight inside the run would move the "today" and "tomorrow" the checks read: start on the far side of one that is close
now0 = time.time()
DAY, HOUR = 86400.0, 3600.0
ZONE_OFFSET = 4 * HOUR                       # the instance timezone (Asia/Dubai, "timezone" above): UTC+4, no DST
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a"} for n, u in U.items()}))
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project",
                                                                                "session": "home-stew", "status": "active", "board": [], "board_open": 0,
                                                                                "agents": {"home-front": "the front", "team-back": "the back", "home-other": "the other"},
                                                                                "back_agents": {"team-back": "the back", "home-other": "the other"}}}}))
(T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\ndisplay-name: home-stew\nagents:\n  home-front: the front\n  background:\n    team-back: the back\n    home-other: the other\n---\n\n# Alpha\n")
(T / "store/next-id").write_text("900"); (T / "store/anchors.json").write_text("{}")
DESC = "- A thing\n- It lives here\n- Done when done"
def item(i, status="open", su=None, desc=DESC, **meta):
    su = now0 - 10 * DAY if su is None else su
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item {i}", "description": desc, "status": status,
                                                       "updated": su, "state_updated": su, "confirmed": su,
                                                       "metadata": {"owner": U["home-front"], "project": "projects/alpha", "next": "do the thing", **meta}}))
def mof(g): return _service_store._load(g)["metadata"]
def rd(i): return json.loads((T / f"store/a/{i}.json").read_text())
mt = lambda i: rd(i)["metadata"]
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))
logging.disable(logging.INFO)
from stackshot.web import server; from stackshot.web.tools import anchors as _wt_anchors; from stackshot.web.tools import route as _wt_route; from stackshot.waits import waiting as W, until_write as UW, watchers as WK; from stackshot.model import model as MODEL; from stackshot.service import create as create_svc
from stackshot.service import wait_fixes as _wait_fixes_svc
from stackshot.web.tools import get as _get_tool
from stackshot.service import client_reads as client_reads_svc
from stackshot.service import item_read as _item_read
from stackshot.service import store as _service_store
from stackshot.core import config as _cfg
from stackshot.web import render as _rmod
from stackshot.web import publish as _web_publish
from stackshot.web import page_debts as _web_page_debts
from stackshot.service import wakes as wakes_svc, watching as watching_svc
from stackshot.service import runner as runner_svc
from stackshot.web.tools import brief as _wt_brief
from stackshot.web.tools import update as _wt_update
from stackshot.service import telling
from stackshot.audit import audit_checks as AC
_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
_web_page_debts._owing_note = lambda debtor: ""
telling.front_sender = lambda who: False
BACK = "team-back"
def bupd(i, **kw):
    if kw.get("wake") or kw.get("until") or kw.get("ask_by") or kw.get("wait_kind"): kw.setdefault("wait_reason", "the vendor replies only after that date")
    return _wt_update.stackshot_update(f"a{i}", sender=BACK, **kw)
local_day = lambda ts: dt.datetime.fromtimestamp(ts + ZONE_OFFSET, dt.timezone.utc).strftime("%Y-%m-%d")
w = lambda n: local_day(now0 + n * DAY)
OLD = ("wake", "ask_by", "hold", "hold_set")
no_old = lambda m: not any(k in m for k in OLD)
def refused(name, f, *want):
    try:
        out = f(); check(name, False, out)
    except Exception as e:
        check(name, all(x in str(e) for x in want), str(e)[:600])

# ================================================================ 1. the old parameters are aliases of until
item(1, needs=[BACK])
out = bupd(1, wake=w(2))
check("1 wake alone is stored as until, with no old field, and the reply names until", W.stored_until(mt(1)) == w(2) and no_old(mt(1)) and "wake is now written as until" in out and f"until={w(2)}" in out, (out[-400:], mt(1)))
check("1 …the reply says when the old parameter stops being accepted", _wait_fixes_svc._wait_alias_until().isoformat() in out and "refused after" in out, out[-400:])
item(2, needs=[BACK])
out = bupd(2, wait_kind="relay", wait_event="the vendor's reply", ask_by=w(3))
check("1 ask_by on a relay wait is stored as until (the relay's ask-by day), the kind beside it", W.stored_until(mt(2)) == w(3) and mt(2).get("wait_kind") == "relay" and no_old(mt(2)) and "ask_by is now written as until" in out, (out[-400:], mt(2)))
item(3, needs=[BACK])
out = bupd(3, hold=True, wake=w(3), wait_basis=f"the vendor ships {w(3)}")
check("1 hold with a wake and a reason is stored as until with the reason, no hold and no hold stamp, and both old names are in the note",
      W.stored_until(mt(3)) == w(3) and no_old(mt(3)) and W.basis_of(mt(3)) == f"the vendor ships {w(3)}" and "wake and hold are now written as until" in out, (out[-400:], mt(3)))
check("1 …the board reads it as a wait on a time", MODEL.derive({**rd(3), "gid": "a3"}).state == MODEL.WAITING, mt(3))
item(4, needs=[BACK])
out = bupd(4, until=w(2))
check("1 the until parameter stores until with no note about an old name", W.stored_until(mt(4)) == w(2) and no_old(mt(4)) and "now written as until" not in out, (out[-300:], mt(4)))
item(7, needs=[BACK])
out = bupd(7, until=w(3) + "T09:30")
check("1 …a date with a time of day is kept as written", W.stored_until(mt(7)) == f"{w(3)}T09:30", mt(7))
out = bupd(4, until="none")
check("1 …until=none drops it", not W.stored_until(mt(4)) and no_old(mt(4)), mt(4))
refused("1 an until in the past is refused", lambda: bupd(4, until=w(-1)), "until must be in the future")
refused("1 …and one that is no date", lambda: bupd(4, until="2030-02-31"), "until is YYYY-MM-DD")
item(5, needs=[BACK])
out = bupd(5, wake=w(3))
check("1 a second write of the old name moves the one date (it replaces, it does not add a second field)", (bupd(5, wake=w(2)) and True) and W.stored_until(mt(5)) == w(2) and no_old(mt(5)), mt(5))

# a create
g, out = create_svc.create_item(subject="[home] created with an old name", description=DESC, project="projects/alpha", owner=U["home-front"], next=f"{BACK}: wait for the reply", needs=[BACK],
                             wait_kind="relay", wait_event="the vendor's reply", ask_by=w(4), request_id="uw-create-1")
m_ = mof(g)
check("1 create: ask_by is stored as until, with the kind beside it and no old field, and the reply names until", W.stored_until(m_) == w(4) and m_.get("wait_kind") == "relay" and no_old(m_) and "ask_by is now written as until" in out, (out[-300:], m_))
g2, out2 = create_svc.create_item(subject="[home] created with until", description=DESC, project="projects/alpha", owner=U["home-front"], next=f"{BACK}: wait for the reply", needs=[BACK],
                               wait_kind="relay", wait_event="the vendor's reply", until=w(5), request_id="uw-create-2")
m2_ = mof(g2)
check("1 create: the until parameter is stored as it is, with no note about an old name", W.stored_until(m2_) == w(5) and no_old(m2_) and "now written as until" not in out2, (out2[-300:], m2_))

# the window
real_gate = _wait_fixes_svc._wait_alias_until
_wait_fixes_svc._wait_alias_until = lambda: dt.date(2020, 1, 1)
try:
    item(6, needs=[BACK])
    refused("1 after [model] wait_alias_until a wake is refused with the way out", lambda: bupd(6, wake=w(2)), "wake is not a parameter any more", "until=")
    refused("1 …ask_by and hold too", lambda: bupd(6, wait_kind="relay", wait_event="x", ask_by=w(2)), "ask_by is not a parameter any more")
    refused("1 …hold with its wake names both", lambda: bupd(6, hold=True, wake=w(2), wait_basis=f"vendor reply {w(2)}"), "wake, hold are not a parameter any more")
    check("1 …and until still works", bupd(6, until=w(2)) and W.stored_until(mt(6)) == w(2), mt(6))
finally:
    _wait_fixes_svc._wait_alias_until = real_gate
_held_open = _cfg.CFG.setdefault("model", {}).pop("wait_alias_until", None)      # the suites hold the window open (tests/_instance.py); the code's own default is read with the key unset
try:
    check("1 the window is a config value read at use: [model] wait_alias_until, the code's default when unset", _wait_fixes_svc._wait_alias_until() == dt.date.fromisoformat(UW.ALIAS_UNTIL), None)
finally:
    if _held_open is not None:
        _cfg.CFG["model"]["wait_alias_until"] = _held_open
import pathlib as _pl
_example = (_pl.Path(__file__).resolve().parent.parent / "stackshot.example.toml").read_text(encoding="utf-8")
check("1 stackshot.example.toml lists wait_alias_until with the code's date, next to owner_param_until (so a start from it warns of nothing)",
      f'wait_alias_until = "{UW.ALIAS_UNTIL}"' in _example and _example.index("owner_param_until =") < _example.index("wait_alias_until ="), UW.ALIAS_UNTIL)
check("1 …and the suites' own start holds the window open (a fixed date in the example fails no suite after it)", _held_open is None or str(_held_open) >= "2099", _held_open)

# ================================================================ 2. a kind with no date takes a date
item(10, needs=[BACK], next=f"{BACK}: the vendor replies until {w(2)}")
out = bupd(10, wait_kind="relay", wait_event="the vendor's reply")
check("2 a date in the item's own words is taken, and the reply quotes the words", W.stored_until(mt(10)) == w(2) and "wait_kind=relay came with no date" in out and "read from the item's own words" in out, (out[-400:], mt(10)))
item(11, needs=[BACK], due=w(4))
out = bupd(11, wait_kind="relay", wait_event="the vendor's reply")
check("2 no date in the words: the deadline is suggested", W.stored_until(mt(11)) == w(4) and "suggested by its due date" in out, (out[-400:], mt(11)))
item(12, needs=[BACK], until=w(5), wait_kind="time")
item(13, needs=[BACK])
out = bupd(13, wait_kind="item", after=["a12"])
check("2 …or the date of the item it waits after", W.stored_until(mt(13)) == w(5) and "suggested by the item it waits after" in out and mt(13).get("after") == ["a12"], (out[-400:], mt(13)))
item(14, needs=[BACK])
out = bupd(14, wait_kind="relay", wait_event="the vendor's reply")
check("2 nothing gives a date: tomorrow, and the reply says so and how to change it", W.stored_until(mt(14)) == w(1) and "set to tomorrow" in out and "clear_wait=true" in out and no_old(mt(14)), (out[-400:], mt(14)))
for kind, extra, idx in (("event", dict(wait_event="recycle", mover=BACK), 16), ("time", {}, 17)):
    item(idx, needs=[BACK])
    try:
        out = bupd(idx, wait_kind=kind, **extra); ok = True
    except Exception as e:
        out, ok = str(e), False
    check(f"2 a {kind} wait with no date is not refused: until is taken and no old field is stored", ok and W.stored_until(mt(idx)) and no_old(mt(idx)) and f"wait_kind={kind} came with no date" in out, (out[-300:], mt(idx)))
item(18, needs=[BACK])
bupd(18, wait_kind="item", after=["a12"])
out = bupd(18, wait_kind="relay", wait_event="the vendor's reply")
check("2 a date held for one kind moves with the wait to another kind (no second fallback, no note)", mt(18).get("wait_kind") == "relay" and W.stored_until(mt(18)) == w(5) and "came with no date" not in out, (out[-300:], mt(18)))
g3, out3 = create_svc.create_item(subject="[home] created with a kind and no date", description=DESC, project="projects/alpha", owner=U["home-front"], next=f"{BACK}: wait for the reply", needs=[BACK],
                               wait_kind="relay", wait_event="the vendor's reply", request_id="uw-create-3")
m3_ = mof(g3)
check("2 create: a kind with no date is not refused: until is taken and the reply says so", W.stored_until(m3_) == w(1) and "set to tomorrow" in out3 and no_old(m3_), (out3[-300:], m3_))
# the pure part
D = dt.date(2026, 11, 11)
pd = lambda t, today: (WK.parse_date(t, today) or "")
check("2 fallback_date: the earliest date after today and within the cap in the words, else a suggestion, else tomorrow",
      UW.fallback_date(["file it on 2026-11-14", "or 2026-11-13"], D, pd, 7)[:2] == ("2026-11-13", UW.TEXT)
      and UW.fallback_date(["no date"], D, pd, 7, due="2026-11-15")[:2] == ("2026-11-15", UW.SUGGESTED)
      and UW.fallback_date(["no date"], D, pd, 7, other=["2026-11-17", "2026-11-12"])[:2] == ("2026-11-12", UW.SUGGESTED)
      and UW.fallback_date(["on 2026-12-30"], D, pd, 7, due="2026-12-30")[:2] == ("2026-11-12", UW.TOMORROW), None)

# ================================================================ 3. the end of a wait clears until and wait_kind together
item(20, needs=[BACK], until=w(-1))
item(21, needs=[BACK], until=w(-1), wait_kind="time", mover=BACK)
item(22, needs=[BACK], hold=True, wake=w(-1), wait_kind="time", mover=BACK)             # stored by the old fields: the pass leaves its kind as it did
woke = wakes_svc.wake_pass()
check("3 the wake pass: a past until ends the wait, and until goes (with the kind when it stood beside it)", "a20" in woke and "a21" in woke and not W.stored_until(mt(20)) and not W.stored_until(mt(21)) and "wait_kind" not in mt(21), (woke, mt(20), mt(21)))
check("3 …an item that stores the old fields is released as it was: wake and hold go", "a22" in woke and "wake" not in mt(22) and "hold" not in mt(22), mt(22))
item(23, needs=[BACK], until=w(4), wait_kind="item", after=["a24"], mover=BACK)
item(24, needs=[BACK])
p24 = rd(24); p24["status"] = "completed"; p24["outcome"] = "done"; (T / "store/a/24.json").write_text(json.dumps(p24))
rel = wakes_svc.release_after("a24", "done", "", "home-other")
check("3 the release of an after link: the wait is over, until, after and the kind go", "a23" in rel and not W.stored_until(mt(23)) and "after" not in mt(23) and "wait_kind" not in mt(23), (rel, mt(23)))
item(25, needs=[BACK], until=w(4), wait_kind="relay", wait_event="the vendor's reply", mover=BACK)
bupd(25, clear_wait=True)
check("3 clear_wait drops until with the kind and the rest of the wait", not W.stored_until(mt(25)) and "wait_kind" not in mt(25) and "wait_event" not in mt(25) and no_old(mt(25)), mt(25))
m26 = {"until": w(4), "wait_kind": "anchor", "wait_anchor": "https://github.com/o/r/pull/9", "wait_event": "merged", "watch": {"set_at": 1.0}, "needs": [BACK]}
WK.end_wait(m26)
check("3 the watchers' end_wait clears until with the kind group", "until" not in m26 and "wait_kind" not in m26, m26)

# ================================================================ 4. the readers that read the old fields only
from stackshot.model import model_guards as MG
timed_next = f"{BACK}: collect the logs until {w(2)}, then review them"
note = _wait_fixes_svc._wake_window_note({"wake": w(2), "next": timed_next, "needs": [BACK], "project": "projects/alpha"})
check("4 the window note prints the date the wait stands for (the legacy wake)", w(2) in note and "alone is a wait until that date" in note, note)
check("4 …and the same date stored as until with a kind is the wait, not a reminder: no note", _wait_fixes_svc._wake_window_note({"until": w(2), "wait_kind": "time", "next": timed_next, "needs": [BACK], "project": "projects/alpha"}) == "", None)
check("4 …and a kind-less until is a wait too: no reminder note for any stored until", _wait_fixes_svc._wake_window_note({"until": w(2), "next": timed_next, "needs": [BACK], "project": "projects/alpha"}) == ""
      and not _wait_fixes_svc._wake_alone_on_agent({"until": w(2), "needs": [BACK]}), None)
item(40, needs=[BACK], until=w(5), mover=BACK, watch={"set_at": now0}, wait_basis={"text": f"the vendor ships {w(5)}", "wake": w(5), "by": BACK, "at": now0})
bupd(40, clear_hold=True)
check("4 clear_hold on an item that stores only until releases it: until, the watcher stamps and the basis go", not W.stored_until(mt(40)) and not any(k in mt(40) for k in ("watch", "wait_basis", "wait_kind", "ask_by")), mt(40))
item(41, needs=[BACK], until=w(5), wait_kind="relay", wait_event="the vendor's reply", mover=BACK)
bupd(41, clear_wake=True)
check("4 clear_wake on a relay keeps its until (the ask-by day was never a wake)", W.stored_until(mt(41)) == w(5) and mt(41).get("wait_kind") == "relay", mt(41))
bupd(41, clear_hold=True)
check("4 clear_hold on a relay keeps it too, and its post-wake mover", W.stored_until(mt(41)) == w(5) and mt(41).get("mover") == BACK, mt(41))
item(42, needs=[BACK], until=w(30), wait_basis={"text": f"the license expires {w(31)}", "wake": w(30), "by": BACK, "at": now0}, cap_ok={"wake": w(30), "by": "a checked said entry"})
bupd(42, priority="p2")
check("4 the basis is read against the until it was given for: an unrelated write keeps it", W.basis_of(mt(42)) == f"the license expires {w(31)}" and W.stored_until(mt(42)) == w(30), mt(42))
bupd(42, until=w(3))
check("4 …and a write that moves the date to another day drops the record bound to the old one", not W.basis_of(mt(42)) and W.stored_until(mt(42)) == w(3), mt(42))

# ================================================================ 5. defects a review found: each one failed before its fix
# 5.1 clearing the date of a wait that unfolds as a hold (a basis, or the kind time) is not refused as an indefinite park
item(50, needs=[BACK], until=w(5), wait_basis={"text": f"the vendor ships {w(5)}", "wake": w(5), "by": BACK, "at": now0})
try:
    bupd(50, until="none"); e50 = ""
except Exception as e:
    e50 = str(e)
check("5.1 until=none on a wait that carries a basis ends it, no refusal", not e50 and not W.stored_until(mt(50)), (e50, mt(50)))
item(51, needs=[BACK], until=w(5), wait_kind="time")
try:
    bupd(51, clear_wake=True); e51 = ""
except Exception as e:
    e51 = str(e)
check("5.1 clear_wake on a stored time wait ends it, no refusal", not e51 and not W.stored_until(mt(51)), (e51, mt(51)))

# 5.2 a date given in the write that changes the kind of the wait is the date that stands
item(52, needs=[BACK], until=w(3), wait_kind="relay", wait_event="the vendor's reply", mover=BACK)
item(53, needs=[BACK])
bupd(52, wait_kind="item", after=["a53"], until=w(6))
check("5.2 relay → item with a new until: the new date stands, not the earlier one", W.stored_until(mt(52)) == w(6) and mt(52).get("wait_kind") == "item", mt(52))
item(54, needs=[BACK], until=w(6), wait_kind="item", after=["a53"])
bupd(54, wait_kind="relay", wait_event="the vendor's reply", ask_by=w(3), mover=BACK)
check("5.2 item → relay with a new ask_by: the new date stands", W.stored_until(mt(54)) == w(3) and mt(54).get("wait_kind") == "relay", mt(54))

# 5.3 a date written as until is a wait, never a reminder: the reply carries no reminder note
item(55, needs=[BACK], next=timed_next)
out55 = bupd(55, until=w(2))
check("5.3 update(until=D) with a timed next line: no reminder note, and the item reads waiting", "alone is a reminder" not in out55 and W.stored_until(mt(55)) == w(2) and mt(55).get("phase") == "waiting", (out55[-500:], mt(55)))

# 5.4 a wait on a date alone ends by dropping the date: needs, after and the mover stay as stored
item(56, needs=["external"], until=w(1))
item(57, needs=[BACK], until=w(1), after=["a53"], wait_kind="item")
for g in (56,):
    d = rd(g); d["metadata"]["until"] = w(-1); (T / f"store/a/{g}.json").write_text(json.dumps(d))
watching_svc.watch_pass()
check("5.4 a date-only wait that ends keeps needs=external (the item goes back to others, not to a session)", W.stored_until(mt(56)) is None or not W.stored_until(mt(56)), mt(56))
check("5.4 …and needs stays external, with the arrival recorded", mt(56).get("needs") == ["external"] and mt(56).get("woke"), mt(56))
item(58, needs=[BACK], until=w(1), after=["a53"])
d = rd(58); d["metadata"]["until"] = w(-1); (T / "store/a/58.json").write_text(json.dumps(d))
watching_svc.watch_pass()
check("5.4 a date that passes never drops an open after link", mt(58).get("after") == ["a53"], mt(58))

# 5.5 update matches create: a date beside an after link with no kind is the item wait's backstop
item(59, needs=[BACK], hold=True, after=["a53"], wake=w(5), wait_basis={"text": f"the vendor ships {w(5)}", "wake": w(5), "by": BACK, "at": now0})
bupd(59, wake=w(4))
check("5.5 a legacy hold + after given wake= stores the item wait with the date as its backstop", mt(59).get("wait_kind") == "item" and W.stored_until(mt(59)) == w(4) and mt(59).get("after") == ["a53"], mt(59))

# 5.6 a session reads a wait on a date alone as parked, as the board draws it (get's tag, the session items listing); a decision item is never parked
item(60, needs=[BACK], until=w(3))
item(61, needs=["decision"], until=w(3))
fm60, fm61 = _get_tool._fmt(dict(rd(60), gid="a60")).splitlines()[0], _get_tool._fmt(dict(rd(61), gid="a61")).splitlines()[0]
check("5.6 get tags a wait on a date alone as parked, and never a decision item", "[open · parked]" in fm60 and "parked" not in fm61, (fm60, fm61))
st_, ct_, body_ = client_reads_svc._client_get("items", {"key": U["team-back"]})
held_ = {x["gid"]: x["held"] for x in json.loads(body_)["items"]}
check("5.6 the session items listing says held for it, as the board draws it", held_.get("a60") is True, held_)
check("5.6 _is_parked is the renderers' rule: a date-only wait, a hold flag and never a decision item", _item_read._is_parked(rd(60)) and not _item_read._is_parked(rd(61)) and _item_read._is_parked(dict(rd(60), metadata={"hold": True, "needs": [BACK]})), None)

# 5.7 until given to an item that already stores an open after link (no kind, no hold, no after in this write) is that link's backstop, as create stores it
item(62, needs=[BACK], after=["a53"])
bupd(62, until=w(5))
check("5.7 update(until) beside a stored open after link stores the kind item", mt(62).get("wait_kind") == "item" and W.stored_until(mt(62)) == w(5) and mt(62).get("after") == ["a53"], mt(62))
item(63, needs=[BACK], after=["a98"])
bupd(63, until=w(5))
check("5.7 ...a stored link that is already closed stays a date alone", mt(63).get("wait_kind", "") in ("", "time") and W.stored_until(mt(63)) == w(5), mt(63))

# 5.8 a time wait stated as one (wait_kind=time) and written as until carries the basis or his words, as a hold's wake does; a bare date carries wait_reason as a reminder's wake did
item(64, needs=[BACK])
refused("5.8 until with wait_kind=time and no basis is refused for its reason, as a hold's wake is", lambda: bupd(64, until=w(3), wait_kind="time"), "no reason")
item(65, needs=[BACK])
refused("5.8 hold=true with until and no basis is refused for its reason too", lambda: bupd(65, until=w(3), hold=True), "no reason")
out65 = bupd(65, until=w(3), hold=True, wait_basis=f"the vendor ships {w(3)}")
check("5.8 ...with the basis it stands, stored as until with its basis", W.stored_until(mt(65)) == w(3) and W.basis_of(mt(65)), mt(65))
item(66, needs=[BACK])
bupd(66, until=w(3))
check("5.8 a bare date still needs only wait_reason (the wait on a date alone), no basis", W.stored_until(mt(66)) == w(3) and not W.basis_of(mt(66)), mt(66))

# 5.9 a create is capped as an update's wake is
cap9 = W.cap_days()
far9 = local_day(now0 + (cap9 + 20) * DAY)
try:
    create_svc.create_item(subject="[home] created far out", description=DESC, project="projects/alpha", owner=U["home-front"], next=f"{BACK}: wait for the date", needs=[BACK], until=far9, request_id="uw-create-cap-1"); e9 = ""
except Exception as e_:
    e9 = str(e_)
check("5.9 create with an until past the cap is refused as an update's wake is", "a wait runs at most" in e9 and "until" in e9, e9[:400])
g9, out9 = create_svc.create_item(subject="[home] created inside the cap", description=DESC, project="projects/alpha", owner=U["home-front"], next=f"{BACK}: wait for the date", needs=[BACK], until=w(3), request_id="uw-create-cap-2")
check("5.9 ...an until inside the cap is stored", W.stored_until(mof(g9)) == w(3), mof(g9))
g9b, out9b = create_svc.create_item(subject="[home] relay far out", description=DESC, project="projects/alpha", owner=U["home-front"], next=f"{BACK}: wait for the reply", needs=[BACK], wait_kind="relay", wait_event="the vendor's reply", until=far9, request_id="uw-create-cap-3")
check("5.9 ...a relay's ask-by day is no wake: the cap does not judge it, as on an update", W.stored_until(mof(g9b)) == far9, mof(g9b))

# 5.10 a decision beside an until is never parked: the tag, the brief and the session items listing read it the one way the board does (_is_parked)
item(67, needs=["decision", BACK], until=w(3), ask="Decide: ship the thing now · Recommend: yes · Stakes: a week of delay · By: no date")
item(68, needs=[BACK], until=w(3))
f67, f68 = _get_tool._fmt(dict(rd(67), gid="a67")).splitlines()[0], _get_tool._fmt(dict(rd(68), gid="a68")).splitlines()[0]
check("5.10 tag: a decision with an until is not parked, a date-only wait is", "parked" not in f67 and "[open · parked]" in f68, (f67, f68))
st_, ct_, body_ = client_reads_svc._client_get("items", {"key": U["team-back"]})
held10 = {x["gid"]: x["held"] for x in json.loads(body_)["items"]}
check("5.10 listing: a decision with an until is held False, a date-only wait True", held10.get("a67") is False and held10.get("a68") is True, held10)
(T / "board.md").write_text("", encoding="utf-8")
brief10 = _wt_brief.stackshot_brief(); act10, _, hold10 = brief10.partition("\n\nParked (")
check("5.10 brief: a decision with an until is among the active items, a date-only wait among the parked", "a67 [open" in act10 and "a67 [open" not in hold10 and "a68 [open" in hold10 and "a68 [open" not in act10, (act10[-300:], hold10[:300]))
check("5.10 all three read the one rule: _is_parked is render.is_held", _item_read._is_parked(rd(68)) and not _item_read._is_parked(rd(67)) and _item_read._is_parked(rd(68)) == _rmod.is_held(rd(68)) and _item_read._is_parked(rd(67)) == _rmod.is_held(rd(67)), None)

# 5.11 the alias window's own end is read from the config: a missing [model] wait_alias_until is said once at the start
import contextlib, io as _io
was_model = dict(_cfg.CFG.get("model") or {})
try:
    _cfg.CFG.setdefault("model", {}).pop("wait_alias_until", None)
    buf11 = _io.StringIO()
    with contextlib.redirect_stderr(buf11):
        _wait_fixes_svc._wait_alias_check()
    miss11 = buf11.getvalue()
    _cfg.CFG["model"]["wait_alias_until"] = "2030-01-01"
    buf11b = _io.StringIO()
    with contextlib.redirect_stderr(buf11b):
        _wait_fixes_svc._wait_alias_check()
    _cfg.CFG["model"]["wait_alias_until"] = "soon"
    buf11c = _io.StringIO()
    with contextlib.redirect_stderr(buf11c):
        _wait_fixes_svc._wait_alias_check()
finally:
    _cfg.CFG["model"] = was_model
check("5.11 a missing [model] wait_alias_until is warned once, naming the default it stands on", "wait_alias_until is missing" in miss11 and UW.ALIAS_UNTIL in miss11 and miss11.count("config:") == 1, miss11)
import inspect
src11 = inspect.getsource(server._start_background)
check("5.11 the server's start calls the check, after the config notes and before the first migration, so the warning is in the log of every start (the check fails when the call is removed)",
      "_wait_alias_check()" in src11 and src11.index("_cfg.notes()") < src11.index("_wait_alias_check()") < src11.index("_migrations.migrate_holds()"), None)
check("5.11 ...a date there is silent, and a value that is not a date is warned too", buf11b.getvalue() == "" and "not a date (soon)" in buf11c.getvalue(), (buf11b.getvalue(), buf11c.getvalue()))

# 5.12 the keeper's relay names a date-only wait as the park it replaces, and the minute loop is woken by it
rel12 = []
real_charge, real_relay, real_owes = telling.pilot_charge, telling.pilot_relay, _web_page_debts._writer_owes
telling.pilot_charge = lambda project, who: ("home-stew", "name")
_web_page_debts._writer_owes = lambda: False
telling.pilot_relay = lambda project, gid, item, what, debtor, stew, role, tail="": (rel12.append(what), "told")[1]
try:
    item(69, needs=[BACK]); runner_svc.WAKE_EVENT.clear()
    bupd(69, until=w(3))
    woke12 = runner_svc.WAKE_EVENT.is_set()
    bupd(69, clear_hold=True)
finally:
    telling.pilot_charge, telling.pilot_relay, _web_page_debts._writer_owes = real_charge, real_relay, real_owes
check("5.12 a write that sets a date-only wait tells the keeper 'parked', and one that clears it 'unparked'", len(rel12) == 2 and rel12[0] == "parked" and rel12[1] == "unparked", rel12)
check("5.12 ...and the minute loop is woken by the write that parks it", woke12, None)

# 5.13 the words that teach the date carry the hand-off exception, and none calls a date a reminder or recommends the aliases the window ends
until_desc = _wt_update._UNTIL_PARAM.__metadata__[0].description
check("5.13 the until parameter's own text says that in a hand-off the date is only the backstop and parks nothing", "outside a hand-off" in until_desc and "backstop" in until_desc and "stays active" in until_desc, until_desc[:400])
upd_desc = _wt_update._UPDATE_DESC
check("5.13 the update description calls a date a reminder nowhere (a decision's dropped hold, the drop of a date) and drops a date with until=none",
      "its wake stays, a reminder" not in upd_desc and "a reminder simply goes" not in upd_desc and "(its date stays" in upd_desc and 'until="none"' in upd_desc, None)
import pathlib as pathlib_
docs13 = {n_: (pathlib_.Path(__file__).resolve().parent.parent / "docs" / n_).read_text(encoding="utf-8") for n_ in ("handoffs.md", "waiting-and-doing.md")}
check("5.13 docs/handoffs.md no longer calls the wake a reminder that parks only with hold=true, and says a hand-off write ends a park", "a wake parks an item only with an explicit" not in docs13["handoffs.md"] and "ends that wait" in docs13["handoffs.md"] and "backstop" in docs13["handoffs.md"], None)
check("5.13 docs/waiting-and-doing.md's paragraph carries the hand-off exception", "outside a hand-off" in docs13["waiting-and-doing.md"] and "backstop" in docs13["waiting-and-doing.md"], None)

# 5.14 no refusal text, state hint or comment teaches the date as a reminder that leaves the item active
import pathlib as _pl14
root14 = _pl14.Path(__file__).resolve().parent.parent
from stackshot.model import model_guards as _mg14, states as _st14
defer14 = _pl14.Path(_mg14.__file__).read_text(encoding="utf-8")
check("5.14 the next_defers refusal says a bare date makes the item wait until then (outside a hand-off it parks), not that it is a reminder that leaves the item active",
      "is a reminder that leaves the item active" not in defer14 and "until=YYYY-MM-DD makes the item wait until then (outside a hand-off the date parks the item" in defer14, None)
states14 = _pl14.Path(_st14.__file__).read_text(encoding="utf-8")
check("5.14 the parked state's missing-field hint no longer says a wake alone is never a park", "a wake alone is a reminder, never a park" not in states14 and "a date alone makes the item wait until then, outside a hand-off" in states14, None)
import re as _re14
# The phrases the old model used for a date (a reminder that leaves the item active, a check-back, never a park) and the ones the wake pass, the History and the docs used for it before until.
# "reminder wake" is also the front agent's own sense (a front agent's wake only reminds it: its own wake on an item another session moves is refused), so that one phrase is allowed on a line that names a front agent.
OLD14_ANY = _re14.compile("|".join((r"alone (?:is|was|stays) (?:only |just )?a (?:plain )?reminder", r"is a reminder that leaves the item active", r"check-back reminder", r"never a park", r"(?:wake|date) (?:that )?only reminds",
                                    r"(?<!hold=true, )until=\\*\"<when the (?:window|wait) ends>\\*\", wait_basis", r"shows? no wait", r"a reminder, never", r"check-back", r"wake[^.\n]{0,60}is a (?:plain )?reminder", r"reminder[^.\n]{0,40}leaves (?:it|the item) (?:on agent|in its lane|active)",
                                    r"reminder \(wake", r"reminders came due", r"set another wake", r"a reminder's leaves it alone", r"reminder (?:set to|cleared)\b", r"\(a reminder:", r"no session text suggests parking")), _re14.I)
OLD14_TEXT = _re14.compile(r"hold=true, wake=|hold=true with (?:its |a |the )?wake|park with hold=true|(?:ask_by|wake)=(?:<|YYYY)")      # the park and wait forms taught with the retired parameters: in the docs and the served text only (a test calls the alias on purpose)
OLD14_FRONT_OK = _re14.compile(r"reminder wakes?\b", _re14.I)
def old14_hit(line, text=True):
    """The old-model phrase a line carries, "" when none: a front agent's own reminder wake is the one allowed sense."""
    m = OLD14_ANY.search(line) or (OLD14_TEXT.search(line) if text else None)
    if m:
        return m.group(0)
    m = OLD14_FRONT_OK.search(line)
    return m.group(0) if m and not _re14.search(r"\bfront\b|front agent|_front|-front", line, _re14.I) else ""
check("5.14 the check lets a front agent's reminder wake through and catches the same words elsewhere",
      not old14_hit("A front agent's own reminder wakes are refused, so a step it is given needs a mover") and not old14_hit("this suite sets a reminder wake on an alive item as home-front")
      and old14_hit("a reminder wake is sent to the mover") == "reminder wake" and old14_hit("N reminders came due for you") == "reminders came due" and old14_hit("reminder set to 2099-03-02") == "reminder set to"
      and old14_hit("update(hold=true, wake=…, wait_basis=…)") == "hold=true, wake=" and old14_hit("hold=true with wake and wait_basis for a park") == "hold=true with wake"
      and old14_hit("wait_event=\"x\", ask_by=<the day>") == "ask_by=<" and not old14_hit("update(until=\"2099-03-02\", wait_kind=\"time\", wait_basis=\"x\")"), None)
hits14 = []
for f14 in sorted([*(root14 / "docs").glob("*.md"), *[x for x in (root14 / "stackshot").rglob("*") if x.is_file() and x.suffix not in (".pyc",)], *(root14 / "tests").glob("*_scenario.py")]):
    if f14.name == "until_write_scenario.py":
        continue                                                   # this file holds the phrases it bans
    try:
        t14 = f14.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError):
        continue
    for n14, l14 in enumerate(t14.split("\n"), 1):
        h14 = old14_hit(l14, text=f14.parent.name != "tests")
        if h14:
            hits14.append(f"{f14.relative_to(root14)}:{n14}: {h14!r}")
check("5.14 no doc (docs/*.md), file under stackshot/ or scenario under tests/ still teaches the old model: a wake alone is a reminder or never a park, a check-back, a reminder wake (a front agent's own is allowed), a wake pass that reminds, hold=true with wake=, a date that shows no wait", not hits14, hits14[:8])
# what the update description now says about a basis is what the guard does: a bare date within the cap refuses one, a hold's wake and a date past the cap take one
item(94, needs=[BACK]); item(95, needs=[BACK]); item(96, needs=[BACK])
from stackshot.core import call_log as _CL94
tok94 = _CL94.begin(); out94 = bupd(94, until=w(3), wait_basis=f"the vendor ships {w(3)}"); made94 = dict(_CL94.end(tok94))
check("5.14 a bare date within the cap drops a wait_basis and says so: the date is stored as sent, no basis", "wait_basis was dropped" in made94.get("wait-basis-dropped", "") and "needs no basis" in made94.get("wait-basis-dropped", "") and W.stored_until(mt(94)) == w(3) and not W.basis_of(mt(94)), (made94, mt(94)))
check("5.14 …a hold's wake takes it", bool(bupd(95, hold=True, wake=w(3), wait_basis=f"the vendor ships {w(3)}")) and bool(W.basis_of(mt(95))), mt(95))
check("5.14 …and a date past the cap takes it", bool(bupd(96, until=w(40), wait_basis=f"the vendor ships {w(40)}")) and bool(W.basis_of(mt(96))), mt(96))
upd14 = _wt_update._UPDATE_DESC + _wt_update._WAIT_FORM
check("5.14 the update description says so: a bare date within the cap drops a basis, a park of the cap's days or less takes his recorded words, and a date does not leave an item active as a reminder",
      "A bare date within the cap is a wait on its own" in upd14 and "a basis sent with such a date is dropped, the reply saying so" in upd14 and "a date does not leave the item active as a reminder" in upd14 and not _re14.search(r"\bhold=true\b|\bask_by=", upd14), None)
check("5.14 docs/item-model.md names until as the one date of a wait", "stored as `until`" in (root14 / "docs" / "item-model.md").read_text(encoding="utf-8"), None)

# ================================================================ 6. a write that sets a new end date replaces what the item stored: an old date never fires on it
AURL6 = "https://github.com/o/r/pull/5"
_wt_anchors.stackshot_anchors(project="projects/alpha", add=[AURL6])
PAST6, SOON6, NEW6 = w(-26), w(2), w(5)
def tried6(i, **kw):
    try:
        return bupd(i, **kw)
    except Exception as e_:
        return "REFUSED " + str(e_)
def quiet6(i):
    """both passes run now: nothing woke the item, nobody was handed it, and it still waits until the new date"""
    watching_svc.watch_pass(); wakes_svc.wake_pass()
    m = mt(i)
    return "woke" not in m and "handoff" not in m and W.stored_until(m) == NEW6
item(601, needs=[BACK])
# a held item with a wake ahead and a past ask_by, no kind; the write gives it a wait on an item
for gid6, extra6 in ((602, dict(wait_kind="item")), (603, {})):
    item(gid6, needs=[], hold=True, hold_set=now0 - DAY, wake=SOON6, ask_by=PAST6)
    out6 = tried6(gid6, after=["a601"], until=NEW6, **extra6)
    m6 = mt(gid6)
    check(f"6 a held item with a past ask_by given an item wait with a new until ({gid6}) stores that date and neither old one",
          W.stored_until(m6) == NEW6 and m6.get("wait_kind") == "item" and no_old(m6) and "came" not in out6, (out6[-500:], m6))
    check(f"6 ...and neither pass wakes it or hands it over ({gid6})", quiet6(gid6), mt(gid6))
# a past ask_by, no kind; the write gives it an anchor wait, no needs passed
for gid6, stored6 in ((604, dict(needs=["external"])), (605, dict(needs=[])), (606, dict(needs=[], hold=True, hold_set=now0 - DAY, wake=SOON6))):
    item(gid6, ask_by=PAST6, **stored6)
    out6 = tried6(gid6, wait_kind="anchor", wait_anchor=AURL6, wait_event="PR merged", until=NEW6)
    m6 = mt(gid6)
    check(f"6 an item with a past ask_by given an anchor wait with a new until ({gid6}) stores that date and neither old one",
          W.stored_until(m6) == NEW6 and m6.get("wait_kind") == "anchor" and no_old(m6) and "stayed silent" not in out6, (out6[-500:], m6))
    check(f"6 ...and neither pass wakes it or hands it over ({gid6})", quiet6(gid6), mt(gid6))
# the same with a stale date in the other field: it does not outlive a new relay or event date
for gid6, kw6 in ((607, dict(wait_kind="relay", wait_event="the vendor's reply")), (608, dict(wait_kind="event", wait_event="recycle", mover=BACK))):
    item(gid6, needs=[BACK], wake=PAST6)
    out6 = tried6(gid6, until=NEW6, **kw6)
    m6 = mt(gid6)
    check(f"6 a past bare wake does not outlive a new {kw6['wait_kind']} wait's date", W.stored_until(m6) == NEW6 and no_old(m6) and quiet6(gid6), (out6[-500:], m6))
# an item that stores both until and the old fields: the write's date is the one that stands
item(609, needs=[BACK], until=w(3), wait_kind="time", wake=PAST6, ask_by=PAST6)
out6 = tried6(609, until=NEW6, wait_kind="relay", wait_event="the vendor's reply")
check("6 an old field stored beside an until is dropped by a write of a new date", W.stored_until(mt(609)) == NEW6 and no_old(mt(609)) and quiet6(609), (out6[-500:], mt(609)))
# a write that sets a wait with no date: a past ask_by the item never acted on is not its date
item(610, needs=["external"], ask_by=PAST6)
out6 = tried6(610, wait_kind="relay", wait_event="the vendor's reply")
check("6 a wait set with no date takes a new one, never the past ask_by the item held with no kind", str(W.stored_until(mt(610)) or "") >= w(1) and no_old(mt(610)) and "came with no date" in out6, (out6[-500:], mt(610)))
watching_svc.watch_pass(); wakes_svc.wake_pass()
check("6 ...and neither pass wakes it", "woke" not in mt(610) and mt(610).get("wait_kind") == "relay", mt(610))
item(611, needs=[], ask_by=PAST6); item(618, needs=[])
out6, plain6 = tried6(611, after=["a601"]), tried6(618, after=["a601"])
watching_svc.watch_pass(); wakes_svc.wake_pass()
check("6 an after link alone on such an item is refused for its missing end as before: the item holds an end field (the past ask_by), so the server makes no default end and nothing wakes it", out6.startswith("REFUSED") and "has no end" in out6 and "woke" not in mt(611) and not mt(611).get("until_server"), (out6[-300:], mt(611)))
check("6 ...on an item that holds no date the same write takes the server's default end, marked", not plain6.startswith("REFUSED") and mt(618).get("until_server") and W.stored_until(mt(618)) == mt(618).get("until_server"), (plain6[-300:], mt(618)))
item(612, needs=["external"], ask_by=w(3))
out6 = tried6(612, wait_kind="relay", wait_event="the vendor's reply")
check("6 an ask_by still ahead stays the wait's date", (W.stored_until(mt(612)) or mt(612).get("ask_by")) == w(3), (out6[-500:], mt(612)))
item(615, needs=[BACK], until=w(3), wait_kind="anchor", wait_anchor=AURL6, wait_event="PR merged", ask_by=PAST6, wake=PAST6)
out6 = tried6(615, next=f"{BACK}: watch the pull request")
check("6 an old field stored beside an until never becomes the until on an unrelated write", W.stored_until(mt(615)) == w(3) and no_old(mt(615)), (out6[-500:], mt(615)))
item(616, needs=["external"], ask_by=PAST6)
out6 = tried6(616, waits=[{"kind": "item", "after": "a601"}, {"kind": "anchor", "anchor": AURL6, "event": "PR merged"}])
watching_svc.watch_pass(); wakes_svc.wake_pass()
check("6 a list with no backstop day never takes the past ask_by as its backstop", out6.startswith("REFUSED") and "needs its backstop day" in out6 and "woke" not in mt(616), (out6[-700:], mt(616)))
item(617, needs=["external"], ask_by=w(2))
out6 = tried6(617, until=w(5), wait_kind="anchor", wait_anchor=AURL6, wait_event="PR merged")
check("6 an ask_by still ahead is replaced by a later new date, not kept as the earlier end", W.stored_until(mt(617)) == w(5) and no_old(mt(617)), (out6[-500:], mt(617)))
# an unrelated write leaves the stored date as it is
item(613, needs=["external"], ask_by=PAST6)
out6 = tried6(613, next=f"{BACK}: chase the vendor")
check("6 a write that sets no wait leaves a bare ask_by as stored", mt(613).get("ask_by") == PAST6 and not W.stored_until(mt(613)), (out6[-500:], mt(613)))
# clear_wait with a new date in the same write stores no ask_by without a kind
item(614, needs=[BACK], wait_kind="relay", wait_event="the vendor's reply", until=w(4))
out6 = tried6(614, clear_wait=True, until=w(3), mover=BACK)
m6 = mt(614)
check("6 clear_wait with an until on a relay wait is refused, so it leaves no ask_by without a kind", out6.startswith("REFUSED") and m6.get("wait_kind") == "relay" and not m6.get("ask_by"), (out6[-700:], m6))

# no new write leaves a waiting item that nothing can wake (the two live shapes: an ask_by with no wait_kind, needs external)
def stuck6(i):
    """the item reads as waiting, no watcher owns its wait, and the wake pass has no date for it"""
    it = rd(i)
    return MODEL.derive({**it, "gid": f"a{i}"}).state == MODEL.WAITING and not WK.watches(it) and not W.wake_value(it["metadata"])
item(620, needs=["external"], ask_by=PAST6, wait_event="the vendor's reply")
item(621, needs=["external"], ask_by=PAST6, wait_anchor=AURL6, wait_event="PR merged")
check("6 the two live shapes are waiting items nothing can wake", stuck6(620) and stuck6(621), (mt(620), mt(621)))
SHAPES6 = (("ask_by alone", {}), ("ask_by with needs external", dict(needs=["external"])), ("ask_by with a hand-off by mover", dict(needs=["external"], mover="home-other")),
           ("ask_by with a hand-off by next", dict(needs=["external"], next="home-other: chase the vendor")), ("ask_by with the relay words", dict(needs=["external"], wait_event="the vendor's reply")),
           ("ask_by with the anchor", dict(needs=["external"], wait_anchor=AURL6, wait_event="PR merged")), ("ask_by with clear_wait", dict(clear_wait=True)),
           ("ask_by with a hand-off by mover and the relay words", dict(needs=["external"], mover="home-other", wait_event="the vendor's reply", check="item_closed a601")),
           ("ask_by with a hand-off by next and the relay words", dict(needs=["external"], next="home-other: chase the vendor", wait_event="the vendor's reply", check="item_closed a601")),
           ("ask_by with a hand-off by next and no needs", dict(next="home-other: chase the vendor", check="item_closed a601")),
           ("until with a hand-off by mover", dict(needs=["external"], mover="home-other")),
           ("until with a hand-off by mover and the relay words", dict(needs=["external"], mover="home-other", wait_event="the vendor's reply", check="item_closed a601")),
           ("ask_by with a hand-off by next and the anchor", dict(needs=["external"], next="home-other: watch it", wait_anchor=AURL6, wait_event="PR merged", check="item_closed a601")),
           ("until with a hand-off by next and the relay words", dict(needs=["external"], next="home-other: chase the vendor", wait_event="the vendor's reply", check="item_closed a601")),
           ("until with a hand-off by next and the anchor", dict(needs=["external"], next="home-other: watch it", wait_anchor=AURL6, wait_event="PR merged", check="item_closed a601")))
for n6, (label6, kw6) in enumerate(SHAPES6):
    gid6 = 630 + n6
    item(gid6, needs=[BACK])
    date6 = dict(until=w(3)) if label6.startswith("until") else dict(ask_by=w(3))
    out6 = tried6(gid6, **date6, **kw6)
    check(f"6 with the old parameters accepted, {label6} leaves no waiting item that nothing can wake", not stuck6(gid6), (out6[-600:], mt(gid6)))
    if label6 != "ask_by with a hand-off by next and no needs":
        check(f"6 ...and no ask_by stored where nothing reads it ({label6})", not (mt(gid6).get("ask_by") and not mt(gid6).get("wait_kind")), (out6[-600:], mt(gid6)))
    if label6 == "ask_by with a hand-off by next and no needs":
        check("6 ...a hand-off that leaves the item active keeps its ask_by backstop as given", not out6.startswith("REFUSED") and mt(gid6).get("ask_by") == w(3) and MODEL.derive({**rd(gid6), "gid": f"a{gid6}"}).state == MODEL.ALIVE and f"stored as ask_by={w(3)}" in out6, (out6[-600:], mt(gid6)))
    if label6 in ("ask_by alone", "ask_by with a hand-off by next and the relay words"):
        check(f"6 ...the write goes through with its date stored where it is read ({label6})", not out6.startswith("REFUSED") and w(3) in (mt(gid6).get("until"), mt(gid6).get("wake")), (out6[-600:], mt(gid6)))
        if "hand-off" in label6:
            check(f"6 ...and the reply names the field the hand-off's date went into ({label6})", f"stored as wake={w(3)}" in out6 and "stored as ask_by" not in out6, out6[-600:])
item(721, needs=[BACK])
out6 = tried6(721, ask_by=w(3), needs=["external"], wait_event="the vendor's reply")
check("6 an ask_by that makes a relay wait on a clean item is taken as its end and stored as until", not out6.startswith("REFUSED") and not stuck6(721) and mt(721).get("until") == w(3) and not mt(721).get("ask_by"), (out6[-600:], mt(721)))
item(722, needs=["external"], wait_event="the vendor's reply")
out6 = tried6(722, until=w(4), wait_event="another reply")
check("6 an until with no kind on a relay-like item that stored no ask_by is refused as before (a call that gives its own date gets no server day)", out6.startswith("REFUSED") and "has no end" in out6 and not mt(722).get("until_server"), (out6[-600:], mt(722)))
_wait_fixes_svc._wait_alias_until = lambda: dt.date(2020, 1, 1)
try:
    for n6, (label6, kw6) in enumerate(SHAPES6):
        if label6.startswith("until"):
            continue
        gid6 = 650 + n6
        item(gid6, needs=[BACK])
        out6 = tried6(gid6, ask_by=w(3), **kw6)
        check(f"6 after the window, {label6} is refused and nothing is written", out6.startswith("REFUSED") and "not a parameter any more" in out6 and not mt(gid6).get("ask_by"), (out6[-600:], mt(gid6)))
    refused("6 after the window a create with ask_by alone is refused", lambda: create_svc.create_item(subject="[home] old name late", description=DESC, project="projects/alpha", owner=U["home-front"], next=f"{BACK}: wait for the reply", needs=["external"], ask_by=w(4), request_id="uw-create-late-1"), "not a parameter any more")
finally:
    _wait_fixes_svc._wait_alias_until = real_gate
try:
    g6, out6 = create_svc.create_item(subject="[home] old name early", description=DESC, project="projects/alpha", owner=U["home-front"], next=f"{BACK}: wait for the reply", needs=["external"], ask_by=w(4), request_id="uw-create-early-1")
    it6 = _service_store._load(g6)
    ok6, got6 = bool(WK.watches(it6) or W.wake_value(it6["metadata"])), it6["metadata"]
except Exception as e_:
    ok6, got6 = True, str(e_)
check("6 with the old parameters accepted, a create with ask_by alone stores a wait something can end, or is refused", ok6, got6)

# the no-end guard: an ask_by with no wait_kind is no end for a write that makes or restates the wait, and stays one for a write that sets nothing of it
from stackshot.web.tools import complete as _wt_complete, message as _wt_message
LIVE6 = dict(relay=dict(needs=["external"], wait_event="the vendor's reply"), anchor=dict(needs=["external"], wait_anchor=AURL6, wait_event="PR merged"))
n6 = 700
for shape6, stored6 in LIVE6.items():
    for when6, day6 in (("past", PAST6), ("ahead", w(3))):
        n6 += 1; item(n6, ask_by=day6, **stored6)
        was6 = mt(n6)
        for label6, kw6 in (("next", dict(next=f"{BACK}: chase the vendor")), ("the description", dict(description="- Goal: the thing works\n- Problem: the thing is still open\n- one more fact")), ("the subject", dict(subject=f"[home] item {n6} renamed")),
                            ("the priority", dict(priority="p1")), ("the deadline", dict(due=w(9))), ("the mover", dict(mover="home-other"))):
            out6 = tried6(n6, **kw6)
            check(f"6 {shape6}-like item with an ask_by {when6} and no kind: a write of {label6} goes through", not out6.startswith("REFUSED") and mt(n6).get("ask_by") == day6 and not mt(n6).get("wait_kind"), (out6[-500:], mt(n6)))
        try:
            _wt_complete.stackshot_confirm(f"a{n6}", sender=BACK); c6 = ""
        except Exception as e_:
            c6 = str(e_)
        try:
            c6m = _wt_message.stackshot_message(BACK, f"a{n6}: is the vendor's reply in?", sender="home-other")
        except Exception as e_:
            c6m = str(e_)
        check(f"6 ...a confirm and a message that names it are not refused by the guard ({n6})", not c6 and "has no end" not in c6m and mt(n6).get("ask_by") == day6, (c6, c6m[-400:], mt(n6)))
        for label6, kw6 in (("needs", dict(needs=["external"])), ("the event", dict(wait_event="another reply"))):
            out6 = tried6(n6, **kw6)
            check(f"6 ...a write of {label6} alone restates the wait and is refused for its missing end ({n6}), naming until", out6.startswith("REFUSED") and "has no end" in out6 and "until=" in out6, (out6[-500:], mt(n6)))
        out6 = tried6(n6, until=w(4), wait_event="another reply")
        check(f"6 ...the same write with an until repairs it ({n6}): a wait something can end, no ask_by left over", not out6.startswith("REFUSED") and not stuck6(n6) and W.stored_until(mt(n6)) == w(4) and no_old(mt(n6)), (out6[-500:], mt(n6)))
item(720, needs=["external"], ask_by=w(3), wait_event="the vendor's reply")
out6 = tried6(720, wait_kind="relay")
check("6 a kind given to an item with an ask_by ahead takes that date as its end", not out6.startswith("REFUSED") and WK.watches(rd(720)) and (W.stored_until(mt(720)) or mt(720).get("ask_by")) == w(3), (out6[-500:], mt(720)))

check("6 a passed ask_by is dead only with no stored kind: a kind's own date, a date ahead and no date are not",
      [WK.dead_ask_by(m_, time.time()) for m_ in (dict(ask_by=PAST6), dict(ask_by=PAST6, wait_kind="relay"), dict(ask_by=PAST6, wait_kind="event"), dict(ask_by=w(3)), {})] == [True, False, False, False, False])
item(721, needs=["external"], ask_by=PAST6, wait_kind="relay", wait_event="the vendor's reply")
out6 = tried6(721, wait_event="another reply")
check("6 a stored kind's passed date is not dropped by a write that restates its wait", mt(721).get("ask_by") == PAST6 or W.stored_until(mt(721)) == PAST6, (out6[-500:], mt(721)))

# ================================================================ 7. the park forms the audit's finding and the idle-mover tell name are accepted by the update write
# audit_checks.CLOCK_WAIT_FIX and audit_ticks.PARK_EXIT name these forms; each is sent here exactly as the text words it, so the texts cannot drift from the server.
def sends(i, **kw):
    try:
        return "", _wt_update.stackshot_update(f"a{i}", sender=BACK, **kw)
    except Exception as e:
        return str(e)[:500], ""
for i7 in range(7001, 7010): item(i7, needs=[BACK])
e, out = sends(7001, until=w(1) + "T22:00", wait_reason="the step waits for 22:00")
check("7 a time within the cap: a bare until with a wait_reason is accepted and parks the item", not e and W.stored_until(mt(7001)).startswith(w(1)), (e, mt(7001)))
e, out = sends(7002, until=w(1) + "T22:00", wait_kind="time", wait_reason="the step waits for 22:00")
check("7 within the cap a wait_kind=time park is refused (so the text names the bare until there)", "recorded words" in e, (e, out[-200:]))
e, out = sends(7003, until=w(30), wait_kind="time", wait_basis=f"the soak window ends {w(30)}")
check("7 a time beyond the cap: until with wait_kind=time and a wait_basis naming the date is accepted", not e and mt(7003).get("wait_kind") == "time", (e, mt(7003)))
e, out = sends(7004, wait_kind="event", wait_event="pr_merged acme/widgets#12")
check("7 an outside event the server watches: wait_kind=event with a wait_event of the listed form is accepted", not e and mt(7004).get("wait_kind") == "event", (e, mt(7004)))
check("7 CLOCK_WAIT_FIX names exactly these forms (bare until + wait_reason, wait_kind=time + wait_basis, wait_kind=event + a listed wait_event, wait_kind=relay)", all(x in AC.CLOCK_WAIT_FIX for x in ("until=<the time> with wait_reason", 'wait_kind=\"time\" and wait_basis', 'wait_kind=\"event\" with wait_event=\"pr_merged <owner/repo#n>\"', 'wait_kind=\"relay\" with wait_event=<who or what> and until=')), AC.CLOCK_WAIT_FIX)
e, out = sends(7005, wait_kind="event", wait_event="the vendor replies")
check("7 an event the server cannot watch is refused as an event wait (so the text sends it as a relay)", "is not an event the server watches" in e, (e, out[-200:]))
e, out = sends(7006, wait_kind="relay", wait_event="the vendor replies", until=w(2), wait_reason="the vendor replies only after that date")
check("7 any other outside event: wait_kind=relay with a wait_event and until is accepted", not e and mt(7006).get("wait_kind") == "relay", (e, mt(7006)))
from stackshot.service import audit_ticks as _at7
check("7 PARK_EXIT names the generic forms: until and a wait_reason, the far date's wait_kind=time and wait_basis", "`until` and a `wait_reason`" in _at7.PARK_EXIT and 'wait_kind="time"' in _at7.PARK_EXIT and "wait_basis" in _at7.PARK_EXIT, _at7.PARK_EXIT)

import shutil; shutil.rmtree(tmp, ignore_errors=True)
print(("ok" if not fails else "FAILED") + f": until write scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)
