"""Scenario test for the `delivered` done check - fixture data, no live store, no network, no sala (its read-only call is faked).

An item that came from a request (metadata.request: the sender, the message id m-...) stays open after its mover closes it, until the reply that carried the result is drawn on the person's screen; then the server closes it.

Covers:
  1. The form `delivered <session> <message id>`: stored as written on a request item, refused on an item with no request, on a pair that is not the request's, on a bad id, on a create; the other kinds still parse as before.
  2. The mover's close of a request item (complete, outcome done) leaves the item open with the check, the mover's words kept for the close; the reply says so. The close of a non-request item, a dropped close, a close by the
     sending front agent, a close while the fleet's tool is not configured, and a close that passes its own check are as before.
  3. The pass: unknown, waiting, answered and held stay open; a sala that cannot be read stays open and is logged; drawn closes it (outcome done, the mover's words, the reason naming the check), once.
  4. The re-notice: after the wait the sending front agent is told again through the existing notice path, at most a few times, never before the wait, never once drawn; the notice is no message to the person.
  5. The existing checks (item_closed, pr_merged form, unit_active form) behave as before.
  6. The tool text names the kind (complete, get, the check forms), and a get shows what the pass last read.

    tests/run-suite delivered   -> exit 0 / 1"""
import json, logging, os, pathlib, re, sys, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="delivered-"); T = pathlib.Path(tmp)
toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
toml, n = re.subn(r"(?m)^require_marks = true", "require_marks = false", toml); assert n == 1
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state/anchor-hub", "brain/projects"): (T / d).mkdir(parents=True)
U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate(("home-owner", "home-stew", "team-back", "home-front", "home-other"), 1)}
now0 = time.time()
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a", "seen": now0} for n, u in U.items()}))
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project", "session": "sparrow", "status": "active",
                                                                                "board": [], "board_open": 0, "agents": {"home-front": "the front", "team-back": "the back", "home-stew": "builds it"},
                                                                                "back_agents": {"team-back": "the back", "home-stew": "builds it"}}}}))
DESC = "- A thing\n- It lives here\n- Done when done"
MID = {i: f"m-{i:08x}" for i in range(1, 40)}
def item(i, status="open", request=True, by="home-front", mid=None, **meta):
    base = {"owner": U["home-front"], "mover": "team-back", "project": "projects/alpha", "next": f"team-back: do what message {mid or MID[i]} asks, then close this with the result"}
    if request: base["request"] = {"by": by, "asked_at": int(now0 - 600), "message": mid or MID[i], "to": "team-back", "hash": f"h{i}"}
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item {i}", "description": DESC, "status": status, "updated": now0 - 60, "state_updated": now0 - 60,
                                                       "confirmed": now0 - 60, "metadata": {**base, **meta}}))
for i in range(1, 34): item(i)
item(20, request=False)                          # no request behind it
item(30, status="completed", outcome="done", reason="before", check=f"delivered home-front {MID[30]}")   # a closed item with the check left on it
(T / "store/next-id").write_text("60"); (T / "store/anchors.json").write_text("{}")
(T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\ndisplay-name: sparrow\nagents:\n  home-front: the front\n  background:\n    team-back: the back\n    home-stew: builds it\n---\n\n# Alpha\n")
sys.path.insert(0, STACK); logging.disable(logging.INFO)
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))
def rd(i): return json.loads((T / f"store/a/{i}.json").read_text())

from stackshot.web import server  # noqa: F401  — wires the hooks the services call
from stackshot.anchors import anchors as _anc
from stackshot.service import checks as checks_svc
from stackshot.service import update as _update_svc
from stackshot.service import telling
from stackshot.web import publish as _web_publish
from stackshot.web import page_debts as _web_page_debts
from stackshot.web.tools import anchors as _wt_anchors
from stackshot.web.tools import route as _wt_route
from stackshot.web.tools import complete as _wt_complete
from stackshot.web.tools import get as _wt_get
from stackshot.web.tools import create as _wt_create
from stackshot.web.tools import get as _wt_get
from fastmcp.exceptions import ToolError
_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
_web_page_debts._owing_note = lambda debtor: ""
told = []
telling.tell_woken = lambda gid, owner, note, tag="wake", result=None: told.append((tag, gid, owner, note))
def refused(name, f, *want):
    try:
        out = f(); check(name, False, out)
    except ToolError as e:
        check(name, all(w in str(e) for w in want), str(e))

# ---- the fake of sala's read-only call: states by message id, or down
SALA = {"down": False}; CALLS = []
def fake_delivered(session, ids, timeout=None):
    CALLS.append((session, list(ids)))
    if SALA["down"]: return None, "sala did not answer"
    return {i: dict(SALA.get(i) or {"state": "unknown", "reply": None, "drawn_at": None}) for i in ids}, ""
REAL_DELIVERED = _anc.sala_delivered
_anc.sala_delivered = fake_delivered
FLEET = [True]; _anc.sala_on = lambda: FLEET[0]
clock = [now0]
def tick(n=1):
    out = []
    for _ in range(n):
        clock[0] += 60; out += checks_svc.check_tick(clock[0])
    return out
def st(): return json.loads((T / "state/checks.json").read_text())
def state(mid, s, drawn=None): SALA[mid] = {"state": s, "reply": "r-" + mid if s in ("answered", "drawn") else None, "drawn_at": drawn}
def close(i, sender="team-back", **kw):
    return _wt_complete.stackshot_complete(f"a{i}", outcome=kw.pop("outcome", "done"), reason=kw.pop("reason", "Export shipped"), outcome_text=kw.pop("outcome_text", "- shipped\n- live"), sender=sender, **kw)

# ---- 1. the form
_update_svc._update("a1", check=f"  delivered   home-front   {MID[1]} ", sender="team-back")
check("1 delivered is stored as written on a request item, whitespace folded", rd(1)["metadata"].get("check") == f"delivered home-front {MID[1]}", rd(1)["metadata"])
refused("1 an item that came from no request is refused", lambda: _update_svc._update("a20", check=f"delivered home-front {MID[20]}", sender="team-back"), "Refused: check", "delivered", "request")
refused("1 a session that is not the request's sender is refused", lambda: _update_svc._update("a2", check=f"delivered home-other {MID[2]}", sender="team-back"), "Refused: check", "delivered")
refused("1 a message that is not the request's is refused", lambda: _update_svc._update("a2", check=f"delivered home-front {MID[3]}", sender="team-back"), "Refused: check", "delivered")
refused("1 a message id of another shape is refused", lambda: _update_svc._update("a2", check="delivered home-front 1234", sender="team-back"), "Refused: check", "delivered")
refused("1 no id is refused", lambda: _update_svc._update("a2", check="delivered home-front", sender="team-back"), "Refused: check", "delivered")
refused("1 a create never takes it", lambda: _wt_create.stackshot_create(subject="[home] fresh one", description=DESC, project="projects/alpha", check=f"delivered home-front {MID[4]}", sender="team-back"), "delivered")
check("1 the valid forms name the kind", "delivered <session> <message id>" in checks_svc.CHECK_HOW, checks_svc.CHECK_HOW)
_update_svc._update("a1", check="item_closed a3", sender="team-back")
check("1 the other kinds still parse", rd(1)["metadata"].get("check") == "item_closed a3", rd(1)["metadata"])
_update_svc._update("a1", check="unit_active x.service", sender="team-back")
check("1 unit_active still parses", rd(1)["metadata"].get("check") == "unit_active x.service", rd(1)["metadata"])
_update_svc._update("a1", check="none", sender="team-back")
check("1 check=none clears it", "check" not in rd(1)["metadata"], rd(1)["metadata"])

# ---- 2. the close
out = close(5)
m5 = rd(5)["metadata"]
check("2 the mover's close of a request item leaves it open", rd(5)["status"] == "open", rd(5))
check("2 it carries the delivered check", m5.get("check") == f"delivered home-front {MID[5]}", m5)
check("2 it keeps the mover's words for the close", (m5.get("delivered") or {}).get("reason") == "Export shipped" and "- shipped" in (m5.get("delivered") or {}).get("outcome_text", ""), m5.get("delivered"))
check("2 the reply says it stays open until the reply is drawn", "open" in out and "drawn" in out, out)
g5 = _wt_get.stackshot_get("a5")
check("2 get shows what the item waits for with no message id", "check: the reply that carried the result is shown on the screen" in g5 and MID[5] not in g5, g5)
check("2 the item waits on no session turn: nobody nags the mover", "external" in (m5.get("needs") or []) or m5.get("needs") == "external", m5)
check("2 nothing was told as a close", not told, told)
out = close(20)
check("2 a non-request item closes at once, as before", rd(20)["status"] == "completed" and rd(20)["metadata"].get("outcome") == "done", rd(20))
close(6, outcome="dropped", reason="not needed", outcome_text="- not needed")
check("2 a dropped close of a request item closes at once", rd(6)["status"] == "completed" and rd(6)["metadata"].get("outcome") == "dropped", rd(6))
close(7, sender="home-front")
check("2 the sending front agent's own close closes at once", rd(7)["status"] == "completed", rd(7))
FLEET[0] = False
close(8)
check("2 with no fleet tool configured the close is as before", rd(8)["status"] == "completed", rd(8))
FLEET[0] = True
refused("2 a bad close is refused as before (no reason, no outcome text)", lambda: _wt_complete.stackshot_complete("a9", outcome="done", sender="team-back"), "Refused")
check("2 …and the item is untouched", rd(9)["status"] == "open" and "check" not in rd(9)["metadata"], rd(9)["metadata"])
item(10, check="item_closed a3")
close(10)
check("2 a request item that carries a check of its own keeps closing as before", rd(10)["status"] == "completed", rd(10))

# ---- 3. the pass
told.clear(); CALLS.clear()
for s in ("unknown", "waiting", "answered"):
    state(MID[5], s)
    check(f"3 {s} closes nothing", tick() == [] and rd(5)["status"] == "open", (s, rd(5)["status"]))
check("3 it asked sala for the sending session and the message id, one id", CALLS and all(c == ("home-front", [MID[5]]) for c in CALLS), CALLS)
check("3 the last state read is kept for get", (st()["items"].get("a5") or {}).get("state") == "answered", st())
SALA["down"] = True
check("3 a sala that cannot be read closes nothing and is recorded", tick() == [] and rd(5)["status"] == "open" and "sala" in ((st()["items"].get("a5") or {}).get("err") or ""), st())
SALA["down"] = False
state(MID[5], "drawn", "2026-12-10T21:50:03+09:00")
closed = tick()
m5 = rd(5)["metadata"]
check("3 drawn closes it on the next pass", closed == ["a5"] and rd(5)["status"] == "completed", (closed, rd(5)["status"]))
check("3 outcome done with the mover's words and the check named in the reason, with no message id in it", m5.get("outcome") == "done" and "Export shipped" in m5.get("reason", "") and "shown on the screen" in m5.get("reason", "") and MID[5] not in m5.get("reason", ""), m5)
check("3 the mover's outcome text is the item's", "- shipped" in m5.get("outcome_text", ""), m5)
check("3 the live fields are gone", not ({"check", "delivered", "needs", "next"} & set(m5)), m5)
check("3 the mover is told of the close, once", len([t for t in told if t[0] == "check"]) == 1, told)
check("3 a pass after it asks nothing more of sala for it", (CALLS.clear() or tick()) == [] and not CALLS, CALLS)
check("3 a closed item with the check left on it is left alone", rd(30)["metadata"].get("reason") == "before")

# ---- 4. the re-notice
close(11); told.clear(); state(MID[11], "answered")
tick(5)
check("4 no re-notice inside the wait", not told, told)
clock[0] += checks_svc.DELIVERED_AGAIN_S
tick()
again = [t for t in told if t[1] == "a11"]
check("4 after the wait the sending front agent is told again, once", len(again) == 1 and again[0][2] == U["home-front"], told)
check("4 it names the item, the message and what to do", MID[11] in again[0][3] and "drawn" in again[0][3] and "a11" in again[0][3].replace("home#", "a").replace("#", ""), again[0][3] if again else told)
check("4 it goes by the existing notice path (the check tag), no message kind of its own", again[0][0] == "check", again)
tick(3)
check("4 not again before the next wait", len([t for t in told if t[1] == "a11"]) == 1, told)
for _ in range(6):
    clock[0] += checks_svc.DELIVERED_AGAIN_S; tick()
check("4 at most a few times", len([t for t in told if t[1] == "a11"]) == checks_svc.DELIVERED_AGAIN_MAX, len([t for t in told if t[1] == "a11"]))
check("4 the item is still open and nothing else was said", rd(11)["status"] == "open", rd(11)["status"])
close(12); told.clear(); state(MID[12], "drawn", "2026-12-10T22:00:00+09:00")
clock[0] += checks_svc.DELIVERED_AGAIN_S * 2
tick()
check("4 a drawn reply is never told again", not [t for t in told if t[1] == "a12" and t[0] != "check"] and rd(12)["status"] == "completed" and len([t for t in told if t[1] == "a12"]) == 1, told)

# ---- 4b. a reply held on purpose is pending by design
def heard(g): return len([t for t in told if t[1] == g])
close(31); told.clear(); state(MID[31], "held")
for _ in range(5):
    clock[0] += checks_svc.DELIVERED_AGAIN_S * 2; tick()
check("4b held is a state sala may give: no error", not (st()["items"].get("a31") or {}).get("err"), st()["items"].get("a31"))
check("4b held is read and kept for get", (st()["items"].get("a31") or {}).get("state") == "held", st()["items"].get("a31"))
check("4b no notice while held, far past the wait and past the cap", heard("a31") == 0, told)
check("4b the notices counted stay unchanged while held", int((st()["items"].get("a31") or {}).get("told_n") or 0) == 0, st()["items"].get("a31"))
check("4b held keeps the item open", rd(31)["status"] == "open", rd(31)["status"])
state(MID[31], "waiting"); tick(29)
check("4b after the hold ends, no notice before the wait counted from its last pass", heard("a31") == 0, told)
tick()
check("4b after the hold ends, one notice once the wait has passed since the last held pass", heard("a31") == 1, told)
close(32); told.clear(); state(MID[32], "answered")
for _ in range(2):
    clock[0] += checks_svc.DELIVERED_AGAIN_S; tick()
n32 = heard("a32")
state(MID[32], "held")
for _ in range(4):
    clock[0] += checks_svc.DELIVERED_AGAIN_S; tick()
check("4b notices told before a hold stay as they were", n32 == 2 and heard("a32") == 2 and int((st()["items"].get("a32") or {}).get("told_n") or 0) == 2, (n32, heard("a32"), st()["items"].get("a32")))
state(MID[32], "waiting")
for _ in range(6):
    clock[0] += checks_svc.DELIVERED_AGAIN_S; tick()
check("4b notices told before a hold still count toward the cap", heard("a32") == checks_svc.DELIVERED_AGAIN_MAX, heard("a32"))
close(33); told.clear(); state(MID[33], "held"); clock[0] += checks_svc.DELIVERED_AGAIN_S * 3; tick()
state(MID[33], "drawn", "2026-12-10T22:00:00+09:00"); tick()
check("4b a drawn reply after a hold closes the item", rd(33)["status"] == "completed" and heard("a33") == 1 and told[-1][0] == "check", (rd(33)["status"], told))

# ---- 4c. a send sala cannot find never turns up by waiting: told once, then left to the sender's own close
item(34); item(35)
close(34); told.clear(); state(MID[34], "unknown")
for _ in range(6):
    clock[0] += checks_svc.DELIVERED_AGAIN_S; tick()
check("4c a send sala cannot find is told once, however long it stays unknown", heard("a34") == checks_svc.DELIVERED_UNKNOWN_MAX == 1, told)
check("4c the notice says sala cannot find the message and that the sender closes the item", "cannot find" in told[0][3] and "close it yourself" in told[0][3] and "Give him the result again" not in told[0][3], told)
check("4c the item stays open and the count is kept", rd(34)["status"] == "open" and int((st()["items"].get("a34") or {}).get("told_n") or 0) == 1, st()["items"].get("a34"))
close(35); told.clear(); state(MID[35], "waiting")
for _ in range(6):
    clock[0] += checks_svc.DELIVERED_AGAIN_S; tick()
check("4c a real reply the person has not seen is still told up to the cap", heard("a35") == checks_svc.DELIVERED_AGAIN_MAX and "Give him the result again" in told[0][3], told)

# ---- 5. the existing checks
item(13, next="x", request=False); item(14, next="x", request=False)
_update_svc._update("a13", check="item_closed a14", sender="home-owner")
tick(); check("5 item_closed waits while the other is open", rd(13)["status"] == "open")
_wt_complete.stackshot_complete("a14", outcome="done", reason="finished", outcome_text="- Finished", sender="home-owner")
check("5 …and closes on the pass after it completes, as before", tick() == ["a13"] and rd(13)["metadata"].get("reason", "").startswith("done check passed: item_closed"), rd(13)["metadata"])
for bad in ("pr_merged stackshot#171", "lane box", "nothing x"):
    refused(f"5 {bad!r} is refused with the forms", lambda bad=bad: _update_svc._update("a15", check=bad, sender="home-owner"), "Refused: check", "pr_merged <owner>/<repo>#<n>")
check("5 the reason of a plain check close is as before (no delivered words)", "delivered" not in rd(13)["metadata"].get("reason", ""))

# ---- 5b. the real reader of sala's call, against a fake `sala` (never the real one)
argv_log = T / "sala-argv.log"
def fake_sala(body):
    p = T / "fake-sala"
    p.write_text("#!/bin/sh\nprintf '%s\\n' \"$*\" >> " + str(argv_log) + "\n" + body + "\n"); p.chmod(0o755); os.environ["STACKSHOT_SALA"] = str(p)
_anc._sr._dir = lambda: T                     # a fleet store is configured
fake_sala("""echo '{"m-0000000a": {"state": "drawn", "reply": "r1", "drawn_at": "2026-12-10T21:50:03+09:00"}, "m-0000000b": {"state": "waiting", "reply": null, "drawn_at": null}}'""")
got, err = REAL_DELIVERED("home-front", ["m-0000000a", "m-0000000b"])
check("5b the call is `sala chat delivered --session NAME --json <ids>` and its object is read per id", err == "" and got and got["m-0000000a"]["state"] == "drawn" and got["m-0000000b"]["state"] == "waiting"
      and argv_log.read_text().strip() == "chat delivered --session home-front --json m-0000000a m-0000000b", (got, err, argv_log.read_text()))
fake_sala("exit 2")
got, err = REAL_DELIVERED("home-front", ["m-0000000a"])
check("5b a wrong call (exit 2) is an error, never a state", got is None and "2" in err, (got, err))
fake_sala("echo not-json")
check("5b output that is not an object of the ids is an error", REAL_DELIVERED("home-front", ["m-0000000a"])[0] is None)
fake_sala("""echo '{"m-0000000c": {"state": "drawn"}}'""")
check("5b an answer that lacks an id asked is an error", REAL_DELIVERED("home-front", ["m-0000000a"])[0] is None)
n_calls = len(argv_log.read_text().splitlines())
check("5b more than 50 ids are refused before any call", REAL_DELIVERED("home-front", [f"m-{i:08x}" for i in range(51)])[0] is None and len(argv_log.read_text().splitlines()) == n_calls)
del os.environ["STACKSHOT_SALA"]

# ---- 6. the text
ctext = (pathlib.Path(STACK) / "stackshot/web/tools/text/complete.md").read_text()
check("6 complete.md says a request item stays open until the reply is drawn", "delivered" in ctext and "drawn" in ctext, ctext[:200])
close(16)
g = _wt_get.stackshot_get("a16")
check("6 get shows the check and what the pass last read", "check: the reply that carried the result is shown on the screen" in g and "home-front" not in g.split("check:",1)[1].split("\n",1)[0] and "closes the item" in g, g)
state(MID[16], "answered"); tick()
g = _wt_get.stackshot_get("a16")
check("6 …with the last state", "answered" in g, g)

# ---- 2b. a request item that was stored blocked (after, supplies) or parked (a wake date) when its mover closes it reads as outside, never blocked
from stackshot.tools import board_report as _board_report
from stackshot.core import retired_inputs as _retired
from stackshot.model import states as _states_m
for n, extra in ((34, {"state": "blocked", "after": ["a1"], "supplies": "what a1 gives"}), (35, {"state": "blocked", "after": ["a1"], "supplies": "what a1 gives", "wake": time.strftime("%Y-%m-%d", time.localtime(now0 + 5 * 86400))})):
    item(n, **extra)
    close(n)
    mn = rd(n)["metadata"]
    its = {f"a{k}": rd(k) for k in (1, 3, n)}
    flagged = [k for k, _ in _board_report.check_item(rd(n), f"a{n}", its, {}, now0)]
    check(f"2b item {n}: the held close drops the stored blocked state and its supplies", "state" not in mn and "supplies" not in mn, mn)
    check(f"2b item {n}: it reads as outside", _states_m.of(rd(n))[0] == "outside", _states_m.of(rd(n)))
    check(f"2b item {n}: the audit's mislabeled-state rule does not flag it", "mislabeled-state" not in flagged, flagged)
    check(f"2b item {n}: no audit rule flags it (arbitrary-hold included), its after, wake and hold fields as they stand", flagged == [], (flagged, {k: mn.get(k) for k in ("after", "wake", "hold")}))
    _update_svc._update(f"a{n}", next="team-back: nothing is left; the server closes this item once the reply is drawn", sender="team-back")
    check(f"2b item {n}: the closer's later update goes through and the check stays", rd(n)["metadata"].get("check") == f"delivered home-front {MID[n]}" and "state" not in rd(n)["metadata"], rd(n)["metadata"])
    for word in ("blocked", "parked"):
        check(f"2b item {n}: a call passing state={word} is refused before the tool runs (the input is retired)", bool(_retired.passed({"item_id": f"a{n}", "state": word, "sender": "team-back"})) and "state" in _retired.refusal({"item_id": f"a{n}", "state": word}), word)
    again = [k for k, _ in _board_report.check_item(rd(n), f"a{n}", {f"a{k}": rd(k) for k in (1, 3, n)}, {}, now0)]
    check(f"2b item {n}: after those refused calls the item is still unflagged and holds the check", again == [] and rd(n)["metadata"].get("check") == f"delivered home-front {MID[n]}" and "state" not in rd(n)["metadata"], (again, rd(n)["metadata"]))

# ---- 2c. the held close waits on the reply, not on a stored wait: no write is refused for a missing relay event or end it never had, and a clear_wait says where it ends
item(36); close(36)
before36 = json.dumps(rd(36), sort_keys=True)
refused("2c clear_wait on the held close says it is a hold on the reply and how it ends, not a missing wait_event", lambda: _update_svc._update("a36", clear_wait=True, sender="team-back"), "Refused", f"delivered home-front {MID[36]}", "complete")
try:
    _update_svc._update("a36", clear_wait=True, sender="team-back")
except ToolError as e:
    check("2c …and does not ask for a wait_event or an end the hold never had", "wait_event=<who or what>" not in str(e) and "has no end" not in str(e), str(e))
check("2c …nothing was written", json.dumps(rd(36), sort_keys=True) == before36, rd(36)["metadata"])
item(37); close(37)
try:
    _update_svc._update("a37", mover="home-stew", sender="team-back"); ok37 = True
except ToolError as e:
    ok37 = str(e)
check("2c a write that names the mover of the held close is not refused for a relay wait it never stored", ok37 is True, ok37)
check("2c the held close still holds the check", rd(37)["metadata"].get("check") == f"delivered home-front {MID[37]}" and rd(37)["status"] == "open", rd(37)["metadata"])
close(37)
check("2c the mover's second complete closes it at once", rd(37)["status"] == "completed" and rd(37)["metadata"].get("outcome") == "done", rd(37))

# ---- 2d. the board judges every write whole ([model] switchover): a request item that stores an anchor, event or relay wait is still held by its mover's close, never refused for the wait's input
from stackshot.core import config as _cfg_sw
_cfg_sw.CFG.setdefault("model", {})["switchover"] = True
MID.update({i: f"m-{i:08x}" for i in range(50, 56)})
for n, extra in ((50, {"wait_kind": "relay"}), (51, {"wait_kind": "anchor", "wait_anchor": "https://example.test/page"}), (52, {"wait_kind": "event"}), (53, {"wait_kind": "anchor", "wait_anchor": "https://example.test/page", "wait_event": "the page answers", "ask_by": "2026-12-30"})):
    item(n, **extra)
    try:
        out = close(n); err = ""
    except ToolError as e:
        out, err = "", str(e)
    mn = rd(n)["metadata"]
    check(f"2d item {n} ({extra['wait_kind']} wait stored): the close is held, not refused for the wait's input", not err and rd(n)["status"] == "open" and mn.get("check") == f"delivered home-front {MID[n]}", err or mn)
    check(f"2d item {n}: the held close stores no wait (the reply is what it waits on)", not any(k in mn for k in ("wait_kind", "wait_anchor", "wait_event", "ask_by")), mn)
    check(f"2d item {n}: the reply says the stored wait was dropped", "wait" in out and "dropped" in out, out)
    if not err:
        close(n)
        check(f"2d item {n}: the mover's second complete closes it", rd(n)["status"] == "completed", rd(n)["status"])
_cfg_sw.CFG["model"]["switchover"] = False

# ---- 7. a check the pass cannot read, for good, is told to the mover (check-unread): the shape of a request item whose send is older than the part of the transcript sala reads
from stackshot.audit import audit_checks as AC
from stackshot.audit import audit_run as AR
ROLES = {"team-back": {"role": "background"}, "home-front": {"role": "front"}}
def env7(): return AR.Env(roles=ROLES, fallback=lambda p: "home-front", builder=lambda p: "team-back", page_of=lambda p: ("", None), deliver=lambda to, text, fyi=False: (True, "ok"), sessions=lambda: None)
def unread(*ids):
    fs, _ = AC.filing_findings({f"a{i}": rd(i) for i in ids}, {}, clock[0], env7())
    return sorted(f["id"].split("#")[-1] for f in fs if f["category"] == "check-unread"), [f for f in fs if f["category"] == "check-unread"]
MID.update({i: f"m-{i:08x}" for i in range(40, 45)})
for i in (40, 41, 42): item(i)
item(43, check="frobnicate x.service")             # a kind the server does not know
close(40); close(41); close(42)
state(MID[41], "waiting"); state(MID[42], "unknown")
SALA.pop(MID[40], None)                              # sala finds no such send: unknown for good
tick(3)
check("7 inside the first minutes an unread check is not yet a finding (a blip is not one)", unread(40, 43)[0] == [], st()["items"].get("a40"))
tick(12)
rec40 = st()["items"].get("a40") or {}
check("7 the pass records the stretch of an unknown reading: why, since when, how many passes", rec40.get("n", 0) >= 12 and rec40.get("since") and "transcript" in str(rec40.get("unread")), rec40)
ids, fs7 = unread(40, 41, 42, 43)
check("7 an item whose delivered check reads unknown for good is a check-unread finding to its mover; a waiting one is none", "40" in ids and "41" not in ids, (ids, rec40))
check("7 an unknown kind of check is one too, with the server's own words as the reason", "43" in ids and "not a check the server knows" in next((f["detail"] for f in fs7 if f["id"].endswith("43")), ""), fs7)
f40 = next((f for f in fs7 if f["id"].endswith("40")), {})
check("7 the finding says in plain words which check, for how long and why, and goes to the mover", f40.get("mover") == "team-back" and "delivered" in f40.get("detail", "") and "minutes" in f40.get("detail", "") and "transcript" in f40.get("detail", "") and f40.get("fix"), f40)
check("7 check-unread asks nothing of the person and is a filing check", "check-unread" in AC.CHECKS_FILING and not AC.needs_person("check-unread") and AC.FIX.get("check-unread"), None)
SALA["down"] = True
tick(12)
check("7 a sala that cannot be read for a stretch is a finding with its own error as the reason", "41" in unread(41)[0] and "sala did not answer" in unread(41)[1][0]["detail"], st()["items"].get("a41"))
SALA["down"] = False
tick(1)
check("7 a pass that reads again ends the stretch: the record drops it and the finding goes", "unread" not in (st()["items"].get("a41") or {}) and unread(41)[0] == [], st()["items"].get("a41"))
SALA["down"] = True; tick(12)
first = (st()["items"].get("a41") or {}).get("since")
SALA["down"] = False; tick(1); SALA["down"] = True; tick(12)
check("7 the next unreadable stretch starts afresh", first and (st()["items"].get("a41") or {}).get("since", 0) > first, (first, st()["items"].get("a41")))
SALA["down"] = False
state(MID[42], "drawn", "2026-12-10T21:50:03+09:00"); tick()
check("7 a drawn reply still closes it, as before", rd(42)["status"] == "completed", rd(42)["status"])

if fails:
    print(f"{len(fails)} of {len(ran)} checks failed"); sys.exit(1)
from stackshot.waits import handoff as _ho
check("6 the hand-off clock reads the held close as the work taken", bool(_ho.started({"status": "open", "metadata": {"next": "x"}}, {"status": "open", "metadata": {"delivered": {"at": 1}, "check": "delivered a m-00000001"}}))
      and not _ho.started({"status": "open", "metadata": {"next": "x"}}, {"status": "open", "metadata": {"next": "y"}}), None)
print(f"all {len(ran)} checks passed")
