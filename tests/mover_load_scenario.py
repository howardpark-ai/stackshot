"""Scenario test for the load rule (audit_checks.mover_load_findings, read by audit_run.dates_pass): a session that holds more than 8 open items with a step of its own and has written none of them for more
than 60 minutes is flagged ONCE, in one finding, before its items go idle one by one. Fixture items, messages replaced by recorders, no live store, no network, no model call.

  1  the rule: 9 own-step items, the newest write 70 minutes ago: ONE finding for the session, listing the 5 idle longest (next, then waiting behind) with the rest counted; the same 9 written 30 minutes ago: none;
     exactly 8 items idle 70 minutes: none; 9 items of which 4 are parked on a time or wait on the person: 5 count, none
  2  the split: the finding names the project's engineer with the shortest queue and suggests handing the oldest idle items to it; with no other engineer it says so; nothing is moved
  3  the send: to the project's lead (a front agent's through the page key), never to the person or the overloaded session, once; a second pass sends nothing; after the session writes and falls quiet again it is sent again
  4  separate findings: two sessions of one board give two findings; the same session on two boards gives one for each board; the person as a mover is never flagged

    tests/run-suite mover_load         -> exit 0 / 1"""
import datetime as dt, json, os, pathlib, re, sys, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="moverload-"); T = pathlib.Path(tmp)
sys.path.insert(0, STACK); sys.path.insert(0, os.path.join(STACK, "tools"))

toml = pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8")
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml   # never the host's sala store
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"), ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"),
                 ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml = _instance.set_person(toml)
for key, val in (("agent", "falcon-audit"), ("builder", "falcon-engineer"), ("main", "falcon-main")):
    toml, n = re.subn(rf"(?m)^{key} = \"my-[a-z]+\"", f"{key} = \"{val}\"", toml); assert n == 1, key
toml, n = re.subn(r'(?m)^(\[audit\][^\n]*\n)enabled = false', r'\g<1>enabled = true', toml); assert n == 1
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "home/.claude/sessions").mkdir(parents=True)                                              # an isolated HOME: the pane registry is a folder of ours
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", HOME=str(T / "home"), STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "brain/projects", "fleet/a", "state", "state2"): (T / d).mkdir(parents=True)
(T / "store/anchors.json").write_text("{}"); (T / "store/projects.json").write_text(json.dumps({"pages": {}})); (T / "store/next-id").write_text("1")
(T / "fleet/a/sessions.json").write_text("{}"); (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))

from stackshot.core import config as _cfg; from stackshot.audit import audit_checks as AC; from stackshot.audit import audit_run as AR
H = 3600; MIN = 60; now = time.time()
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))

from stackshot.core import members as _members; from stackshot.github import ghsync as _gh
PERSON = _members.first().name      # the person the example instance names
BD = _gh.id_prefix()                # the board word an item id is written with
def item(i, ago, mover="session-a", **meta):
    """An open item the mover moves with a step of its own, last written `ago` seconds ago."""
    meta = {"owner": "00000000-0000-4000-8000-000000000001", "project": "projects/project-x", "state": "doing", "needs": [mover], "mover": mover, "next": f"{mover}: build it", **meta}
    return f"a{i}", {"id": str(i), "subject": f"[work] item a{i}", "description": "- A thing, finished when it works", "status": "open", "updated": now - ago, "state_updated": now - ago,
                     "confirmed": now - ago, "written_at": now - ago, "written_by": mover, "metadata": meta}
ZONE = dt.timezone(dt.timedelta(hours=4))      # the instance timezone pinned above (Asia/Dubai, no DST)
def parked(i, ago, mover="session-a"): return item(i, ago, mover, state="parked", hold=True, wake=dt.datetime.fromtimestamp(now + 5 * H, ZONE).strftime("%Y-%m-%dT%H:%M"), cap_ok=True, next=f"{mover}: later")
def waits_on_person(i, ago, mover="session-a"):
    k, d = item(i, ago, mover, state="your-call", needs=["decision"], ask="Decide: pick one", next=f"{PERSON}: pick"); d["metadata"]["mover"] = PERSON
    return k, d
def build(*pairs): return dict(pairs)
def nine(ago_of_newest, n=9, mover="session-a", first=1):
    """n own-step items: the newest written `ago_of_newest` seconds ago, the others one hour apart further back."""
    return [item(first + k, ago_of_newest + k * H, mover) for k in range(n)]

ROLES = {"session-a": {"role": "background"}, "session-b": {"role": "background"}, "session-c": {"role": "background"}, "project-x-main": {"role": "front"}}
sent = []
def deliver(to, text, fyi=False): sent.append((to, text, fyi)); return True, "[200] ok"
def env(**kw):
    kw.setdefault("pages", lambda run, deadline: {"enabled": False, "mode": "", "counts": {}})      # the server is never asked here
    kw.setdefault("engineers", lambda p: ["session-a", "session-b", "session-c"])
    return AR.Env(roles=ROLES, fallback=lambda p: "project-x-main", builder=lambda p: "session-b", page_of=lambda p: ("", None), deliver=kw.pop("deliver", deliver),
                  push=lambda to, text: (True, "ok"), sessions=lambda: None, **kw)
def clear_state(d="state"):
    for p in (T / d / "audit").glob("*.json"): p.unlink()
    sent.clear()
def load_pass(items, at=None, e=None):
    sent.clear()
    return AR.dates_pass(now=now if at is None else at, items=items, anchors={}, env=e or env())
def load_of(items, e=None):
    fn = getattr(AC, "mover_load_findings", None)      # a build without the rule finds none, so every check below reads that as it stands
    return fn(items, now, e or env()) if fn else []
def first_of(items, e=None): return (load_of(items, e) or [{"detail": "", "mover": ""}])[0]      # the first finding, or an empty one the checks then fail on
loads = lambda: [(to, t) for to, t, _f in sent if "mover-load" in t]

# ---- 1. the rule
clear_state()
r = load_pass(build(*nine(70 * MIN)))
check("1 nine own-step items, the newest written 70 minutes ago: ONE finding for the session, sent once", r["findings"] == 1 and r["fresh"] == 1 and len(loads()) == 1, (r, sent))
text = loads()[0][1] if loads() else ""
check("1 it says what is wrong (9 open items, nothing written for 70 minutes) and why it matters (the items behind it wait)",
      "session-a holds 9 open items" in text and "written nothing on any of them for 70 minutes" in text and "the items behind it wait" in text, text)
ids = re.findall(rf"{BD}#\d+", text.split("Idle longest", 1)[-1])
check("1 the 5 idle longest are named in order, the first as next and the rest as waiting behind, and the other 4 are counted",
      ids == [f"{BD}#9", f"{BD}#8", f"{BD}#7", f"{BD}#6", f"{BD}#5"] and "next " + f"{BD}#9" in text and "waiting behind: " + f"{BD}#8" in text and "and 4 more" in text, (ids, text))
check("1 an item id is always written with its board word, never a bare number", not re.search(r"(?<![\w#])#\d+|\bitem \d+\b", text), text)
clear_state()
r = load_pass(build(*nine(30 * MIN)))
check("1 the same nine items with a write 30 minutes ago: no finding (the session is not quiet)", r["findings"] == 0 and loads() == [] and len(load_of(build(*nine(70 * MIN)))) == 1, (r, sent))
r = load_pass(build(*nine(70 * MIN, n=8)))
check("1 exactly 8 items idle 70 minutes: no finding (more than 8 is the line), and a ninth item makes one", r["findings"] == 0 and len(load_of(build(*nine(70 * MIN, n=8)))) == 0 and len(load_of(build(*nine(70 * MIN, n=9)))) == 1, r)
mixed = build(*nine(70 * MIN, n=5), parked(20, 70 * MIN), parked(21, 71 * MIN), waits_on_person(22, 72 * MIN), waits_on_person(23, 73 * MIN))
check("1 nine items of which two are parked on a time and two wait on the person: 5 count, no finding; with four own-step items more there is one that counts 9",
      load_of(mixed) == [] and len(load_of(build(*mixed.items(), *nine(70 * MIN, n=4, first=30)))) == 1 and "holds 9 open items" in first_of(build(*mixed.items(), *nine(70 * MIN, n=4, first=30)))["detail"], load_of(mixed))
exactly_60 = load_of(build(*nine(60 * MIN)))
check("1 a session quiet for exactly 60 minutes is not yet flagged, 61 minutes is", exactly_60 == [] and len(load_of(build(*nine(61 * MIN)))) == 1, exactly_60)

# ---- 2. the split
f = first_of(build(*nine(70 * MIN), item(40, 10 * MIN, "session-b"), item(41, 10 * MIN, "session-b"), item(42, 10 * MIN, "session-b")))
check("2 it names the engineer with the shortest queue in the project (session-c has none, session-b has 3) and suggests handing the oldest idle items to it",
      "session-c has the shortest queue in projects/project-x (0 open items): hand the oldest idle items to it." in f["detail"], f["detail"])
f = first_of(build(*nine(70 * MIN), item(40, 10 * MIN, "session-c")), env(engineers=lambda p: ["session-a", "session-b", "session-c"]))
check("2 a queue of one still beats a longer one: session-b (0) over session-c (1)", "session-b has the shortest queue" in f["detail"], f["detail"])
f = first_of(build(*nine(70 * MIN)), env(engineers=lambda p: ["session-a"]))
check("2 with no other engineer in the project it says so", "No other engineer is listed in projects/project-x" in f["detail"] and "has the shortest queue" not in f["detail"], f["detail"])
f = first_of(build(*nine(70 * MIN)), env(engineers=lambda p: ["session-a", PERSON]))
check("2 the person is never named as the engineer", PERSON not in f["detail"] and "No other engineer" in f["detail"], f["detail"])
src = build(*nine(70 * MIN)); snap = json.dumps(src, sort_keys=True); load_of(src); load_pass(src)
check("2 the audit only says it: no item is moved or written", json.dumps(src, sort_keys=True) == snap and all(v["metadata"]["mover"] == "session-a" for v in src.values()))
reg = {"projects/project-x": {"agents": {"session-a": "lead, builds", "session-b": "builds", "project-x-main": "front"}, "back_agents": {"session-a": "lead, builds", "session-b": "builds"}}}
f = load_of(build(*nine(70 * MIN)), AR.Env(roles=ROLES, fallback=lambda p: "project-x-main", registry=lambda: reg, page_of=lambda p: ("", None), sessions=lambda: None))
check("2 read from the project record (its background agents), the engineer is the other background agent, never the front agent", f and "session-b has the shortest queue" in f[0]["detail"] and "project-x-main" not in f[0]["detail"], f)

# ---- 3. the send
clear_state()
r1 = load_pass(build(*nine(70 * MIN)))
check("3 it goes to the project's -main agent through its page key (unmarked), never to the person or the overloaded session",
      [to for to, _t in loads()] == ["projects/project-x"] and "[for " not in loads()[0][1] and PERSON not in loads()[0][0] and "session-a" != loads()[0][0], sent)
sent.clear()
r2 = AR.dates_pass(now=now + 10 * MIN, items=build(*nine(80 * MIN)), anchors={}, env=env())
check("3 the same state ten minutes on: no second send (the record keeps the first one's stamps)", r2["fresh"] == 0 and r2["repeats"] == 1 and sent == [], (r2, sent))
sent.clear()
r2b = AR.dates_pass(now=now + 14 * H, items=build(*nine(14 * H + 70 * MIN)), anchors={}, env=env())
check("3 …nor after hours of the same silence: it is sent once, not reminded or escalated", sent == [] and r2b["fresh"] == 0, (r2b, sent))
# the session writes on one of its items: the finding ends; it goes quiet again: sent again
w = now + 20 * H
wrote = build(*nine(70 * MIN)); k, d = item(3, 0); d["written_at"] = d["updated"] = w; wrote[k] = d
sent.clear(); AR.dates_pass(now=w + 5 * MIN, items=wrote, anchors={}, env=env())
check("3 a write on any one of its items ends the finding: it is off the record and nothing is sent", sent == [] and not [f for f in json.loads((T / "state/audit/dates.json").read_text())["findings"] if f["category"] == "mover-load"], sent)
sent.clear(); r3 = AR.dates_pass(now=w + 75 * MIN, items=wrote, anchors={}, env=env())
check("3 …and when the session has written nothing for more than an hour again, it is sent again", r3["fresh"] == 1 and len(loads()) == 1 and "written nothing on any of them for 75 minutes" in loads()[0][1], (r3, sent))
sent.clear(); AR.dates_pass(now=w + 85 * MIN, items=wrote, anchors={}, env=env())
check("3 …and again not twice", sent == [], sent)
# a write after the send that is the session's own other item (not the oldest one): the finding comes back fresh when it falls quiet, not held back by the item it names
clear_state(); load_pass(build(*nine(70 * MIN)))
later = build(*nine(70 * MIN)); k, d = item(1, 0); d["written_at"] = d["updated"] = now + 30 * MIN; later[k] = d      # the newest of the nine, not the one the finding names
sent.clear(); r4 = AR.dates_pass(now=now + 30 * MIN + 75 * MIN, items=later, anchors={}, env=env())
check("3 a write on another of its items after the send counts as the session writing: the finding is sent again once it is quiet again", r4["fresh"] == 1 and len(loads()) == 1, (r4, sent))
clear_state(); load_pass(build(*nine(70 * MIN)))
e_none = env(); sent.clear()
rd = AR.dates_pass(now=now + 5 * MIN, items=build(*nine(75 * MIN)), anchors={}, env=e_none, dry=True)
check("3 a dry pass sends nothing", sent == [] and rd["dry"] is True and rd["repeats"] == 1, rd)
clear_state()
r = load_pass(build(*nine(70 * MIN)), e=env(deliver=lambda to, text, fyi=False: (False, "[500] down")))
check("3 a message no one received leaves the finding without a send stamp: the next pass sends it again", not any(f.get("sent") for f in json.loads((T / "state/audit/dates.json").read_text())["findings"])
      and AR.dates_pass(now=now + 10 * MIN, items=build(*nine(80 * MIN)), anchors={}, env=env())["fresh"] == 1)

# ---- 4. separate findings
clear_state()
two = build(*nine(70 * MIN), *nine(100 * MIN, mover="session-b", first=50))
r = load_pass(two)
check("4 two sessions of one board: two findings, one message line each, each with its own count and items",
      r["findings"] == 2 and len(loads()) == 1 and sum(t.count("mover-load") for _to, t in loads()) == 2
      and "session-a holds 9" in loads()[0][1] and "session-b holds 9" in loads()[0][1] and "written nothing on any of them for 100 minutes" in loads()[0][1], (r, sent))
sent.clear()
person = build(*[item(60 + k, (100 + k) * MIN, PERSON) for k in range(10)], *nine(70 * MIN))
r = load_pass(person); fa = load_of(person)
check("4 the person as a mover is never flagged, however many items he holds and however long they sit; the session beside him still is",
      [f["mover"] for f in fa] == ["session-a"] and r["findings"] == 1 and PERSON not in " ".join(t for _to, t in loads()), (fa, sent))
# a second board: its own state, its own record, its own finding
_cfg.CFG["paths"]["state"] = f"{tmp}/state2"
try:
    sent.clear(); r = AR.dates_pass(now=now, items=build(*nine(70 * MIN)), anchors={}, env=env())
    second = json.loads((T / "state2/audit/dates.json").read_text())
finally:
    _cfg.CFG["paths"]["state"] = f"{tmp}/state"
check("4 the same session on a second board gets a finding of that board's own, sent and recorded there",
      r["fresh"] == 1 and len(loads()) == 1 and [f["category"] for f in second["findings"]] == ["mover-load"], (r, sent))
first = json.loads((T / "state/audit/dates.json").read_text())
check("4 …and the first board's record is not touched by it", [f["category"] for f in first["findings"]] == ["mover-load"] and first["findings"][0]["detail"].startswith("session-a holds 9"), first)

if fails:
    print(f"\n{len(fails)} of {len(ran)} checks failed"); sys.exit(1)
print(f"ok: mover load scenario, {len(ran)} checks")
