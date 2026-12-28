"""Scenario test for the event wait `box_online <machine>` (event_waits.py, evwaits_svc.evwait_box_poll) — fixture data, no live store, no network, no server socket.

An item whose mover waits for an offline machine used to park on a dated backstop and sit there after the machine was back. The wait names the machine; the server reads the machine's puller
check-ins itself (liveness.puller_online) and turns the item to its post-wake mover on the first pass after the machine is online. Covered:

  * the pure half: the phrase (one machine, nothing else), its canonical text and words, what matches (the machine, case ignored), the arrival line, that it is live, that a machine cannot report it.
  * the write: a machine offline now is accepted and stored under its fleet name (a hostname resolves to it); an unknown machine is refused naming the machines the fleet knows; a machine that is online
    now is refused (the precedent of a PR already merged: there is nothing to wait for); a create takes the same gate; the reply says what is watched.
  * the wake: while the machine is offline the pass turns nothing; when its puller checks in again the next pass turns every item waiting for it to its post-wake mover, writes the History line, and tells
    the mover once; a wait on another machine stays.
  * the backstop: a machine that never returns leaves the wait open (the stall pass does not run for it) until the backstop day, when the item comes back saying the event did not come.
  * the tool text names the kind.

    tests/run-suite box_online_wait      → exit 0 / 1"""
import asyncio, datetime, json, os, re, sys, pathlib, time, logging
BID_A = 9210
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _midnight, _env
tmp = _scratch.mkdtemp(prefix="boxonwait-"); T = pathlib.Path(tmp)
toml = _instance.apply(_instance.base_toml())
for key, val in (("fleet_names", f"{tmp}/names.tsv"),):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
_env.write(tmp, toml, prefixes=True, transcripts=("no-such-root", "transcripts"), require_marks=False)
for d in ("store/a", "store/g", "fleet/a", "state/clients", "brain/projects", "transcripts/-home-x"): (T / d).mkdir(parents=True)
NAMES = ("home-owner", "home-stew", "team-back", "home-front", "home-other", "home-gone")
U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate(NAMES, 1)}
_midnight.wait_out("Asia/Dubai")      # a local midnight inside the run would move the "today" and "tomorrow" the checks read: start on the far side of one that is close
now0 = time.time()
DAY = 86400.0
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a"} for n, u in U.items()}))
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project",
                                                                                "session": "home-stew", "status": "active", "board": [], "board_open": 0,
                                                                                "agents": {"home-front": "the front", "team-back": "the back", "home-other": "the other", "home-gone": "the third"},
                                                                                "back_agents": {"team-back": "the back", "home-other": "the other", "home-gone": "the third"}}}}))
(T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\ndisplay-name: home-stew\nagents:\n  home-front: the front\n  background:\n    team-back: the back\n    home-other: the other\n    home-gone: the third\n---\n\n# Alpha\n\n## Current state\n\nthe state.\n")
(T / "store/next-id").write_text("900"); (T / "store/anchors.json").write_text("{}")
# the fleet: box-a is online, box-b was online hours ago, box-c is named in the fleet's names table and has never checked in
(T / "names.tsv").write_text("host-a\tbox-a\ta\nhost-b\tbox-b\tb\nhost-c\tbox-c\tc\n")
def iso(ts): return datetime.datetime.fromtimestamp(ts, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
PULLERS = {"host-a": now0 - 30.0, "host-b": now0 - 3 * 3600.0}
def write_state():
    PULLERS["host-a"] = time.time() - 30.0      # box-a keeps checking in, however long the suite takes
    ms = {h: {"letter": {"host-a": "b", "host-b": "d"}[h], "fleet": {"host-a": "box-a", "host-b": "box-b"}[h], "first": iso(now0 - 9 * DAY), "puller": iso(t), "online_since": iso(t - 600)} for h, t in PULLERS.items()}
    (T / "state/clients/state.json").write_text(json.dumps({"machines": ms, "sessions": {}}))
write_state()
DESC = "- A thing\n- It lives here\n- Done when done"
def item(i, owner=None, status="open", su=None, subject=None, project="projects/alpha", **meta):
    su = now0 - 10 * DAY if su is None else su
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": subject or f"[home] item {i}", "description": DESC, "status": status,
                                                       "updated": su, "state_updated": su, "confirmed": su,
                                                       "metadata": {"owner": owner or U["home-front"], "project": project, "next": "team-back: do the thing", **meta}}))
def rd(i): return json.loads((T / f"store/a/{i}.json").read_text())
def mt(i): return rd(i)["metadata"]
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))
def refused(name, f, *want):
    try:
        out = f(); check(name, False, out)
    except Exception as e:
        check(name, all(w in str(e) for w in want), str(e))
sys.path.insert(0, STACK); logging.disable(logging.INFO)
from stackshot.web import server; from stackshot.web.tools import anchors as _wt_anchors; from stackshot.web.tools import route as _wt_route; from stackshot.service import writes; from stackshot.model import model; from stackshot.waits import watchers as wk; from stackshot.waits import event_waits as EW; from stackshot.waits import stall as S; from stackshot.web import itempage; from stackshot.service import create as create_svc
from stackshot.service import wait_gates as wait_gates_svc
from stackshot.service import item_read as _item_read
from stackshot.service import update as _update_svc
from stackshot.fleet import liveness as _lv
from stackshot.core import config as _cfg
from stackshot.service import store as _service_store
from stackshot.web import publish as _web_publish
from stackshot.service import watching as watching_svc, event_waits as evwaits_svc
from stackshot.web.tools import text as _wt_text
from stackshot.waits import waiting as _WT  # the wait is stored as one date, until: these read it as the old fields were read
hd_ = lambda m: bool(m.get("hold") or _WT.stored_until(m))
wk_ = lambda m: _WT.wake_value(m)
ab_ = lambda m: _WT.stored_until(m) or m.get("ask_by")
_env.no_publish()
_env.no_owing_note()
SENT: list[tuple[str, str, str, str]] = []
_env.notices(lambda gid, owner, note, tag="wake": SENT.append((gid, owner, note, tag)))
NOTES: list[tuple[str, str]] = []
_real_save = writes.save
def spy_save(gid, item, writer="", note="", *a, **kw):
    if note: NOTES.append((gid, note))
    return _real_save(gid, item, writer, note, *a, **kw)
writes.save = spy_save
ST = T / "state/waiting.json"
ST.parent.mkdir(parents=True, exist_ok=True); ST.write_text(json.dumps({"baseline": now0 - 56 * DAY, "seen": {}, "reported": []}))
ZONE_OFFSET = 4 * 3600      # the instance zone is Asia/Dubai: UTC+4, no daylight saving
day = lambda n: time.strftime("%Y-%m-%d", time.gmtime(now0 + n * DAY + ZONE_OFFSET))
BACK, FRONT = "team-back", "home-front"
UB = U["team-back"]
CFG = _cfg.CFG.setdefault("model", {})
CFG.update(guards=False, watchers=True, pause=False)
def sent(tag=None): return [x for x in SENT if tag is None or x[3] == tag]
def reset(): SENT.clear(); NOTES.clear()

# ================================================================ the pure half
P = EW.parse
check("parse: one machine, the case kept, the canonical text and the words", P("box_online box-b") == EW.Spec("box_online", "", "box-b") and P("BOX_ONLINE  Box-B").machine == "Box-B"
      and EW.text(P("box_online box-b")) == "box_online box-b" and EW.words("box_online box-b") == "box-b coming online", [P("box_online box-b")])
for bad in ("box_online", "box_online a b", "box_online -x", "box_online a/b"):
    check(f"parse: {bad!r} is refused with the form", EW.problem(bad) != "" and "box_online <machine>" in EW.problem(bad), EW.problem(bad))
ev = EW.event
check("match: the machine decides, the case is ignored; no other kind of event matches", EW.matches(P("box_online box-b"), ev("box_online", machine="BOX-B")) and not EW.matches(P("box_online box-b"), ev("box_online", machine="box-a"))
      and not EW.matches(P("box_online box-b"), ev("recycle", machine="box-b")) and not EW.matches(P("recycle box-b"), ev("box_online", machine="box-b")), None)
check("arrival: the event's own words, else a plain line; the kind is live; a machine cannot report it", EW.arrival(ev("box_online", machine="box-b")) == "box-b is online" and EW.live(P("box_online box-b"))
      and "box_online <machine>" in EW.FORMS and "box_online" not in EW.REPORTED, None)
try:
    EW.event_from_report({"kind": "box_online", "machine": "box-b"}); rep_ok = False
except EW.EventWaitError as e:
    rep_ok = "kind is one of" in str(e)
check("report: client.py event refuses box_online (the server reads it itself)", rep_ok is True, rep_ok)
W = lambda **m: {"status": "open", "metadata": {"wait_kind": "event", **m}}
check("watchers: a box_online wait with a backstop is watched; without one it is not", wk.watches(W(wait_event="box_online box-b", ask_by=day(3))) and not wk.watches(W(wait_event="box_online box-b")), None)

# ================================================================ the write
item(10, mover=BACK, subject="[home] doing, will wait for box-b")
out = _update_svc._update("a10", sender=BACK, wait_kind="event", wait_event="box_online host-b", ask_by=day(5), mover=BACK)
check("write: a machine offline now is accepted, stored under its fleet name (a hostname resolves), and the reply says what the server watches",
      mt(10).get("wait_kind") == "event" and mt(10).get("wait_event") == "box_online box-b" and "event wait: the server watches for box-b coming online" in out and "Nothing tells the server" not in out, (mt(10), out[-500:]))
check("write: ...the wait is stamped (watch.set_at)", (mt(10).get("watch") or {}).get("set_at"), mt(10))
item(11, mover=BACK, subject="[home] doing, will wait for box-c")
_update_svc._update("a11", sender=BACK, wait_kind="event", wait_event="BOX_ONLINE Box-C", ask_by=day(5), mover=BACK)
check("write: a machine in the names table that has never checked in is known, and offline: the wait is accepted", mt(11).get("wait_event") == "box_online box-c", mt(11))
item(12, mover=BACK, subject="[home] doing, will try the wrong machine")
refused("write: an unknown machine is refused, naming the machines the fleet knows", lambda: _update_svc._update("a12", sender=BACK, wait_kind="event", wait_event="box_online box-zz", ask_by=day(5), mover=BACK),
        "'box-zz' is not one", "box-a, box-b, box-c")
refused("write: ...a phrase with no machine is refused with the form", lambda: _update_svc._update("a12", sender=BACK, wait_kind="event", wait_event="box_online", ask_by=day(5), mover=BACK), "box_online <machine>")
refused("write: a machine that is online now is refused: there is nothing to wait for (as for a PR already merged)", lambda: _update_svc._update("a12", sender=BACK, wait_kind="event", wait_event="box_online box-a", ask_by=day(5), mover=BACK),
        "box-a is online now", "nothing to wait for", "last checked in at", "the same write is accepted once 10 minutes have passed", "after ")
try:
    _update_svc._update("a12", sender=BACK, wait_kind="event", wait_event="box_online box-a", ask_by=day(5), mover=BACK); why = ""
except Exception as e:
    why = str(e)
m_seen = re.search(r"last checked in at (\d{4}-\d\d-\d\d \d\d:\d\d) (\S+)\)", why); m_after = re.search(r"that check-in, that is after (\d{4}-\d\d-\d\d \d\d:\d\d) (\S+);", why)
_tfmt = lambda t: datetime.datetime.fromtimestamp(t, _wt_text.ZONE).strftime("%Y-%m-%d %H:%M")
_seen_ts = _lv.ts(json.loads((T / "state/clients/state.json").read_text())["machines"]["host-a"]["puller"])
check("write: ...the refusal says when the machine last checked in and the time after which the same write is accepted (check-in + online_minutes), in the instance zone, and no UTC beside it",
      m_seen and m_after and m_seen.group(1) == _tfmt(_seen_ts) and m_after.group(1) == _tfmt(_seen_ts + 600) and m_seen.group(2) == m_after.group(2) == _cfg.tz_abbr() and "UTC" not in why, why)
check("write: ...a refused write leaves the item as it was", "wait_kind" not in mt(12) and mt(12).get("mover") == BACK, mt(12))
refused("write: ...and the hostname of an online machine is refused the same way", lambda: _update_svc._update("a12", sender=BACK, wait_kind="event", wait_event="box_online host-a", ask_by=day(5), mover=BACK), "box-a is online now")
# two records of one fleet name: the newest check-in speaks for the machine, whichever the file lists first
def state_with(ms): (T / "state/clients/state.json").write_text(json.dumps({"machines": ms, "sessions": {}}))
_fresh = {"letter": "d", "fleet": "box-b", "first": iso(now0 - 9 * DAY), "puller": iso(time.time() - 30.0)}
_stale = {"letter": "e", "fleet": "box-b", "first": iso(now0 - 9 * DAY), "puller": iso(now0 - 3 * 3600.0)}
for order, ms in (("stale first", {"host-b-old": _stale, "host-b": _fresh}), ("fresh first", {"host-b": _fresh, "host-b-old": _stale})):
    state_with(ms)
    bx = evwaits_svc.evw_boxes()
    check(f"duplicates ({order}): the record with the newest check-in speaks for the fleet name, under the fleet name and under both hostnames", all(bx[k][1] == _fresh for k in ("box-b", "host-b", "host-b-old")), bx.get("box-b"))
    refused(f"duplicates ({order}): so a wait on that machine is refused as online, not accepted on the stale record", lambda: _update_svc._update("a12", sender=BACK, wait_kind="event", wait_event="box_online box-b", ask_by=day(5), mover=BACK), "box-b is online now")
# a clients state that is not a table of records knows no machine and never raises out of the write
for label, ms in (("a machine record that is not a dict", {"host-b": "garbage", "host-a": 7, "host-x": None}), ("machines that is not a dict", ["host-b"]), ("machines that is a string", "host-b")):
    state_with(ms)
    try:
        bx = evwaits_svc.evw_boxes(); ok = {f for f, _r in bx.values()} == {"box-a", "box-b", "box-c"} and all(r == {} for _f, r in bx.values())
    except Exception as e:
        bx, ok = f"{e.__class__.__name__}: {e}", False
    check(f"non-dict state ({label}): no machine is known from it, the names table still is, and nothing raises", ok, bx)
state_with(["host-b"])
check("non-dict state: ...a wait on a machine of the names table is accepted (offline), not an error", wait_gates_svc._evw_box_spec(EW.parse("box_online box-b")).machine == "box-b", None)
write_state()
refused("write: the backstop is still required to be after now", lambda: _update_svc._update("a12", sender=BACK, wait_kind="event", wait_event="box_online box-b", ask_by=day(0), mover=BACK), "is not after now")
_update_svc._update("a10", sender=BACK, next="team-back: keep going")
check("write: an unrelated update keeps the wait (the gate reads only a changed wait)", mt(10).get("wait_event") == "box_online box-b", mt(10))
try:
    g, cout = create_svc.create_item(subject="[home] filed waiting on box-b", description=DESC, project="projects/alpha", owner=U["home-front"], next="team-back: nothing until box-b is back", goal="Done when box-b ran it.",
                                  wait_kind="event", wait_event="box_online box-b", ask_by=day(4), mover=BACK, request_id="boxon-create-1")
except Exception as e:
    g, cout = None, f"ERR {e}"
check("create: an item can be filed already waiting on a machine, the gate the same", g and _service_store._load(g)["metadata"].get("wait_event") == "box_online box-b" and "event wait:" in cout, cout[-400:])
refused("create: ...and a create for a machine online now is refused", lambda: create_svc.create_item(subject="[home] filed waiting on box-a", description=DESC, project="projects/alpha", owner=U["home-front"], next="team-back: nothing",
        goal="Done when box-a ran it.", wait_kind="event", wait_event="box_online box-a", ask_by=day(4), mover=BACK, request_id="boxon-create-2"), "box-a is online now")

# ================================================================ the model reads it as waiting, and the stall pass leaves it alone
m10 = _item_read._model_of({**rd(10), "gid": "a10"})
check("model: the stored wait is waiting, with no mover, the event and its post-wake mover; the stall pass has no work to look at", m10.state == model.WAITING and m10.wait.event == "box_online box-b" and m10.wait.mover == BACK
      and not m10.mover and S.not_due({**rd(10), "gid": "a10"}, now0) != "", (m10.state, m10.wait, S.not_due({**rd(10), "gid": "a10"}, now0)))
check("display: the item page says what it waits on and the until word (its backstop day is stored as until)", itempage.wait_what(m10.wait) == "box-b coming online" and itempage.wait_end_label(m10.wait) == "until", itempage.wait_what(m10.wait))

# ================================================================ the wake
for i in (20, 21, 22, 23):
    (T / f"store/a/{i}.json").unlink(missing_ok=True)
item(20, wait_kind="event", wait_event="box_online box-b", ask_by=day(5), mover=BACK, needs=[], subject="[home] waits for box-b (one)")
item(21, wait_kind="event", wait_event="box_online box-b", ask_by=day(5), mover=BACK, needs=[], subject="[home] waits for box-b (two)")
item(22, wait_kind="event", wait_event="box_online box-c", ask_by=day(5), mover=BACK, needs=[], subject="[home] waits for box-c, which stays away")
reset()
check("wake: while box-b is offline the pass turns nothing, however often it runs", evwaits_svc.evwait_poll(now0) == [] and evwaits_svc.evwait_poll(now0 + 60) == [] and mt(20).get("wait_kind") == "event" and not sent(), (mt(20), sent()))
evwaits_svc.EVW_LAST[0] = 0.0
check("wake: ...the runner's tick is the same pass", evwaits_svc.evwait_tick() == [], None)
PULLERS["host-b"] = time.time(); write_state()          # box-b's puller checks in again
reset()
evwaits_svc.EVW_LAST[0] = 0.0
fired = evwaits_svc.evwait_tick()
check("wake: the first pass after the puller checks in turns every item waiting for that machine to its post-wake mover; another machine's wait stays",
      {"a20", "a21", "a10"} <= set(fired) and "a22" not in fired and mt(20).get("mover") == BACK and mt(21).get("mover") == BACK and "wait_kind" not in mt(20) and mt(22).get("wait_kind") == "event", (fired, mt(20), mt(22)))
check("wake: ...with what arrived recorded on the item (woke) and the History line the server writes", "box-b is online again" in mt(20)["woke"]["what"]
      and any(g == "a20" and n.startswith("woke: box-b is online again") for g, n in NOTES), (mt(20).get("woke"), NOTES))
check("wake: ...the mover is told once, in one message that names the items", len([x for x in sent("watch") if x[1] == UB]) == 1 and {"a20", "a21"} <= {g for x in sent("watch") for g in x[0].split(",")}
      and "box-b is online again" in sent("watch")[0][2], sent())
reset()
check("wake: ...the next pass does nothing more", evwaits_svc.evwait_poll(time.time() + 200) == [] and not sent(), sent())

# ================================================================ a machine that never returns: the wait stays until its backstop day
check("never: a machine that stays away leaves its wait open, pass after pass, and the stall pass does not look at it", all(evwaits_svc.evwait_poll(now0 + 300 + 60 * k) == [] for k in range(5)) and mt(22).get("wait_kind") == "event"
      and S.not_due({**rd(22), "gid": "a22"}, now0 + 3 * DAY) != "" and wk.due(rd(22), now0) == "", mt(22))
item(23, wait_kind="event", wait_event="box_online box-c", ask_by=day(-1), mover=BACK, needs=[], subject="[home] box-c never came back")
reset()
woke = watching_svc.watch_pass(now0)
check("backstop: the day passes with the machine still away: the item comes back to its post-wake mover saying the event did not come, naming the machine",
      "a23" in woke and mt(23).get("mover") == BACK and "the event did not come" in mt(23)["woke"]["what"] and "box-c coming online" in mt(23)["woke"]["what"] and "wait_kind" not in mt(23) and "a22" not in woke, (woke, mt(23)))

# ================================================================ a wait left open on a machine that is online (the write refuses it, but a state can change under a stored wait): the pass turns it
write_state()
item(24, wait_kind="event", wait_event="box_online box-a", ask_by=day(5), mover=BACK, needs=[], subject="[home] box-a is online")
reset()
check("pass: an open wait whose machine is online turns on the next pass (the refusal is at the write only)", evwaits_svc.evwait_poll(time.time()) == ["a24"] and mt(24).get("mover") == BACK, mt(24))

# ================================================================ a session of a member who is no admin of the instance is told of no machine
from stackshot.anchors import machine_anchor as MA
from stackshot.service import wait_fixes as wait_fixes_svc
from stackshot.waits import wait_end as WE
from stackshot.service import agent_key_store as _agent_key_store, member_scope as _scope
_cfg.CFG["members"] = [{"name": "Pat Example", "emails": ["owner@example.test"], "admin": True},
                       {"name": "Sam Example", "emails": ["second@example.test"], "agents": ["home-other"]}]
THEIRS, UT = "home-other", U["home-other"]
write_state()
item(40, owner=UT, wait_kind="event", wait_event="box_online box-a", ask_by=day(5), mover=THEIRS, needs=[], subject="[home] a member's session waits for a machine")
reset()
evwaits_svc.evwait_poll(time.time() + 400)
told = " ".join(x[2] for x in sent() if x[1] == UT)
check("member: the wait still ends and the member's session is told", "a40" in {g for x in sent() for g in x[0].split(",")} and "online again" in told, sent())
check("member: ...without the machine's name", told and "box-a" not in told, told)

item(41, owner=UT, mover=THEIRS, next="home-other: run the test", subject="[home] a member's item under a machine anchor")
item(42, owner=UB, mover=BACK, next="team-back: run the test", subject="[home] an admin's item under a machine anchor")
MA.save({"projects/alpha": [{"machine": "box-a", "items": ["a41", "a42"], "added": now0, "by": "team-back"}]})
MA.seen_save({"box-a": 0.0})
reset()
evwaits_svc.machine_anchor_poll(time.time(), set())
to = lambda sid: " ".join(x[2] for x in sent() if x[1] == sid)
check("member: a machine anchor still tells the member's session about its item", "a41" in {g for x in sent() for g in x[0].split(",")} and to(UT), sent())
check("member: ...without the machine's name", to(UT) and "box-a" not in to(UT), to(UT))
check("admin: the same anchor names the machine to the admin's session", "box-a checked in" in to(UB), to(UB))

facts = wait_fixes_svc._wait_end_facts()
def gaps(gid, who, text):
    return WE.item_gaps(gid, {"next": f"{who}: {text}", "project": "projects/alpha"}, who, "alive", facts, lambda ref: "", lambda a, b: a == b, now0)
for text, secret in (("wait for box-a to come online", ("online now",)), ("wait for box-b to come online", ("box_online box-b",)), ("wait for box-zz9 to come online", ("box-a", "box-c", "known"))):
    mine = gaps("a41", THEIRS, text)
    said = " ".join(f"{g.evidence} {g.plan} {g.entity}" for g in mine)
    check(f"member: the wait-end rule on {text!r} says a wait is missing and nothing about the fleet", len(mine) == 1 and not mine[0].plan and not any(w in said for w in secret), mine)
check("admin: the wait-end rule names the machine and its state", "online now" in gaps("a42", BACK, "wait for box-a to come online")[0].evidence
      and gaps("a42", BACK, "wait for box-b to come online")[0].entity == "box-b")
KEYED = "home-keyed"      # Sam's by the record of its agent key alone: no [[members]] line, no project record, no machine
_agent_key_store.issue(KEYED, member="Sam Example", mark=_agent_key_store.ORDINARY)
check("member: an agent known only by its key is a member's session", _scope.members_session(KEYED))
mine = gaps("a41", KEYED, "wait for box-a to come online")
check("member: ...so the wait-end rule says nothing of the fleet to it", len(mine) == 1 and not mine[0].plan and "box-a" not in f"{mine[0].evidence} {mine[0].entity}", mine)
asked: list[str] = []
facts = facts._replace(machines_closed=lambda mover: not asked.append(mover))
gaps("a41", KEYED, "run the test")
check("wait-end: an item with no machine line does not ask whose the mover is", not asked, asked)
_cfg.CFG.pop("members")

# ================================================================ the tool text
tools = {t.name: t for t in asyncio.run(server.mcp.list_tools())}
check("tool text: create and update name box_online in the wait_event parameter and in the description (what it is for; an online or unknown machine is refused)",
      all("box_online <machine>" in tools[n].parameters["properties"]["wait_event"]["description"] and "box_online <machine>" in tools[n].description for n in ("create", "update"))
      and "unknown name is refused" in tools["update"].description, None)

# ================================================================ a renamed machine
# The table's id column (6th) and its other names (7th): box-b is now lab-b. The stored records, anchors and waits still say box-b.
from stackshot.anchors import machine_anchor as MA
from stackshot.core import machine_names as MN
from stackshot.fleet import clients as _clients
from stackshot.fleet import fleet as _fl
(T / "names.tsv").write_text("host-a\tbox-a\ta\nlab-b\tlab-b\tb\t\t\tid-2\thost-b,box-b\nhost-c\tbox-c\tc\n")
(T / "fleet/b").mkdir()
(T / "fleet/b/machine.json").write_text(json.dumps({"letter": "b", "fleet": "box-b"}))
_cfg.CFG["paths"]["fleet_names"] = str(T / "names.tsv")
_fl.FLEET_DIR = T / "fleet"
write_state()
check("renamed: the fleet's names give the current one, though the machine's own file still says the old one", _fl.names().get("b") == "lab-b", _fl.names())
check("renamed: a former name and the hostname it had find the machine's row, so a box under a new name takes no new letter",
      all(_clients.names_table().get(n) == ("lab-b", "b") for n in ("box-b", "host-b", "lab-b")), _clients.names_table())
boxes = evwaits_svc.evw_boxes()
check("renamed: every name of the machine is one box, shown under the current name", [boxes.get(n, ("", None))[0] for n in ("box-b", "host-b", "lab-b")] == ["lab-b"] * 3, {k: v[0] for k, v in boxes.items()})
check("renamed: a stored box_online wait reads under the current name", EW.parse("box_online box-b").machine == "lab-b" and EW.words("box_online host-b") == "lab-b coming online", EW.parse("box_online box-b"))
check("renamed: a wait turns on an event under any name of the machine",
      EW.matches(EW.parse("box_online box-b"), EW.event(EW.BOX_ONLINE, machine="lab-b")) and EW.matches(EW.parse("box_online lab-b"), EW.event(EW.BOX_ONLINE, machine="box-b")), None)
check("renamed: a recycle wait that names the old name matches the new one, and no other machine",
      EW.matches(EW.parse("recycle box-b"), EW.event(EW.RECYCLE, machine="host-b")) and not EW.matches(EW.parse("recycle box-b"), EW.event(EW.RECYCLE, machine="box-a")), None)
MA.save({"projects/alpha": [{"machine": "box-b", "items": None, "added": now0, "by": BACK}]})
check("renamed: a stored machine anchor is one of the machine's current name", [e["machine"] for e in MA.load().get("projects/alpha", [])] == ["lab-b"], MA.load())
MA.seen_save({"box-b": 7.0, "lab-b": 5.0})
check("renamed: the check-ins already told carry over, the latest of them", MA.seen_load() == {"lab-b": 7.0}, MA.seen_load())
(T / "state/machines-list.json").write_text(json.dumps({"machines": [{"name": "lab-b", "hostname": "lab-b"}, {"name": "box-a"}]}))
check("renamed: a step naming a former name still names the machine", MN.groups()[0] == ("lab-b", "host-b", "box-b") and MN.groups()[1] == ("box-a",), MN.groups())
_own = _fl.own_hostname
_fl.own_hostname = lambda: "host-b"
check("renamed: this box answers to its former and current names", all(_fl.is_own_host(n) for n in ("box-b", "host-b", "lab-b")) and not _fl.is_own_host("box-a"), _fl.own_names())
_fl.own_hostname = _own
from stackshot.service import recycle as _recycle
from stackshot.web.ui import state_shared as _shared
_had = _recycle._fleetev.fleet_names, _recycle._sr._sessions_index
_recycle._fleetev.fleet_names, _recycle._sr._sessions_index = (lambda: {"b": "lab-b"}), (lambda: {"s-b": {"machine": "b"}})
check("renamed: a session of the machine is still on it for a client token minted under the former name", _recycle._on_machine("box-b")[1]("s-b") and not _recycle._on_machine("box-a")[1]("s-b"), None)
_recycle._fleetev.fleet_names, _recycle._sr._sessions_index = _had
_st = json.loads((T / "state/clients/state.json").read_text())
_st["machines"]["host-b"].update(puller_version="1", puller=iso(time.time()))
(T / "state/clients/state.json").write_text(json.dumps(_st))
_lag = _shared.provision_lag(datetime.datetime.now(datetime.timezone.utc))
check("renamed: a machine behind on its puller is listed under the current name, and as online", _lag == [("lab-b", True)], _lag)
# the machine was minted again under its new name and the old record is still there: the record that checked in last speaks for it
def _records(**by_name):
    st = json.loads((T / "state/clients/state.json").read_text())
    st["machines"] = {n.replace("_", "-"): {"letter": "b", "fleet": f, "puller_version": v, "puller": iso(time.time() - ago)} for n, (f, v, ago) in by_name.items()}
    (T / "state/clients/state.json").write_text(json.dumps(st))
    return _shared.provision_lag(datetime.datetime.now(datetime.timezone.utc))
_cur = _clients.puller_current()
_lag = _records(lab_b=("lab-b", _cur, 0), host_b=("box-b", "1", 86400))
check("renamed, two records: a current machine that checked in is not listed for the stale record under its old name", _lag == [], _lag)
_lag = _records(lab_b=("lab-b", "1", 0), host_b=("box-b", "1", 86400))
check("renamed, two records: a machine behind is listed once, online as its newest record says", _lag == [("lab-b", True)], _lag)
_lag = _records(host_b=("box-b", "1", 86400), lab_b=("lab-b", "1", 0))
check("renamed, two records: the order of the records does not matter", _lag == [("lab-b", True)], _lag)
def _card(): return _clients._view(_clients.load(), time.time())["b"][0]["online"]["ok"]
_records(lab_b=("lab-b", "1", 0), host_b=("box-b", "1", 86400))
check("renamed, two records: the machine's card is online as its newest record says, the stale one sorting last", _card() is True, _clients.load()["machines"])
_records(host_b=("box-b", "1", 86400), lab_b=("lab-b", "1", 0))
check("renamed, two records: ...and in the other order", _card() is True, _clients.load()["machines"])
def _claim(*records):
    """Machine "a" reports a session that machine "b" holds and reported just now; `records` are b's, as (name, seconds since its puller). True when the report is taken."""
    now, u = time.time(), "0f0f0f0f-0000-4000-8000-000000000001"
    st = {"machines": {n: {"letter": "b", "puller": iso(now - ago)} for n, ago in records}, "sessions": {u: {"machine": "b", "name": "held", "seen": iso(now)}}}
    return _clients._upsert(st, "a", {"uuid": u, "name": "held"}, "hook", now) is not None
check("renamed, two records: the holder is online by its newest record, the stale one first", not _claim(("host-b", 86400), ("lab-b", 0)), None)
check("renamed, two records: ...and in the other order", not _claim(("lab-b", 0), ("host-b", 86400)), None)
check("renamed, two records: a holder with no record checked in lately does not keep the session", _claim(("host-b", 86400), ("lab-b", 3600)), None)
# a name that two ids claim names neither machine
_good = (T / "names.tsv").read_text()
(T / "names.tsv").write_text("lab-b\tlab-b\tb\t\t\tid-2\tshared,box-b\nlab-c\tlab-c\tc\t\t\tid-3\tShared\n")
check("renamed: a name claimed by two machine ids renames nothing, and the other names still do",
      MN.current_name("shared") == "shared" and MN.current_name("box-b") == "lab-b" and "shared" not in MN.renamed(), MN.renamed())
(T / "names.tsv").write_text(_good)
write_state()
(T / "names.tsv").write_text("host-a\tbox-a\ta\nhost-b\tbox-b\tb\nhost-c\tbox-c\tc\n")
check("renamed: a table with no id column renames nothing", _fl.names().get("b") == "box-b" and EW.parse("box_online host-b").machine == "host-b" and "lab-b" not in _clients.names_table(), _fl.names())

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
