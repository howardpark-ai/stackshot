"""tests/server_fixes_scenario.py: the server files four kinds of item wrongly written itself, and says what was wrong (server_fixes.py).

Four facts-only fixes, each with the audit message or refusal it retires. A fixed write goes through, the fix is a line in History ("stackshot: ..."), and the reply (or, for a fix made by the
ten-minute pass, one message to the mover) says what was wrong. A mover who disagrees sends that fix back and the server leaves the field alone. Never by the server: closing an item, writing an
ask, changing an item the owner moves. Checked against a scratch store and config (no port, no real server, no model call):

  1  wake_park     the write that parks a wake which is the whole of the mover's wait (service/wait_fixes `_date_only_wait`) is a History line and records the fix; clear_hold sends it back and neither the write nor the
                   pass parks that wake again (a different wake is a new fact); the ten-minute pass parks the same shape set in the store (service/wait_fixes `_wake_park` through audit_run.Env.wake_park) and tells the
                   mover once, so the why-not-now finding for it is no longer sent; a run with no writer (the command line, --dry-run) still lists the finding
  2  front_mover   another session's mover or then set to a front agent becomes the project's builder, with the reply and History saying so; sending the same value again keeps it as sent;
                   a project with no builder is refused as before; the sender naming itself, the owner and a background agent are as they were
  3  wait_reason   a hold with a wake and no reason, whose own next or description says what it waits for on the wake's day, takes that line as its wait_basis (the snooze refusal it retired); the mover's
                   own wait_basis is used as given; with no loose reason the refusal stands, and an item waiting on the owner is never fixed
  4  settled_pick  a quoted span or a pick the owner already made is no wait on him: board_report's mislabeled-state check and the server's hold note stay quiet, a present wait on him is still found
  5  never         the fixes close nothing, write no ask and leave an item the owner moves as it was
  6  review        no wait reason for an item the owner moves; the pass's park is the server's own save; the front-mover mark is bound to its sender and a day; a negated or awaited pick still waits on him;
                   no park for a front agent's item

    tests/run-suite server_fixes        -> exit 0 / 1"""
import datetime as dt, json, logging, os, pathlib, re, sys, time
import _stored_roles
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _stored_roles
sys.path.insert(0, STACK); sys.path.insert(0, os.path.join(STACK, "tools"))
tmp = _scratch.mkdtemp(prefix="dateonlywait-"); T = pathlib.Path(tmp)
toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/no-such-root", "{tmp}/transcripts"]', toml); assert n == 1
toml, n = re.subn(r"(?m)^require_marks = true", "require_marks = false", toml); assert n == 1
toml, n = re.subn(r'(?m)^(\[audit\][^\n]*\n)enabled = false', r'\g<1>enabled = true', toml); assert n == 1
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
(T / "home/.claude/sessions").mkdir(parents=True)
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", HOME=str(T / "home"), STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state/anchor-hub", "brain/projects", "transcripts/-home-x"): (T / d).mkdir(parents=True)
NAMES = ("home-owner", "home-stew", "team-back", "home-front", "home-other", "home-echo-main")
U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate(NAMES, 1)}
now0 = time.time()
DAY, HOUR = 86400.0, 3600.0
ZONE_OFFSET = 4 * HOUR                       # the instance timezone (Asia/Dubai, "timezone" above): UTC+4, no DST
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a"} for n, u in U.items()}))
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project",
                                                                                "session": "home-stew", "status": "active", "board": [], "board_open": 0,
                                                                                "agents": {"home-front": "the front", "team-back": "builds the back", "home-other": "the other"},
                                                                                "back_agents": {"team-back": "builds the back", "home-other": "the other"}},
                                                  "projects/echo": {"title": "Echo", "name": "Echo", "org": "home", "tags": [], "type": "project", "session": "", "status": "active", "board": [], "board_open": 0,
                                                                    "agents": {"home-echo-main": "the front"}}}}))
_stored_roles.backfill(T / "store")
(T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\ndisplay-name: home-stew\nagents:\n  home-front: the front\n  background:\n    team-back: builds the back\n    home-other: the other\n---\n\n# Alpha\n")
(T / "store/next-id").write_text("900"); (T / "store/anchors.json").write_text("{}")
DESC = "- A thing\n- It lives here\n- Done when done"
def item(i, status="open", su=None, desc=None, **meta):
    su = now0 - 10 * DAY if su is None else su
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item {i}", "description": DESC if desc is None else desc, "status": status,
                                                       "updated": su, "state_updated": su, "confirmed": su,
                                                       "metadata": {"owner": U["home-front"], "project": "projects/alpha", "next": "do the thing", **meta}}))
def rd(i): return json.loads((T / f"store/a/{i}.json").read_text())
mt = lambda i: rd(i)["metadata"]
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))
logging.disable(logging.INFO)
from stackshot.service import gates; from stackshot.web import server; from stackshot.web.tools import anchors as _wt_anchors; from stackshot.web.tools import route as _wt_route; from stackshot.web.tools import create as _wt_create; from stackshot.web.tools import update as _wt_update; from stackshot.audit import audit_checks as AC; from stackshot.audit import audit_run as AR; from stackshot.waits import dated_wait as DW; from stackshot.model import model as MODEL
from stackshot.service import wait_fixes as _wait_fixes_svc
from stackshot.web.tools import notes as _notes_tool
from stackshot.service import update as _update_svc
from stackshot.core import instance as _core_instance
from stackshot.core import members as _own_members
from stackshot.service import store as _service_store
from stackshot.web import answers as _web_answers
from stackshot.core import config as _cfg
from stackshot.web import publish as _web_publish
from stackshot.web import page_debts as _web_page_debts
from stackshot.service import telling
from stackshot.waits import waiting as _WT  # the wait is stored as one date, until: these read it as the old fields were read
hd_ = lambda m: bool(m.get("hold") or _WT.stored_until(m))
wk_ = lambda m: _WT.wake_value(m)
ab_ = lambda m: _WT.stored_until(m) or m.get("ask_by")
_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
_web_page_debts._owing_note = lambda debtor: ""
telling.front_sender = lambda who: False
BACK = "team-back"
def bupd(i, **kw): return _update_svc._update(f"a{i}", sender=BACK, **kw)
def stamped(i): return (mt(i).get("phase"), mt(i).get("waits_on"))
local_day = lambda ts: dt.datetime.fromtimestamp(ts + ZONE_OFFSET, dt.timezone.utc).strftime("%Y-%m-%d")
w2 = local_day(now0 + 2 * DAY)
PARK = "(parked: until"
SN_HEAD = "alone is a wait until that date, and this item's only open next line"
TIMED = f"{BACK}: at 08:00 run the nightly check and report"

from stackshot.waits import server_fixes as SF; from stackshot.tools import board_report as BR
from stackshot.audit import audit_checks as AC; from stackshot.audit import audit_run as AR
OWN = _own_members.first_name()
log = lambda i: [e["text"] for e in ((mt(i).get("stall") or {}).get("log") or [])]
w3 = local_day(now0 + 3 * DAY)
FRONT, BUILD, OTHER = "home-front", "team-back", "home-other"
fm_marked = lambda meta: any(e.startswith(f"mover={FRONT}|") for e in SF.mark_tokens(meta, SF.FRONT_MOVER))      # the front_mover mark is bound to the sender and a time

# ================================================================ 1. wake_park
item(101, needs=[BACK], next="")
out = bupd(101, next=TIMED, wake=f"{w2}T08:00", wait_reason="the nightly job writes the report at 08:00")
check("1 the write parks it, as before", out.count(PARK) == 1 and hd_(mt(101)) is True, out)
check("1 History: one line in the item's log, naming the wake and the way out", len(log(101)) == 1 and "parked" in log(101)[0] and f"{w2}T08:00" in log(101)[0] and "clear_hold" in log(101)[0], log(101))
check("1 …and the fix is recorded for that wake", SF.marked(mt(101), SF.WAKE_PARK, f"{w2}T08:00"), mt(101).get(SF.MARK))
out = bupd(101, clear_hold=True, next=f"{BACK}: write the report now")
check("1 the mover who disagrees sends it back with clear_hold: released, and the wake is recorded as declined", not hd_(mt(101)) and SF.declined(mt(101), SF.WAKE_PARK, f"{w2}T08:00") and not SF.marked(mt(101), SF.WAKE_PARK, f"{w2}T08:00"), mt(101))
out = bupd(101, next=TIMED, wake=f"{w2}T08:00")
check("1 …and the same wake with the same kind of step is not parked again (the date is stored as until and no hold)", PARK not in out and "hold" not in mt(101) and wk_(mt(101)) == f"{w2}T08:00", (out[-300:], mt(101)))
out = bupd(101, next=TIMED, wake=f"{w3}T08:00", wait_reason="the nightly job writes the report at 08:00")
check("1 …a different wake is a new fact and is parked", out.count(PARK) == 1 and hd_(mt(101)) is True, (out[-300:], mt(101)))

# the ten-minute pass
H = 3600; now = time.time()
if min((now + ZONE_OFFSET) % 86400, 86400 - (now + ZONE_OFFSET) % 86400) < 600: now -= 900
wake_f = lambda ts: dt.datetime.fromtimestamp(ts + ZONE_OFFSET, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M")
def aitem(i, wake_in_h=6.0, nxt=None, mover="team-back", **kw):
    w = wake_f(now + wake_in_h * H)
    nxt = f"{mover}: at {w[-5:]} run the nightly check and report" if nxt is None else nxt
    d = {"id": str(i), "subject": f"[home] item a{i}", "description": "- A thing, finished when it works", "status": "open", "updated": now - H, "written_at": now - H, "written_by": mover,
         "state_updated": now - H, "confirmed": now - H,
         "metadata": {"owner": U["home-front"], "project": "projects/alpha", "state": "doing", "needs": [mover], "next": nxt, "wake": w, **kw}}
    (T / f"store/a/{i}.json").write_text(json.dumps(d))
    return f"a{i}", d
ROLES = {"team-back": {"role": "background"}, "ops-other": {"role": "background"}, "alpha-main": {"role": "front"}, "alpha-builder": {"role": "background"}}
sent = []
def deliver(to, text, fyi=False): sent.append((to, text, fyi)); return True, "[200] ok"
def env(**kw): return AR.Env(roles=ROLES, fallback=lambda p: "alpha-main", builder=lambda p: "alpha-builder", page_of=lambda p: ("", None), deliver=deliver, sessions=lambda: None,
                             pages=lambda run, deadline: {"enabled": False, "mode": "", "counts": {}}, **kw)
shape = dict([aitem(9031), aitem(9071)])
fs, _f = AC.filing_findings(shape, {}, now, env())
check("1 (as before) the check itself still finds the shape, for a run that cannot write", sorted(re.sub(r"\D", "", f["id"]) for f in fs if f["category"] == "why-not-now") == ["9031", "9071"], fs)
dry = AR.filing_pass(now=now, items=shape, anchors={}, env=env(wake_park=_wait_fixes_svc._wake_park), dry=True)
check("1 --dry-run lists them and parks nothing", dry["findings"] == 2 and not hd_(mt(9031)) and not sent, (dry, sent))
r0 = AR.filing_pass(now=now, items=shape, anchors={}, env=env())
check("1 a pass with no writer (the command line) sends the finding as it always did", r0["fresh"] == 2 and sent and "· why-not-now ·" in sent[0][1], (r0, sent))
sent.clear(); (T / "state/audit/filing.json").unlink(missing_ok=True)
w9031 = wk_(mt(9031))
r1 = AR.filing_pass(now=now, items=shape, anchors={}, env=env(wake_park=_wait_fixes_svc._wake_park))
check("1 the pass parks each item itself: on hold with the wake as it was, a wait_basis from the step, stored waiting on a time", all(hd_(mt(i)) is True and wk_(mt(i)) for i in (9031, 9071))
      and "text" in (mt(9031).get("wait_basis") or {}) and stamped(9031) == ("waiting", "time"), (mt(9031), stamped(9031)))
check("1 …History has a line for each, and the fix is recorded", len(log(9031)) == 1 and "parked" in log(9031)[0] and "clear_hold" in log(9031)[0] and SF.marked(mt(9031), SF.WAKE_PARK, w9031), (log(9031), mt(9031).get(SF.MARK)))
check("1 …the why-not-now finding is not sent (the audit message is retired): one short message to the mover says what the server did and how to undo it", r1["fresh"] == 0
      and not [m for m in sent if "· why-not-now ·" in m[1]] and len(sent) == 1 and sent[0][0] == "team-back" and sent[0][2] is True and "clear_hold" in sent[0][1] and all(str(i) in sent[0][1] for i in (9031, 9071))
      and "The server parked 2 items of yours whose only open step waits for its date" in sent[0][1] and ". Each is parked until its date, with a wait_basis made from the step's own words, and History has a line." in sent[0][1] and "on hold" not in sent[0][1], (r1, sent))
check("1 …the record says what the pass did", [re.sub(r"\D", "", x) for x in r1.get("wake_park", {}).get("parked", [])] == ["9031", "9071"], r1)
sent.clear()
r2 = AR.filing_pass(now=now + 600, items={"a9031": rd(9031), "a9071": rd(9071)}, anchors={}, env=env(wake_park=_wait_fixes_svc._wake_park))
check("1 the next pass finds nothing to do and sends nothing", r2["findings"] == 0 and not sent, (r2, sent))
_update_svc._update("a9031", sender="team-back", clear_hold=True, next="team-back: write the report now")
check("1 clear_hold on the pass's park is the mover's no: recorded as declined", SF.declined(mt(9031), SF.WAKE_PARK, w9031) and not hd_(mt(9031)), mt(9031))
back_ = dict([aitem(9031, nxt=f"team-back: at {w9031[-5:]} run the nightly check and report")])
back_["a9031"]["metadata"]["wake"] = w9031; back_["a9031"]["metadata"]["fix_declined"] = {"wake_park": [w9031]}
(T / "store/a/9031.json").write_text(json.dumps(back_["a9031"]))
sent.clear()
r3 = AR.filing_pass(now=now + 1200, items=back_, anchors={}, env=env(wake_park=_wait_fixes_svc._wake_park))
check("1 a declined wake is left alone by the pass: not parked, no finding, no message", not hd_(mt(9031)) and r3["findings"] == 0 and not sent, (r3, sent, mt(9031)))

# ================================================================ 2. front_mover
def fput(i, **meta):
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item {i}", "description": "- A thing\n- It lives here\n- Done when done", "status": "open",
        "updated": now0 - 60, "state_updated": now0 - 60, "confirmed": now0 - 60, "metadata": {"owner": BUILD, "project": "projects/alpha", "next": f"{BUILD}: carry on", **meta}}))
holder = lambda i: telling.holder(rd(i))
telling.tell_woken = lambda *a, **k: None
def refusal(fn):
    try:
        fn(); return ""
    except Exception as e:  # noqa: BLE001
        return str(e)
fput(201, mover=BUILD, needs=[BUILD])
out = _wt_update.stackshot_update(item_id="a201", sender=OTHER, mover=FRONT, next=f"{BUILD}: carry on")
check("2 another session's mover=<front agent> goes through with the project's builder as mover", "Refused" not in out and holder(201) == BUILD, (out[:300], mt(201)))
check("2 …the reply says what was wrong, names the builder and how to keep the front agent", f"mover={BUILD}" in out and f"mover={FRONT}" in out and "no hand-off notice" in out and "send mover=" in out, out)
check("2 …History has a line naming both, and the fix is recorded", len(log(201)) == 1 and FRONT in log(201)[0] and BUILD in log(201)[0] and fm_marked(mt(201)), (log(201), mt(201).get(SF.MARK)))
out = _wt_update.stackshot_update(item_id="a201", sender=OTHER, mover=FRONT, next=f"{BUILD}: carry on")
check("2 the same value sent again is the mover's no: kept as sent, the front agent is the mover", "Refused" not in out and holder(201) == FRONT and not fm_marked(mt(201)), (out[:300], mt(201)))
check("2 …and the reply says so", "as you sent it" in out, out)
fput(202, mover=OWN, needs=["decision"], ask="Decide: a or b - Recommend: a - Stakes: none - By: no date", then=BUILD, state="your-call")
out = _wt_update.stackshot_update(item_id="a202", sender=OTHER, then=FRONT)
check("2 then=<front agent> becomes the builder; the item the owner moves is otherwise as it was (his mover, his decision, his ask)", "Refused" not in out and mt(202).get("then") == BUILD and mt(202).get("mover") == OWN
      and mt(202).get("needs") == ["decision"] and mt(202).get("ask") == "Decide: a or b - Recommend: a - Stakes: none - By: no date", (out[:300], mt(202)))
DESC2 = "- Goal: A thing\n- It lives here\n- Done when done"
r = _wt_create.stackshot_create(subject="[home] handed to the front", description=DESC2, project="projects/alpha", sender=OTHER, mover=FRONT, next=f"{BUILD}: look at it")
new_gid = re.search(r"created (\w+) ", r).group(1)
new_item = _service_store._load(new_gid)
new_log = [e["text"] for e in ((new_item["metadata"].get("stall") or {}).get("log") or [])]
check("2 create: the same fix; the item is made with the builder as mover and the reply says so", r.startswith("created") and telling.holder(new_item) == BUILD and f"mover={BUILD}" in r and "no hand-off notice" in r, r[:400])
check("2 …History has the line on the new item, and the fix is recorded", any(FRONT in x and BUILD in x for x in new_log) and fm_marked(new_item["metadata"]), (new_log, new_item["metadata"]))
fput(203, mover=FRONT)
out = _wt_update.stackshot_update(item_id="a203", sender=OTHER, mover=FRONT, next=f"{BUILD}: carry on")
check("2 re-sending the mover the item already holds changes nothing and says nothing", holder(203) == FRONT and "no hand-off notice" not in out and not log(203), out[:300])
fput(204, mover=BUILD)
out = _wt_update.stackshot_update(item_id="a204", sender=FRONT, mover=FRONT, next=f"{FRONT}: take it over")
check("2 a front agent naming itself is as it was: no fix, no line", holder(204) == FRONT and not log(204) and "no hand-off notice" not in out, out[:300])
fput(205, mover=BUILD)
out = _wt_update.stackshot_update(item_id="a205", sender=FRONT, mover=OTHER)
check("2 …a background mover set by a front agent", holder(205) == OTHER and not log(205), out[:200])
fput(207, mover=OTHER, project="projects/echo")
msg = refusal(lambda: _wt_update.stackshot_update(item_id="a207", sender="home-stranger", mover="home-echo-main", next=f"{OTHER}: x"))      # a session no page lists (a listed one hands it through: builderless_handover)
check("2 a project with no builder keeps the refusal, as before (nothing to substitute)", msg.startswith("Refused:") and "has no builder to hand it to" in msg and holder(207) == OTHER, (msg, mt(207)))

# ================================================================ 3. wait_reason
item(301, needs=[BACK], next="")
out = bupd(301, hold=True, wake=w2, next=f"{BACK}: collect the logs until {w2}, then review")
check("3 a hold with a wake and no reason, whose own next says what it waits for on that day, goes through", "Refused" not in out and hd_(mt(301)) is True, out[:400])
check("3 …the line is the wait_basis, with the wake it stands for", "collect the logs until" in mt(301)["wait_basis"]["text"] and w2 in mt(301)["wait_basis"]["text"] and mt(301)["wait_basis"]["wake"] == w2, mt(301).get("wait_basis"))
check("3 …the reply says what was missing and what the server took", "wait_basis" in out and "collect the logs until" in out, out)
check("3 …History has a line", len(log(301)) == 1 and "wait reason" in log(301)[0], (log(301), mt(301).get(SF.MARK)))
item(302, needs=[BACK], next=f"{BACK}: carry on", desc=f"- The export is not ready\n- We wait for the vendor's export until {w2}\n- Done when imported")
out = bupd(302, hold=True, wake=w2)
check("3 the loose reason in the description is lifted the same way", "Refused" not in out and hd_(mt(302)) is True and "vendor's export until" in mt(302)["wait_basis"]["text"], (out[:300], mt(302)))
item(303, needs=[BACK], next="")
out = bupd(303, hold=True, wake=w2, wait_basis=f"the export ships the export on {w2}", next=f"{BACK}: collect the logs until {w2}, then review")
check("3 a mover's own wait_basis in the call is used as given (the server leaves the field alone)", mt(303)["wait_basis"]["text"] == f"the export ships the export on {w2}" and not log(303), (mt(303), log(303)))
out = bupd(303, priority="p2")
check("3 …and a later write leaves it alone", mt(303)["wait_basis"]["text"] == f"the export ships the export on {w2}" and not log(303), mt(303))
item(304, needs=[BACK], next="")
msg = refusal(lambda: bupd(304, hold=True, wake=w2, next=f"{BACK}: carry on with the thing"))
check("3 with no loose reason the refusal stands, as before", msg.startswith("Refused:") and "no reason" in msg and not hd_(mt(304)), msg[:300])
item(305, needs=["decision"], ask="Decide: a or b - Recommend: a - Stakes: none - By: no date", mover=OWN, state="your-call", next=f"{OWN}: pick one")
msg = refusal(lambda: bupd(305, hold=True, wake=w2, next=f"{OWN}: pick one, we wait until {w2}"))
check("3 an item that waits on the owner is never fixed (a hold beside his decision is refused as before)", msg.startswith("Refused:") and not hd_(mt(305)) and not log(305), (msg[:300], mt(305)))

# ================================================================ 4. settled_pick
names = SF.owner_names()
o = (_cfg.owner_names() or [OWN])[0]      # a name the board report matches (the instance's alias); the server's own hold note matches server.OWNER
settled = lambda t: SF.settled_out(t, names)
check("4 a quoted span and a past pick are blanked, a present wait is not", o not in settled(f"{o} picked A") and "decides" not in settled(f'He wrote "wait until {o} decides"')
      and f"waiting on {o}" in settled(f"waiting on {o}") and settled("a b") == "a b", (settled(f"{o} picked A"), settled(f'He wrote "{o} decides"')))
def item_br(i, text):
    wake = wake_f(now + 3 * 86400)
    d = {"id": str(i), "subject": f"[home] item a{i}", "description": "- A thing, finished when it works", "status": "open", "updated": now - H, "state_updated": now - H, "confirmed": now - H, "written_at": now - H, "written_by": "team-back",
         "metadata": {"owner": U["home-front"], "project": "projects/alpha", "state": "parked", "hold": True, "needs": ["team-back"], "wake": wake, "next": "team-back: look at it later",
                      "wait_basis": {"text": text, "wake": wake, "by": "team-back", "at": now - H}}}
    return f"a{i}", d
def br(text):
    gid, d = item_br(8000, text)
    return [k for k, _ in BR.check_item(d, gid, {gid: d}, {}, now)]
check("4 (as before) a hold whose words wait on the owner's decision is mislabeled", "mislabeled-state" in br(f"{o}'s decision on the vendor comes after {w2}") and "mislabeled-state" in br(f"waiting on {o} until {w2}"), None)
check("4 a hold that records a pick the owner already made is not", "mislabeled-state" not in br(f"the export ships {w2}; {o} picked option A on the board") and "mislabeled-state" not in br(f"the export ships {w2}; {o} has approved the release"), br(f"the export ships {w2}; {o} picked option A"))
check("4 …nor one that quotes his words", "mislabeled-state" not in br(f'the export ships {w2}; his answer was "{o} approves B"') and "mislabeled-state" not in br(f"the export ships {w2}; his note, 'waiting on {o} was over'"), None)
check("4 …but a pick recorded beside a present wait on him is still found", "mislabeled-state" in br(f"{o} picked A; waiting on {o} for the date, after {w2}"), None)
note_q = _notes_tool._form_notes(parked=True, meta={"next": f'{BACK}: his answer was "wait until {_own_members.first_name()} decides"; carry out A'}, gid="a1")
note_p = _notes_tool._form_notes(parked=True, meta={"next": f"{BACK}: wait until {_own_members.first_name()} decides"}, gid="a1")
check("4 the server's hold note is quiet for a quoted past answer and still speaks for a present wait on him", "waits on" not in note_q and "waits on" in note_p, (note_q, note_p))

# ================================================================ 5. never by the server
sent.clear()
aitem(9100, mover=OWN, needs=["decision"], ask="Decide: a or b - Recommend: a - Stakes: none - By: no date", nxt=f"{OWN}: at 08:00 pick one", state="your-call")
raw_ = (T / "store/a/9100.json").read_bytes()
res_ = _wait_fixes_svc._wake_park("a9100", now)
check("5 the pass does not park an item the owner moves: byte for byte as it was", res_.get("parked") is False and (T / "store/a/9100.json").read_bytes() == raw_, (res_, mt(9100)))
_k, d9 = aitem(9101, nxt="team-back: at 08:00 run it"); d9["status"] = "completed"; (T / "store/a/9101.json").write_text(json.dumps(d9))
check("5 …nor a closed item", _wait_fixes_svc._wake_park("a9101", now).get("parked") is False and rd(9101)["status"] == "completed", rd(9101))
fixed_ids = (101, 201, 202, 301, 302, 9071)
check("5 no fix closed an item or wrote an ask: every item the fixes touched is still open, and none carries an ask it was not given",
      all(rd(i)["status"] == "open" for i in fixed_ids) and all(not mt(i).get("ask") for i in fixed_ids if i != 202), None)
check("5 the fix keys are the server's bookkeeping: a write that changes only them is no re-park", SF.MARK in gates._REPARK_QUIET and SF.DECLINED in gates._REPARK_QUIET, None)


# ================================================================ 6. the review's fixes
# 6.1 an item the owner moves: a session's hold with a wake and a next line is refused as before, and nothing is written
item(401, mover=OWN, state="your-step", needs=[], next=f"{OWN}: collect the logs until {w2}, then review")
raw_ = (T / "store/a/401.json").read_bytes()
msg = refusal(lambda: bupd(401, hold=True, wake=w2))
check("6.1 a session's hold on an item the owner moves (state your-step) stays refused", msg.startswith("Refused:"), msg[:300])
check("6.1 …and the item is byte for byte as it was", (T / "store/a/401.json").read_bytes() == raw_, mt(401))
item(402, mover=OWN, state="your-call", needs=[], next=f"{BACK}: collect the logs until {w2}, then review")
raw_ = (T / "store/a/402.json").read_bytes()
msg = refusal(lambda: bupd(402, hold=True, wake=w2))
check("6.1 …also with the owner as mover and a next line that is the session's own", msg.startswith("Refused:") and (T / "store/a/402.json").read_bytes() == raw_, (msg[:300], mt(402)))

# 6.2 the pass's park is the server's own save: no writer, so the author, the activity clock and a pending answer are as they were
_k, d_ = aitem(9200)
d_["written_by"] = "someone-else"; d_["activity"] = now - 5 * H; (T / "store/a/9200.json").write_text(json.dumps(d_))
_web_answers._answers_save({"a9200": {"told": [_web_page_debts._session_id(BACK)], "kind": "decision"}})
before_ = rd(9200)
res_ = _wait_fixes_svc._wake_park("a9200", now)
after_ = rd(9200)
check("6.2 the pass parks it", res_.get("parked") is True and hd_(after_["metadata"]) is True and "text" in (after_["metadata"].get("wait_basis") or {}), (res_, after_["metadata"]))
check("6.2 …written_by and written_at are as they were", after_.get("written_by") == "someone-else" and after_.get("written_at") == before_.get("written_at"), (before_.get("written_by"), after_.get("written_by")))
check("6.2 …the activity clock did not move", before_.get("activity") and after_.get("activity") == before_.get("activity"), (before_.get("activity"), after_.get("activity")))
check("6.2 …and the pending answer record is still there", "a9200" in _web_answers._answers_load(), _web_answers._answers_load())
check("6.2 …with the History line and the record", len(log(9200)) == 1 and "parked" in log(9200)[0] and SF.marked(mt(9200), SF.WAKE_PARK, str(wk_(before_["metadata"]))), (log(9200), mt(9200)))

# 6.3 the front_mover mark is bound to the session whose write was fixed, and lasts a day
fput(210, mover=BUILD, needs=[BUILD])
out = _wt_update.stackshot_update(item_id="a210", sender=OTHER, mover=FRONT, next=f"{BUILD}: carry on")
check("6.3 the first send is substituted and marked for its sender", holder(210) == BUILD and fm_marked(mt(210)), (out[:200], mt(210).get(SF.MARK)))
fput(211, mover=BUILD, **{SF.MARK: {SF.FRONT_MOVER: [SF.bind(f"mover={FRONT}", _web_page_debts._session_id(OTHER) or OTHER, time.time())]}})
out = _wt_update.stackshot_update(item_id="a211", sender=BACK, mover=FRONT, next=f"{BUILD}: carry on")
check("6.3 an unrelated session after another's token is substituted, not waved through", holder(211) == BUILD and "as you sent it" not in out, (out[:300], mt(211)))
fput(212, mover=BUILD, **{SF.MARK: {SF.FRONT_MOVER: [SF.bind(f"mover={FRONT}", _web_page_debts._session_id(OTHER) or OTHER, time.time() - 2 * DAY)]}})
out = _wt_update.stackshot_update(item_id="a212", sender=OTHER, mover=FRONT, next=f"{BUILD}: carry on")
check("6.3 …and the same session after a stale token (two days) is substituted again", holder(212) == BUILD and "as you sent it" not in out, (out[:300], mt(212)))
fput(213, mover=BUILD, **{SF.MARK: {SF.FRONT_MOVER: [SF.bind(f"mover={FRONT}", _web_page_debts._session_id(OTHER) or OTHER, time.time() - 2 * HOUR)]}})
out = _wt_update.stackshot_update(item_id="a213", sender=OTHER, mover=FRONT, next=f"{BUILD}: carry on")
check("6.3 …while the same session within the day sending it again is kept as sent", holder(213) == FRONT and "as you sent it" in out, (out[:300], mt(213)))

# 6.4 a negation, a waiting word before the name and his name alone in quotes still wait on him
check("6.4 'wait until <owner> has not yet decided' is still a wait on him", o in settled(f"wait until {o} has not yet decided") and o in settled(f"{o} hasn't decided"), settled(f"wait until {o} has not yet decided"))
check("6.4 'parked until <owner> confirmed or rejected' is still a wait on him", o in settled(f"parked until {o} confirmed or rejected") and o in settled(f"waiting on {o} picked one"), settled(f"parked until {o} confirmed or rejected"))
check("6.4 a quoted <owner> name alone ('blocked on <owner> approval') is the name, not a quoted answer", o in settled(f"blocked on '{o}' approval") and _notes_tool._waits_on_owner(f"blocked on '{_own_members.first_name()}' approval"), settled(f"blocked on '{o}' approval"))
check("6.4 …the readers find them: the board report calls each hold mislabeled", all("mislabeled-state" in br(f"{t} (after {w2})") for t in (f"wait until {o} has not yet decided", f"parked until {o} confirmed or rejected", f"blocked on '{o}' approval")), None)
check("6.4 (as before) a past pick with nothing waiting before it is still blanked", o not in settled(f"the export ships; {o} has approved it") and o not in settled(f"{o} picked A"), None)

# 6.5 the pass parks nothing whose mover is a front agent: the finding stands and the item is as it was
_k, d_ = aitem(9210, mover="alpha-main")
raw_ = (T / "store/a/9210.json").read_bytes()
parked_calls = []
sent.clear()
r_ = AR.filing_pass(now=now, items={"a9210": rd(9210)}, anchors={}, env=env(wake_park=lambda g, n: parked_calls.append(g) or {"parked": False}))
check("6.5 the pass does not call the park for a front agent's item", not parked_calls and (T / "store/a/9210.json").read_bytes() == raw_, (parked_calls, r_, sent))
fs_, _f = AC.filing_findings({"a9210": rd(9210)}, {}, now, env())
check("6.5 …and the finding for it is still raised", any(f["category"] == "why-not-now" for f in fs_), fs_)

# 6.7 the wait-end fix is one of the server's fixes (wait_passes_scenario holds its cases); a send-back unmarks and declines only the kinds it names
check("6.7 wait_end is one of the fixes", SF.WAIT_END == "wait_end" and SF.WAIT_END in SF.FIXES)
meta_ = {}
SF.mark(meta_, SF.WAIT_END, "item:board#" "1|aaaaaaaa"); SF.mark(meta_, SF.WAIT_END, "pr:o/r#7|bbbbbbbb")
_wait_fixes_svc._wait_end_sent_back(meta_, ("item",))
check("6.7 a send-back of the item kind unmarks and declines only that kind", SF.declined(meta_, SF.WAIT_END, "item:board#" "1|aaaaaaaa") and not SF.marked(meta_, SF.WAIT_END, "item:board#" "1|aaaaaaaa")
      and SF.marked(meta_, SF.WAIT_END, "pr:o/r#7|bbbbbbbb") and not SF.declined(meta_, SF.WAIT_END, "pr:o/r#7|bbbbbbbb"), meta_)

# 6.6 nothing left of the dead pieces
check("6.6 the unused front-mover gate is gone", not hasattr(server, "_gate_front_mover"), None)

# ================================================================ 7. outside_park: an idle item that waits only on an outsider
from stackshot.audit import outside_park as OP; from stackshot.audit import silence as _SIL
from stackshot.anchors import anchors as _ANC; from stackshot.fleet import sessions_registry as _sr_mod
OUT = "Vendor Corp"; OUT2 = "Acme Legal"
def mutated(patches, probe):
    """Run `probe` with each (object, name, value) of `patches` replaced, restoring them after."""
    old = [(o, n, getattr(o, n)) for o, n, _v in patches]
    for o, n, v in patches: setattr(o, n, v)
    try: return probe()
    finally:
        for o, n, v in old: setattr(o, n, v)
def rule(name, probe, patches):
    """The rule holds as the code is, and fails once `patches` revert it (a check that cannot fail proves nothing)."""
    for o_, n_, _v in patches: getattr(o_, n_)
    try: held = probe()
    except Exception as e_: held = f"raised {e_!r}"
    check(name, held is True, held)
    try: broke = mutated(patches, probe)
    except Exception as e_: broke = f"raised {e_!r}"
    check(name + " [reverted: the check fails]", broke is not True, broke)
IDLE_AT = now - 0.5 * H
def oput(i, nxt=None, mover=BACK, line="audit_idle", moved=3.0, stored=None, **kw):
    """An open item an agent moves, idle past the hour: the hourly audit's newest line on it says `idle, nothing verified` (`line`), nothing has moved it since (`moved`: hours ago)."""
    meta = {"owner": U["home-front"], "project": "projects/alpha", "needs": [mover], "next": f"{OUT}: send the signed contract back" if nxt is None else nxt, **kw}
    if stored: meta["mover"] = stored
    if line: meta["hourly_audit"] = {"log": [{"at": IDLE_AT, "text": "Audit 10:00: idle, nothing verified", "kind": line}]}
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item o{i}", "description": "- A thing, finished when it works", "status": "open", "updated": now - moved * H,
        "written_at": now - moved * H, "written_by": mover, "state_updated": now - moved * H, "confirmed": now - moved * H, "activity": now - moved * H, "metadata": meta}))
    return f"a{i}"
OPARK = _wait_fixes_svc._outside_park
AC.session_names = lambda: {n.casefold() for n in NAMES}      # the scratch board has no session registry file: the names a session goes by are the fleet's above
def opass(i, at=None):
    """One ten-minute filing pass over item i alone, with the server's park as the env gives it; what it sent to anyone is in `sent`."""
    sent.clear(); (T / "state/audit/filing.json").unlink(missing_ok=True)
    return AR.filing_pass(now=now if at is None else at, items={f"a{i}": rd(i)}, anchors={}, env=env(outside_park=OPARK))
parked_ = lambda i: mt(i).get("wait_kind") == "relay" and SF.mark_tokens(mt(i), SF.OUTSIDE_PARK) != []
NOPASS = [(AR, "outside_park_pass", lambda items, now_, env_: {"parked": [], "errors": []})]
AGENT = lambda *a, **k: "agent"
NEVER = lambda *a, **k: False

# 7.1 the shape: parked as a relay wait, by the server's own save
oput(9300, needs=[BACK, "home-other"])
d_ = rd(9300); d_["written_by"] = "someone-else"; (T / "store/a/9300.json").write_text(json.dumps(d_)); before_ = rd(9300)
r7 = opass(9300)
m7 =mt(9300); until7 = local_day(now + 7 * DAY)
check("7.1 the pass parks an idle item whose only open step names an outsider: needs gets external, the others stay", m7.get("needs") == [BACK, "home-other", "external"], m7.get("needs"))
check("7.1 …stored as a relay wait on that outsider, until a day inside the cap (7 days by default), the mover kept as the picker, no hold", m7.get("wait_kind") == "relay" and m7.get("wait_event") == OUT and m7.get("until") == until7
      and m7.get("mover") == BACK and not m7.get("hold"), (m7, until7))
check("7.1 …one History line says it waits on the outsider and that clear_wait sends it back, and the fix is recorded", len(log(9300)) == 1 and OUT in log(9300)[0] and "clear_wait" in log(9300)[0] and "parked" in log(9300)[0]
      and len(SF.mark_tokens(m7, SF.OUTSIDE_PARK)) == 1, (log(9300), m7.get(SF.MARK)))
check("7.1 …the record says what the pass did, and nothing was sent to anyone", r7.get("outside_park", {}).get("parked") == ["a9300"] and not sent, (r7, sent))
check("7.1 …the server's own save: the author and the activity clock are as they were; the item is open and asks nothing", rd(9300).get("written_by") == "someone-else" and rd(9300).get("activity") == before_.get("activity") and rd(9300)["status"] == "open" and not m7.get("ask"), rd(9300))
check("7.1 …and the board now shows it waiting, not on an agent", _SIL.reading(rd(9300), BACK, lambda x: [], now) == "", _SIL.reading(rd(9300), BACK, lambda x: [], now))
r7b = opass(9300, now + 600)
check("7.1 the next pass finds nothing to do", not r7b.get("outside_park", {}).get("parked") and len(log(9300)) == 1, (r7b, log(9300)))
rule("7.1 the pass parks the idle outsider-only item", lambda: (oput(9301), opass(9301), parked_(9301))[-1], NOPASS)
rule("7.1 two outsiders are both named as the wait", lambda: (oput(9302, nxt=f"{OUT}: send the contract\n{OUT2}: sign it"), opass(9302), mt(9302).get("wait_event") == f"{OUT}, {OUT2}")[-1], NOPASS)

# 7.2 never parked
def stays(i, nxt=None, **kw):
    """The probe of a no-park rule: the item is built, the pass runs, and it is as it was (no wait, no mark, no needs added)."""
    def probe():
        oput(i, nxt=nxt, **kw); raw = (T / f"store/a/{i}.json").read_bytes(); opass(i)
        return (T / f"store/a/{i}.json").read_bytes() == raw and not SF.mark_tokens(mt(i), SF.OUTSIDE_PARK)
    return probe
def stays_anchored(i):
    def probe():
        store_ = {}; _ANC.add(store_, "projects/alpha", ["https://github.com/o/r/pull/7"], [f"a{i}"], by="t"); _ANC.save(store_)
        try: return stays(i)()
        finally: _ANC.save({})
    return probe
ONLY_OUT = [(OP, "_outsider", lambda n, names: True), (OP, "_known_session", lambda n, f: False)]
IDLE_REVERT = [(OP, "_idle_since_line", lambda *a: True), (OP._hourly, "idle_marked", lambda *a, **k: True)]      # both the pass's cheap pre-read and the park's own
rule("7.2 a step a session has is no outsider's: no park", stays(9310, nxt=f"{OUT}: send the contract\n{OTHER}: check it when it comes"), ONLY_OUT)
rule("7.2 …a step of the owner's open beside the outsider's: no park", stays(9311, nxt=f"{OUT}: send the contract\n{OWN}: sign it"), ONLY_OUT)
rule("7.2 …a step that names nobody: no park", stays(9312, nxt=f"{OUT}: send the contract\nthen look at it"), ONLY_OUT)
rule("7.2 …a label is no actor (Status:): no park", stays(9313, nxt="Status: waiting for the vendor"), ONLY_OUT)
rule("7.2 …a decision asked: no park", stays(9314, stored=BACK, needs=[BACK, "decision"], ask="Decide: a or b - Recommend: a - Stakes: none - By: no date"), [(OP, "_asks_decision", NEVER), (_SIL, "reading", AGENT)])
rule("7.2 …a pull request or anchor scoped to the item (a build in flight): no park", stays_anchored(9315), [(_wait_fixes_svc, "_pr_in_flight", NEVER)])
STEP_IP = lambda: [{"text": f"{OUT}: send the signed contract back", "status": "open", "by": "", "at": 0, "tag": {"text": "chasing", "state": "in progress", "ts": now - 600}}]
rule("7.2 …a subagent running on it (a step in progress): no park", stays(9316, steps=STEP_IP()), [(OP, "_subagent", NEVER)])
rule("7.2 …the newest audit line is not `idle, nothing verified`: no park", stays(9317, line="audit"), IDLE_REVERT)
rule("7.2 …no audit line at all: no park", stays(9318, line=""), IDLE_REVERT)
rule("7.2 …something moved the item after the idle line: no park", stays(9319, moved=0.1), [(OP, "_idle_since_line", lambda *a: True)])
rule("7.2 …already on hold: no park", stays(9320, hold=True), [(OP, "_waits_already", NEVER), (_SIL, "reading", AGENT)])
rule("7.2 …already has a date to wait for (until): no park", stays(9321, until=local_day(now + 3 * DAY)), [(OP, "_waits_already", NEVER), (_SIL, "reading", AGENT)])
rule("7.2 …already has a wait kind: no park", stays(9322, wait_kind="event", wait_event="the vendor ships", until=local_day(now + 3 * DAY)), [(OP, "_waits_already", NEVER), (_SIL, "reading", AGENT)])
rule("7.2 …a mover no session goes by: no park", stays(9323, mover="ghost-session"), [(OP._ac, "check_mover_no_session", NEVER)])
check("7.2 …a registry that cannot be read (no names) parks nothing", OP.plan({"a9324": rd(int(oput(9324)[1:]))}, "a9324", now, None, lambda g, i: False) is None)
check("7.2 …an anchor store that cannot be read counts as a build in flight", OP.plan({"a9325": rd(int(oput(9325)[1:]))}, "a9325", now, {BACK}, lambda g, i: 1 / 0) is None)
check("7.2 …and the pass never closes an item or writes an ask", all(rd(i)["status"] == "open" for i in (9300, 9310, 9311, 9314)) and not mt(9310).get("ask"), None)

# 7.3 the mover sends it back
_update_svc._update("a9300", sender=BACK, clear_wait=True, needs=[BACK, "home-other"])
tok9300 = SF.declined_tokens(mt(9300), SF.OUTSIDE_PARK)
check("7.3 clear_wait by the mover releases the wait and records the steps' words as declined, the mark gone", not mt(9300).get("wait_kind") and len(tok9300) == 1 and not SF.mark_tokens(mt(9300), SF.OUTSIDE_PARK), mt(9300))
def idle_again(i, **kw):
    d = rd(i); d["updated"] = d["state_updated"] = d["confirmed"] = d["activity"] = now - 3 * H
    d["metadata"]["hourly_audit"] = {"log": [{"at": IDLE_AT, "text": "Audit 10:00: idle, nothing verified", "kind": "audit_idle"}]}
    d["metadata"].update(kw); (T / f"store/a/{i}.json").write_text(json.dumps(d))
def reparks():
    idle_again(9300); opass(9300, now + 1200); return not parked_(9300) and not mt(9300).get("wait_kind")
rule("7.3 …the same steps are not parked again", reparks, [(OP, "_declined", NEVER)])
rule("7.3 …the update path records the send-back (clear_wait on the server's park)", lambda: (oput(9330), opass(9330), _update_svc._update("a9330", sender=BACK, clear_wait=True, needs=[BACK]), idle_again(9330), opass(9330, now + 1200), not parked_(9330))[-1], [(SF, "send_back", lambda *a: None)])
idle_again(9300, next=f"{OUT}: still waiting for the countersigned contract")
r73 = opass(9300, now + 1800)
check("7.3 a changed step is a new fact: parked again", parked_(9300) and mt(9300).get("wait_event") == OUT, (r73, mt(9300)))

# 7.4 the day never exceeds the cap
_cfg.CFG.setdefault("waiting", {}); had_cap = _cfg.CFG["waiting"].get("cap_days", "none")
def until_with(cap, i):
    _cfg.CFG["waiting"]["cap_days"] = cap
    try: oput(i); opass(i); return mt(i).get("until")
    finally:
        if had_cap == "none": _cfg.CFG["waiting"].pop("cap_days", None)
        else: _cfg.CFG["waiting"]["cap_days"] = had_cap
check("7.4 with the board's cap at 3 days the wait ends in 3 days", until_with(3, 9340) == local_day(now + 3 * DAY), mt(9340))
rule("7.4 with the cap at 30 days the wait ends in 14, never past the lower of the two", lambda: until_with(30, 9341) == local_day(now + 14 * DAY), [(OP, "MAX_DAYS", 1000.0)])

# 7.5 left alone
check("7.5 a wait a session words in its own step is no outsider's: not parked", stays(9350, nxt=f"{BACK}: carry on after upstream replies")(), None)

# 7.6 whatever the rest of the code treats as a session is no outsider (role pages, permanent ids, short ids), though the registry's names lack it
ROLE_ONLY = "Quartz-Lead"; PERM = "3f2b8c1e-5a47-4d0e-9b61-7c2d4e8f0a13"; SHORT = "3f2b8c1e"
def stays_in(world, i, who):
    """The probe: the item whose only open step opens with `who` is left alone while `world` (patches) holds."""
    return lambda: mutated(world, stays(i, nxt=f"{who}: send the contract back"))
WORLD_ROLES = [(_ANC, "session_roles", lambda *a, **k: {ROLE_ONLY: {"role": "back", "project": "projects/alpha"}})]
WORLD_REG = [(_sr_mod, "resolve", lambda x, _r=_sr_mod.resolve: "perm-1" if str(x).lower() in (PERM, SHORT, "quartz") else _r(x)), (_sr_mod, "display_name", lambda x, _d=_sr_mod.display_name: None if str(x).lower() in (PERM, SHORT, "quartz") else _d(x))]      # a registry that knows one session by three references
check("7.6 a step opened by a session only a role page names is no outsider's: no park", stays_in(WORLD_ROLES, 9360, ROLE_ONLY)() is True, None)
check("7.6 …a step opened by the permanent id of a session: no park", stays_in(WORLD_REG, 9361, PERM)() is True, None)
check("7.6 …a step opened by the short id of a session: no park", stays_in(WORLD_REG, 9362, SHORT)() is True, None)
check("7.6 …a step opened by a name the registry resolves (a short form of a session name): no park", stays_in(WORLD_REG, 9363, "Quartz")() is True, None)
NOT_SESSION = [(_wait_fixes_svc, "_is_session", lambda n: False)]
rule("7.6 …the reading of a session beyond the registry's names is what stops the park (role page)", lambda: stays_in(WORLD_ROLES, 9365, ROLE_ONLY)() is True, NOT_SESSION)
rule("7.6 …the same for a permanent id", lambda: stays_in(WORLD_REG, 9366, PERM)() is True, NOT_SESSION)
rule("7.6 …and a short id", lambda: stays_in(WORLD_REG, 9367, SHORT)() is True, NOT_SESSION)
check("7.6 …a real outsider is still parked in those worlds", mutated(WORLD_ROLES + WORLD_REG, lambda: (oput(9364), opass(9364), parked_(9364))[-1]) is True, mt(9364))
check("7.5 the fix is one of the fixes", SF.OUTSIDE_PARK == "outside_park" and SF.OUTSIDE_PARK in SF.FIXES, SF.FIXES)

import shutil; shutil.rmtree(tmp, ignore_errors=True)
print(("ok" if not fails else "FAILED") + f": server fixes scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)
