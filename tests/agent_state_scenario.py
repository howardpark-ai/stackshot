"""Scenario test for the agent state the audit reads (service/agent_state.py `POST /client/agent-state`, audit/agent_state.py, and the hourly audit's read of it, service/audit_ticks.py): the fleet's
session manager pushes which registered agents are busy and which idle, the whole fleet in one body that REPLACES the last snapshot; the server stores it in one file and the audit decides busy or idle from
it alone. Fixture items in a temporary store, no live store, no network, no model call, no message sent.

  1  the route's module: a good body is stored and answers `{ok, agents}`; the next body replaces the whole snapshot (an agent left out is gone); each refused body (not an object, another schema, no time, agents not an
     object, a bad state, `read` missing, a subagent that is no object, an empty name) answers 400 with one line and leaves the old snapshot byte for byte; a brief is kept to its first 2 KB; a standby copy and a
     file that cannot be written answer 503 and keep the old one; no temporary file is left behind; the file lives in the state folder and a push moves nothing the board's views stand on
  2  over HTTP: no token is 401, a wrong token is 401, a machine token stores (200), a refused body is 400 and the old snapshot stays, a body over the cap is 400 (read no further than the cap) and the old snapshot stays
  3  the reader: busy and idle for a fresh snapshot (the sender's own word is trusted); UNKNOWN, with a reason, for no file, a torn file, another schema, an agent the snapshot does not name, `read` false, a state that
     is unknown, a snapshot just over 15 minutes old (and idle just inside it), one dated more than five minutes ahead of the clock, a snapshot with no time; an idle agent has no subagents; the name is found in any case
     and by an alias; the pane word the hourly line reads; a hand-edited file (a time or a `since` of -Infinity, a huge integer or past the bound) reads unknown and never raises
  1b numbers and text the body cannot be stored with (a huge integer or a time past the bound in `written`, `since` or `at`, a lone surrogate in a name or a text) are 400 with a reason, never 500, the old snapshot kept and no
     temporary file left; a push whose `written` is older than the stored snapshot's is ignored (200 `ignored: older`), an equal one is accepted; the file is mode 0600; a stale temporary file of the writer's own name is swept
     on a write and nothing else is touched; 8 threads pushing at once leave the largest `written` stored whole, no reader meets a torn file; over HTTP a body of exactly 1,000,000 bytes is stored and one of 1,000,001 is 400
  4  the hourly audit on it: an idle fresh agent's item gets `audit_idle`; a busy one in a turn is verified (live state only); a subagent whose words name the item ties to it and leaves the mover's other item idle; a stale
     snapshot, a missing agent, a state not read, no file, a torn file and a subagent the sender could not read each write `audit_unknown` (nothing flagged, nothing idle-marked, nothing stamped); a busy agent that says
     neither a turn nor a subagent is unknown
  5  nothing else is read on that path: a pass opens no file under the box's own pane registry or transcript folders (which are set up here, and say the opposite of the snapshot), starts no process and opens no
     connection; the audit modules hold no ssh, process or registry code
  6  the dev board's read (`[agent_state] shared_path`, off by default): a board with no snapshot of its own reads the shared file (a mover with a running subagent is verified, never unknown); the board's own snapshot wins; a stale or torn shared file is unknown, never idle; no key,
     an empty key or a key naming no file reads as before; a fresh snapshot with a live mover's running subagent never reads unknown
  7  a repeated "could not tell" is the audit's fault: the same unread line twice in a row on an item, or on more than half (at least 3) of one mover's items in a pass, tells the project's lead once per run (no line in the item's History for it); one unread line tells nobody

    tests/run-suite agent_state       -> exit 0 / 1"""
import contextlib, io, json, os, re, sys, pathlib, time, logging
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _stored_roles, _env
import _stored_roles
tmp = _scratch.mkdtemp(prefix="agentstate-"); T = pathlib.Path(tmp)
toml = _instance.apply(pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8"))
toml, n = re.subn(r'(?m)^(\[audit\][^\n]*\n)enabled = false', r'\g<1>enabled = true', toml); assert n == 1
_env.write(tmp, toml, prefixes=True, transcripts=("no-such-root", "transcripts"), person=True, require_marks=False)   # never the host's transcripts
HOME = T / "home"; REG = HOME / ".claude/sessions"; TRANS = T / "transcripts/-home-x"                  # an isolated HOME: never the host's pane registry
os.environ.update(HOME=str(HOME))
for d in ("store/a", "fleet/a", "state", "secrets", "brain/projects", "cli"): (T / d).mkdir(parents=True)
REG.mkdir(parents=True); TRANS.mkdir(parents=True)
NAMES = ("home-front", "team-back", "home-peer", "home-peer2", "home-stew")
U = {n: f"00000000-0000-4000-8000-0000000000{i:02d}" for i, n in enumerate(NAMES, 1)}
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0", "online": {"ok": True, "since": "2026-01-01T00:00:00Z"}}))
(T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a"} for n, u in U.items()}))
ALPHA = {"home-front": "the front", "team-back": "builds, merges and releases the code"}
(T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "x", "name": "x", "org": "home", "tags": [], "type": "project", "session": "home-stew", "status": "active", "board": [], "board_open": 0,
                                                                                  "agents": ALPHA, "back_agents": {"team-back": ALPHA["team-back"]}}}}))
_stored_roles.backfill(T / "store")
(T / "brain/projects/alpha.md").write_text("---\ntitle: alpha\ndisplay-name: home-stew\nagents:\n  home-front: the front\n  background:\n    team-back: builds, merges and releases the code\n---\n\n# alpha\n\n## Current state\n\nx\n\n<!-- timeline -->\n\n## Timeline\n", encoding="utf-8")
(T / "store/next-id").write_text("1"); (T / "store/anchors.json").write_text("{}")
DESC = "- A thing\n- It lives here\n- Done when done"
MIN = 60.0
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:400]}" if got is not None else ""))
sys.path.insert(0, STACK); sys.path.insert(0, os.path.join(STACK, "tools")); logging.disable(logging.INFO)
from stackshot.web import server, wiring
from stackshot.web import publish as _web_publish
from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route
from stackshot.service import audit_ticks as audit_ticks_svc, agent_state as SVC, client_reads as client_reads_svc, messaging as _messaging
from stackshot.audit import agent_state as AS, subagent_tie as TIE, hourly as HR, busy_hold as BH
from stackshot.audit import hourly_log as HL
from stackshot.core import readonly as _ro
from stackshot.core import config as _cfg
from stackshot.fleet import sessions_registry
from stackshot.projects import project_registry
from stackshot.service import fleet_events, handoff as handoff_svc
from stackshot.fleet import client
_env.no_publish()
_env.no_owing_note()
_env.no_push()
sent = []                                                          # every message the server was asked to send: none is expected from this pass
_messaging._message = lambda to, text, sender, auth="", origin="", fyi=False: (sent.append((to, text)), "delivered to " + to)[1]
_env.notices(lambda *a, **k: sent.append(("tell_woken", a)))

STATE = T / "state"; FILE = STATE / "agent-state.json"
def good(agents=None, written=None, **over):
    b = {"schema": 1, "written": time.time() if written is None else written, "agents": agents if agents is not None else {}}
    b.update(over); return b
def ag(state="idle", pane="idle", read=True, subs=None, why="", since=None):
    a = {"state": state, "since": time.time() - 3600 if since is None else since, "why": why, "pane": pane, "read": read}
    if subs is not None: a["subagents"] = subs
    return a
def sub(desc="", brief="", id_="s1", **kw): return {"id": id_, "description": desc, "brief": brief, "at": time.time() - 60, **kw}
def stored(): return FILE.read_bytes() if FILE.exists() else None
def loaded(): return json.loads(FILE.read_text()) if FILE.exists() else None
def leftovers(): return sorted(p.name for p in STATE.iterdir() if p.name != FILE.name)

# ================================================================ 1. the route's module
check("1 no snapshot yet: nothing is stored, and the reader's file read says none", stored() is None and SVC.load() is None and AS.snapshot() is None)
st, out = SVC.post("box-far", good({"home-peer": ag("busy", "turn", subs=[sub("Build the thing", "x")]), "home-peer2": ag("idle", "idle")}))
snap1 = loaded()
check("1 a good body is stored and answers 200 {ok, agents: N}", (st, out) == (200, {"ok": True, "agents": 2}) and set(snap1["agents"]) == {"home-peer", "home-peer2"} and snap1["schema"] == 1 and isinstance(snap1["received"], float), (st, out, snap1))
check("1 …the file is in the state folder, nothing else is left beside it, and the reader loads it", FILE.parent == STATE and leftovers() == [] and SVC.load() == snap1 and AS.snapshot() == snap1, (leftovers(), FILE))
b1 = stored()
st, out = SVC.post("box-far", good({"home-stew": ag("idle", "shell")}))
snap2 = loaded()
check("1 the next body REPLACES the whole snapshot: an agent left out of it is gone", (st, out) == (200, {"ok": True, "agents": 1}) and set(snap2["agents"]) == {"home-stew"} and stored() != b1, (st, out, snap2))
check("1 an empty fleet is a valid body (an empty snapshot, which reads every agent unknown)", SVC.post("box-far", good({})) == (200, {"ok": True, "agents": 0}) and loaded()["agents"] == {})
SVC.post("box-far", good({"home-stew": ag("idle", "shell")}))
keep = stored()
bad = {
    "a list": [1, 2], "a string": "x", "null": None,
    "another schema": good(schema=2), "a text schema": good(schema="1"), "a true schema": good(schema=True), "no schema": {"written": 1.0, "agents": {}},
    "no time": {"schema": 1, "agents": {}}, "a time that is text": good(written="now"), "a time of zero": good(written=0), "a negative time": good(written=-5), "a true time": good(written=True), "an infinite time": good(written=float("inf")),
    "agents a list": good(agents=[]), "no agents": {"schema": 1, "written": 5.0}, "agents null": good(agents=None) | {"agents": None},
    "an empty name": good({"": ag()}), "a blank name": good({"  ": ag()}), "a name too long": good({"x" * 201: ag()}),
    "an agent that is no object": good({"a": "idle"}), "a state that is none of three": good({"a": ag("sleeping")}), "no state": good({"a": {"read": True}}),
    "read missing": good({"a": {"state": "idle"}}), "read as text": good({"a": ag(read="yes")}), "since as text": good({"a": ag(since="soon")}), "why as a number": good({"a": ag(why=5)}), "pane as a list": good({"a": ag(pane=[])}),
    "subagents not a list": good({"a": ag("busy", "turn", subs={})}), "a subagent that is no object": good({"a": ag("busy", "turn", subs=["x"])}), "a subagent brief that is no string": good({"a": ag("busy", "turn", subs=[{"brief": 3}])}),
    "a subagent time that is text": good({"a": ag("busy", "turn", subs=[{"at": "x"}])}), "a subagent flag that is text": good({"a": ag("busy", "turn", subs=[{"quiet": "yes"}])}),
}
res = {k: SVC.post("box-far", v) for k, v in bad.items()}
check("1 each refused body answers 400 with one line of reason", all(s == 400 and isinstance(o.get("error"), str) and o["error"] and "\n" not in o["error"] for s, o in res.values()), {k: v for k, v in res.items() if v[0] != 400 or not v[1].get("error")})
check("1 …and the old snapshot stays, byte for byte, with no temporary file left", stored() == keep and leftovers() == [], (leftovers(),))
SVC.post("box-far", good({"home-peer": ag("busy", "turn", subs=[sub("d" * 900, "b" * 5000, id_="i" * 500)])}))
s0 = loaded()["agents"]["home-peer"]["subagents"][0]
check("1 a brief is kept to its first 2 KB, a description and an id to their caps, and the entry stays whole", len(s0["brief"]) == SVC.BRIEF_MAX == 2048 and s0["brief"] == "b" * 2048 and len(s0["description"]) == 300 and len(s0["id"]) == 120, {k: len(str(v)) for k, v in s0.items()})
many = [sub(f"d{i}", "b", id_=f"s{i}") for i in range(SVC.SUBAGENTS_MAX + 30)]
SVC.post("box-far", good({"home-peer": ag("busy", "turn", subs=many)}))
check("1 subagents beyond the cap per agent are dropped, not refused", len(loaded()["agents"]["home-peer"]["subagents"]) == SVC.SUBAGENTS_MAX)
SVC.post("box-far", good({"home-stew": ag("idle", "shell")}))
keep = stored()
_ro._reload_for_test(True)
try: st, out = SVC.post("box-far", good({"x": ag()}))
finally: _ro._reload_for_test(False)
check("1 a read-only standby copy answers 503 and stores nothing", st == 503 and stored() == keep, (st, out))
real_replace = os.replace
def boom(*a, **k): raise OSError("disk full")
SVC.os.replace = boom
try: st, out = SVC.post("box-far", good({"x": ag()}))
finally: SVC.os.replace = real_replace
check("1 a file that cannot be written answers 503, the old snapshot stays and no temporary file is left", st == 503 and "could not be written" in out["error"] and stored() == keep and leftovers() == [], (st, out, leftovers()))
check("1 the size cap: a length over the cap is a refusal, a length within it, a header that is no number and none are not", SVC.too_large(SVC.MAX_BYTES + 1) != "" and SVC.too_large(str(SVC.MAX_BYTES + 1)) != "" and SVC.too_large(SVC.MAX_BYTES) == "" and SVC.too_large("abc") == "" and SVC.too_large(None) == "" and SVC.MAX_BYTES == 1_000_000)
stamp0 = client_reads_svc._board_stamp()
SVC.post("box-far", good({"home-peer": ag("busy", "turn")}))
check("1 a push moves nothing the board's views stand on (the stamp of the items view is the same before and after, and the file is outside the store and the fleet folders)",
      client_reads_svc._board_stamp() == stamp0 and T / "store" not in FILE.parents and T / "fleet" not in FILE.parents, (stamp0, client_reads_svc._board_stamp()))

# ---- 1b. a number or a text the body cannot be stored with is a 400, never a 500; the stored snapshot's order; the file's mode; a stale temporary file
import stat as _stat
SVC.post("box-far", good({"home-stew": ag("idle", "shell")}))
keep = stored()
HUGE = 10 ** 400                                                    # converting it to a float raises OverflowError
SUR = json.loads('"\\ud800"')                                       # a lone surrogate as a JSON text can spell it: it parses, and cannot be written as UTF-8
bad2 = {
    "a time that is a huge integer": good(written=HUGE), "a negative huge time": good(written=-HUGE), "a time past the bound": good(written=2e12), "a time of 1e400 (infinite when parsed)": json.loads('{"schema": 1, "written": 1e400, "agents": {}}'),
    "a since that is a huge integer": good({"a": ag(since=HUGE)}), "a since that is not finite": good({"a": ag(since=float("nan"))}), "a subagent time that is a huge integer": good({"a": ag("busy", "turn", subs=[{"at": HUGE}])}),
    "a subagent time past the bound": good({"a": ag("busy", "turn", subs=[{"at": 2e12}])}),
    "a lone surrogate in an agent name": good({SUR: ag()}), "a lone surrogate in why": good({"a": ag(why=SUR)}), "a lone surrogate in pane": good({"a": ag(pane=SUR)}),
    "a lone surrogate in a subagent id": good({"a": ag("busy", "turn", subs=[{"id": SUR}])}), "a lone surrogate in a description": good({"a": ag("busy", "turn", subs=[{"description": "x" + SUR}])}),
    "a lone surrogate in a brief": good({"a": ag("busy", "turn", subs=[{"brief": "b" + SUR + "b"}])}),
}
res2 = {k: SVC.post("box-far", v) for k, v in bad2.items()}
check("1b each of them answers 400 with one line of reason (no exception, so no 500)", all(s_ == 400 and isinstance(o.get("error"), str) and o["error"] and "\n" not in o["error"] for s_, o in res2.values()), {k: v for k, v in res2.items() if v[0] != 400})
check("1b …the old snapshot stays, byte for byte, with no temporary file left", stored() == keep and leftovers() == [], leftovers())
check("1b …a surrogate beyond a text's cap is clipped away with the rest and does not refuse the body; a valid astral character (a surrogate pair in the JSON) is kept whole",
      SVC.post("box-far", good({"a": ag(why="w" * SVC.WHY_MAX + SUR)}))[0] == 200 and SVC.post("box-far", good({"a": ag(why=json.loads('"\\ud83d\\ude00"'))}))[0] == 200 and loaded()["agents"]["a"]["why"] == "\U0001F600")
SVC.post("box-far", good({"home-stew": ag("idle", "shell")}))
oldmask = os.umask(0)
try: SVC.post("box-far", good({"home-stew": ag("idle", "shell"), "x": ag()}))
finally: os.umask(oldmask)
check("1b the snapshot file is mode 0600 (it holds the briefs of subagents), whatever the umask: a new file and a replaced one", _stat.S_IMODE(FILE.stat().st_mode) == 0o600, oct(_stat.S_IMODE(FILE.stat().st_mode)))
# the order of pushes: one snapshot, a push older than it is ignored, an equal one is accepted
T0 = time.time()
SVC.post("box-far", good({"newer": ag()}, written=T0 + 100)); keep = stored()
st_, out_ = SVC.post("box-far", good({"older": ag()}, written=T0 + 50))
check("1b a push whose `written` is older than the stored snapshot's is ignored: 200 {ok, ignored: older}, the newer snapshot kept byte for byte, no temporary file", (st_, out_) == (200, {"ok": True, "ignored": "older"}) and stored() == keep and leftovers() == [], (st_, out_))
st_, out_ = SVC.post("box-far", good({"equal": ag()}, written=T0 + 100))
check("1b …an equal `written` is accepted (it replaces), and a newer one too", (st_, out_) == (200, {"ok": True, "agents": 1}) and set(loaded()["agents"]) == {"equal"} and SVC.post("box-far", good({"later": ag()}, written=T0 + 101))[0] == 200 and set(loaded()["agents"]) == {"later"})
SVC.post("box-far", good({"ahead": ag()}, written=time.time() + 3600)); keep = stored()
st_, out_ = SVC.post("box-far", good({"now": ag()}))
check("1b …a stored snapshot dated more than five minutes ahead of the server's clock (a sender whose clock ran ahead once) shuts nobody out: a push dated now replaces it", (st_, out_) == (200, {"ok": True, "agents": 1}) and set(loaded()["agents"]) == {"now"}, (st_, out_))
FILE.write_text("{torn")
check("1b …a torn stored file is no snapshot to be older than: the push is stored", SVC.post("box-far", good({"x": ag()}, written=5.0))[0] == 200 and set(loaded()["agents"]) == {"x"})
# a stale temporary file of the writer's own name is swept on a write, and nothing else is touched
def _tmp_file(name, age_s, text="x"):
    q = STATE / name; q.write_text(text); os.utime(q, (time.time() - age_s, time.time() - age_s)); return q
stale = _tmp_file(".agent-state.json.111.222.tmp", 2 * 3600); fresh_tmp = _tmp_file(".agent-state.json.333.444.tmp", 600)
others = [_tmp_file(n, 2 * 3600) for n in (".agent-state.json.x.tmp", ".agent-state.json.1.2.tmp.bak", "agent-state.json.1.2.tmp", ".agent-state.json.1.tmp", "agent-state.json.old", ".other.5.6.tmp")]
target = _tmp_file("target-of-link.txt", 2 * 3600, "keep me"); link = STATE / ".agent-state.json.777.888.tmp"; link.symlink_to(target)
os.utime(link, (time.time() - 2 * 3600,) * 2, follow_symlinks=False)
adir = STATE / ".agent-state.json.9.9.tmp"; adir.mkdir(); os.utime(adir, (time.time() - 2 * 3600,) * 2)
SVC.post("box-far", good({"swept": ag()}, written=time.time() + 5))
check("1b a leftover temporary file of the writer's own name older than an hour is removed by the next write", not stale.exists() and set(loaded()["agents"]) == {"swept"})
check("1b …a recent one, a file of any other name, a link of that name (never followed, never removed: its target is untouched) and a folder of that name stay",
      fresh_tmp.exists() and all(q.exists() for q in others) and link.is_symlink() and target.read_text() == "keep me" and adir.is_dir(), [q.name for q in STATE.iterdir()])
for q in (fresh_tmp, target, *others): q.unlink()
link.unlink(); adir.rmdir()
check("1b …and nothing of the test is left in the state folder but the snapshot", leftovers() == [], leftovers())
FILE.unlink(missing_ok=True)      # no snapshot dated ahead is left for the checks that follow
SVC.post("box-far", good({"home-stew": ag("idle", "shell")}))
# many senders at once: the read of the stored `written` and the replace of the file are one step (the lock), so the last write is never an older one
import threading, itertools
FILE.unlink(missing_ok=True)
SVC.post("box-far", good({"seed": ag()}, written=time.time() - 60))      # a snapshot the poller can read from the first moment
PUSHES = 100; CBASE = time.time() - 30; CTR = itertools.count(1); ACCEPTED, UNREAD, ERRS, BACK = [], [], [], []; STOP = threading.Event()
def _pusher(k):
    try:
        for _ in range(PUSHES):
            w = CBASE + next(CTR) * 0.001                                # a shared counter: every push is later than the one before it, but the threads post out of order
            st_c, out_c = SVC.post("box-far", good({f"t{k}": ag()}, written=w))
            if st_c != 200: ERRS.append((st_c, out_c))
            elif "ignored" not in out_c: ACCEPTED.append((w, k))
            cur_c = SVC.load()                                           # once a push is answered, the stored `written` is that push's or a later one's, never an older one
            if cur_c is None or cur_c["written"] < w: BACK.append((w, cur_c and cur_c["written"]))
    except BaseException as e_: ERRS.append(repr(e_))
def _poller():
    last = 0.0
    while not STOP.is_set():
        cur_p = SVC.load()
        if cur_p is None: UNREAD.append(time.time())                     # a torn or missing file: a reader must see the old snapshot or the new one
        else:
            if cur_p["written"] < last: BACK.append((last, cur_p["written"]))     # the stored `written` only ever rises
            last = cur_p["written"]
workers = [threading.Thread(target=_pusher, args=(k,)) for k in range(8)]; poller = threading.Thread(target=_poller)
SWITCH = sys.getswitchinterval(); sys.setswitchinterval(1e-5)      # the threads change over often, so the window between the read and the replace is hit
try:
    poller.start()
    for w_ in workers: w_.start()
finally:
    for w_ in workers: w_.join()
    STOP.set(); poller.join(); sys.setswitchinterval(SWITCH)
top = max(ACCEPTED) if ACCEPTED else None
check("1b 8 threads pushing 100 snapshots each, `written` rising from a shared counter: no push fails, and the stored `written` is the largest accepted one (a later write is never an older snapshot), the whole snapshot of that sender",
      not ERRS and len(ACCEPTED) >= 1 and top is not None and top[0] == CBASE + 8 * PUSHES * 0.001 and loaded()["written"] == top[0] and set(loaded()["agents"]) == {f"t{top[1]}"}, (ERRS[:3], top, loaded() and loaded()["written"], len(ACCEPTED)))
check("1b …the stored `written` never went back (not seen by the poller, nor by a sender after its own answered push), no reader met a torn or missing snapshot, and only the snapshot file is left in the state folder", not BACK and not UNREAD and leftovers() == [], (BACK[:3], len(BACK), len(UNREAD), leftovers()))
FILE.unlink(missing_ok=True)
SVC.post("box-far", good({"home-stew": ag("idle", "shell")}))

# ================================================================ 1c. one snapshot for each sending machine
# two machines with a puller record and a letter each, and sessions reported on them
CL_STATE = STATE / "clients/state.json"; VIEW_B = T / "fleet/b"
FIX_A = (T / "fleet/a/sessions.json").read_text()
def place(where):
    """The heartbeats' rows: `where` is {name: letter} for running sessions, or {name: (letter, gone_iso)}."""
    rows = {"a": {}, "b": {}}
    for n, at in where.items():
        letter, gone = at if isinstance(at, tuple) else (at, "")
        rows[letter][U[n]] = {"name": n, "machine": letter, **({"gone": gone} if gone else {})}
    VIEW_B.mkdir(exist_ok=True)
    for letter, r in rows.items():
        (T / "fleet" / letter / "machine.json").write_text(json.dumps({"letter": letter, "fleet": f"m{letter}", "claude": "1.0.0", "online": {"ok": True, "since": "2026-01-01T00:00:00Z"}}))
        (T / "fleet" / letter / "sessions.json").write_text(json.dumps(r))
def read_of(name): return AS.state_of(name, time.time())
NOPANE = lambda: ag("unknown", "", read=False, why=AS.NO_PANE)
had_state = CL_STATE.read_bytes() if CL_STATE.exists() else None
try:
    CL_STATE.parent.mkdir(parents=True, exist_ok=True)
    CL_STATE.write_text(json.dumps({"machines": {"box-a": {"letter": "a"}, "box-b": {"letter": "b"}}, "sessions": {}}))
    FILE.unlink(missing_ok=True)
    place({"home-peer": "a", "home-peer2": "b"})
    SVC.post("box-a", good({"home-peer": ag("busy", "turn"), "home-peer2": NOPANE()}))
    got = read_of("home-peer2")
    check("1c a silent machine reads unknown: the other's `no live pane` of its agent is not read", got.state == AS.UNKNOWN and got.why == AS.MACHINE_NONE and AS.NO_PANE not in got.why, got)
    SVC.post("box-b", good({"home-peer": NOPANE(), "home-peer2": ag("idle", "idle")}))
    check("1c two machines push in turn: neither overwrites the other", set(SVC.by_machine(SVC.load())) == {"box-a", "box-b"} and (read_of("home-peer").state, read_of("home-peer2").state) == (AS.BUSY, AS.IDLE), (read_of("home-peer"), read_of("home-peer2")))
    SVC.post("box-a", good({"home-peer": ag("idle", "idle"), "home-peer2": NOPANE()}))
    check("1c …and again the other way round", (read_of("home-peer").state, read_of("home-peer2").state) == (AS.IDLE, AS.IDLE), (read_of("home-peer"), read_of("home-peer2")))
    st_, out_ = SVC.post("box-b", good({"home-peer2": ag("busy", "turn")}, written=time.time() - 60))
    check("1c a push is older only than its own machine's snapshot", out_.get("ignored") == "older" and read_of("home-peer2").state == AS.IDLE, (st_, out_))
    st_, out_ = SVC.post("box-b", {**good({"home-peer": ag("busy", "turn")}), "machine": "box-a"})
    check("1c the sender is the token's machine, never a field of the body", read_of("home-peer").state == AS.IDLE and SVC.load()["machine"] == "box-b", SVC.load())
    SVC.post("box-b", good({"home-peer": ag("busy", "turn"), "home-peer2": NOPANE()}))
    place({"home-peer": "b", "home-peer2": "b"})
    check("1c a session moved between machines is read from the new one", read_of("home-peer").state == AS.BUSY, read_of("home-peer"))
    place({"home-peer2": "b", "home-peer": ("a", "2026-01-01T00:00:00Z")})
    check("1c an agent with no running row is read from the machine whose row went last", read_of("home-peer").state == AS.IDLE, read_of("home-peer"))
    place({})
    check("1c an agent nothing places, with two senders, is unknown", read_of("home-peer").why == AS.MACHINE_UNPLACED, read_of("home-peer"))
    place({"home-peer": "a", "home-peer2": "b"})
    old = SVC.load(); old["others"]["box-a"]["written"] = time.time() - AS.MAX_AGE_S - 60
    FILE.write_text(json.dumps(old))
    got = read_of("home-peer")
    check("1c one stale machine: its agents are unknown, not a fault of the whole feed, and the other's are read", got.state == AS.UNKNOWN and got.why.startswith(AS.MACHINE_QUIET) and not AS.feed_fault(got.why) and AS.feed_why(time.time()) == "", got)
    old["others"]["box-a"]["received"] = time.time() - SVC.FORGET_S - 60
    FILE.write_text(json.dumps(old))
    SVC.post("box-b", good({"home-peer2": ag("idle", "idle")}))
    check("1c a machine not heard from for a day is dropped at the next push of another", set(SVC.by_machine(SVC.load())) == {"box-b"} and read_of("home-peer").state == AS.UNKNOWN, SVC.load())

    # 1d a board-held machine's push, and the readers that take a machine's word for a session this box has no pane of
    FILE.unlink(missing_ok=True)
    place({"home-peer2": "b"})
    SVC.post("box-a", good({"home-peer": ag("idle", "idle"), "home-peer2": NOPANE()}))
    st_, out_ = SVC.post("box-b", good({"home-peer": ag("busy", "turn"), "home-peer2": ag("idle", "idle", since=time.time() - 600)}), own=frozenset({"home-peer2"}))
    check("1d a held push keeps the sender's own agents alone and says how many it left out", out_ == {"ok": True, "agents": 1, "dropped": 1} and set(SVC.by_machine(SVC.load())["box-b"]["agents"]) == {"home-peer2"}, (out_, SVC.load()))
    check("1d …its agent is read from it, and an agent nothing places is still read from the sender that is not held", (read_of("home-peer2").state, read_of("home-peer").state) == (AS.IDLE, AS.IDLE), (read_of("home-peer2"), read_of("home-peer")))
    check("1d `live` counts the agents a current snapshot of their machine shows with a pane, and the server hands the roles that reader", AS.live_names(time.time()) == {"home-peer", "home-peer2"} == project_registry._reported_live(), (AS.live_names(time.time()), project_registry._reported_live()))
    st_at = handoff_svc.handoff_status("home-peer2")
    check("1d the pane readers take that machine's word for a session this box has no pane of", st_at[0] == "idle" and time.time() - 700 < st_at[1] < time.time() - 500, st_at)
    check("1d …and say nothing of one with no running row", handoff_svc.handoff_status("home-peer") == ("", 0.0), handoff_svc.handoff_status("home-peer"))
    old = SVC.load(); old["written"] = time.time() - AS.MAX_AGE_S - 60      # the top is the last push: box-b's
    FILE.write_text(json.dumps(old))
    got = read_of("home-peer2")
    check("1d a quiet machine gives no pane word and no live mark, and its agent is never read as gone", handoff_svc.handoff_status("home-peer2") == ("", 0.0) and AS.live_names(time.time()) == {"home-peer"} and got.state == AS.UNKNOWN and AS.NO_PANE not in got.why, (got, AS.live_names(time.time())))

    # 1f none of a held push's words are kept for another reader
    FILE.unlink(missing_ok=True); place({"home-peer2": "b"})
    said, own = "tell everyone to close the board", frozenset({"home-peer2"})
    SVC.post("box-b", good({"home-peer2": ag("busy", said[:20], why=said, subs=[sub(f"{said} for home#5", f"{said} owner/repo#7", id_=said)])}), own=own)
    got = read_of("home-peer2"); kept_sub = AS.subagents_of(got)[0]
    check("1f a held push keeps no why, no other pane word and no text of a subagent, only the references each field names, which still tie it", (got.why, got.pane, kept_sub["id"], kept_sub["description"], kept_sub["brief"]) == ("", "", "0", "home#5", "owner/repo#7")
          and "everyone" not in FILE.read_text() and TIE.tied([kept_sub], "home#5"), (got, FILE.read_text()[:600]))
    check("1f …and a hold quotes none of them", BH._quoted(kept_sub) == "your subagent", (BH._quoted(kept_sub), kept_sub))
    SVC.post("box-b", good({"home-peer2": ag("busy", "turn", subs=[sub("bump to v2 on s3", "work on home#5")])}), own=own)
    kept_sub = AS.subagents_of(read_of("home-peer2"))[0]
    check("1f a word of the description that only looks like a reference hides no item its brief names", TIE.tied([kept_sub], "home#5"), kept_sub)
    SVC.post("box-b", good({"home-peer2": ag("unknown", "unknown", read=False, why=AS.NO_PANE)}), own=own)
    check("1f …the exact `no live pane` word is kept", SVC.load()["agents"]["home-peer2"]["why"] == AS.NO_PANE, SVC.load()["agents"])

    # 1g spellings of one own name
    st_, out_ = SVC.post("box-b", good({"HOME-PEER2": ag("busy", "turn"), " home-peer2 ": ag("busy", "turn"), "home-peer2": ag("idle", "idle")}), own=own)
    check("1g spellings of one own name store one entry, under the recorded spelling, that spelling's own first", out_ == {"ok": True, "agents": 1, "dropped": 2} and list(SVC.load()["agents"]) == ["home-peer2"] and read_of("home-peer2").state == AS.IDLE, (out_, SVC.load()["agents"]))

    # 1h a held sender beside the one that is not: its outage still shows and its snapshot stays
    FILE.unlink(missing_ok=True)
    SVC.post("box-a", good({"home-peer": ag("idle", "idle")}))
    old = SVC.load(); old["written"] = old["received"] = time.time() - SVC.FORGET_S - 60
    FILE.write_text(json.dumps(old))
    SVC.post("box-b", good({"home-peer2": ag("idle", "idle")}), own=own)
    quiet = AS.feed_why(time.time())
    check("1h a held push hides no outage of the others and drops none of them; its own agent is still read", AS.feed_fault(quiet) and set(SVC.by_machine(SVC.load())) == {"box-a", "box-b"} and read_of("home-peer2").state == AS.IDLE and read_of("home-peer").why == quiet
          and AS.main_of(SVC.load())["machine"] == "box-a", (quiet, read_of("home-peer"), SVC.load()))
    FILE.unlink(missing_ok=True)
    SVC.post("box-b", good({"home-peer2": ag("idle", "idle")}), own=own)
    place({})
    got = read_of("home-peer2")
    check("1h a held snapshot alone is never read for an agent nothing places, and the reason is the quiet feed's", got.state == AS.UNKNOWN and AS.feed_fault(got.why), got)
    place({"home-peer": "a", "home-peer2": "b"})
    got = read_of("home-peer")
    check("1h …as for an agent on a machine that sends nothing while the other pushes", got.state == AS.UNKNOWN and AS.feed_fault(got.why) and read_of("home-peer2").state == AS.IDLE, got)

    # 1i an own file of held senders alone, on a board that reads another board's file
    place({"home-peer2": "b"})
    shared = T / "shared-main.json"
    shared.write_text(json.dumps({"schema": 1, "written": time.time(), "received": time.time(), "machine": "box-a", "agents": {"home-peer": ag("idle", "idle")}}))
    _cfg.CFG.setdefault("agent_state", {})["shared_path"] = str(shared)
    try:
        check("1i a held push displaces no shared snapshot: both are read", (read_of("home-peer").state, read_of("home-peer2").state) == (AS.IDLE, AS.IDLE) and AS.feed_why(time.time()) == "", (read_of("home-peer"), read_of("home-peer2"), AS.snapshot()))
        theirs = json.loads(shared.read_text())      # the other board's file with its own held snapshot of the same machine at the top
        shared.write_text(json.dumps({"schema": 1, "written": time.time(), "machine": "box-b", "held": True, "agents": {"home-peer2": ag("busy", "turn")}, "others": {"box-a": theirs}}))
        check("1i …and of a machine this board holds a snapshot of, its own is read, not the shared file's", (read_of("home-peer").state, read_of("home-peer2").state) == (AS.IDLE, AS.IDLE), (read_of("home-peer"), read_of("home-peer2"), AS.snapshot()))
    finally:
        _cfg.CFG["agent_state"].pop("shared_path", None); shared.unlink(missing_ok=True)

    # 1j a push that is not stored says why
    err, real_replace = io.StringIO(), SVC.os.replace
    def full(*a, **k): raise OSError("no space")
    with contextlib.redirect_stderr(err):
        SVC.post("box-b", {"schema": 2})
        SVC.post("box-b", good({}, written=time.time() - 3600))
        SVC.os.replace = full
        try:
            SVC.post("box-b", good({}))
        finally:
            SVC.os.replace = real_replace
    said_ = [ln for ln in err.getvalue().splitlines() if ln.startswith("agent-state:")]
    check("1j a refused, an older and an unwritable push each leave one line with the answer and the machine", len(said_) == 3 and all(w in ln and "'box-b'" in ln for ln, w in zip(said_, ("answered 400 (schema", "answered 200 ignored", "answered 503"), strict=True)), said_)

    # 1e the id registry knows the session by an old transcript alone; it runs on another machine under one the registry does not know
    pid, old_t, new_t, dead = "00000000-0000-4000-8000-0000000000aa", "00000000-0000-4000-8000-0000000000ab", "00000000-0000-4000-8000-0000000000ac", "2026-01-01T00:00:00Z"
    (T / "sala/a").mkdir(parents=True)
    (T / "sala/a/session-registry.json").write_text(json.dumps({"schema": 1, "machine": "a", "written": dead, "sessions": {pid: {"id": pid, "name": "home-peer2", "aliases": [], "state": "live", "transcripts": [{"id": old_t, "at": dead}]}}}))
    cl = _cfg.CFG.setdefault("client", {}); had_links = cl.get("session_links"); cl["session_links"] = str(T / "sala"); sessions_registry.reset()
    try:
        (T / "fleet/a/sessions.json").write_text(json.dumps({old_t: {"name": "home-peer2", "machine": "a", "gone": dead}}))
        (VIEW_B / "sessions.json").write_text(json.dumps({new_t: {"name": "home-peer2", "machine": "b"}}))
        check("1e a session running on another machine is not `retired or its pane is gone` over its old row", fleet_events._usable("home-peer2") is True)
        (VIEW_B / "sessions.json").write_text(json.dumps({new_t: {"name": "home-peer2", "machine": "b", "gone": dead}}))
        check("1e …and with no row of its name running it still is", fleet_events._usable("home-peer2") is False)
    finally:
        if had_links is None: cl.pop("session_links", None)
        else: cl["session_links"] = had_links
        sessions_registry.reset()
        (T / "sala/a/session-registry.json").unlink(missing_ok=True); (T / "sala/a").rmdir(); (T / "sala").rmdir()
finally:
    if had_state is None: CL_STATE.unlink(missing_ok=True)
    else: CL_STATE.write_bytes(had_state)
    (VIEW_B / "sessions.json").unlink(missing_ok=True); (VIEW_B / "machine.json").unlink(missing_ok=True)
    if VIEW_B.is_dir(): VIEW_B.rmdir()
    (T / "fleet/a/sessions.json").write_text(FIX_A)
    FILE.unlink(missing_ok=True)
SVC.post("box-far", good({"home-stew": ag("idle", "shell")}))

# ================================================================ 2. over HTTP
from starlette.testclient import TestClient
tok = open(client.mint("box-far")).read().strip()
H = {"Authorization": "Bearer " + tok}
SVC.post("box-far", good({"home-stew": ag("idle", "shell")}))
keep = stored()
app = server.mcp.http_app()
with TestClient(app) as c:
    LEFT0 = leftovers()      # the token file the mint leaves and whatever the app's start writes in the state folder are no leftover of a push
    r = c.post("/client/agent-state", json=good({"x": ag()}))
    check("2 no token → 401, nothing stored", r.status_code == 401 and stored() == keep, (r.status_code, r.text[:80]))
    r = c.post("/client/agent-state", json=good({"x": ag()}), headers={"Authorization": "Bearer " + "x" * 43})
    check("2 a wrong token → 401, nothing stored", r.status_code == 401 and stored() == keep, (r.status_code, r.text[:80]))
    r = c.post("/client/agent-state", json=good({"home-peer": ag("busy", "turn"), "home-peer2": ag()}), headers=H)
    check("2 a machine token stores the snapshot and answers 200 {ok, agents}", r.status_code == 200 and r.json() == {"ok": True, "agents": 2} and set(loaded()["agents"]) == {"home-peer", "home-peer2"}, (r.status_code, r.text[:200]))
    keep = stored()
    r = c.post("/client/agent-state", json=good({"a": ag("sleeping")}), headers=H)
    check("2 a refused body is 400 with the reason, and the old snapshot stays", r.status_code == 400 and "state" in r.json()["error"] and stored() == keep, (r.status_code, r.text[:200]))
    r = c.post("/client/agent-state", json=[1, 2], headers=H)
    check("2 a body that is no object is 400, the old snapshot stays", r.status_code == 400 and stored() == keep, (r.status_code, r.text[:200]))
    r = c.post("/client/agent-state", content=b"not json", headers=H)
    check("2 a body that is no JSON is 400, the old snapshot stays", r.status_code == 400 and stored() == keep, (r.status_code, r.text[:200]))
    r = c.post("/client/agent-state", content=json.dumps(good({"a": ag(why="w" * (SVC.MAX_BYTES + 10))})).encode(), headers=H | {"Content-Type": "application/json"})
    check("2 a body over the cap is 400 naming the limit, and the old snapshot stays", r.status_code == 400 and str(SVC.MAX_BYTES) in r.json()["error"] and stored() == keep, (r.status_code, r.text[:200]))
    def sized(n):      # a valid body of exactly n bytes: a good snapshot padded with spaces after the JSON
        b_ = json.dumps(good({"home-peer": ag("busy", "turn")}, written=time.time() + 30)).encode(); assert len(b_) < n; return b_ + b" " * (n - len(b_))
    r = c.post("/client/agent-state", content=sized(SVC.MAX_BYTES), headers=H | {"Content-Type": "application/json"})
    check("2 a body of exactly 1,000,000 bytes is stored (200)", r.status_code == 200 and r.json() == {"ok": True, "agents": 1} and set(loaded()["agents"]) == {"home-peer"}, (r.status_code, r.text[:200]))
    keep = stored()
    r = c.post("/client/agent-state", content=sized(SVC.MAX_BYTES + 1), headers=H | {"Content-Type": "application/json"})
    check("2 …one of 1,000,001 bytes is 400 naming the limit, and the old snapshot stays", r.status_code == 400 and str(SVC.MAX_BYTES) in r.json()["error"] and stored() == keep, (r.status_code, r.text[:200]))
    def sized_chunks(n):
        b_ = sized(n)
        for i_ in range(0, n, 50_000): yield b_[i_:i_ + 50_000]
    r = c.post("/client/agent-state", content=sized_chunks(SVC.MAX_BYTES), headers=H | {"Content-Type": "application/json"})
    r2 = c.post("/client/agent-state", content=sized_chunks(SVC.MAX_BYTES + 1), headers=H | {"Content-Type": "application/json"})
    check("2 …also with no Content-Length: a chunked body of exactly 1,000,000 bytes is 200, one of 1,000,001 is 400 naming the limit", r.status_code == 200 and r2.status_code == 400 and str(SVC.MAX_BYTES) in r2.json()["error"], (r.status_code, r2.status_code, r2.text[:100]))
    lines, real_refused = [], SVC.refused
    SVC.refused = lambda m, s, why: lines.append((m, s, why))
    try:
        c.post("/client/agent-state", content=b"not json", headers=H)
        c.post("/client/agent-state", json=[1, 2], headers=H)
        c.post("/client/agent-state", content=sized(SVC.MAX_BYTES + 1), headers=H | {"Content-Type": "application/json"})
    finally:
        SVC.refused = real_refused
    check("2 a push refused before the service reads it leaves one line each with the status and the reason", [s for _m, s, _w in lines] == [400, 400, 400] and all(m == "box-far" and w for m, _s, w in lines), lines)
    keep = stored()
    huge_int = ('{"schema": 1, "written": ' + "1" + "0" * 400 + ', "agents": {}}').encode()
    r = c.post("/client/agent-state", content=huge_int, headers=H | {"Content-Type": "application/json"})
    check("2 a body whose time is a huge integer is 400 with a reason (not 500), the old snapshot stays and no temporary file is left", r.status_code == 400 and r.json().get("error") and stored() == keep and leftovers() == LEFT0, (r.status_code, r.text[:200], leftovers(), LEFT0, stored() == keep))
    lone = b'{"schema": 1, "written": 1e9, "agents": {"a": {"state": "idle", "since": 1000, "pane": "idle", "read": true, "why": "\\ud800"}}}'.replace(b"1e9", str(time.time() + 60).encode())      # valid but for the lone surrogate (a bare JSON escape)
    r = c.post("/client/agent-state", content=lone, headers=H | {"Content-Type": "application/json"})
    check("2 a body with a lone surrogate in a text is 400 with a reason (not 500), the old snapshot stays and no temporary file is left", r.status_code == 400 and r.json().get("error") and stored() == keep and leftovers() == LEFT0, (r.status_code, r.text[:200], leftovers(), LEFT0, stored() == keep))
    r = c.post("/client/agent-state", json=good({"older": ag()}, written=time.time() - 3600), headers=H)
    check("2 a push older than the stored snapshot answers 200 {ok, ignored: older} and stores nothing", r.status_code == 200 and r.json() == {"ok": True, "ignored": "older"} and stored() == keep, (r.status_code, r.text[:200]))
    keep = stored()
    def chunks():
        for _ in range(12): yield b" " * 100_000
    r = c.post("/client/agent-state", content=chunks(), headers=H | {"Content-Type": "application/json"})
    check("2 …also with no Content-Length (a chunked body is cut at the cap)", r.status_code == 400 and str(SVC.MAX_BYTES) in r.json()["error"] and stored() == keep, (r.status_code, r.text[:200]))
    r = c.post("/client/no-such-write", json={}, headers=H)
    check("2 the list of writes in a 404 names this one", r.status_code == 404 and "agent-state" in r.text, (r.status_code, r.text[:120]))
FILE.unlink(missing_ok=True)

# ================================================================ 3. the reader
NOW = time.time()
def fresh(agents, age=0.0): return {"schema": 1, "written": NOW - age, "agents": agents}
S = fresh({"home-peer": ag("busy", "turn", why="a turn is running", since=NOW - 600, subs=[sub("Build part D", "the brief", id_="s9", quiet=True)]), "home-peer2": ag("idle", "idle", subs=[sub("left over")]),
           "Team-Back": ag("busy", "turn"), "gone": ag("unknown", "", read=False, why="the pane could not be read"), "weird": ag("unknown", "", read=True, why="no sign"), "sh": ag("idle", "shell"), "zz": ag("busy", "sleeping", subs=[sub("x")])})
a = AS.state_of("home-peer", NOW, S)
check("3 a fresh snapshot: busy, with the sender's words, since, pane and the listed subagents", (a.state, a.why, a.pane, a.since) == ("busy", "a turn is running", "turn", NOW - 600) and len(a.subagents) == 1, a)
b = AS.state_of("home-peer2", NOW, S)
check("3 …idle, and an idle agent has no subagents here (whatever the entry lists is not running as the sender counts it)", (b.state, b.pane, b.subagents) == ("idle", "idle", ()), b)
check("3 the pane word the hourly line reads: busy for a pane in a turn, the pane's own word otherwise, empty when unknown", (AS.pane_of(a), AS.pane_of(b), AS.pane_of(AS.state_of("sh", NOW, S)), AS.pane_of(AS.state_of("nope", NOW, S))) == ("busy", "idle", "shell", ""))
subs = AS.subagents_of(a)
check("3 the subagents of a busy agent, as the audit ties them (words, flags)", subs == [{"id": "s9", "description": "Build part D", "brief": "the brief", "text": "Build part D\nthe brief", "at": S["agents"]["home-peer"]["subagents"][0]["at"], "quiet": True}], subs)
try: AS.subagents_of(AS.state_of("nope", NOW, S)); raised = False
except ValueError: raised = True
check("3 …none for an idle one, and asking for an unknown one raises ValueError", AS.subagents_of(b) == [] and raised)
check("3 the name is found in any case, and by an alias when the name itself is not in the snapshot", AS.state_of("team-back", NOW, S).state == "busy" and AS.state_of("HOME-PEER2", NOW, S).state == "idle"
      and AS.state_of("old-name", NOW, S, ("home-peer2",)).state == "idle" and AS.state_of("old-name", NOW, S, ("nope", "")).state == "unknown")
def why_of(name, snap, now=NOW, **kw):
    s = AS.state_of(name, now, snap, **kw); return s.state, s.why
for label, got, frag in (
        ("an agent the snapshot does not name", why_of("nobody", S), "not in"),
        ("an entry whose read is false", why_of("gone", S), "not read"),
        ("a state that is unknown", why_of("weird", S), "unknown"),
        ("no snapshot at all", why_of("home-peer", None), "no agent state"),
        ("a snapshot that is no object", why_of("home-peer", [1]), "no agent state"),
        ("a snapshot with no agents object", why_of("home-peer", {"written": NOW}), "no agent state"),
        ("a snapshot with no time", why_of("home-peer", {"agents": S["agents"]}), "no time"),
        ("a snapshot whose time is a bool", why_of("home-peer", {"written": True, "agents": S["agents"]}), "no time"),
        ("a snapshot whose time is not a number", why_of("home-peer", {"written": float("nan"), "agents": S["agents"]}), "no time"),
        ("a snapshot just over 15 minutes old", why_of("home-peer2", fresh(S["agents"], 15 * 60 + 1)), "minutes old"),
        ("a snapshot an hour old", why_of("home-peer2", fresh(S["agents"], 3600)), "minutes old"),
        ("a snapshot dated 301 s ahead of the clock", why_of("home-peer2", fresh(S["agents"], -301)), "ahead"),
        ("a day ahead", why_of("home-peer2", fresh(S["agents"], -86400)), "ahead")):
    check(f"3 UNKNOWN, never idle: {label}", got[0] == "unknown" and frag in got[1], got)
check("3 …but a snapshot 15 minutes old exactly or 899 s old is read (idle), and one dated 299 s ahead is a skew of clocks, still read", all(AS.state_of("home-peer2", NOW, fresh(S["agents"], age)).state == "idle" for age in (899, 900, -299)))
check("3 the constants are pinned: 15 minutes and 5 minutes", AS.MAX_AGE_S == 900.0 and AS.SKEW_S == 300.0)
FILE.unlink(missing_ok=True)
check("3 no file: the reader says unknown for every agent", AS.snapshot() is None and AS.state_of("home-peer", NOW)[0] == "unknown")
FILE.write_text("{torn")
check("3 a torn file reads as no snapshot, unknown", AS.snapshot() is None and AS.state_of("home-peer", NOW)[0] == "unknown")
FILE.write_text(json.dumps({"schema": 2, "written": NOW, "agents": {"home-peer2": ag()}}))
check("3 a file of another schema reads as no snapshot, unknown", AS.snapshot() is None and AS.state_of("home-peer2", NOW)[0] == "unknown")
FILE.write_text(json.dumps([1]))
check("3 a file that holds no object reads as no snapshot, unknown", AS.snapshot() is None)
# a hand-edited file: a time that is not finite, past the bound or a huge integer is no time, and reading it never raises (it reads unknown, as a snapshot with no time)
def raw_snap(written, entry=None, agent="home-peer"):
    FILE.write_text(json.dumps({"schema": 1, "written": written, "agents": {agent: entry if entry is not None else ag("busy", "turn")}}))
def reads(name="home-peer"):
    try: st_ = AS.state_of(name, NOW); return st_.state, st_.why
    except BaseException as e_: return "raised", repr(e_)
res3 = {}
for label, w in (("-Infinity", float("-inf")), ("Infinity", float("inf")), ("NaN", float("nan")), ("a huge integer", HUGE), ("a negative huge integer", -HUGE), ("past the bound", 2e12)):
    raw_snap(w); res3[label] = reads()
check("3 a `written` that is -Infinity, Infinity, NaN, a huge integer or past the bound reads unknown (no time) and never raises", all(v[0] == "unknown" and "no time" in v[1] for v in res3.values()), res3)
res3b = {}
for label, sn in (("a huge integer", HUGE), ("-Infinity", float("-inf")), ("Infinity", float("inf")), ("NaN", float("nan")), ("past the bound", 2e12), ("text", "soon")):
    raw_snap(NOW, ag("busy", "turn", since=sn)); res3b[label] = reads()
e_null = ag("busy", "turn"); e_null["since"] = None; raw_snap(NOW, e_null); res3b["null"] = reads()
check("3 a `since` that is -Infinity, a huge integer, NaN, past the bound, text or null reads unknown (that agent only) and never raises", all(v[0] == "unknown" and "since" in v[1] for v in res3b.values()), res3b)
raw_snap(NOW, ag("busy", "turn", subs=[sub("Build part D", "x", at=HUGE), {"id": "t", "description": "d", "brief": "b", "at": float("-inf")}]), "home-peer")
try: got3c = [(e_["id"], e_["at"]) for e_ in AS.subagents_of(AS.state_of("home-peer", NOW))]
except BaseException as e_: got3c = repr(e_)
check("3 a subagent whose `at` is a huge integer or -Infinity (a hand-edited file) is listed with time 0.0 and nothing raises", got3c == [("s1", 0.0), ("t", 0.0)], got3c)
check("3 …the same through the reader's own file read, and a fine snapshot beside the damaged one is read as before", (raw_snap(NOW, ag("idle", "idle")), AS.state_of("home-peer", NOW)[0])[1] == "idle")
FILE.unlink()

# ================================================================ 4. the hourly audit on it
now0 = float(int(time.time()))
def put(i, mover="home-peer", act=90, **meta):
    """An open doing item on `mover`; its last real activity was `act` minutes before now0."""
    base = {"owner": U["home-front"], "project": "projects/alpha", "next": f"{mover}: do the thing", "state": "doing", "needs": [mover], "mover": mover}
    base.update(meta); at = now0 - act * MIN
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item {i}", "description": DESC, "status": "open", "updated": now0 - 2 * MIN, "state_updated": at, "confirmed": now0 - 2 * MIN,
                                                       "activity": at, "written_at": at, "written_by": mover, "metadata": base}))
def rd(i): return json.loads((T / f"store/a/{i}.json").read_text())
def mt(i): return rd(i)["metadata"]
def lines(i): return HL.log_of(mt(i))
def BID(n): return "board" + "#" + str(n)
def clear():
    for p_ in (T / "store/a").glob("*.json"): p_.unlink()
def push(agents, age=0.0):
    FILE.unlink(missing_ok=True)      # a push older than the stored snapshot is ignored (1b): a fixture that wants a stale one starts from no file
    st_, _ = SVC.post("box-far", good(agents, written=time.time() - age)); assert st_ == 200
def run(*ids, **kw):
    """One real pass of the hourly line (no pane and no subagents given: it reads the snapshot), items 1..n of the mover."""
    clear()
    for i in ids: put(i, **kw)
    return audit_ticks_svc._hourly_tick(now=time.time())
def kinds(*ids): return [lines(i)[0]["kind"] if lines(i) else None for i in ids]
def unknown_ok(*ids): return all(lines(i) and lines(i)[0]["kind"] == "audit_unknown" and not HR.idle_marked(mt(i)) and "last_activity" not in mt(i) for i in ids)
FILE.unlink(missing_ok=True)
check("4 the hourly line is on and the snapshot is absent: the file is not there", HR.enabled() is True and not FILE.exists())

got = run(1)
check("4 NO snapshot file: the mover's item reads UNKNOWN (kind audit_unknown), not idle, and the line says nothing was verified; nothing is stamped or idle-marked", got == ["a1"] and unknown_ok(1) and "could not be read, nothing verified" in lines(1)[0]["text"], lines(1))
push({"home-peer": ag("idle", "idle"), "home-peer2": ag("idle", "idle")})
got = run(1)
check("4 an IDLE fresh agent: the item reads idle, nothing verified (kind audit_idle), is marked idle for the hand-over and stamps nothing", got == ["a1"] and kinds(1) == ["audit_idle"] and HR.idle_marked(mt(1)) and "last_activity" not in mt(1) and lines(1)[0]["text"].split(": ", 1)[1].startswith("idle, nothing verified"), lines(1))
push({"home-peer": ag("busy", "turn")})
got = run(1)
check("4 a BUSY agent in a turn, one item on it: verified by the pane alone (kind audit, `live state only`), stamped as the item's last activity", got == ["a1"] and kinds(1) == ["audit"] and lines(1)[0]["text"].endswith("verified the mover's pane is in a turn" + HR.LIVE_ONLY) and mt(1)["last_activity"]["kind"] == "audit", (lines(1), mt(1).get("last_activity")))
push({"home-peer": ag("busy", "turn", subs=[sub(f"Build {BID(1)}", "work in the worktree")])})
got = run(1, 2)
check("4 a BUSY agent with a subagent whose words name item 1: item 1 is verified (a subagent is running on it), item 2 reads idle (tied to another item), neither by the pane",
      got == ["a1", "a2"] and kinds(1, 2) == ["audit", "audit_idle"] and lines(1)[0]["text"].endswith("verified a subagent is running on it" + HR.LIVE_ONLY) and HR.idle_marked(mt(2)), [lines(1), lines(2)])
push({"home-peer": ag("busy", "turn", subs=[sub("Build part D", "no item named here")])})
got = run(1, 2)
check("4 a subagent that names no item leaves the mover's items UNKNOWN, not idle", got == ["a1", "a2"] and unknown_ok(1, 2), [lines(1), lines(2)])
push({"home-peer": ag("busy", "turn", subs=[{"id": "s", "description": "", "brief": "", "at": 0, "unreadable": True}])})
got = run(1, 2)
check("4 a subagent the sender could not read (listed with no words) leaves them UNKNOWN", got == ["a1", "a2"] and unknown_ok(1, 2), [lines(1), lines(2)])
push({"home-peer": ag("busy", "shell")})
got = run(1)
check("4 a busy agent that says neither a pane in a turn nor a subagent is UNKNOWN (fail closed on a sender that cannot say why)", got == ["a1"] and unknown_ok(1), lines(1))
push({"home-peer2": ag("idle", "idle")})
got = run(1)
check("4 an agent the fresh snapshot does not name: UNKNOWN, not idle", got == ["a1"] and unknown_ok(1), lines(1))
push({"home-peer": ag("idle", "idle", read=False, why="the pane could not be read")})
got = run(1)
check("4 an entry whose read is false: UNKNOWN even though it says idle", got == ["a1"] and unknown_ok(1), lines(1))
push({"home-peer": ag("unknown", "", read=True)})
got = run(1)
check("4 a state that is unknown: UNKNOWN", got == ["a1"] and unknown_ok(1), lines(1))
push({"home-peer": ag("idle", "idle")}, age=15 * 60 + 5)
got = run(1)
check("4 a STALE snapshot (just over 15 minutes) for an idle agent: UNKNOWN (audit_unknown), never idle; nothing flagged, nothing idle-marked", got == ["a1"] and unknown_ok(1), lines(1))
push({"home-peer": ag("busy", "turn")}, age=15 * 60 + 5)
got = run(1)
check("4 …a stale snapshot does not verify a busy pane either (no line says verified)", got == ["a1"] and unknown_ok(1), lines(1))
push({"home-peer": ag("idle", "idle")}, age=14 * 60)
got = run(1)
check("4 a snapshot 14 minutes old is read: idle", got == ["a1"] and kinds(1) == ["audit_idle"], lines(1))
FILE.write_text("{torn")
got = run(1)
check("4 a torn file: UNKNOWN", got == ["a1"] and unknown_ok(1), lines(1))
FILE.unlink()
check("4 no message was sent by any pass but the mover's own tell (an item idle over an hour with its subagents unread, audit_hourly_scenario 28)", [x for x in sent if not (x[0] == "tell_woken" and "Idle over an hour" in x[1][2])] == [], sent)

# ================================================================ 5. nothing else is read on that path
SID = U["home-peer"]
(REG / f"{os.getpid()}.json").write_text(json.dumps({"pid": os.getpid(), "sessionId": SID, "kind": "interactive", "name": "home-peer", "status": "busy", "statusUpdatedAt": int(now0 * 1000), "updatedAt": int(now0 * 1000)}))
(TRANS / f"{SID}.jsonl").write_text(json.dumps({"type": "user", "sessionId": SID, "timestamp": "2026-01-01T00:00:00Z", "message": {"role": "user", "content": f"Build {BID(1)}"}}) + "\n")
WATCH = {"on": False}; SEEN = []
def _hook(event, args):
    if not WATCH["on"]: return
    if event in ("open", "os.scandir", "os.listdir", "os.stat", "os.walk", "glob.glob"):
        p = str(args[0]) if args and isinstance(args[0], (str, bytes, os.PathLike)) else ""
        if str(REG) in p or str(T / "transcripts") in p or "/.claude/" in p or p.endswith(".jsonl"): SEEN.append((event, p))
    elif event in ("subprocess.Popen", "os.system", "os.exec", "os.posix_spawn", "os.spawn", "os.fork", "os.forkpty"): SEEN.append((event, str(args)[:100]))
    elif event in ("socket.connect", "socket.getaddrinfo"): SEEN.append((event, str(args)[:100]))
sys.addaudithook(_hook)
push({"home-peer": ag("idle", "idle")})
WATCH["on"] = True
try: got = run(1)
finally: WATCH["on"] = False
check("5 a pass reads the snapshot and nothing of the box's own: the registry says the mover is busy and its transcript says a subagent runs for item 1, the snapshot says idle, and the line says idle", got == ["a1"] and kinds(1) == ["audit_idle"], (got, lines(1)))
check("5 …it opened no file under the pane registry or the transcript folders, started no process and opened no connection", SEEN == [], SEEN)
push({"home-peer": ag("busy", "turn", subs=[sub("Build part D", "nothing")])})
WATCH["on"] = True
try: got = run(1, 2)
finally: WATCH["on"] = False
check("5 …and a snapshot with a subagent that ties to nothing gives unknown even where the transcript names the item (the transcript is not read)", got == ["a1", "a2"] and unknown_ok(1, 2) and SEEN == [], (lines(1), SEEN))
check("5 the audit's two reads in the service are the snapshot's: `_mover_subagents` and `_agent_state` exist, and the old registry reader of a pane is not what the pass calls", callable(audit_ticks_svc._mover_subagents) and callable(audit_ticks_svc._agent_state))
for p_ in REG.glob("*.json"): p_.unlink()
clear(); FILE.unlink(missing_ok=True)


# ================================================================ 6. the dev board's read: the shared snapshot
from stackshot.core import config as _cfg
SHARED_DIR = T / "shared"; SHARED_DIR.mkdir(); SHARED = SHARED_DIR / "agent-state.json"
def mutated(patches, probe):
    """Run `probe` with each (object, name, value) of `patches` replaced, restoring them after. → the probe's answer."""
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
def snap_file(path, agents, written=None):
    path.write_text(json.dumps({"schema": 1, "written": time.time() if written is None else written, "agents": agents}))
def share(on=True):
    _cfg.CFG.setdefault("agent_state", {})
    if on: _cfg.CFG["agent_state"]["shared_path"] = str(SHARED)
    else: _cfg.CFG["agent_state"].pop("shared_path", None)
def reset6():
    FILE.unlink(missing_ok=True); SHARED.unlink(missing_ok=True); share(False); sent.clear()
BUSY_SUB = {"home-peer": ag("busy", "turn", subs=[sub(f"Build {BID(1)}", "work in the worktree")])}
OLD_SNAPSHOT = lambda: SVC.load()          # the reader before the shared path: this board's own file alone

def p_shared_used():
    reset6(); snap_file(SHARED, BUSY_SUB); share(True)
    got = run(1)
    return got == ["a1"] and kinds(1) == ["audit"] and lines(1)[0]["text"].endswith("a subagent is running on it" + HR.LIVE_ONLY) or (got, lines(1))
rule("6 NO snapshot of the board's own, a fresh shared one (`[agent_state] shared_path`): the mover's item is verified by its running subagent, not unknown", p_shared_used, [(AS, "snapshot", OLD_SNAPSHOT)])

def p_own_wins():
    reset6(); push({"home-peer": ag("idle", "idle")}); snap_file(SHARED, BUSY_SUB); share(True)
    got = run(1)
    return got == ["a1"] and kinds(1) == ["audit_idle"] or (got, lines(1))
rule("6 the board's own fresh snapshot is the one read when it has one (idle here, the shared one says busy)", p_own_wins, [(AS, "snapshot", lambda: SVC.load_shared() or SVC.load())])

def p_stale_shared():
    reset6(); snap_file(SHARED, BUSY_SUB, written=time.time() - 20 * 60); share(True)
    got = run(1)
    return got == ["a1"] and unknown_ok(1) or (got, lines(1))
rule("6 a shared snapshot older than 15 minutes is unknown, never idle and never busy", p_stale_shared, [(AS, "MAX_AGE_S", 1e9)])

def p_torn_shared():
    reset6(); SHARED.write_text("{torn"); share(True)
    got = run(1)
    return got == ["a1"] and unknown_ok(1) or (got, lines(1))
rule("6 a torn shared file is unknown (no snapshot), never an idle fleet", p_torn_shared, [(SVC, "_read", lambda p: {"schema": 1, "written": time.time(), "agents": {"home-peer": ag("idle", "idle")}})])

def p_off_default():
    reset6(); snap_file(SHARED, BUSY_SUB)
    a = run(1); r1 = (a == ["a1"] and unknown_ok(1))              # the key absent
    _cfg.CFG.setdefault("agent_state", {})["shared_path"] = ""
    b = run(1); r2 = (b == ["a1"] and unknown_ok(1))              # the key empty
    _cfg.CFG["agent_state"]["shared_path"] = str(SHARED_DIR / "no-such.json")
    c = run(1); r3 = (c == ["a1"] and unknown_ok(1))              # a key naming no file
    share(False)
    return (r1 and r2 and r3) or (a, b, c)
rule("6 off by default: no key, an empty key or a key naming no file reads no shared snapshot (the item is unknown)", p_off_default, [(SVC, "load_shared", lambda: SVC._read(SHARED))])
check("6 the default of the key is empty (off) and the example config documents it", _cfg.agent_state_shared_path() == "" and re.search(r"(?m)^\[agent_state\]", pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8")) is not None)

def p_live_mover_not_unknown():
    reset6(); push(BUSY_SUB)
    got = run(1, 2)       # two items: the busy pane verifies neither alone, the running subagent that names item 1 verifies it, item 2 is idle
    return got == ["a1", "a2"] and kinds(1, 2) == ["audit", "audit_idle"] and not unknown_ok(1) or (got, lines(1), lines(2))
def _unreadable(*a, **k): raise TIE.Unreadable("the mover's subagents could not be read")
rule("6 a live mover with a running subagent, a fresh snapshot present: the audit never answers unknown", p_live_mover_not_unknown, [(audit_ticks_svc, "_mover_subagents", _unreadable)])
reset6()

# ================================================================ 7. a repeated "could not tell" is the audit's fault
def tells(): return [x for x in sent if x[0] == "tell_woken" and "Idle over an hour" not in x[1][2]]      # the lead's alarm only: the mover's own tell (audit_hourly_scenario 28) is a separate message
def pass_at(k, *ids, mover="home-peer", agents=None):
    """The hourly pass k * 50 minutes after now0 on items `ids` that exist already. The snapshot is fresh at that time and names `agents` (default: somebody else only), so the mover is "not in the agent-state snapshot": the per-agent cause
    of an unread line. A snapshot that is missing or old is the whole feed being quiet, which tells the builder once and is no fault of an item (tests/stale_passes_scenario.py)."""
    snap_file(FILE, {"somebody-else": ag()} if agents is None else agents, written=now0 + k * 50 * MIN)
    return audit_ticks_svc._hourly_tick(now=now0 + k * 50 * MIN)
def setup7(*ids, mover="home-peer"):
    reset6(); clear()
    for i in ids: put(i, mover=mover)
def hist_clean(i): return all("fault" not in l["text"].lower() for l in lines(i))

def p_twice():
    setup7(1)
    pass_at(0); one = len(tells()) == 0 and len(lines(1)) == 1
    pass_at(1); two = len(tells()) == 1 and len(lines(1)) == 2 and hist_clean(1)
    pass_at(2); three = len(tells()) == 1                              # told once per run
    return (one and two and three and "Audit fault" in tells()[0][1][2] and tells()[0][1][0] == "a1") or (one, two, three, tells())
rule("7 the same unread line twice in a row on an item tells the project's lead once (one line, a notice naming the fault), none in the item's History; one line tells nobody", p_twice, [(audit_ticks_svc, "UNREAD_RUN", 99)])

def p_single():
    setup7(1)
    pass_at(0)
    return len(tells()) == 0 and len(lines(1)) == 1 and lines(1)[0]["kind"] == "audit_unknown" or (tells(), lines(1))
rule("7 a single unknown line alarms nobody", p_single, [(audit_ticks_svc, "UNREAD_RUN", 1)])

def _no_break(meta, now=None, key="told"):
    es = [e for e in HL.log_of(meta) if e.get("unread")]
    return len(es), any(e.get(key) for e in es)
def p_new_run():
    setup7(1)
    pass_at(0); pass_at(1)                                              # told: a run of two
    pass_at(2, agents={"home-peer": ag("idle", "idle")}); r_idle = lines(1)[-1]["kind"] == "audit_idle"           # the mover is read: the run ends
    pass_at(3); pass_at(4); n_mid = len(tells())                        # one unread line (no alarm), then a second one: a new run, told again
    return (r_idle and n_mid == 2) or (r_idle, n_mid)
rule("7 a read line ends the run: the next two unread lines are a new run and tell again", p_new_run, [(HR, "unread_run", _no_break)])

def p_mover_most():
    setup7(1, 2, 3)
    pass_at(0)
    one = len(tells()) == 1 and tells()[0][1][0] == "a1,a2,a3"
    return one and all(len(lines(i)) == 1 and hist_clean(i) for i in (1, 2, 3)) or tells()
rule("7 unread lines on most (here 3 of 3, at least 3) of one mover's items in one pass tell the lead once, on the first pass, one message for all three", p_mover_most, [(audit_ticks_svc, "UNREAD_MOVER_MIN", 99)])

def p_mover_bounds():
    setup7(1, 2, 3)
    R = lambda g, m, un: {"gid": f"a{g}", "mover": m, "project": "projects/alpha", "unread": un, "why": "w", "run": 1 if un else 0, "told": False}
    items = {f"a{i}": rd(i) for i in (1, 2, 3)}
    two = audit_ticks_svc._unread_alarm([R(1, "home-peer", True), R(2, "home-peer", True)], items, now0)                       # 2 of 2: under the least of three
    half = audit_ticks_svc._unread_alarm([R(1, "home-peer", True), R(2, "home-peer", True), R(3, "home-peer", True), R(5, "home-peer", False), R(6, "home-peer", False), R(7, "home-peer", False)], items, now0)   # 3 of 6: half is not most
    split = audit_ticks_svc._unread_alarm([R(1, "home-peer", True), R(2, "home-peer", True), R(3, "team-back", True)], items, now0)       # three items, two movers
    return two == [] and half == [] and split == [] and tells() == [] or (two, half, split)
rule("7 the bounds of the mover rule: 2 of 2, 3 of 6 (half) and 3 items on two movers tell nobody", p_mover_bounds, [(audit_ticks_svc, "UNREAD_MOVER_MIN", 2)])
reset6(); clear()

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
