"""Scenario test for the audit's checks on an item the person moves (audit_checks: check_stale, date_only_wait, clock_only_wait, dates_findings, filing_findings, check_step_passed; audit_run.finding_route).
Fixture items, no live store, no network, no model call.

  1  the clock, the date and the stale checks read a member's item as they read a session's: each finding is the front agent's (to_front), says what is wrong in plain words and what to do, and a session's finding is unchanged
  2  a step of his that opens with a date and a clock time that is over, with no write since, is a `step-time-passed` finding; a write since, a time ahead, a parked item, another party's step and a session's step are none
  3  where each goes: the project's front agent, held, never marked for the person and never the builder; sent once
  4  a board of settled items (parked, answered, dated ahead and parked, closed, plain work) is no finding at all

    tests/run-suite audit_his_move         -> exit 0 / 1"""
import datetime as dt, json, os, pathlib, re, sys, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="dates-"); T = pathlib.Path(tmp)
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
for d in ("store/a", "brain/projects", "fleet/a", "state"): (T / d).mkdir(parents=True)
(T / "store/anchors.json").write_text("{}"); (T / "store/projects.json").write_text(json.dumps({"pages": {}})); (T / "store/next-id").write_text("1")
(T / "fleet/a/sessions.json").write_text("{}"); (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))

from stackshot.core import config as _cfg; from stackshot.audit import audit; from stackshot.audit import audit_checks as AC; from stackshot.audit import audit_run as AR
_cfg.CFG["audit"]["pattern_review"] = "off"      # this suite holds the run to its other stages: the pattern review has its own suite (pattern_review_scenario)
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))
from stackshot.audit import audit_overview as AO
def AO_group(kind): return AO.group_of("filing", kind) == "filing"

H = 3600; now = time.time()
ZONE_HOURS = 4
if min((now + ZONE_HOURS * 3600) % 86400, 86400 - (now + ZONE_HOURS * 3600) % 86400) < 600: now -= 900     # not within ten minutes of a local midnight
ZONE = dt.timezone(dt.timedelta(hours=ZONE_HOURS)); OWNER = "00000000-0000-4000-8000-000000000001"
local = lambda ts: dt.datetime.fromtimestamp(ts, ZONE).strftime("%Y-%m-%dT%H:%M")
day_of = lambda ts: local(ts)[:10]
HIM = "Oliver"
def item(i, status="open", wrote_ago=1.0, **meta):
    w = now - wrote_ago * H
    d = {"id": str(i), "subject": f"[home] item a{i}", "description": "- A thing, finished when it works", "status": status, "updated": w, "written_at": w, "written_by": "home-agent",
         "state_updated": w, "confirmed": w, "metadata": {"owner": OWNER, "project": "projects/alpha", **meta}}
    return f"a{i}", d
def his(i, nxt, **kw): return item(i, mover=HIM, next=f"{HIM}: {nxt}", **kw)
def ses(i, nxt, **kw): return item(i, state="doing", needs=["home-agent"], next=f"home-agent: {nxt}", **kw)
PARK = {"text": "the window opens later", "wake": "x", "by": "home-agent", "at": now}
ROLES = {"home-agent": {"role": "background"}, "alpha-main": {"role": "front"}, "alpha-builder": {"role": "background"}}
sent = []
def deliver(to, text, fyi=False): sent.append((to, text, fyi)); return True, "[200] ok"
def env():
    return AR.Env(roles=ROLES, fallback=lambda p: "alpha-main", builder=lambda p: "alpha-builder", page_of=lambda p: ("", None), deliver=deliver, sessions=lambda: None,
                  pages=lambda run, deadline: {"enabled": False, "mode": "", "counts": {}})
def filing(*pairs):
    fs, _flags = AC.filing_findings(dict(pairs), {}, now, env()); return fs
def dates(*pairs): return AC.dates_findings(dict(pairs), {}, now, env())
from stackshot.tools import next_report as _nr
sid = lambda g: _nr.shown(f"a{g}")      # the id as the board shows it
def cats(fs, gid): return sorted(f["category"] for f in fs if f["id"] == sid(gid))
def one(fs, gid, cat): return next((f for f in fs if f["id"] == sid(gid) and f["category"] == cat), None)
in6 = local(now + 6 * H); in30 = local(now + 30 * H)

# ---- 1. the clock, date and stale checks on his item and on a session's
fs = filing(his(1, "after 23:59, check and close"), ses(2, "after 23:59, check and close"))
f1, f2 = one(fs, 1, "why-not-now"), one(fs, 2, "why-not-now")
check("1 no wake: 'after 23:59, check and close' is a why-not-now finding on his move, as on a session's", f1 is not None and f2 is not None, fs)
check("1 …his is the front agent's, in words about his move, and its fix says park, reword or clear", f1 and f1.get("to_front") is True and "move" in f1["detail"] and "nothing is for him to do before then" in f1["detail"]
      and f1["fix"] == AC.HIS_PARK_FIX and "park it until that time" in f1["fix"] and "clear the step as done" in f1["fix"], f1)
check("1 …the session's finding is as it was: no to_front, the read-as-doing words, the clock fix", f2 and "to_front" not in f2 and f2["detail"].startswith("read as doing with no wake") and f2["fix"] == AC.CLOCK_WAIT_FIX, f2)
fs = filing(his(3, f"at {in6[-5:]} run the nightly check and report", wake=in6), ses(4, f"at {in6[-5:]} run the nightly check and report", wake=in6), his(5, f"at {in6[-5:]} run the nightly check and report", state="your-step", step="run it", wake=in6))
f3, f4 = one(fs, 3, "why-not-now"), one(fs, 4, "why-not-now")
check("1 with a wake: the date-only wait is a finding on his move, as on a session's", f3 is not None and f4 is not None, fs)
check("1 …his names the wake and the hours, goes to the front agent, with the park fix", f3 and f3.get("to_front") is True and "hours away" in f3["detail"] and in6 in f3["detail"] and f3["fix"] == AC.HIS_PARK_FIX, f3)
check("1 …the session's is as it was", f4 and "to_front" not in f4 and f4["detail"].startswith("read as doing, but its wake") and f4["fix"] == AC.DATE_ONLY_FIX, f4)
check("1 …a step of his stored as your-step is read the same", one(fs, 5, "why-not-now") is not None, cats(fs, 5))
fs = filing(his(6, "after 23:59, check and close", hold=True, wait_basis=PARK, wake=in30), his(7, "after 23:59, check and close", needs=["decision"], ask="ok?"), his(8, "after 23:59, check and close", wake=in6, state="parked"))
check("1 a parked item of his, and a decision of his, are no why-not-now finding", not [f for f in fs if f["category"] == "why-not-now"], fs)
dt_, passes = dates(item(10, wrote_ago=5, mover=HIM, next=f"{HIM}: call the clinic", wake=local(now - 2 * H)),            # his, past its wake, no write since
                    item(11, wrote_ago=1, mover=HIM, next=f"{HIM}: call the clinic", wake=local(now - 2 * H)),            # a write since the wake
                    item(12, wrote_ago=5, mover=HIM, next=f"{HIM}: call the clinic", wake=local(now + 2 * H)),            # wake ahead
                    item(13, wrote_ago=5, mover=HIM, state="your-call", needs=["decision"], ask="pick one", wake=local(now - 2 * H), next=f"{HIM}: pick"),      # a pending decision
                    item(14, wrote_ago=5, state="doing", needs=["home-agent"], next="home-agent: build it", wake=local(now - 2 * H)))                       # a session's
check("1 stale: his item past its wake with no write is found; a write since, a wake ahead and a pending decision are not", sorted(f["id"] for f in dt_) == sorted([sid(10), sid(14)]), dt_)
d10, d14 = one(dt_, 10, "stale"), one(dt_, 14, "stale")
check("1 …his goes to the front agent with its own fix; the session's is as it was", d10 and d10.get("to_front") is True and d10["fix"] == AC.HIS_STALE_FIX and d14 and "to_front" not in d14 and d14["fix"] == AC.FIX["stale"], (d10, d14))

# ---- 2. a step of his whose time is over
past = f"{day_of(now - 3 * 86400)} 17:00"
future = f"{day_of(now + 3 * 86400)} 17:00"
fs = filing(his(20, f"{past} call the clinic", wrote_ago=96),                                         # a dated step, three days over, nothing written since
            his(21, f"{past} call the clinic", wrote_ago=1),                                          # written after the moment
            his(22, f"{future} call the clinic", wrote_ago=96),                                       # the time is ahead
            his(23, f"{past} call the clinic", wrote_ago=96, hold=True, wait_basis=PARK, wake=in30),    # parked
            ses(24, f"{past} call the clinic", wrote_ago=96),                                         # a session's step
            item(25, wrote_ago=96, mover=HIM, next=f"{HIM}: call the clinic\nhome-agent: {past} check the log"),     # another party's dated step
            his(26, "call the clinic and say hello", wrote_ago=96),                                   # no time named
            item(27, wrote_ago=96, mover=HIM, state="your-step", step="call", next=f"{HIM}: {past} call the clinic"))      # his step, stored as one
check("2 his past dated step with no write since is a step-time-passed finding (also when stored as your-step)", one(fs, 20, "step-time-passed") is not None and one(fs, 27, "step-time-passed") is not None, fs)
p20 = one(fs, 20, "step-time-passed")
check("2 …its words: his name, the time that is over, no write since; the fix: ask him, then clear, reword or park", p20 and "step opens with a time that is over" in p20["detail"] and past in p20["detail"] and "nothing says he did it" in p20["detail"]
      and p20["fix"] == AC.HIS_PASSED_FIX and "ask him whether he did it" in p20["fix"] and "clear the step as done" in p20["fix"] and p20.get("to_front") is True, p20)
check("2 a write since the moment, a time ahead, a parked item, a session's step, another party's step and a step with no time are none", not [f for g in (21, 22, 23, 24, 25, 26) for f in fs if f["id"] == sid(g) and f["category"] == "step-time-passed"], [(f["id"], f["category"]) for f in fs])
check("2 the weekday form (always the next such weekday, never over) is no step-time-passed finding", not [f for f in filing(his(28, "Thu 17:00 call the clinic", wrote_ago=96)) if f["category"] == "step-time-passed"], None)
check("2 an hour's grace: a step whose time began ten minutes ago is not asked about", not [f for f in filing(his(29, f"{local(now - 600)[:10]} {local(now - 600)[-5:]} call the clinic", wrote_ago=96)) if f["category"] == "step-time-passed"], None)

# ---- 3. where they go
routed = [f for f in (one(fs, 20, "step-time-passed"), f1, f3, d10) if f]
check("3 the four findings on his move exist to be routed", len(routed) == 4, routed)
for f in routed:
    to, marked, held = AR.finding_route(f, env())
    check(f"3 {f['category']} on his move goes to the front agent, held, never marked for him, never the builder ({to}, {marked}, {held})", to == "alpha-main" and marked is False and held is True, (to, marked, held))
    check(f"3 {f['category']} on his move is sent once", AR.once_only(f) is True, f)
to, marked, held = AR.finding_route(f2, env()) if f2 else ("", None, None)
check("3 a session's finding goes to that session as it did", to == "home-agent" and marked is False and held is False, (to, marked, held))
check("3 the audit's overview lists the new check as a filing audit", AO_group("step-time-passed"), None)

# ---- 4. no new noise on a board of settled items
settled = [
    his(40, "call the clinic", wrote_ago=3), his(41, f"{future} call the clinic", hold=True, wait_basis=PARK, wake=local(now + 3 * 86400), wait_kind="relay", wait_event="the clinic"), his(42, "pick one", state="your-call", needs=["decision"], ask="A or B?"),
    his(43, f"{past} call the clinic", wrote_ago=1), ses(44, "build it"), item(45, needs=["home-agent"], next=f"home-agent: at {in6[-5:]} run it", wake=in6, hold=True, wait_basis=PARK, wait_kind="relay", wait_event="the vendor"), his(46, "sign the form", wrote_ago=30),
    item(47, status="completed", wrote_ago=200, mover=HIM, next=f"{HIM}: {past} call the clinic", outcome="done"), his(48, "call the clinic", wrote_ago=5, wake=local(now + 2 * H)),
    item(49, wrote_ago=2, mover=HIM, state="your-step", step="sign", next=f"{HIM}: sign the form"), his(50, "review the draft", wrote_ago=0.2), ses(51, "fix the retry loop and check the log"),
]
ff = filing(*settled); dd, pp = dates(*settled)
check(f"4 a board of {len(settled)} settled items gives {len(ff) + len(dd)} findings from the filing and the dates passes", not ff and not dd and not pp, (ff, dd))

if fails:
    print(f"\n{len(fails)} of {len(ran)} checks failed"); sys.exit(1)
print(f"ok: audit his-move scenario, {len(ran)} checks")
