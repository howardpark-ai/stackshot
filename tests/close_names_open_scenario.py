"""Scenario test for the other direction of the close notice: a closed item names an open item (its description, outcome text or reason), and the mover of that open item is told to
recheck its steps — fixture items made by the test, no live store, no network, no server socket, no model call.

  1  named          an open item named in the closed item's description / outcome text / reason (and in the other form of the board's name) → its mover hears one notice
  2  batched        two named items of one mover → one notice; seven named → five told and a log line for the rest
  3  left out       a completed item, the closed item itself, an item that waits on it (its wake is the notice), an id that only starts like a named one
  4  once           the same close again (a reopen and a close) tells nobody a second time
  5  recipients     a member's item goes to its session, never the member; no session found → nothing sent, one log line, no error

    tests/run-suite close_names_open        → exit 0 / 1"""
import json, logging, os, pathlib, re, subprocess, sys, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="itemwaits-"); T = pathlib.Path(tmp)
toml = _instance.apply(_instance.base_toml(), keywords=True)
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/no-such-root", "{tmp}/transcripts"]', toml); assert n == 1
toml, n = re.subn(r"(?m)^require_marks = true", "require_marks = false", toml); assert n == 1
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "store/g", "fleet/a", "state/anchor-hub", "brain/projects", "transcripts/-home-x"): (T / d).mkdir(parents=True)
NAMES = ("home-owner", "home-stew", "team-back", "home-front", "home-other", "home-peer", "home-lost", "home-beta-front")
U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate(NAMES, 1)}
now0 = time.time(); DAY = 86400.0
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a", **({"gone": "2026-01-01T00:00:00Z"} if n == "home-lost" else {})} for n, u in U.items()}))
def proj(session, agents, back):
    return {"title": "x", "name": "x", "org": "home", "tags": [], "type": "project", "session": session, **({"role": "mark"} if session else {}), "status": "active", "board": [], "board_open": 0, "agents": agents, "back_agents": back}
(T / "store/projects.json").write_text(json.dumps({"pages": {
    "projects/alpha": proj("home-front", {"home-front": "the front", "team-back": "the back", "home-other": "the other"}, {"team-back": "the back", "home-other": "the other"})}}))
(T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\ndisplay-name: home-stew\nkeeper: home-front\nagents:\n  home-front: the front\n  background:\n    team-back: the back\n    home-other: the other\n---\n\n# Alpha\n")
(T / "store/next-id").write_text("900"); (T / "store/anchors.json").write_text("{}")
DESC = "- A thing\n- It lives here\n- Done when done"
NEW = "- The thing works now\n- It lives here\n- Finished when it ships"
def item(i, owner=None, status="open", letter="g", subject=None, desc=None, **meta):
    base = {"owner": owner or U["home-front"], "project": "projects/alpha", "next": "home-front: do the thing"}
    base.update(meta)
    su = now0 - 10 * DAY
    (T / f"store/{letter}/{i}.json").write_text(json.dumps({"id": str(i), "subject": subject or f"[home] item {i}", "description": desc or DESC, "status": status,
                                                              "updated": su, "state_updated": su, "confirmed": su, "metadata": base}))
def rd(i, letter="g"): return json.loads((T / f"store/{letter}/{i}.json").read_text())
def raw(i, letter="g"): return (T / f"store/{letter}/{i}.json").read_text()
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:1200]}" if got is not None else ""))
def refused(name, f, *want, none=()):
    try:
        out = f(); check(name, False, out)
    except Exception as e:
        check(name, all(w in str(e) for w in want) and not any(w in str(e) for w in none), str(e))
def passes(name, f, *want):
    try:
        out = f(); check(name, all(w in out for w in want), out)
    except Exception as e:
        check(name, False, str(e))
def refused_nw(name, i, f, *want, none=()):
    was = raw(i); refused(name, f, *want, none=none); check(name + " (nothing written)", raw(i) == was, None)
sys.path.insert(0, STACK); logging.disable(logging.INFO)
from stackshot.web import server; from stackshot.web.tools import anchors as _wt_anchors; from stackshot.web.tools import route as _wt_route; from stackshot.model import model_guards as mg
from stackshot.web.tools import get as _get_tool
from stackshot.service import update as _update_svc
from stackshot.router import router_live as _router_live
from stackshot.router import routing as _routing
from stackshot.model import model as _model
from stackshot.web import publish as _web_publish
from stackshot.web import page_debts as _web_page_debts
from stackshot.web.tools import complete as _wt_complete
from stackshot.web.tools import create as _wt_create
from stackshot.web.tools import get as _wt_get
from stackshot.web.tools import text as _wt_text
from stackshot.service import telling
_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
_web_page_debts._owing_note = lambda debtor: ""
told: list[tuple[str, str, str, str]] = []           # every notice the server sends: (gid(s), recipient, note, tag)
telling.tell_woken = lambda gid, owner, note, tag="wake", result=None: told.append((gid, owner, note, tag))
def close_told(since=0): return [t for t in told[since:] if t[3] == "close"]
OWN = _model.item_person().name
ZONE_HOURS = 4                                  # the instance timezone pinned above (Asia/Dubai, UTC+4, no DST)
FUT = time.strftime("%Y-%m-%d", time.gmtime(now0 + 5 * DAY + ZONE_HOURS * 3600))
FRONT, PEER, OTHER, BACK = U["home-front"], U["home-peer"], U["home-other"], U["team-back"]


from stackshot.github import ghsync as _gh
import contextlib, io
def SH(n): return _gh.shown(f"g{n}")            # an item id as a note shows it, from the item's number
TEXT = "- The thing works now\n- Finished when it ships"
def closes(i, by="home-front", **kw):
    return _wt_complete.stackshot_complete(SH(i), outcome="done", reason=kw.pop("reason", "all shipped"), outcome_text=kw.pop("outcome_text", TEXT), sender=by)
def named_told(since): return [t for t in close_told(since) if "is named by it" in t[2] or "are named in it" in t[2] or "is named in it" in t[2]]
def sink():
    buf = io.StringIO(); return buf, contextlib.redirect_stderr(buf)

# ---- 1. named in the description, the outcome text, the reason, and by another form of the board's name
item(4001, subject="[home] closed names in description", desc=None)
item(4002, needs=[PEER], mover="home-peer", subject="[home] open item one", next="home-peer: do the first part")
rw = rd(4001); rw["description"] = f"- Background\n- It touches {SH(4002)} in the middle\n- Done when done"; (T / "store/g/4001.json").write_text(json.dumps(rw))
n0 = len(told); closes(4001); c = named_told(n0)
check("1 named in the description: one notice, to the mover of the named item", len(c) == 1 and c[0][1] == PEER and c[0][0] == "g4002", c)
check("1 …it names the closed item, its outcome and reason, and asks for a recheck", bool(c) and SH(4001) in c[0][2] and "closed (done: all shipped)" in c[0][2] and "step or premise" in c[0][2] and "no action" in c[0][2], c[0][2][:400] if c else c)
check("1 …and changes nothing on the named item", rd(4002)["status"] == "open" and not (rd(4002)["metadata"].get("after") or rd(4002)["metadata"].get("hold")), rd(4002))

item(4003, subject="[home] closed names in outcome"); item(4004, needs=[PEER], mover="home-peer", subject="[home] open item two", next="home-peer: do it")
n0 = len(told); closes(4003, outcome_text=f"- Switched on by the output of {SH(4004)}\n- Finished when it ships"); c = named_told(n0)
check("1 named in the outcome text only", len(c) == 1 and c[0][0] == "g4004" and c[0][1] == PEER, c)

item(4005, subject="[home] closed names in reason"); item(4006, needs=[PEER], mover="home-peer", subject="[home] open item three", next="home-peer: do it")
n0 = len(told); closes(4005, reason=f"made {SH(4006)} unnecessary"); c = named_told(n0)
check("1 named in the reason only", len(c) == 1 and c[0][0] == "g4006", c)

real_names = _gh.id_names
_gh.id_names = lambda: ("board", "orchard")
try:
    item(4007, subject="[home] closed names by the other form"); item(4008, needs=[OTHER], mover="home-other", subject="[home] open item four", next="home-other: do it")
    n0 = len(told); closes(4007, outcome_text=f"- Replaces the step in orchard#4008\n- Finished when it ships"); c = named_told(n0)
finally:
    _gh.id_names = real_names
check("1 named as <board name>#N", len(c) == 1 and c[0][0] == "g4008" and c[0][1] == OTHER, c)

# ---- 2. batching and the limit
item(4010, subject="[home] closed names two"); item(4011, needs=[PEER], mover="home-peer", subject="[home] open item five", next="home-peer: do it"); item(4012, needs=[PEER], mover="home-peer", subject="[home] open item six", next="home-peer: do it")
n0 = len(told); closes(4010, outcome_text=f"- Touches {SH(4011)} and {SH(4012)}\n- Finished when it ships"); c = named_told(n0)
check("2 two named items with one mover → one batched notice naming both", len(c) == 1 and sorted(c[0][0].split(",")) == ["g4011", "g4012"] and "2 open items you move are named in it" in c[0][2], c)
item(4020, subject="[home] closed names seven")
for i in range(4021, 4028): item(i, needs=[PEER], mover="home-peer", subject=f"[home] open item {i}", next="home-peer: do it")
buf, ctx = sink()
n0 = len(told)
with ctx: closes(4020, outcome_text="- Touches " + ", ".join(SH(i) for i in range(4021, 4028)) + "\n- Finished when it ships")
c = named_told(n0)
check("2 seven named → five told (the first five, as the text names them)", len(c) == 1 and c[0][0].split(",") == [f"g{i}" for i in range(4021, 4026)], c)
check("2 …and one log line says how many were left", "2 not told" in buf.getvalue(), buf.getvalue())

# ---- 3. left out
item(4030, subject="[home] closed names left-out ones"); item(4031, status="completed", outcome="done", reason="x", needs=[], next="", subject="[home] already completed")
item(4032, needs=[BACK], mover="team-back", subject="[home] waits after it", after=["g4030"], hold=True, next="team-back: waits")
item(4033, needs=[PEER], mover="home-peer", subject="[home] a longer id is not it"); item(4034, needs=[PEER], mover="home-peer", subject="[home] id with a longer number", next="home-peer: do it")
item(40340, status="completed", outcome="done", reason="x", needs=[], next="", subject="[home] the longer number")
n0 = len(told)
closes(4030, outcome_text=f"- Touches {SH(4031)}, itself {SH(4030)}, {SH(4032)} and {SH(40340)}\n- Finished when it ships")
check("3 a completed item, the closed item itself and an id that only starts like a named one → no notice", named_told(n0) == [], named_told(n0))
check("3 a named item that waits on the closed one is woken, and told nothing more", [t[0] for t in told[n0:] if t[3] == "wake"] == ["g4032"] and not any("g4032" in t[0] for t in close_told(n0)), [(t[0], t[3]) for t in told[n0:]])
check("3 …and 4034, whose number only starts like 40340, was not told", not any("g4034" in t[0] for t in told[n0:]), [t[0] for t in told[n0:]])

# ---- 4. once
item(4040, subject="[home] closed names one", ); item(4041, needs=[PEER], mover="home-peer", subject="[home] open item seven", next="home-peer: do it")
n0 = len(told); closes(4040, outcome_text=f"- Touches {SH(4041)}\n- Finished when it ships"); first = named_told(n0)
n1 = len(told); telling.tell_close_names("g4040", "done", "all shipped", "home-front"); again = named_told(n1)
_update_svc._update(SH(4040), status="open", sender="home-front", next="home-front: look again")
n2 = len(told); closes(4040, outcome_text=f"- Touches {SH(4041)}\n- Finished when it ships"); third = named_told(n2)
check("4 the same close told once: a retry and a reopen-and-close tell nobody again", len(first) == 1 and again == [] and third == [], (first, again, third))

# ---- 5. recipients
item(4050, subject="[home] closed names a member's item", needs=[PEER], next=""); item(4051, needs=["decision"], mover=OWN, ask="Decide: x · Recommend: y · Stakes: z · By: no date", subject="[home] a member's item", next=f"{OWN}: decide", owner=U["home-other"])
real_holds = _router_live.holds
_router_live.holds = lambda project, sid, stand_in_too=False: False
try:
    n0 = len(told); closes(4050, by="home-peer", outcome_text=f"- Touches {SH(4051)}\n- Finished when it ships"); c = named_told(n0)
finally:
    _router_live.holds = real_holds
check("5 a member's item: the notice goes to a session, never to the member", len(c) == 1 and c[0][1] and c[0][1] != OWN and c[0][1] in U.values(), c)
real_nt = telling.notice_to; telling.notice_to = lambda m: []
item(4052, subject="[home] closed names an item with no session", needs=[PEER], next=""); item(4053, needs=["decision"], mover=OWN, ask="Decide: x · Recommend: y · Stakes: z · By: no date", subject="[home] a member's item two", next=f"{OWN}: decide", owner=U["home-other"])
buf, ctx = sink()
try:
    n0 = len(told)
    with ctx: out = closes(4052, by="home-peer", outcome_text=f"- Touches {SH(4053)}\n- Finished when it ships")
finally:
    telling.notice_to = real_nt
check("5 no session found → nothing sent, one log line, and the close went through", named_told(n0) == [] and "has no session to tell" in buf.getvalue() and rd(4052)["status"] == "completed", (buf.getvalue(), out[-200:]))

# ---- a failure never fails the close
real_cn = telling.tell_close_names; telling.tell_close_names = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom"))
item(4060, subject="[home] closes though the notice fails")
buf, ctx = sink()
with ctx: out = closes(4060)
telling.tell_close_names = real_cn
check("5 a notice that fails is a log line, never a failed close", rd(4060)["status"] == "completed" and "not told" in buf.getvalue(), buf.getvalue())

print(("ok" if not fails else "FAILED") + f": close names open scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)
