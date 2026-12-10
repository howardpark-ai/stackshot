"""Scenario test for hold=true and a wake or until with a time of day on a relay or event wait (stackshot/service/update.py, stackshot/service/gates.py until_in) — a scratch store and config, no port,
no network, no model call. Three parts, one after the other on one scratch store: part A, a hold on a relay or event wait that still stores a work-in-hand state; part B, a hold with a wake on a relay wait;
part C, the conflict line's advice on the other kinds of wait, followed as printed.

Part A. The report: an item stored wait_kind=relay beside state doing (the state was stored before the wait was rewritten) listed "model conflict: wait_kind=relay on an item whose state is doing, which
is alive: the wait wins. To drop the wait, update clear_wait=true; to keep it, park the item: update hold=true (a park ends a stored work-in-hand state)". hold=true with a wake was accepted, but on
a relay or event wait no hold flag is stored (the wait is the park), and the stored state was left alone, so the conflict stayed: the advice was circular. And wake=<day>T10:00 on a relay wait was
refused with the ask_by date wording, not the reason until's refusal gives.

  1  hold ends the state   hold=true + wake (or ask_by) on a relay or event wait stored beside state doing: the model has no conflict, the stored state is gone, the wait stays a relay or event wait with its
                           date, no hold flag; the reply says the state was dropped
  2  hold, no state        a relay wait with no stored state is unchanged: accepted, no flag, no state note
  3  wake with a time      wake=<day>T10:00 (and ask_by, and hold with either) on a relay or event wait is fixed, not refused: the day is stored, the time dropped, and the call log counts an ask-by-day fix
  4  unchanged             a hold on an item with no wait still ends its stored state and sets the flag
  5  derived state         a relay or event wait whose needs name only a session and that stores no state lists no alive-state conflict; with a stored doing state it does, and a hold clears it;
                           an anchor wait is the same
  6  alive states only     the hold on a relay or event wait ends doing, your-call and your-step (the states the conflict names); outside (party, chase) and verifying (end, proof) keep state and fields

Part B. The report: on an item that waits on a relay with an anchor scoped to it, `update hold=true wake=<a date inside the cap>` was refused with "a hold that waits on a notice from the anchor scoped to
<id> still carries a backstop wake", although a wake was given; and `until=<date>T10:00` was refused with the ask_by wording. Cause: the date of a relay or event wait stands in its ask_by (until_in
sends a wake there), so the hold flag was set with no wake beside it. A relay wait is itself the park until its ask-by day, so the hold adds nothing:

  1  relay + hold   hold=true with a wake (or ask_by) on a relay or event wait is accepted: the date is stored as until, no hold flag, the reply says the wait is the park; hold=true alone on a
                    relay that already has its day is accepted too; a wake past the cap is still refused by the cap
  2  until + time   until with a time of day on a relay or event wait is fixed (the day is stored, the time dropped, an ask-by-day fix is counted)
  3  unchanged      an anchor wait with hold=true and a wake keeps its hold flag; a hold with no date on an anchor-scoped item is still refused with the backstop-wake message

Part C. The report: on an anchor wait the conflict line asked for a bare hold=true, the write was accepted, and the line stayed: with the stored state gone the item reads doing from its needs,
and only relay, event, time and list waits were let stand beside that reading. With decision in needs the advised hold was refused outright.

  1  stored state   an anchor wait beside a stored doing state: following the line ends the state, the line goes, the wait stays
  2  no state       an anchor or item wait that stores no state and names a session in needs lists nothing
  3  decision       with decision in needs the line asks for needs without it, with the hold, and following it works
  4  other needs    the needs the line asks for keeps every other entry, and the line says the update stops asking the owner and hides the ask
  5  no end date    on a wait with no end date the line asks for until with the hold, and following it works
  6  the owner's    on an item with a step for the owner no park is offered (it would delete the step); the drop is the whole advice. On every item every printed update is accepted, and one that
                    stops asking the owner says so

    tests/run-suite hold_relay        -> exit 0 / 1"""
import datetime as dt, json, logging, os, pathlib, re, sys, time
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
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
for d in ("store/a", "fleet/a", "state", "brain/projects", "transcripts/-home-x"): (T / d).mkdir(parents=True)
NAMES = ("home-owner", "home-stew", "team-back", "home-front", "home-other")
U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate(NAMES, 1)}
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
from stackshot.web import server; from stackshot.waits import waiting as W, until_write as UW, watchers as WK; from stackshot.model import model as MODEL; from stackshot.service import create as create_svc
from stackshot.anchors import anchors as _anc
from stackshot.service import store as _service_store
from stackshot.web import publish as _web_publish
from stackshot.web import page_debts as _web_page_debts
from stackshot.web.tools import update as _wt_update
_web_publish._publish = lambda: None
_web_page_debts._owing_note = lambda debtor: ""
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



A1 = "https://github.com/o/r/pull/101"
_anc.save({"projects/alpha": [{"url": A1, "items": [f"a{n}" for n in range(1, 12)], "added": now0, "by": "x"}]})
REL = dict(needs=["external"], until=w(5), wait_kind="relay", wait_event="the vendor's reply", mover=BACK)      # needs external: with the stored state gone the item reads as an outside wait
EVT = dict(needs=["external"], until=w(5), wait_kind="event", wait_event="box_online testbox", mover=BACK)
conflicts = lambda g: list(MODEL.derive(_service_store._load(g)).conflicts)
STATE_CONFLICT = "which is alive: the wait wins"

# ################################################################ part A: hold=true on a relay or event wait that still stores a state (the former hold_relay_state suite)

# ================================================================ 1. hold ends the stored state
item(1, state="doing", **REL)
check("1 setup: the stored doing state beside a relay wait lists the conflict", any(STATE_CONFLICT in c for c in conflicts("a1")), conflicts("a1"))
out = bupd(1, hold=True, wake=w(3))
check("1 hold=true + wake on a relay wait with state doing: the stored state is gone", not mt(1).get("state"), mt(1))
check("1 …the model lists no conflict", not conflicts("a1"), conflicts("a1"))
check("1 …the wait stays a relay wait with its new date, no hold flag", mt(1).get("wait_kind") == "relay" and W.stored_until(mt(1)) == w(3) and not mt(1).get("hold") and no_old(mt(1)), mt(1))
check("1 …the reply says the stored state was dropped", "stored state doing dropped" in out, out[-700:])

item(2, state="doing", **REL)
bupd(2, hold=True, ask_by=w(4))
check("1 the same with ask_by", not mt(2).get("state") and not conflicts("a2") and W.stored_until(mt(2)) == w(4) and mt(2).get("wait_kind") == "relay", (mt(2), conflicts("a2")))

item(3, state="doing", **REL)
bupd(3, hold=True)
check("1 hold=true alone on a relay wait that has its day: the state is gone and the day stands", not mt(3).get("state") and not conflicts("a3") and W.stored_until(mt(3)) == w(5) and not mt(3).get("hold"), (mt(3), conflicts("a3")))

item(4, state="doing", **EVT)
bupd(4, hold=True, wake=w(3))
check("1 an event wait takes the same write", not mt(4).get("state") and not conflicts("a4") and mt(4).get("wait_kind") == "event" and W.stored_until(mt(4)) == w(3) and not mt(4).get("hold"), (mt(4), conflicts("a4")))

# ================================================================ 2. no stored state
item(5, **REL)
out = bupd(5, hold=True, wake=w(3))
check("2 a relay wait with no stored state: accepted as before, no state note", not mt(5).get("hold") and W.stored_until(mt(5)) == w(3) and "stored state" not in out and not conflicts("a5"), (mt(5), out[-500:]))

# ================================================================ 3. a wake with a time of day on a relay or event wait
from stackshot.core import call_log as CL
def fixed_by(fn):
    tok = CL.begin()
    try: fn()
    finally: fx = CL.end(tok)
    return fx
item(6, **REL); item(7, **EVT)
for i, nm in ((6, "relay"), (7, "event")):
    kinds = fixed_by(lambda i=i: bupd(i, wake=w(4) + "T10:00"))
    check(f"3 wake with a time of day on a {nm} wait is fixed: the day is stored, the time dropped, the fix is counted", W.stored_until(mt(i)) == w(4) and [k for k, _ in kinds] == ["ask-by-day"] and "wake" in kinds[0][1], (mt(i), kinds))
    kinds = fixed_by(lambda i=i: bupd(i, hold=True, wake=w(3) + "T10:00"))
    check(f"3 hold=true + wake with a time of day on a {nm} wait is fixed the same way", W.stored_until(mt(i)) == w(3) and not mt(i).get("hold") and [k for k, _ in kinds] == ["ask-by-day"] and "wake" in kinds[0][1], (mt(i), kinds))
    kinds = fixed_by(lambda i=i: bupd(i, ask_by=w(2) + "T10:00"))
    check(f"3 ask_by with a time of day on a {nm} wait is fixed the same way", W.stored_until(mt(i)) == w(2) and "T" not in str(W.stored_until(mt(i))) and [k for k, _ in kinds] == ["ask-by-day"] and "ask_by" in kinds[0][1], (mt(i), kinds))
    kinds = fixed_by(lambda i=i: bupd(i, wake=w(1)))
    check(f"3 …the day alone on the {nm} wait is no fix", W.stored_until(mt(i)) == w(1) and kinds == [], (mt(i), kinds))
item(8, needs=[BACK], until=w(5), wait_kind="anchor", wait_anchor=A1, wait_event="PR merged", mover=BACK)
bupd(8, wake=w(3) + "T10:00")
check("3 a wake with a time of day on an anchor wait is still accepted", W.stored_until(mt(8)) == w(3) + "T10:00", mt(8))

# ================================================================ 4. unchanged
item(9, state="doing", needs=[BACK], answers=[{"ts": now0 - 9 * DAY, "kind": "decision", "text": "park this until Jun 4th", "via": "board"}])
out = bupd(9, hold=True, wake=w(3))
check("4 a hold on an item with no wait still ends its stored state and sets the flag", mt(9).get("hold") is True and not mt(9).get("state") and "stored state doing dropped" in out, (mt(9), out[-500:]))

# ================================================================ 5. a wait whose needs name only a session: the item reads alive from its fields
SES = dict(needs=[BACK], until=w(5), wait_event="the vendor's reply", mover=BACK)
for kind, extra in (("relay", {}), ("event", {"wait_event": "box_online testbox"})):
    item(30, wait_kind=kind, **{**SES, **extra})
    check(f"5 a {kind} wait with session-only needs and no stored state lists no conflict", not conflicts("a30"), conflicts("a30"))
    item(31, wait_kind=kind, state="doing", **{**SES, **extra})
    check(f"5 …with a stored doing state it still lists the conflict", any(STATE_CONFLICT in c for c in conflicts("a31")), conflicts("a31"))
    bupd(31, hold=True, wake=w(3))
    check(f"5 …and a hold on it ends the state and the conflict goes, the {kind} wait and its day stay", not mt(31).get("state") and not conflicts("a31") and mt(31).get("wait_kind") == kind and W.stored_until(mt(31)) == w(3) and not mt(31).get("hold"), (mt(31), conflicts("a31")))
item(32, wait_kind="anchor", wait_anchor=A1, wait_event="PR merged", **{k: v for k, v in SES.items() if k != "wait_event"})
check("5 an anchor wait with session-only needs and no stored state lists no conflict either", not conflicts("a32"), conflicts("a32"))

# ================================================================ 6. the hold ends only the alive states the conflict line names
for st in ("doing", "your-call", "your-step"):
    item(40, state=st, **REL)
    bupd(40, hold=True, wake=w(3))
    check(f"6 a relay wait stored as {st} loses the state on a hold and the day stands", not mt(40).get("state") and W.stored_until(mt(40)) == w(3), mt(40))
item(41, state="outside", party="the vendor", chase=w(4), **REL)
bupd(41, hold=True, wake=w(3))
check("6 a relay wait stored as outside keeps its state, party and chase on a hold", mt(41).get("state") == "outside" and mt(41).get("party") == "the vendor" and mt(41).get("chase") == w(4) and W.stored_until(mt(41)) == w(3), mt(41))
item(42, state="verifying", end=w(4), proof="the log shows it", **REL)
bupd(42, hold=True, wake=w(3))
check("6 a relay wait stored as verifying keeps its state, end and proof on a hold", mt(42).get("state") == "verifying" and mt(42).get("end") == w(4) and mt(42).get("proof") == "the log shows it" and W.stored_until(mt(42)) == w(3), mt(42))
item(43, state="outside", party="the vendor", chase=w(4), **EVT)
bupd(43, hold=True, wake=w(3))
check("6 the same on an event wait stored as outside", mt(43).get("state") == "outside" and mt(43).get("party") == "the vendor" and mt(43).get("chase") == w(4), mt(43))

# ################################################################ part B: hold=true with a wake, and until with a time, on a relay wait (the former hold_relay_wake suite)
# the shared scratch store, helpers and anchor above stand; this part's relay wait names the session in needs (REL2), part A's names external (REL)
REL2 = dict(needs=[BACK], until=w(5), wait_kind="relay", wait_event="the vendor's reply", mover=BACK)

# ================================================================ 1. relay + hold
item(1, **REL2)
out = bupd(1, hold=True, wake=w(3))
check("1 hold=true + wake inside the cap on a relay wait is accepted and stored as until, kind kept", W.stored_until(mt(1)) == w(3) and mt(1).get("wait_kind") == "relay", mt(1))
check("1 …no hold flag and no old field is stored", not mt(1).get("hold") and no_old(mt(1)), mt(1))
check("1 …the reply says the wait is the park until its ask-by day", "stores no park flag" in out and w(3) in out, out[-700:])

item(2, **REL2)
bupd(2, hold=True, ask_by=w(4))
check("1 hold=true + ask_by on a relay wait is accepted too", W.stored_until(mt(2)) == w(4) and not mt(2).get("hold"), mt(2))

item(3, **REL2)
out = bupd(3, hold=True)
check("1 hold=true alone on a relay wait that has its day is accepted, the day stands", W.stored_until(mt(3)) == w(5) and not mt(3).get("hold") and "stores no park flag" in out, (mt(3), out[-500:]))

item(4, needs=[BACK], until=w(5), wait_kind="event", wait_event="box_online testbox", mover=BACK)
bupd(4, hold=True, wake=w(3))
check("1 an event wait takes the same write", W.stored_until(mt(4)) == w(3) and mt(4).get("wait_kind") == "event" and not mt(4).get("hold"), mt(4))

CAP_MSG = "a wait runs at most 7 days from the item's last move"
NOREL = dict(needs=[BACK], wait_kind="relay", wait_event="the vendor's reply", mover=BACK)
item(5, **NOREL)
refused("1 hold=true + a wake past the cap on a relay wait with no stored day is refused by the cap's own message", lambda: bupd(5, hold=True, wake=w(19)), CAP_MSG, "this wake (" + w(19) + ")")
check("1 …and nothing was stored", not W.stored_until(mt(5)), mt(5))
item(50, needs=[BACK], wait_kind="event", wait_event="box_online testbox", mover=BACK)
refused("1 the same on an event wait with no stored day", lambda: bupd(50, hold=True, wake=w(19)), CAP_MSG)
item(51, **REL2)
refused("1 a wake past the cap on a relay wait that has a day is refused too", lambda: bupd(51, hold=True, wake=w(20)), "Refused")
item(52, **NOREL)
bupd(52, hold=True, wake=w(5))
check("1 a wake inside the cap on a relay wait with no stored day is accepted", W.stored_until(mt(52)) == w(5) and not mt(52).get("hold"), mt(52))
park = {"ts": now0 - 9 * DAY, "kind": "decision", "text": "park this until Jun 4th", "via": "board"}
item(53, answers=[park], **NOREL)
bupd(53, hold=True, wake=w(19))
check("1 a wake past the cap with the owner's recorded words on the item is accepted, and the words are recorded for the day",
      W.stored_until(mt(53)) == w(19) and not mt(53).get("hold") and (mt(53).get("cap_ok") or {}).get("quote") == park["text"], mt(53))

item(54, **REL2)
out = bupd(54, clear_hold=True)
check("1 clear_hold on a relay wait that holds no flag says the wait goes on and clear_wait ends it", "(clear_hold releases a park, and this relay or event wait holds no flag" in out and "clear_wait=true ends the wait" in out and "on hold" not in out and mt(54).get("wait_kind") == "relay", (out[-400:], mt(54)))

# ================================================================ 2. until with a time
item(6, **REL2)
from stackshot.core import call_log as CL
tok = CL.begin()
try: bupd(6, until=w(4) + "T10:00")
finally: fx2 = CL.end(tok)
check("2 until with a time of day on a relay wait is fixed: the day is stored, the time dropped, and the fix is counted", W.stored_until(mt(6)) == w(4) and [k for k, _ in fx2] == ["ask-by-day"] and "until" in fx2[0][1], (mt(6), fx2))
bupd(6, until=w(3))
check("2 until with the day alone is accepted", W.stored_until(mt(6)) == w(3), mt(6))

tok = CL.begin()
try: gid_c, _ = create_svc.create_item(subject="[home] new relay", description=DESC, project="projects/alpha", owner=U["home-front"], next="team-back: wait for the reply", needs=[BACK],
                                       wait_kind="relay", wait_event="the vendor's reply", until=w(3) + "T10:00", mover=BACK, request_id="hrw-create-1")
finally: fxc = CL.end(tok)
check("2 a create with until and a time on a relay wait is fixed the same way: the day is stored", W.stored_until(_service_store._load(gid_c)["metadata"]) == w(3) and [k for k, _ in fxc] == ["ask-by-day"], (gid_c, fxc))

# ================================================================ 3. unchanged
item(8, needs=[BACK], until=w(5), wait_kind="anchor", wait_anchor=A1, wait_event="PR merged", mover=BACK)
bupd(8, hold=True, wake=w(3))
check("3 hold=true + wake on an anchor wait keeps the hold flag and the date", mt(8).get("hold") is True and W.stored_until(mt(8)) == w(3), mt(8))
item(10, needs=[BACK])
res10 = _wt_update.stackshot_update("a10", sender=BACK, hold=True)
check("3 a hold with no date on an item with a scoped anchor is accepted with the server's backstop day; the hold flag stays (the anchor's notice releases a hold) and no time kind is stamped",
      mt(10).get("hold") is True and W.stored_until(mt(10)) == w(14) and mt(10).get("until_server") == w(14) and "wait_kind" not in mt(10), (res10, mt(10)))

# ################################################################ part C: following the conflict line's advice clears the line and keeps the wait
# every item here is in no scoped anchor (the ones above cover a1 to a11)
from stackshot.web.tools import get as _wt_get
ASK = "Decide: merge now · Recommend: yes · Stakes: a day · By: no date"
KINDS = {"anchor": dict(wait_kind="anchor", wait_anchor="https://github.com/o/r/pull/102", wait_event="PR merged"),
         "item": dict(wait_kind="item", after=["a200"]),
         "time": dict(wait_kind="time", wait_basis={"text": "the vendor answers", "wake": w(5)}),
         "list": dict(wait_kind="list", wait_mode="any", waits=[{"kind": "relay", "event": "a"}, {"kind": "relay", "event": "b"}])}
item(200, needs=[BACK])
item(201, status="completed", needs=[BACK])
conflict_line = lambda g: next((l for l in _wt_get.stackshot_get(g).splitlines() if l.startswith("model conflict:") and STATE_CONFLICT in l), "")
def send(i, kw):
    try: return _wt_update.stackshot_update(f"a{i}", sender=BACK, **kw)      # not bupd: it adds a wait_reason the line does not name
    except Exception as e: return "ERR " + str(e)
def drop(i):
    """Send the update the line prints to drop the wait."""
    part = conflict_line(f"a{i}").partition("To drop the wait, ")[2].split(";")[0]
    return send(i, {k: True for k in re.findall(r"(clear_\w+)=true", part)})
def follow(i):
    """Send the update the item's own conflict line asks for to keep the wait, its arguments read off the line; where it offers none, the one that drops the wait."""
    line = conflict_line(f"a{i}")
    if "to keep it, " not in line: return drop(i)
    advice = line.partition("to keep it, ")[2]
    kw = {}
    if "hold=true" in advice: kw["hold"] = True
    named = re.search(r"needs=\[([^\]]*)\]", advice)
    if named: kw["needs"] = [BACK if x.startswith("<session") else x for x in (p.strip().strip('"') for p in named.group(1).split(","))]
    if "until=<" in advice: kw["until"] = w(5)
    if "wait_basis=<" in advice: kw["wait_basis"] = "the vendor answers after " + w(5)
    return send(i, kw)
def kept(i, kind):
    m = mt(i)
    return m.get("wait_kind") == kind and W.stored_until(m) == w(5) and all(m.get(k) == v for k, v in KINDS[kind].items() if k in ("wait_anchor", "waits", "after"))
def stored_as(state):
    return {"state": state, **({"step": "sign it"} if state == "your-step" else {})} if state else {}

# ================================================================ 1. a stored state beside an anchor wait
item(210, needs=[BACK], mover=BACK, until=w(5), state="doing", **KINDS["anchor"])
check("C1 an anchor wait stored beside state doing: get prints the conflict line", conflict_line("a210"), _wt_get.stackshot_get("a210"))
out = follow(210)
check("C1 …following it clears the line, ends the stored state and keeps the wait", not conflict_line("a210") and not mt(210).get("state") and kept(210, "anchor"), (mt(210), conflict_line("a210"), out[-500:]))

# ================================================================ 2. no stored state: nothing to end, so nothing is listed
item(220, needs=[BACK], mover=BACK, until=w(5), **KINDS["anchor"])
check("C2 an anchor wait that stores no state, needs naming a session, prints no conflict line", not conflict_line("a220"), conflict_line("a220"))
bupd(220, hold=True)
check("C2 …nor after a bare hold, and the wait stands", not conflict_line("a220") and kept(220, "anchor"), (mt(220), conflict_line("a220")))
item(221, needs=[BACK], mover=BACK, until=w(5), wait_kind="item", after=["a201"])
check("C2 the same for an item wait whose item has closed", not conflict_line("a221"), conflict_line("a221"))

# ================================================================ 3. decision in needs, where a park is refused
n = 230
for kind in KINDS:
    for state in ("your-call", ""):      # your-step is part 6
        if not state and kind in ("time", "list"): continue      # with no stored state these two list nothing
        n += 1
        item(n, needs=["decision", BACK], ask=ASK, mover=BACK, until=w(5), **stored_as(state), **KINDS[kind])
        check(f"C3 {kind} wait with decision in needs, stored state {state or 'none'}: get prints the conflict line", conflict_line(f"a{n}"), _wt_get.stackshot_get(f"a{n}"))
        out = follow(n)
        check("C3 …following it clears the line and keeps the wait and the ask", not conflict_line(f"a{n}") and kept(n, kind) and mt(n).get("ask") == ASK, (mt(n), conflict_line(f"a{n}"), out[-500:]))

# ================================================================ 4. needs=[...] replaces the whole list, so the line names every entry that stays
from stackshot.core import members as _members
OWNER = _members.first_name()
for i, needs, stays in ((260, ["decision", BACK, "external"], [BACK, "external"]), (261, ["decision", "external"], [BACK, "external"]),
                        (262, ["decision", BACK, "home-other"], [BACK, "home-other"]), (263, ["decision"], [BACK])):
    item(i, needs=needs, ask=ASK, mover=BACK, until=w(5), state="your-call", **KINDS["anchor"])
    line = conflict_line(f"a{i}")
    check(f"C4 needs {needs}: the line says the update stops asking, and that decision cannot come back while the wait stands", f"stops asking {OWNER}" in line and "the server refuses to add decision back while the wait stands" in line, line)
    out = follow(i)
    check(f"C4 …following it clears the line, keeps the wait and leaves needs {stays}", not conflict_line(f"a{i}") and kept(i, "anchor") and sorted(mt(i).get("needs")) == sorted(stays),(mt(i), conflict_line(f"a{i}"), out[-500:]))

# ================================================================ 5. no end date, the owner the stored mover: a park needs a date, so the line asks for one
UNDATED = {"anchor": KINDS["anchor"], "item": KINDS["item"], "time": dict(wait_kind="time"),
           "relay": dict(wait_kind="relay", wait_event="the vendor's reply"), "event": dict(wait_kind="event", wait_event="box_online testbox")}
n = 270
for kind, fields in UNDATED.items():
    for state, needs in (("doing", [BACK]), ("your-call", ["decision", BACK])):
        n += 1
        item(n, needs=needs, mover=OWNER, state=state, **({"ask": ASK} if "decision" in needs else {}), **fields)
        check(f"C5 {kind} wait with no end date, stored state {state}, mover the owner: get prints the conflict line", conflict_line(f"a{n}"), _wt_get.stackshot_get(f"a{n}"))
        out = follow(n)
        check("C5 …following it clears the line, keeps the wait and stores the date given", not conflict_line(f"a{n}") and mt(n).get("wait_kind") == kind and W.stored_until(mt(n)) == w(5), (mt(n), conflict_line(f"a{n}"), out[-500:]))

# ================================================================ 6. what the owner is asked: no printed update removes it unsaid, and none is refused
# the step, the ask and the owner's line in next as the server itself writes them; the wait is then stored beside them
STEP = "sign the form"
item(380, needs=[BACK]); send(380, dict(step=STEP))
item(381, needs=[BACK]); send(381, dict(needs=["decision", BACK], ask=ASK))
S, D = mt(380), mt(381)
owner_lines = lambda m: [l for l in str(m.get("next") or "").split("\n") if l.startswith(OWNER + ":")]
check("C6 setup: the server stored the step, the state and the owner's line", S.get("step") == STEP and S.get("state") == "your-step" and owner_lines(S) and owner_lines(D), (S, D))
FIXTURES = {"a step": S, "a step and a decision": {**S, "needs": ["decision", BACK], "ask": ASK},
            "a call": {**D, "state": "your-call"}, "a decision with no state": {k: v for k, v in D.items() if k != "state"},
            "a call without decision": {**D, "state": "your-call", "needs": [BACK]}, "the owner's line on a doing item": {**D, "state": "doing", "needs": [BACK]},
            "a decision on a doing item": {**D, "state": "doing"},
            "nothing of the owner's": dict(needs=[BACK], state="doing", next="do the thing")}
SWEEP = {**UNDATED, "list": KINDS["list"]}
n = 400
for name, base in FIXTURES.items():
    bad, printed = [], 0
    for kind, fields in SWEEP.items():
        for dated in (True, False):
            for mover in (BACK, OWNER):
                d = {k: v for k, v in base.items() if k not in ("until", "wake", "ask_by", "hold", "wait_basis", "owner", "project")}
                d.update(fields, mover=mover)
                d.pop("wait_basis", None)
                if dated: d["until"] = w(5)
                if dated and kind == "time": d["wait_basis"] = {"text": "the vendor answers", "wake": w(5)}
                n += 1
                item(n, **d)
                line = conflict_line(f"a{n}")
                if not line: continue
                printed += 1
                before, case = mt(n), f"{kind} {'dated' if dated else 'undated'} mover={mover}"
                out = drop(n)
                m = mt(n)
                if out.startswith("ERR") or conflict_line(f"a{n}") or m.get("wait_kind") or any(m.get(k) != before.get(k) for k in ("step", "ask")) or owner_lines(m) != owner_lines(before):
                    bad.append(f"{case}: drop: {out[:200] if out.startswith('ERR') else (m.get('step'), m.get('ask'), m.get('next'), m.get('wait_kind'))}")
                item(n, **d)
                if before.get("step"):
                    if "to keep it" in line or re.search(r"(?<!_)hold=true", line): bad.append(f"{case}: a park is offered on an item with a step: {line[:300]}")
                    out = follow(n)
                    if out.startswith("ERR") or mt(n).get("step") != STEP or owner_lines(mt(n)) != owner_lines(before):
                        bad.append(f"{case}: following the line lost the step: {out[:200]} {mt(n).get('step')!r} {mt(n).get('next')!r}")
                    continue
                out = follow(n)
                m = mt(n)
                if out.startswith("ERR") or conflict_line(f"a{n}") or m.get("wait_kind") != kind:
                    bad.append(f"{case}: keep: {out[:300]}")
                    continue
                removed = owner_lines(m) != owner_lines(before) or ("decision" in before["needs"] and "decision" not in m["needs"]) or before.get("ask") != m.get("ask")
                if removed and f"stops asking {OWNER}" not in line:
                    bad.append(f"{case}: removed unsaid: {owner_lines(m)} {m.get('needs')} {line[:300]}")
                if f"stops asking {OWNER}" in line:      # the way back the line names: decision again, with the wait dropped
                    back = send(n, dict(needs=["decision", *[x for x in m["needs"] if x != "decision"]], clear_wait=True, clear_hold=True))
                    if back.startswith("ERR") or mt(n).get("ask") != before.get("ask") or not owner_lines(mt(n)):
                        bad.append(f"{case}: asking again: {back[:300]}")
    check(f"C6 {name}: every printed update is accepted and removes nothing of the owner's unsaid ({printed} items print a line)", printed and not bad, (len(bad), bad[:3]))

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
