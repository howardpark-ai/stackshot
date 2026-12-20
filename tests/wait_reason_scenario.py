"""Scenario test for the reason a wait on a date alone keeps: an update with a bare until (a day inside the wait cap) and a wait_reason stores that reason on the item, `get` shows it as a `wait reason:` line, the board health check reads it as what the wait is for (the item is not listed as parked with nothing behind it), and clearing or replacing the wait clears it. A park with no reason, or made before the reason was stored, stays listed. Fixture data, no live store, no network.

    tests/run-suite wait_reason        -> exit 0 / 1"""
import asyncio, json, os, re, sys, pathlib, tempfile, time, logging
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _midnight
sys.path.insert(0, STACK)
tmp = _scratch.mkdtemp(prefix="waitingtest-"); T = pathlib.Path(tmp)
toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/no-such-root", "{tmp}/transcripts"]', toml); assert n == 1   # never the host's transcripts
toml, n = re.subn(r"(?m)^require_marks = true", "require_marks = false", toml); assert n == 1   # this suite is about the wake and the waiting rule, its writes replace next wholesale; the checklist has its own suite: checklist
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state/anchor-hub", "brain/projects", "transcripts/-home-x"): (T / d).mkdir(parents=True)
U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate(("home-owner", "home-stew", "team-back", "home-front", "home-other", "home-gone"), 1)}
_midnight.wait_out("Asia/Dubai")      # a local midnight inside the run would move the "today" and "tomorrow" the checks read: start on the far side of one that is close
now0 = time.time()
DAY = 86400.0
ZONE_OFFSET = 4 * 3600.0                             # the instance timezone (the config's `timezone` above): UTC+4, no DST
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a", **({"gone": "2026-01-01T00:00:00Z"} if n == "home-gone" else {})} for n, u in U.items()}))
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project",
                                                                                "session": "home-sparrow", "status": "active", "board": [], "board_open": 0,
                                                                                "agents": {"home-front": "the front", "team-back": "the back", "home-stew": "builds it"}, "back_agents": {"team-back": "the back", "home-stew": "builds it"}}}}))   # the keeper is the page's builder home-stew; the page's name line (home-sparrow) is no session to tell: the router rules what is addressed to it
(T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\ndisplay-name: home-sparrow\nagents:\n  home-front: the front\n  background:\n    team-back: the back\n    home-stew: builds it\n---\n\n# Alpha\n")
(T / "store/next-id").write_text("500"); (T / "store/anchors.json").write_text("{}")
DESC = "- A thing\n- It lives here\n- Done when done"
def item(i, owner=None, status="open", su=None, **meta):
    su = now0 - 10 * DAY if su is None else su
    # the creator is no one's mover. An item the scenario means to be moved by its first session (what the creator used to be) stores that mover, as the server's start pass does for a live item with none.
    if status == "open" and not any(meta.get(k) for k in ("needs", "state", "wait_kind")):
        meta = {"mover": owner or U["home-owner"], **meta}
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item {i}", "description": DESC, "status": status,
                                                       "updated": su, "state_updated": su, "confirmed": su,
                                                       "metadata": {"owner": owner or U["home-owner"], "project": "projects/alpha", "next": "do the thing", **meta}}))
def rd(i): return json.loads((T / f"store/a/{i}.json").read_text())
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))
def refused(name, f, *want):
    try:
        out = f(); check(name, False, out)
    except Exception as e:
        check(name, all(w in str(e) for w in want), str(e))
sys.path.insert(0, STACK); logging.disable(logging.INFO)
from stackshot.web import server; from stackshot.web.tools import anchors as _wt_anchors; from stackshot.web.tools import route as _wt_route; from stackshot.service import writes; from stackshot.waits import waiting as W
from stackshot.service import client_reads as client_reads_svc
from stackshot.service import agents as _agents
from stackshot.service import item_read as _item_read
from stackshot.service import pane_recovery as _pane_recovery
from stackshot.service import update as _update_svc
from stackshot.fleet import sessions_registry as _fleet_sessions_registry
from stackshot.core import instance as _core_instance
from stackshot.core import members as _own_members
from stackshot.core import config as _cfg
from stackshot.anchors import anchors as _anc
from stackshot.web import publish as _web_publish
from stackshot.web import page_debts as _web_page_debts
from stackshot.service import runner as runner_svc
from stackshot.web.tools import brief as _wt_brief
from stackshot.web.tools import complete as _wt_complete
from stackshot.web.tools import create as _wt_create
from stackshot.web.tools import get as _wt_get
from stackshot.web.tools import update as _wt_update
from stackshot.audit import audit as _audit_mod
from stackshot.service import telling
from stackshot.waits import waiting as _WT  # the wait is stored as one date, until: these read it as the old fields were read
hd_ = lambda m: bool(m.get("hold") or _WT.stored_until(m))
wk_ = lambda m: _WT.wake_value(m)
ab_ = lambda m: _WT.stored_until(m) or m.get("ask_by")
from stackshot.web.ui import render as ui_render
_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
_web_page_debts._owing_note = lambda debtor: ""
told = []
real_tell = telling.tell_woken
telling.tell_woken = lambda gid, owner, note, tag="wake": told.append((tag, gid, owner, note))
def wk(offset):                                     # a wake as a session writes it, minute resolution, in the instance timezone
    return time.strftime("%Y-%m-%dT%H:%M", time.gmtime(now0 + offset + ZONE_OFFSET))

from stackshot.core import config as _cfg
from stackshot.web.tools import update as _wt_update
STEP = "call the clinic after 08:00 Thu"       # his sentence, as a step of his and as his typed words
UUID = "11111111-1111-4111-8111-000000000001"
TR = T / "transcripts" / "-home-x"
day = lambda n: time.strftime("%Y-%m-%d", time.gmtime(now0 + n * DAY + ZONE_OFFSET))
def entry(uuid, text, kind="human"):
    return json.dumps({"type": "user", "uuid": uuid, "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime(now0 - 3600)), "origin": {"kind": kind}, "promptSource": "typed", "message": {"role": "user", "content": text}})
(TR / f"{U['home-owner']}.jsonl").write_text(entry(UUID, STEP) + "\n" + entry("11111111-1111-4111-8111-000000000002", "relayed " + STEP, kind="peer") + "\n")
UNTIL = day(2) + "T07:50"                      # the day he named, ahead of the step's 08:00, inside the cap
assert _cfg.CFG["waiting"]["cap_days"] == 7
n = [100]
def fresh(**meta):
    n[0] += 1; item(n[0], su=now0 - DAY, **meta); return f"a{n[0]}"
def upd(gid, **kw): return _wt_update.stackshot_update(gid, sender="home-owner", **kw)
from stackshot.health import parked as _parked
REASON = "check back before the clinic opens"
STEPLINE = "home-stew: check the clinic's answer"
def ids(*gs): return {g: {**rd(int(g[1:])), "gid": g} for g in gs}
def listed(*gs): return dict(_parked.flagged(ids(*gs), time.time(), None, False))
def got(g): return _wt_get.stackshot_get(g)
def reason_line(g): return next((l for l in str(got(g)).split("\n") if l.startswith("wait reason:")), "")

g1 = fresh(next=STEPLINE); upd(g1, until=UNTIL, wait_reason=REASON)
m1 = rd(int(g1[1:]))["metadata"]
check("1 the accepted wait_reason is stored on the item, bound to its date", (m1.get("wait_reason") or {}).get("text") == REASON and m1["wait_reason"].get("wake") == UNTIL, m1)
check("1 get shows it on one `wait reason:` line", reason_line(g1).startswith("wait reason: " + REASON), reason_line(g1))
check("1 the board health check does not list the park as one with nothing behind it", g1 not in listed(g1), listed(g1))

g2 = fresh(next=STEPLINE, until=UNTIL, wait_kind="time", hold=True)       # parked earlier: a date and no stored reason
check("2 a park with no stored reason is still listed", g2 in listed(g2) and "nothing on it says what it waits for" in listed(g2)[g2], listed(g2))
check("2 get has no reason line for it", not reason_line(g2), reason_line(g2))

upd(g1, clear_wait=True)
m1 = rd(int(g1[1:]))["metadata"]
check("3 clearing the wait clears the reason", "wait_reason" not in m1 and not reason_line(g1), m1)

g3 = fresh(next=STEPLINE); upd(g3, until=UNTIL, wait_reason=REASON); upd(g3, until=day(1) + "T07:50", wait_reason="check the second window")
check("4 a new date with a new reason replaces it", (rd(int(g3[1:]))["metadata"].get("wait_reason") or {}).get("text") == "check the second window" and reason_line(g3).startswith("wait reason: check the second window"), rd(int(g3[1:]))["metadata"])
upd(g3, until=day(3) + "T09:50", wait_reason="", next="home-stew: look at the second window")
check("4 a later date written with no reason leaves no reason of the old date", not reason_line(g3) and g3 in listed(g3), (reason_line(g3), listed(g3)))

g4 = fresh(next=STEPLINE); upd(g4, until=UNTIL, wait_reason=REASON); upd(g4, clear_hold=True)
check("5 clear_hold clears the reason", "wait_reason" not in rd(int(g4[1:]))["metadata"], rd(int(g4[1:]))["metadata"])
g5 = fresh(next=STEPLINE); upd(g5, until=UNTIL, wait_reason=REASON)
upd(g5, contact="home-front")
check("6 a write that leaves the wait alone keeps the reason", reason_line(g5).startswith("wait reason: " + REASON), reason_line(g5))

check("7 no reason is stored when no wait_reason came", "wait_reason" not in rd(int(fresh(until=UNTIL, wait_kind="time", said=STEP)[1:]))["metadata"])

# ---- every place a wait ends or an item closes drops the reason, through the real entry points
from stackshot.service import wakes as _wakes, checks as _checks, wait_gates as _wait_gates
from stackshot.waits import watchers as _watchers
PAST = day(-2) + "T07:50"
def stored(i): return {"text": REASON, "wake": PAST}
def has(i): return "wait_reason" in rd(i)["metadata"]
item(201, su=now0 - 5 * DAY, until=PAST, wait_reason=stored(201))                       # a wait on its date alone, its date past: the watchers end it
item(202, su=now0 - 5 * DAY, wake=PAST, wait_reason=stored(202))                         # a wake that is only a backstop, its day past: the wake pass ends it
check("8 setup: both items carry the reason before the pass", has(201) and has(202), (rd(201)["metadata"], rd(202)["metadata"]))
_wakes.wake_pass()
check("8 the wake pass ends a wait on a date alone (watchers' end_date) and leaves no reason", not has(201), rd(201)["metadata"])
check("8 the wake pass drops a backstop wake and leaves no reason", not has(202), rd(202)["metadata"])
m_live = {"wake": PAST, "hold": True, "wait_reason": stored(0)}; _watchers.end_wait(m_live)
check("8 a watcher's end of wait (end_wait, LIVE_DROP) leaves no reason", "wait_reason" not in m_live, m_live)
m_date = {"until": PAST, "wait_reason": stored(0)}; _watchers.end_date(m_date, "its day came", "home-owner", time.time())
check("8 a date's end (end_date, DATE_DROP) leaves no reason", "wait_reason" not in m_date, m_date)
item(203, su=now0 - 5 * DAY, until=PAST, wait_reason=stored(203), after=["a204"]); item(204, status="completed", su=now0 - 5 * DAY)
_wakes.release_after("a204", "done", "", "home-owner")
check("8 the close of an item it waited after ends that wait and leaves no reason", not has(203), rd(203)["metadata"])
item(205, su=now0 - 5 * DAY, until=PAST, wait_reason=stored(205)); item(206, su=now0 - 5 * DAY, until=PAST, wait_reason=stored(206))
_checks.check_close("a205", rd(205), "a done check", time.time())
check("9 the server's close on a done check leaves no reason", rd(205)["status"] == "completed" and not has(205), rd(205)["metadata"])
it206 = rd(206); _wait_gates._watch_close(it206, "dropped on his answer", time.time())
check("9 the close on his drop answer to a watcher ask leaves no reason", it206["status"] == "completed" and "wait_reason" not in it206["metadata"], it206["metadata"])

print(f"wait_reason: {len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
