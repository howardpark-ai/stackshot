"""Scenario test for what a message that names an item does to the item's needs (the server's naming of a background agent on a handover) — fixture data, no live store, no network, no server
process (the server module is imported and called in-process, on a temporary config; the pages are fixture files in a temporary directory; the push to a session is faked).

A message to a background agent that names an open item names the agent in the item's needs (the reply says so). It must never leave the item with two movers: an item has one mover, a second session in
needs is refused by the model guards (`needs names more than one mover`) on the next write of the mover, and the mover would have to reset needs by hand. A background agent of the item's own project is never
counted as a second mover by the guards, so it is still named; any other agent is named only when no other session that the guards count already moves the item (and never beside decision). When the agent is
not named the reply says why in one line and says how to hand the item over (update, mover=<agent>), and the item is exactly as it was.

Covers: the trap as it was found (the mover is another project's background agent, or a front agent, and the message goes to a third agent: the mover's next write is refused after the naming and passes now); an
item with no session in needs and the project's own background agents, named as before, with the mover's next write passing; the decision case; `[model] one_mover = false`; an agent already named, a closed item,
a listed never_named agent and a message that names no item (no line, as before); a message that names two items (one named, one not); the SendMessage route (POST /client/handover) and the message tool
(`_message`) carrying the same line; a waiting item; the way the line points (update, mover=<agent>) working; the tool text saying it.

    tests/run-suite message_naming        → exit 0 / 1"""
import contextlib, datetime, io, json, os, re, sys, pathlib, logging, threading, time
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _stored_roles
import _stored_roles
tmp = _scratch.mkdtemp(prefix="msgnamingtest-"); T = pathlib.Path(tmp)
toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = ""', f'session_links = "{tmp}/sala"', 1); assert f'session_links = "{tmp}/sala"' in toml   # the fixture registry, never the host's sala store
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
toml = _instance.set_person(toml)
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
for d in ("store/a", "fleet/a", "sala/a", "brain/projects", "secrets", "state"): (T / d).mkdir(parents=True)
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
SEEN = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
(T / "store/next-id").write_text("900"); (T / "store/anchors.json").write_text("{}")

def uid(n): return f"00000000-0000-4000-8000-{n:012d}"
NAMES = {"build": "home-sparrow-builder", "notes": "home-sparrow-notes", "main": "home-sparrow-main", "bbuild": "home-beta-builder", "bmain": "home-beta-main", "gbuild": "home-gamma-builder", "dbg": "home-delta-builder"}
S = {k: uid(101 + i) for i, k in enumerate(NAMES)}
PROJ = {"build": "projects/alpha", "notes": "projects/alpha", "main": "projects/alpha", "bbuild": "projects/beta", "bmain": "projects/beta", "gbuild": "projects/gamma", "dbg": "projects/delta"}
def row(key):
    return {"id": S[key], "name": NAMES[key], "aliases": [], "project": None, "project_key": PROJ[key], "role": None, "lane": "max", "model": "opus", "effort": "medium", "pane": NAMES[key],
            "cwd": "/work", "state": "live", "created": "2026-10-21T21:00:00Z", "retired_at": None, "transcripts": [{"id": uid(300 + i), "machine": "a", "at": "2026-10-21T21:00:00Z", "why": "import"} for i in [list(NAMES).index(key)]]}
(T / "sala/a/session-registry.json").write_text(json.dumps({"schema": 1, "machine": "a", "written": "2026-10-22T07:00:00Z", "sessions": {S[k]: row(k) for k in NAMES}}), encoding="utf-8")
(T / "fleet/a/sessions.json").write_text(json.dumps({S[k]: {"name": NAMES[k], "machine": "a", "url": "", "seen": SEEN} for k in NAMES}))      # the heartbeat: every session is live, so the message tool delivers
def page(rel, front):
    q = T / "brain" / rel; q.parent.mkdir(parents=True, exist_ok=True); q.write_text("---\n" + front + "\n---\n\n# x\n", encoding="utf-8"); os.utime(q, (time.time() - 8 * 3600, time.time() - 8 * 3600))
page("projects/alpha.md", "type: project\ntitle: Alpha\ndisplay-name: home-sparrow\nagents:\n  home-sparrow-main: talks to Oliver\n  background:\n    home-sparrow-builder: builds\n    home-sparrow-notes: keeps the notes\nstatus: active")
page("projects/beta.md", "type: project\ntitle: Beta\ndisplay-name: home-beta\nagents:\n  home-beta-main: talks to Oliver\n  background:\n    home-beta-builder: builds\nstatus: active")
page("projects/gamma.md", "type: project\ntitle: Gamma\ndisplay-name: home-gamma\nagents:\n  home-gamma-main: talks to Oliver\n  background:\n    home-gamma-builder: builds\nstatus: active")
page("projects/delta.md", "type: project\ntitle: Delta\ndisplay-name: home-delta\nagents:\n  home-delta-main: talks to Oliver\n  background:\n    home-delta-builder: builds\nstatus: active")
sys.path.insert(0, STACK); logging.disable(logging.INFO)
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))

from stackshot.projects import pages as p
_stored_roles.follow(p, T / "store", T / "brain")
p.cmd_registry(quiet=True)
from stackshot.fleet import sessions_registry as sr
sr.TTL = 0
from stackshot.web import server; from stackshot.fleet import client
from stackshot.web.routes import client_api as _rt_client
from stackshot.service import messaging as _messaging
from stackshot.service import agent_names as _agent_names
from stackshot.service import update as _update_svc
import subprocess
from stackshot.core import config as _cfg
from stackshot.web import publish as _web_publish
from stackshot.web.tools import message as _wt_message
_web_publish._publish = lambda: None
pushed = []                           # every push to a session the server would make: [to, note]
_orig_run = subprocess.run
def _fake_run(cmd, *a, **kw):
    if isinstance(cmd, list) and any(str(x).endswith("push.py") for x in cmd):
        pushed.append(list(cmd)[-2:]); return subprocess.CompletedProcess(cmd, 0, "delivered\n", "")
    return _orig_run(cmd, *a, **kw)
subprocess.run = _fake_run
def settle():
    for t in threading.enumerate():
        if t is not threading.current_thread() and t.daemon and t.is_alive(): t.join(3)

now0 = time.time(); DAY = 86400.0
def day(n): return (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=n)).strftime("%Y-%m-%d")
BUILD, NOTES, MAIN, BBUILD, GBUILD, DBUILD = (NAMES[k] for k in ("build", "notes", "main", "bbuild", "gbuild", "dbg"))
def item(i, status="open", project="projects/alpha", **meta):
    su = now0 - 10 * DAY
    base = {"owner": S["main"], "project": project, "next": f"{BUILD}: do the thing"}
    base.update(meta)
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item {i}", "description": "- A thing\n- It lives here\n- Done when done", "status": status,
                                                    "updated": su, "state_updated": su, "confirmed": su, "metadata": base}))
def mt(i): return json.loads((T / f"store/a/{i}.json").read_text())["metadata"]
def needs(i):
    """The names in the item's needs as the board shows them (the store keeps a session by its id)."""
    v = mt(i).get("needs")
    return [x if x in ("decision", "external") else sr._session_label(x) for x in v] if isinstance(v, list) else v
def set_cfg(**kw): _cfg.CFG["model"] = {"rebullet_machines": ["box-a"], **kw}      # the example-owner instance lists box-a (tests/_instance.py); a suite that sets [model] whole keeps it
set_cfg()
def send(to, text, sender=MAIN): return _agent_names._name_on_handover(to, text, sender)
def write_ok(i, sender, **kw):
    """The mover's next write on the item: (True, "") when it lands, (False, the refusal) when it is refused."""
    try:
        _update_svc._update(f"a{i}", sender=sender, **kw); return True, ""
    except Exception as e:  # noqa: BLE001
        return False, str(e)
REFUSAL = "needs names more than one mover"

# ---- 1. the trap as it was found: the mover is not a background agent of the item's project, and the message goes to another background agent
item(1, needs=[BBUILD])                       # an item of alpha that another project's background agent moves
out = send(GBUILD, "a1 is yours: build it")
check("1 another project's background agent moves the item, a message to a third agent that names it: the third is not named, and the item is as it was", needs(1) == [BBUILD] and "named" not in out.split("did not")[0], (needs(1), out))
check("1 …the reply says so in one line: who moves the item, why, and the way to hand it over", out.startswith(f"\n(did not name {GBUILD} in a1's needs: {BBUILD} already moves it, and an item has one mover") and f"update(mover={GBUILD})" in out and out.count("\n") == 1, out)
ok, why = write_ok(1, BBUILD, wake=day(3))
check("1 …and the mover's next write passes (it was refused with 'needs names more than one mover' once the third agent was named)", ok, why)
check("1 …the needs are still the mover alone after that write", needs(1) == [BBUILD], needs(1))

item(2, needs=[MAIN])                         # a front agent moves it
out = send(BBUILD, "please take a2")
check("2 a front agent moves the item: a message to another project's background agent names nobody", needs(2) == [MAIN] and "did not name" in out, (needs(2), out))
ok, why = write_ok(2, MAIN, wake=day(3))
check("2 …the front agent's next write passes", ok, why)

item(3, needs=[MAIN, BBUILD])                 # a second mover already stored (an older item): the one more agent is refused the same way
out = send(GBUILD, "a3: go")
check("3 an item that already names two movers is not given a third", needs(3) == [MAIN, BBUILD] and "did not name" in out, (needs(3), out))

item(4, needs=[MAIN, BBUILD])                 # an item that already holds two movers still takes the project's own background agent (the guards never count it)
out = send(NOTES, "a4: the notes")
check("4 an item that already holds two movers: a background agent of its project is still named (it changes nothing the guards count)", needs(4) == [MAIN, BBUILD, NOTES] and "(named " in out, (needs(4), out))
item(5, needs=[], mover=MAIN)                 # a stored mover, nothing in needs
out = send(GBUILD, "a5 is yours: build it")
check("5 a stored mover with nothing in needs: another project's background agent is not named (the stored mover moves it)", not needs(5) and f"{MAIN} already moves it" in out and "did not name" in out, (needs(5), out))
item(6, needs=[], mover=S["main"])            # the same, stored by its id
out = send(GBUILD, "a6 is yours: build it")
check("6 …a stored mover kept by its id reads the same, by its name", not needs(6) and f"{MAIN} already moves it" in out, (needs(6), out))
item(7, needs=[], mover=BUILD)                # a stored mover that is the project's own background agent is no clash
out = send(GBUILD, "a7 is yours: build it")
check("7 a stored mover that is a background agent of the project: another project's agent is named, as before", needs(7) == [GBUILD] and "(named " in out, (needs(7), out))
item(8, needs=[], mover=MAIN)
out = send(NOTES, "a8: the notes")
check("8 a stored mover and a background agent of the item's project: named", needs(8) == [NOTES] and "(named " in out, (needs(8), out))

# ---- 2. the cases that still name, as before
item(10, needs=[])                            # no session in needs (the project's builder moves it by default), a message to the project's own background agent
out = send(NOTES, "a10 is yours: write the notes")
check("10 no session in needs, a message to a background agent of the project: named, as before, with the reply line", needs(10) == [NOTES] and out.startswith(f"\n(named {NOTES} in a10's needs: handover message from {MAIN}"), (needs(10), out))
check("10 …the mover's write passes", write_ok(10, NOTES, wake=day(3))[0])
item(11, needs=[BUILD])
out = send(NOTES, "a11: and the notes")
check("11 the builder moves it: a message to the project's other background agent names it too (two background agents of a project are no second mover)", needs(11) == [BUILD, NOTES] and "(named " in out, (needs(11), out))
check("11 …and the builder's next write passes", write_ok(11, BUILD, wake=day(3))[0])
item(12, needs=[BBUILD])
out = send(NOTES, "a12: the notes")
check("12 another project's background agent moves it: a message to a background agent of the item's project still names it (the guards never count it as a second mover)", needs(12) == [BBUILD, NOTES] and "(named " in out, (needs(12), out))
check("12 …and the mover's next write passes", write_ok(12, BBUILD, wake=day(3))[0])
item(13, needs=[])
out = send(GBUILD, "a13: take it")
check("13 no session in needs: another project's background agent that is handed the item is named, the one mover (the way a hand-over to it always worked)", needs(13) == [GBUILD] and "(named " in out, (needs(13), out))
check("13 …and its next write passes", write_ok(13, GBUILD, wake=day(3))[0])

# ---- 3. decision
ASK = "Decide: ship it · Recommend: yes · Stakes: low · By: no date"
item(20, needs=["decision"], ask=ASK)
out = send(GBUILD, "a20: heads up")
check("20 on his call (needs decision): another project's background agent is not named beside it (decision plus a session is a second mover)", needs(20) == ["decision"] and "did not name" in out and "needs decision" in out, (needs(20), out))
item(21, needs=["decision"], ask=ASK)
out = send(NOTES, "a21: heads up")
check("21 on his call: a background agent of the item's project is not named beside it either (a member's open decision keeps the item on his move)", needs(21) == ["decision"] and "did not name" in out and "needs decision" in out, (needs(21), out))
check("21 …and a later write by a front agent passes", write_ok(21, MAIN, wake=day(3))[0])

# ---- 3b. a message that only informs hands nothing over; a member's open decision is never joined by a naming (the case as it was found: "this is a false positive, no reply needed" naming a decision item)
from stackshot.core import members as _members
HIM = _members.first_name()
item(110, needs=["decision"], mover=HIM, ask=ASK)           # on a member's move: needs decision, the mover a member
settle(); pushed.clear()
out = _messaging._message(NOTES, "a110 is a false positive, no reply needed", MAIN)
check("110 a message that says no reply is needed and names a decision item: needs and mover are as they were", out.startswith("delivered") and needs(110) == ["decision"] and mt(110).get("mover") == HIM and "named" not in out, (out, needs(110), mt(110).get("mover")))
item(111, needs=["decision"], mover=HIM, ask=ASK)
out = _messaging._message(NOTES, "a111: take this one", MAIN)
check("111 even a message that does hand work over names nobody beside a member's open decision (the item's own project's agent included)", out.startswith("delivered") and needs(111) == ["decision"] and mt(111).get("mover") == HIM and "did not name" in out and "needs decision" in out, (out, needs(111)))
item(112, needs=[], mover=MAIN)                             # a session moves it, no decision: the existing refusal of a second mover stands
out = _messaging._message(GBUILD, "a112 is a false positive, no reply needed", MAIN)
check("112 a session moves the item, no decision, a note that needs no reply: nobody is named", out.startswith("delivered") and not needs(112) and "named" not in out.replace("did not name", ""), (out, needs(112)))
item(113, needs=[])                                         # the same note to an item no session holds: before the fix it named the agent
out = _messaging._message(NOTES, "a113 is merged, FYI", MAIN)
check("113 a note (FYI as its own statement, nothing asked) to an item with no session in needs names nobody", out.startswith("delivered") and not needs(113) and "named" not in out, (out, needs(113)))
item(114, needs=[])
out = _messaging._message(NOTES, "a114: please check the export, no reply needed", MAIN)
check("114 a request that ends in 'no reply needed' still hands the item over", out.startswith("delivered") and needs(114) == [NOTES] and "(named " in out, (out, needs(114)))
item(115, needs=[])
out = _messaging._message(NOTES, "a115: please check the export", MAIN, fyi=True)
check("115 sent with fyi=true, a message names nobody", not needs(115) and "named" not in out.replace("held for", ""), (out, needs(115)))
item(116, needs=[])
out = _messaging._message(NOTES, "a116: please check the export", MAIN)
check("116 control: the same request without the note phrase hands the item over", out.startswith("delivered") and needs(116) == [NOTES], (out, needs(116)))
item(117, needs=[])
st, res = _rt_client._client_post("testbox", "handover", {"to": NOTES, "text": "a117 is a false positive, no reply needed", "sender": MAIN})
check("117 the SendMessage route reads a note the same way: nothing named", st == 200 and res["result"] == "" and not needs(117), (st, res, needs(117)))

# ---- 3c. Korean and mixed texts: an English note phrase never hides a Korean ask; a Korean note alone still informs
KO = [("FYI \uc774 \ube4c\ub4dc\uac00 \uae68\uc84c\uc73c\ub2c8 \uace0\uccd0 \uc8fc\uc138\uc694", False), ("FYI, \ud655\uc778 \ubd80\ud0c1\ub4dc\ub9bd\ub2c8\ub2e4 {g}", False), ("FYI {g} \uc218\uc815 \ubc14\ub78d\ub2c8\ub2e4", False), ("no action needed, \ubc30\ud3ec\uac00 \uc2e4\ud328\ud588\uc2b5\ub2c8\ub2e4 {g}", False),
      ("FYI \uc624\ub958\uac00 \ub0ac\uc2b5\ub2c8\ub2e4 {g}", False), ("{g}: \uc694\uccad\ub4dc\ub9bd\ub2c8\ub2e4, FYI", False), ("FYI {g} \ub9c9\ud614\uc2b5\ub2c8\ub2e4", False), ("FYI {g} \uc751\ub2f5\uc744 \uae30\ub2e4\ub9ac\ub294 \uc911\uc785\ub2c8\ub2e4", False),
      ("\ubc30\ud3ec \uc644\ub8cc. FYI", True), ("\ud68c\uc2e0 \ubd88\ud544\uc694", True), ("no action needed", True), ("\ucc38\uace0\ub9cc \ud558\uc138\uc694", True)]
for k, (txt, want) in enumerate(KO):
    t = txt.replace("{g}", "a120")
    check(f"120.{k} only-informs {t!r} is {want}", _messaging._only_informs(t) is want, (t, _messaging._only_informs(t)))
item(121, needs=[])
out = _messaging._message(NOTES, "a121: FYI \ud655\uc778 \ubd80\ud0c1\ub4dc\ub9bd\ub2c8\ub2e4", MAIN)
check("121 a Korean ask after FYI hands the item over", needs(121) == [NOTES] and "(named " in out, (out, needs(121)))
item(122, needs=[])
out = _messaging._message(NOTES, "a122 \ud68c\uc2e0 \ubd88\ud544\uc694", MAIN)
check("122 a Korean note alone names nobody", not needs(122) and "named" not in out, (out, needs(122)))

# ---- 4. the switch
set_cfg(one_mover=False)
item(30, needs=[BBUILD])
out = send(GBUILD, "a30: go")
check("30 [model] one_mover = false: the guards allow two movers, so the agent is named", needs(30) == [BBUILD, GBUILD] and "(named " in out, (needs(30), out))
item(31, needs=[BBUILD])
set_cfg(guards=False)
out = send(GBUILD, "a31: go")
check("31 [model] guards = false: nothing refuses two movers, so the agent is named", needs(31) == [BBUILD, GBUILD] and "(named " in out, (needs(31), out))
set_cfg()
item(32, needs=[S["bbuild"]])                 # the store keeps a session in needs by its id: the line shows its name
out = send(GBUILD, "a32: go")
check("32 a mover stored by its id: the line names it by its name, and the item is as it was", f"{BBUILD} already moves it" in out and needs(32) == [BBUILD] and mt(32)["needs"] == [S["bbuild"]], (out, mt(32)))

# ---- 5. no line where there was none
item(40, needs=[BBUILD, NOTES])
check("40 an agent already named: no line, as before", send(NOTES, "a40 again") == "" and needs(40) == [BBUILD, NOTES])
item(41, status="completed", needs=[BBUILD])
check("41 a closed item: no line, as before", send(GBUILD, "a41 is done") == "" and needs(41) == [BBUILD])
item(42, needs=[BBUILD])
_cfg.CFG.setdefault("pilot", {})["never_named"] = [GBUILD]
check("42 an agent listed in [pilot] never_named: no line, nothing named", send(GBUILD, "a42: release please") == "" and needs(42) == [BBUILD])
_cfg.CFG["pilot"]["never_named"] = []
check("43 a message that names no item: no line", send(GBUILD, "just words, no id here") == "")
check("44 an id in backticks names nothing: no line", send(GBUILD, "see `a42` for context") == "" and needs(42) == [BBUILD])
check("45 a front agent as the recipient: nothing (only background agents are named)", send(MAIN, "a42 is yours", sender=GBUILD) == "" and needs(42) == [BBUILD])

# ---- 6. two items in one message: one is named, one is not, and the reply says both
item(50, needs=[]); item(51, needs=[BBUILD])
out = send(GBUILD, "a50 and a51 are yours")
check("50 a message that names two items names the agent on the one it can and says so about the other", needs(50) == [GBUILD] and needs(51) == [BBUILD] and "(named " in out and "did not name" in out and "a51" in out and "a50's needs" in out, (needs(50), needs(51), out))

# ---- 7. a waiting item
item(60, needs=[BBUILD], wait_kind="time", wake=day(5), wait_basis="the soak ends " + day(5))
out = send(GBUILD, "a60: look at it")
check("60 a waiting item with a mover in needs is not given a second one", needs(60) == [BBUILD] and "did not name" in out, (needs(60), out))
ok, why = write_ok(60, BBUILD, next=f"{BBUILD}: check the soak")
check("60 …and the mover's write on it passes", ok, why)

# ---- 8. the other routes carry the same line
item(70, needs=[BBUILD])
st, res = _rt_client._client_post("testbox", "handover", {"to": GBUILD, "text": "a70: from SendMessage", "sender": MAIN})
check("70 the SendMessage route (POST /client/handover): the same line, nothing named", st == 200 and "did not name" in res["result"] and f"update(mover={GBUILD})" in res["result"] and needs(70) == [BBUILD], (st, res, needs(70)))
item(71, needs=[])
st, res = _rt_client._client_post("testbox", "handover", {"to": GBUILD, "text": "a71: from SendMessage", "sender": MAIN})
check("71 …and where it can name, the line it always had", st == 200 and res["result"].startswith(f"(named {GBUILD} in a71's needs: handover message from {MAIN} (SendMessage on testbox))") and needs(71) == [GBUILD], (st, res))
item(72, needs=[BBUILD])
settle(); pushed.clear()
out = _messaging._message(GBUILD, "a72: build the export", MAIN)
check("72 the message tool: delivered, and the reply ends with the line", out.startswith("delivered") and "did not name" in out and needs(72) == [BBUILD] and len([x for x in pushed if x[0] == GBUILD and "a72: build" in x[1]]) == 1, (out, needs(72), pushed))
item(73, needs=[])
out = _messaging._message(GBUILD, "a73: build the export", MAIN)
check("73 the message tool where it names: the reply says named, as before", out.startswith("delivered") and f"(named {GBUILD} in a73's needs" in out and needs(73) == [GBUILD], (out, needs(73)))

# ---- 9. the way the line points works: the sender hands the item over with update(mover=<agent>)
item(80, needs=[BBUILD])
send(GBUILD, "a80 is yours")
r = _update_svc._update("a80", sender=MAIN, mover=GBUILD, needs=[GBUILD], next=f"{GBUILD}: build it", clear_next=True)
check("80 …handing the item over by update(mover=…) works, and the item is the new mover's alone", "Refused" not in str(r) and needs(80) == [GBUILD], (r, needs(80)))

# ---- 9b. a stored mover that is the agent being named, or the legacy word `none`, is no second mover
item(100, needs=[], mover=GBUILD)             # the stored mover is the agent the message goes to
out = send(GBUILD, "a100 is yours: build it")
check("100 the stored mover is the agent being named: it is named, with no \"already moves it\" line", needs(100) == [GBUILD] and "(named " in out and "did not name" not in out, (needs(100), out))
item(101, needs=[], mover=S["gbuild"])        # the same, stored by its id
out = send(GBUILD, "a101 is yours: build it")
check("101 the stored mover is the agent being named, stored by its id: named", needs(101) == [GBUILD] and "did not name" not in out, (needs(101), out))
item(102, needs=[], mover="none")             # the legacy literal: nobody moves it
out = send(GBUILD, "a102 is yours: build it")
check("102 a stored mover of the legacy word `none` is nobody: the agent is named", needs(102) == [GBUILD] and "did not name" not in out and "none already moves" not in out, (needs(102), out))
item(103, needs=[], mover=MAIN)               # control: another session stored as the mover still declines
out = send(GBUILD, "a103 is yours: build it")
check("103 control: another session stored as the mover still declines", not needs(103) and f"{MAIN} already moves it" in out, (needs(103), out))

# ---- 9d. a message that only mentions items names nobody; one that hands them over names the agent
for i in (140, 141, 142, 143):
    item(i, needs=[BBUILD])
said = send(NOTES, "For a140, the step that lists misfiled projects: I read the open items. Please cover the closed ones.\n"
                    "Moves over:\n- a141 (open a folder from a link). I judged it by its title only.\n"
                    "Stays:\n- the rest (a142, a143).\n- a140, which was moved here on purpose.\nTell me if a142 shows the same fault.")
check("140 a message that only mentions items changes nobody's needs, and the reply says they were not handed over",
      said == '\n(mentioned, not handed over: a140, a141, a142, a143; to hand one over, write "a140 is yours")' and all(needs(i) == [BBUILD] for i in (140, 141, 142, 143)), (said, [needs(i) for i in (140, 141, 142, 143)]))
for i, text in ((144, "{g}: the design is done, build the export"), (145, "Two things.\n- {g} (export): build it"), (146, "The draft is ready, {g} is yours now."),
                (147, "please take {g}"), (148, "Done on my side. Take over {g} from here."), (149, "**{g}**: build it"), (153, "Build job, {g}, from the plan.")):
    item(i, needs=[BBUILD])
    said = send(NOTES, text.format(g=f"a{i}"))
    check(f"{i} a hand-off names the agent: {text!r}", f"(named {NOTES} in a{i}'s needs" in said and needs(i) == [BBUILD, NOTES], (said, needs(i)))
for i in (150, 151, 152):
    item(i, needs=[BBUILD])
send(NOTES, "a150, a151 and a152: build them")
check("150 a list that opens a line hands over every item in it", all(needs(i) == [BBUILD, NOTES] for i in (150, 151, 152)), [needs(i) for i in (150, 151, 152)])

# ---- 9e. the other shapes a hand-over is written in; what only looks like one; and the reply to a mention
LINK = "https://board.example/alpha/items/"
def fresh(i, **kw): item(i, **{"needs": [BBUILD], **kw})
shapes = ("Job from home-sparrow-main for a{g} (export): build it", "Job for a{g}", "New item for you: a{g}", "New job for you: a{g}, from the plan.", "a{g} is new and yours.",
          "a{g} is back with you.", "Please build a{g}.", "Can you fix a{g} today?", "Could you review a{g} when you can", "can you take a{g}", "could you pick up a{g} next",
          "Please review a{g} when the run ends", "Build a{g}.", "Fix a{g}: the export drops a row.", "Done here. Review a{g}.", "a{g}, your step", "Your item is a{g}.",
          "> a{g}: build it", "## a{g}: the export", "1. a{g}: build it", "> - **a{g}**: build it",
          "[the export](" + LINK + "a{g}): build it", "[the export](" + LINK + "a{g}) is yours", "Please fix [the export](" + LINK + "a{g}).")
for n, text in enumerate(shapes):
    g = 200 + n; fresh(g)
    said = send(NOTES, text.format(g=g))
    check(f"{g} a hand-off names the agent: {text!r}", f"(named {NOTES} in a{g}'s needs" in said and "not handed over" not in said and needs(g) == [BBUILD, NOTES], (said, needs(g)))
looks = ("do not take a{g}", "Do not build a{g}.", "Please don't fix a{g}.", "Build a{g} passed earlier and nothing is asked.", "The job for a{g} is done.", "I cannot build a{g} here.",
         "a{g} is not yours.", "No new job for you: a{g} went elsewhere.", "See [the export](" + LINK + "a{g}) for the numbers.")
for n, text in enumerate(looks):
    g = 240 + n; fresh(g)
    said = send(NOTES, text.format(g=g))
    check(f"{g} no hand-off, and the reply says so: {text!r}", said == f'\n(mentioned, not handed over: a{g}; to hand one over, write "a{g} is yours")' and needs(g) == [BBUILD], (said, needs(g)))

MISS = '(mentioned, not handed over: a260; to hand one over, write "a260 is yours")'
fresh(260); fresh(261); fresh(262, needs=[NOTES]); item(263, status="completed", needs=[BBUILD])
check("260 backticked and quoted ids: no line", send(NOTES, 'Does `a260` need the export? The log says "a261".') == "")
said = send(NOTES, "a261 is yours. It builds on a260.")
check("261 something named, another mentioned: the naming line alone", "named" in said and "not handed over" not in said and needs(261) == [BBUILD, NOTES] and needs(260) == [BBUILD], said)
check("262 an item that already names the agent, and a closed one: no line", send(NOTES, "Does a262 build on a263?") == "")
check("263 a front agent is never named: no line", send(MAIN, "Does a260 need the export?", NOTES) == "")
_cfg.CFG.setdefault("pilot", {})["never_named"] = [NOTES]
check("264 an agent listed in [pilot] never_named: no line", send(NOTES, "Does a260 need the export?") == "")
_cfg.CFG["pilot"]["never_named"] = []
out = _messaging._message(NOTES, "Does a260 need the export?", MAIN)
check("265 the message tool's reply carries the line", "delivered" in out and "\n" + MISS in out and needs(260) == [BBUILD], out)
out = _messaging._message(NOTES, "a260 is merged, FYI", MAIN)
check("266 a note that only informs: no line", "not handed over" not in out, out)
st, res = _rt_client._client_post("testbox", "handover", {"to": NOTES, "text": "Does a260 need the export?", "sender": MAIN})
check("267 the SendMessage route returns the line", st == 200 and res["result"] == MISS, (st, res))
_post = client.post
client.post = lambda what, body, **kw: _rt_client._client_post("testbox", what, body)
heard, _stdin = io.StringIO(), sys.stdin
sys.stdin = io.StringIO(json.dumps({"tool_name": "SendMessage", "session_id": S["main"], "tool_input": {"to": NOTES, "message": "Does a260 need the export?"}}))
try:
    with contextlib.redirect_stdout(heard): p.cmd_touch()
finally:
    sys.stdin, client.post = _stdin, _post
check("268 the SendMessage hook gives the sender the line", "[stackshot] " + MISS in (json.loads(heard.getvalue() or "{}").get("hookSpecificOutput") or {}).get("additionalContext", ""), heard.getvalue())

# ---- 9f. the reply offers "<id> is yours" only where those words would name the agent
item(270, needs=["decision"], mover=HIM, ask="Which one?")
fresh(271)
check("270 an item that waits on a decision: no line", send(NOTES, "Does a270 need the export?") == "")
check("271 an item another mover holds: no line", send(GBUILD, "Does a271 need the export?") == "")
item(272, needs=[])
said = send(GBUILD, "Do a270, a271 and a272 share it?")
check("272 only the items the wording would hand over are listed", said == '\n(mentioned, not handed over: a272; to hand one over, write "a272 is yours")', said)

# ---- 9g. a long text built to make the hand-over patterns backtrack is read in linear time, and the SendMessage route reads no more than the hook sends
fresh(280)
for name, text in (("list markers", "- " * 20000 + "a280"), ("ids on one line", "see a280 " * 5000), ("sentence marks", ". " * 20000 + "a280 " * 2000),
                   ("spaces after an id", "a280" + " " * 40000 + "x"), ("asterisks and spaces", "please ** " * 4000 + "a280")):
    began = time.monotonic()
    _agent_names._handed_refs(text)
    took = time.monotonic() - began
    check(f"280 a long text ({name}) is scanned quickly", took < 3.0, took)
began = time.monotonic()
st, res = _rt_client._client_post("testbox", "handover", {"to": NOTES, "text": "x " * 3000 + "\na280 is yours", "sender": MAIN})
check("281 the SendMessage route reads the first 4000 characters only", st == 200 and res["result"] == "" and needs(280) == [BBUILD] and time.monotonic() - began < 3.0, (st, res, needs(280)))

# ---- 9h. a cut at the limit never leaves part of an id, which would read as another item's
def cut_at(tail):      # a text whose first 4000 characters end with `tail`
    return ("x " * 2000)[:4000 - len(tail)] + tail
fresh(283)
long = cut_at("\nplease take a283") + "0 when you can"
for n, how, text in ((282, "longer than the limit", long), (283, "cut by an older hook", long[:4000])):
    st, res = _rt_client._client_post("testbox", "handover", {"to": NOTES, "text": text, "sender": MAIN})
    check(f"{n} the SendMessage route, a text {how}: the half of an id at the cut names nothing", st == 200 and res["result"] == "" and needs(283) == [BBUILD], (st, res, needs(283)))
sent = []
client.post = lambda what, body, **kw: (sent.append(body["text"]), (200, {"result": ""}))[1]
try:
    p.handover({"session_id": S["main"], "tool_input": {"to": NOTES, "message": long}})
finally:
    client.post = _post
check("284 the SendMessage hook sends no half of an id", len(sent) == 1 and len(sent[0]) <= 4000 and "a283" not in sent[0] and sent[0].endswith("please take "), sent and sent[0][-30:])
fresh(285)
st, res = _rt_client._client_post("testbox", "handover", {"to": NOTES, "text": cut_at("\nplease take a285, the export") + " and more", "sender": MAIN})
check("285 a whole id before the cut is still named", st == 200 and needs(285) == [BBUILD, NOTES], (st, res, needs(285)))

# ---- 9i. a wrong name comes off needs by itself, on a parked item whose first next line is a member's step. The server judges the result: the item as the write would store it differs in nothing
# but the lost names (needs, the fields, the text and what is derived from them: the mover, the state, the wait)
PARK_UNTIL, STEP = day(3) + "T17:00", f"{HIM}: connect the monitor to the box"
def parked(i, **kw): item(i, **{"needs": [NOTES, BBUILD], "mover": NOTES, "until": PARK_UNTIL, "next": STEP, **kw})
def whole(i): return json.loads((T / f"store/a/{i}.json").read_text())
STAMPS = ("updated", "state_updated", "confirmed", "written_by", "written_at", "written_by_id", "activity", "mover_wrote_at")
def same_item(i):
    """The item with the clocks and writer stamps every save renews left out, and its needs as names."""
    it = {k: v for k, v in whole(i).items() if k not in STAMPS}
    it["metadata"] = {**{k: v for k, v in it["metadata"].items() if k not in STAMPS and k != "last_activity"}, "needs": needs(i)}
    return {**it, "id": "", "subject": ""}
def refused(i, sender=NOTES, **kw):
    was = whole(i)
    ok, why = write_ok(i, sender, **kw)
    return not ok and "Refused" in why and whole(i) == was, (ok, why, mt(i))

parked(630)
ok, why = write_ok(630, NOTES, needs=[NOTES])
check("630 a removal of a wrong name lands on a parked item with a member's step first", ok and needs(630) == [NOTES], (needs(630), why))
check("630 …and the step, the mover and the park are as they were", (mt(630)["next"], mt(630).get("mover"), mt(630).get("until")) == (STEP, NOTES, PARK_UNTIL), mt(630))
parked(631, mover="")
ok, why = write_ok(631, NOTES, needs=[NOTES])
check("631 …also with no stored mover, when the name taken off is not the one the mover is read from", ok and needs(631) == [NOTES] and not mt(631).get("mover") and mt(631).get("until") == PARK_UNTIL, (mt(631), why))
parked(632, needs=[NOTES, BBUILD, GBUILD])
ok, why = write_ok(632, NOTES, needs=[NOTES])
check("632 …and two wrong names come off at once", ok and needs(632) == [NOTES], (needs(632), why))

# every other parameter of the update beside the removal: (the item's extra fields, the value). Each pair is first shown to take the bare removal, so the parameter is what is refused
A_STEP_KEY = "home-sparrow-notes: note it"
LINK_ = {"label": "the plan", "url": "https://example.com/plan"}
ASK_ = "Ship it now? Recommend: yes"
BESIDE = {
    "subject": ({}, "[home] a renamed thing"), "description": ({}, "- Another thing\n- It lives there\n- Done when done"), "status": ({}, "completed"),
    "next": ({}, f"{HIM}: connect the keyboard too"), "priority": ({}, "high"), "due": ({}, day(20)), "anchors": ({}, ["https://example.com/x"]), "owner": ({}, GBUILD),
    "owner_name": ({}, "someone-else"), "clear_needs": ({}, True), "project": ({}, "projects/beta"), "clear_due": ({"due": day(20)}, True), "wake": ({}, day(5)),
    "clear_wake": ({}, True), "hold": ({}, True), "clear_hold": ({}, True), "ask": ({}, ASK_), "recycle": ({}, True), "clear_recycle": ({"recycle": True, "recycle_at": now0}, True),
    "outcome": ({}, "done"), "reason": ({}, "not needed"), "superseded_by": ({}, "a630"), "options": ({}, [{"label": "yes"}, {"label": "no"}]), "agent": ({}, GBUILD),
    "observers": ({}, [GBUILD]), "tell_him": ({}, [MAIN]), "after": ({}, ["a630"]), "work": ({}, {"text": "reading the log", "state": "doing", "agent": NOTES}),
    "said": ({}, [{"tag": "Acked-by", "quote": "go on", "session": "cse_e1"}]), "check": ({}, "pr_merged o/r#7"), "clear_options": ({"options": [{"label": "yes"}]}, True),
    "clear_ask": ({"ask": ASK_}, True), "clear_after": ({"after": ["a630"], "wait_kind": "item"}, True), "wait_basis": ({}, f"the box arrives {day(3)}"),
    "clear_wait_basis": ({"wait_basis": {"text": "the box arrives", "wake": PARK_UNTIL}}, True), "step": ({}, "Connect the keyboard"), "supplies": ({}, "the cable"),
    "goal": ({}, "a working box"), "mover": ({}, GBUILD), "then": ({}, GBUILD), "wait_kind": ({}, "relay"), "wait_anchor": ({}, "https://example.com/x"), "wait_event": ({}, "the box arrives"),
    "ask_by": ({}, day(2)), "clear_goal": ({"goal": "a working box"}, True), "clear_mover": ({}, True), "clear_then": ({}, True), "clear_wait": ({}, True),
    "draft": ({}, "A line to send"), "clear_draft": ({"draft": "A line to send", "draft_closed": []}, True), "links": ({}, [LINK_]), "canvas": ({}, 1), "clear_canvas": ({"canvas": 1}, True),
    "draft_head": ({}, {"to": "someone@example.com"}), "brief": ({}, "The box needs its monitor."), "clear_brief": ({"brief": "The box needs its monitor."}, True),
    "happened": ({}, "a wrong name was taken off"), "clear_next": ({}, True), "clear_check": ({"check": "pr_merged o/r#7"}, True), "done": ({}, [1]), "dropped": ({}, [1]),
    "step_proof": ({}, [{"step": 1, "proof": "pr_merged o/r#7"}]), "wait_reason": ({}, "the monitor arrives that day, nothing before it"), "outcome_text": ({}, "- The box works"),
    "contact": ({}, MAIN), "reword": ({}, {1: f"{HIM}: connect the screen to the box"}), "fixes": ({}, [("wait_reason", "kept", "kept as sent")]),
    "waits": ({}, [{"kind": "time", "until": day(2)}, {"kind": "relay", "event": "the box arrives"}]), "wait_mode": ({}, "any"), "expected_by": ({}, day(2)),
    "expected_reason": ({}, "the box arrives"), "watch_reason": ({}, "watching it"), "until_wait": ({}, True), "busy_note": ({}, "busy"), "route_record": ({}, {"own": STEP, "sent": STEP}),
}
# parameters the server stores nothing for on such an item (retired, a reason with no date of its own, a clear of what is not there, a flag or note read for the reply only, a `then` beside an agent, a basis
# beside a date it does not set): what such a write stores is the bare removal, so it lands as one
STORES_NOTHING = {"busy_note", "clear_needs", "clear_then", "expected_by", "expected_reason", "then", "until_wait", "wait_basis", "watch_reason"}
# parameters that take the step itself out of the way, so no step is hidden: these writes land without this exception, as before
TAKES_THE_STEP = {"clear_next", "done", "dropped", "step"}
import inspect
named = set(inspect.signature(_update_svc.update_unlocked).parameters) - {"item_id", "needs", "sender", "only_unneeds"}
check("633 every parameter of the update is tried beside a removal", named == set(BESIDE), sorted(named ^ set(BESIDE)))
for n, (name, (extra, value)) in enumerate(sorted(BESIDE.items())):
    i = 400 + 3 * n
    parked(i, **extra); parked(i + 1, **extra); parked(i + 2, **extra)
    ok, why = write_ok(i, NOTES, needs=[NOTES])
    check(f"{i} control for {name}: the bare removal lands on this item", ok, (why, mt(i)))
    if name in TAKES_THE_STEP:
        ok, why = write_ok(i + 1, NOTES, needs=[NOTES], **{name: value})
        check(f"{i + 1} a removal with {name}, which takes the step out of the way, lands", ok and needs(i + 1) == [NOTES], (why, mt(i + 1)))
    elif name in STORES_NOTHING:
        ok, why = write_ok(i + 1, NOTES, needs=[NOTES], **{name: value})
        check(f"{i + 1} a removal with {name}, which stores nothing here, stores what the bare removal stores", ok and same_item(i + 1) == same_item(i), (why, same_item(i + 1), same_item(i)))
    else:
        good, got = refused(i + 1, needs=[NOTES], **{name: value})
        check(f"{i + 1} a removal with {name} is still refused, the item as it was", good, got)

# a removal that moves the item, empties needs, adds a name or takes off a kind stays refused
for i, how, extra, kw in ((640, "of the name the mover is read from", {"mover": ""}, {"needs": [BBUILD]}),
                          (641, "of the stored mover's own name", {}, {"needs": [BBUILD]}),
                          (642, "of every name", {}, {"needs": []}),
                          (643, "of every session, a kind left", {"needs": [NOTES, "external"]}, {"needs": ["external"]}),
                          (644, "that adds a name", {}, {"needs": [NOTES, BBUILD, GBUILD]}),
                          (645, "that swaps a name", {}, {"needs": [NOTES, GBUILD]}),
                          (646, "that takes a kind off too", {"needs": [NOTES, BBUILD, "external"]}, {"needs": [NOTES]})):
    parked(i, **extra)
    good, got = refused(i, **kw)
    check(f"{i} a removal {how} is still refused, the item as it was", good, got)

# step="none" (and clear, -) beside the removal still withdraws the member's step: the server settles it by dropping the line, for the mover, a sender with no name and another session alike
for n, word in enumerate(("none", "clear", "-")):
    for k, (who, sender) in enumerate((("the mover", NOTES), ("an unnamed sender", ""), ("another session", GBUILD))):
        for j, (how, extra) in enumerate((("", {}), (" on an item that stores the step", {"state": "your-step", "step": "connect the monitor to the box"}))):
            i = 670 + n * 6 + k * 2 + j
            parked(i, **extra)
            ok, why = write_ok(i, sender, needs=[NOTES], step=word)
            left = [s["status"] for s in mt(i).get("steps") or [] if "connect the monitor" in s["text"]]
            check(f"{i} a removal with step={word} by {who}{how} takes the name off and withdraws the step",
                  ok and needs(i) == [NOTES] and "connect the monitor" not in str(mt(i).get("next") or "") and "open" not in left and not mt(i).get("step"), (ok, why, needs(i), mt(i)))

# a write that leaves needs alone never reaches the exception: it lands as before
for i, how, kw in ((660, "a description edit", {"description": "- Another thing\n- It lives there\n- Done when done"}),
                   (661, "a close", {"status": "completed", "outcome": "done", "reason": "finished", "outcome_text": "- All done"})):
    parked(i)
    ok, why = write_ok(i, NOTES, **kw)
    check(f"{i} {how} with no needs on the parked item lands", ok, why)

# ---- 10. the tool text and the notes say it
check("90 the message tool's text says the naming can be declined for a second mover and what to do then", "second mover" in _wt_message._message_desc() and "update(mover=<agent>)" in _wt_message._message_desc(), _wt_message._message_desc()[:300])
src = (pathlib.Path(STACK) / "docs" / "overview.md").read_text(encoding="utf-8")
check("91 the overview says it", "never leaves the item with a second mover" in src and "update(mover=<agent>)" in src, None)

settle()
if fails:
    print(f"\n{len(fails)} of {len(ran)} checks FAILED"); sys.exit(1)
print(f"ok: {len(ran)} checks"); sys.exit(0)
