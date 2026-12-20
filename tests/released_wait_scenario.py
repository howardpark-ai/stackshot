"""Scenario test for a released wait (stackshot/service/update.py, clear_wait) — a scratch store and config, no port, no network, no model call.

The report: an item parked on a relay or event wait whose date the old fields held (a kind with an ask_by and a wake, stored before `until`) was released with clear_wait=true. The wait kind, the event and the ask_by
went, the wake stayed: the item read alive with a date under it, and the next write that gave a date, or the end of the hand-off the release made, turned that date into a park on a time with no reason. The clear
dropped the old date fields only for an item that stored `until`.

  1  old fields, relay   clear_wait (with the hand-off that releases it) on a relay wait stored as kind + ask_by + wake leaves no wait field and no date; the item reads alive, a confirm and the new mover's write keep it so
  2  old fields, event   the same on an event wait
  3  no hand-off         clear_wait alone (needs=none) on the same relay wait leaves no date
  4  stored until        the same release of a wait stored as `until` leaves none (unchanged)
  5  a backstop          an alive item's hand-off backstop wake is no wait: clear_wait does not take it (unchanged)

    tests/run-suite released_wait        -> exit 0 / 1"""
import datetime as dt, json, logging, os, pathlib, re, sys, time
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
sys.path.insert(0, STACK); sys.path.insert(0, os.path.join(STACK, "tools"))
tmp = _scratch.mkdtemp(prefix="releasedwait-"); T = pathlib.Path(tmp)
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
_anc.save({"projects/alpha": [{"url": A1, "items": [f"a{n}" for n in range(1, 20)], "added": now0, "by": "x"}]})
REL = dict(needs=["external"], until=w(5), wait_kind="relay", wait_event="the vendor's reply", mover=BACK)      # needs external: with the stored state gone the item reads as an outside wait
EVT = dict(needs=["external"], until=w(5), wait_kind="event", wait_event="box_online testbox", mover=BACK)
conflicts = lambda g: list(MODEL.derive(_service_store._load(g)).conflicts)
STATE_CONFLICT = "which is alive: the wait wins"


from stackshot.service import update as _upd
OTHER = "home-other"
D = w(1) + "T18:00"
DATES = ("wait_kind", "wait_anchor", "wait_event", "ask_by", "until", "wake", "hold", "hold_set", "waits", "wait_mode")
bare = lambda m: [k for k in DATES if k in m]
alive = lambda i: MODEL.derive(_service_store._load(f"a{i}")).state == MODEL.ALIVE
OLD_REL = dict(needs=["external"], wait_kind="relay", wait_event="the vendor's reply", ask_by=w(2), wake=D, mover=BACK)      # the old fields: a kind with its ask_by and a wake
OLD_EVT = dict(needs=["external"], wait_kind="event", wait_event="box_online testbox", ask_by=w(2), wake=D, mover=BACK)
HAND = dict(next="home-other: build it", needs=[OTHER], clear_wait=True, check="pr_merged o/r#5")

# ================================================================ 1 and 2. an old-field wait released with the hand-off
for n, (name, kw) in enumerate((("relay", OLD_REL), ("event", OLD_EVT)), 1):
    item(n, **kw)
    check(f"{n} setup: the {name} wait is stored in the old fields", mt(n).get("wake") == D and mt(n).get("ask_by") == w(2) and not mt(n).get("until"), mt(n))
    bupd(n, **HAND)
    check(f"{n} {name} wait released: no wait field and no date is left", not bare(mt(n)), mt(n))
    check(f"{n} …the item reads alive", alive(n), MODEL.derive(_service_store._load(f"a{n}")).state)
    _upd.confirm_item(f"a{n}", sender=OTHER)
    check(f"{n} …a confirm leaves it so", not bare(mt(n)) and alive(n), mt(n))
    _wt_update.stackshot_update(f"a{n}", sender=OTHER, next="home-other: build it\nhome-other: then test it")
    check(f"{n} …and so does the new mover's write", not bare(mt(n)) and alive(n), mt(n))

# ================================================================ 3. no hand-off
item(3, **OLD_REL)
bupd(3, clear_wait=True, needs="none")
check("3 clear_wait alone on an old-field relay wait: no date is left, the item reads alive", not bare(mt(3)) and alive(3), mt(3))

# ================================================================ 4. a wait stored as until
item(4, needs=["external"], until=w(5), wait_kind="relay", wait_event="the vendor's reply", mover=BACK)
bupd(4, **HAND)
check("4 a relay wait stored as until: released the same way, nothing is left", not bare(mt(4)) and alive(4), mt(4))

# ================================================================ 5. a backstop is no wait
item(5, mover=BACK, wake=D)
check("5 setup: an alive item with a hand-off backstop wake", alive(5) and mt(5).get("wake") == D, mt(5))
bupd(5, clear_wait=True)
check("5 clear_wait on an item that waits on nothing leaves its backstop wake", mt(5).get("wake") == D and alive(5), mt(5))

# ================================================================ 6. the hand-off asks for its check or backstop as it would of a wait stored as until
for n, kw in ((6, dict(wait_kind="relay", wait_event="the vendor's reply", ask_by=w(2), wake=D, mover=BACK)), (7, dict(until=w(5), wait_kind="relay", wait_event="the vendor's reply", mover=BACK))):
    item(n, **kw)
    refused(f"{n} clear_wait beside a hand-off line with no check: refused, the old date is no backstop once the wait is cleared", lambda n=n: bupd(n, next="home-other: build it", clear_wait=True), "nothing would close")
    check(f"{n} …the refused write left the wait as it was", mt(n).get("wait_kind") == "relay" and (mt(n).get("wake") == D or mt(n).get("until") == w(5)), mt(n))

# ================================================================ 8. the wake pass, the close of an item and an anchor's notice end a wait: no old date field and no kind is left behind
from stackshot.service import wakes as _wakes
from stackshot.projects import pages as _pages_mod
LATER = _pages_mod.zone_now() + dt.timedelta(days=4)
told = []
_wakes.wake_notify = lambda *a, **k: told.append(a[0])
_wakes.wake_tell = lambda *a, **k: told.append(a[0])
PAST = w(-1) + "T09:00"
GONE = ("wait_kind", "ask_by", "until", "wake", "hold", "hold_set")
gone = lambda m: [k for k in GONE if k in m]
# 8  a date wait stored as until, with an old ask_by beside it (no kind): the date comes
item(8, needs=["external"], until=PAST, ask_by=w(-2), mover=BACK)      # (the watchers end this one, not the wake pass)
# 9  an old-field hold with its wake and an ask_by: the wake comes
item(9, hold="parked for the date", hold_set=now0 - DAY, wake=PAST, ask_by=w(-2), mover=BACK)
# 10 an old-field relay wait no watcher can end (no event named) with its ask_by and a wake: the wake comes
item(10, needs=["external"], wait_kind="relay", ask_by=w(-2), wake=PAST, mover=BACK)
_wakes.wake_pass(LATER)
for n in (8, 9, 10):
    check(f"{n} the date came: no date field and no kind is left", not gone(mt(n)), mt(n))
    check(f"{n} …the item reads alive", n == 8 or alive(n), MODEL.derive(_service_store._load(f"a{n}")).state)      # (8 goes back to others as it stored: needs external)

# 11 an item that waited on another item (old fields: hold, after, ask_by, wake) when that item closes
item(11, hold="waits on the item", hold_set=now0 - DAY, after=["a12"], ask_by=w(2), wake=D, mover=BACK)
item(12, status="closed")
_wakes.release_after("a12", "done", "", "home-front")
check("11 the close of the item it waited on: no old date field and no kind is left", not gone(mt(11)) and "after" not in mt(11), mt(11))
check("11 …the item reads alive", alive(11), MODEL.derive(_service_store._load("a11")).state)

# 13 an old-field hold on an anchor (hold, ask_by, wake) released by the anchor's notice
item(13, hold="waits on the anchor", hold_set=now0 - DAY, ask_by=w(2), wake=D, mover=BACK)
_wakes.anchor_release("projects/alpha", {"kind": "anchor", "anchor": A1, "to": ["home-stew"], "ruling": "passed", "ruled_at": now0, "ts": now0, "id": "n1"}, by="home-stew")
check("13 an anchor's notice: no old date field and no kind is left", not gone(mt(13)), mt(13))
check("13 …the item reads alive", alive(13), MODEL.derive(_service_store._load("a13")).state)

# 14 an alive item with a backstop wake that comes and an ask_by that is still a live deadline: the backstop is no wait, the deadline stays
item(14, needs=["team-back"], wake=PAST, ask_by=w(3), mover=BACK)
# 15 an open owner ask (needs decision, with its question and an ask_by) beside a wake that comes: the ask stays as it was
ASK = dict(needs=["decision"], ask="ship it?", options=[{"label": "Yes"}, {"label": "No"}], ask_by=w(3), mover="home-owner")
item(15, wake=PAST, **ASK)
_wakes.wake_pass(LATER)
check("14 the wake pass: a backstop beside a live ask_by leaves the ask_by", mt(14).get("ask_by") == w(3) and "wake" not in mt(14), mt(14))
check("15 the wake pass: an open owner ask keeps its ask_by, needs and question", mt(15).get("ask_by") == w(3) and mt(15).get("needs") == ["decision"] and mt(15).get("ask") == "ship it?", mt(15))

# 16 and 17: an open owner ask beside an item it waited on (released, the question stays) and beside an anchor's notice (not its wait)
item(16, hold="waits on the item", hold_set=now0 - DAY, after=["a18"], **ASK)
item(18, status="closed")
_wakes.release_after("a18", "done", "", "home-front")
check("16 the close of the item an owner ask waited on: the ask and its question stay", mt(16).get("needs") == ["decision"] and mt(16).get("ask") == "ship it?", mt(16))
item(17, hold="waits on the anchor", hold_set=now0 - DAY, **ASK)
_wakes.anchor_release("projects/alpha", {"kind": "anchor", "anchor": A1, "to": ["home-stew"], "ruling": "passed", "ruled_at": now0, "ts": now0, "id": "n2"}, by="home-stew")
check("17 an anchor's notice: an open owner ask is not its wait, so the ask, its question and its ask_by stay", mt(17).get("needs") == ["decision"] and mt(17).get("ask") == "ship it?" and mt(17).get("ask_by") == w(3), mt(17))

print(f"released_wait: {len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
