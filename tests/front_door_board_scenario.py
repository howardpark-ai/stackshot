"""Scenario test for the front agent's door on a board that runs as its own server - fixture data, no live store, no network, no server.

Such a board sets `[front] back` and `[front] agent` in its own settings file, and its roster files the front agent under another board (here `other-board`, kind `user`, front), because another board's front agent
is that board's. `[front] agent` is the operator's word that the agent is this board's front, so it resolves whatever board the roster files it under (a name found only by the roster or a page is still held to the board's
own roster board); without it the door never closed: observers, then, needs, mover and a message for the front agent went through.

Covers (the settings are read from a file with a `[front]` table, the roster from a roster.json in the roster's own shape):
  1. sole_front names the configured agent; with `agent` unset it names none, and a name that is not on the roster stays none.
  2. door_refusal refuses observers, then, needs and mover naming it, and exempts a name already stored in the field and tell_him.
  3. A create through stackshot_create with observers naming it is refused; one naming the back session is stored.
  4. door_for routes a message addressed to it to the back session, and the back session itself is left alone.
  5. A board with `agent` unset: no refusal, no routing.
  6. A fault swallowed by door_refusal or door_for is logged in one line.
  7. A board whose roster has no entry for the configured front agent: the door still guards the name (observers, then, needs, mover, create, message); the back session, members, [answer] pass.
  8. No front at all: nothing refused or routed.
  9. sole_front's explicit-name rule: a stored front name another board owns is not resolved with `agent` empty; a copied registry skips the step.
  10. The door's log line names no agent.

    tests/run-suite front_door_board   -> exit 0 / 1"""
import json, logging, os, pathlib, re, sys, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="frontdoorboard-"); T = pathlib.Path(tmp)
FRONT, BACK, BUILD = "other-front-agent", "dev-back-session", "stackshot-dev-builder"
toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml   # never the host's fleet store
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "UTC")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/transcripts"]', toml); assert n == 1   # never the host's transcripts
for key, val in (("agent", FRONT), ("back", BACK)):                          # this board's own settings file: the example's [front] table, its two keys set
    toml, n = re.subn(rf'(?m)^{key} = ""', f'{key} = "{val}"', toml, count=1); assert n == 1, key
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state/anchor-hub", "brain/projects", "transcripts/-x"): (T / d).mkdir(parents=True)
NAMES = (FRONT, BACK, BUILD)
U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate(NAMES, 1)}
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a", "url": "", "seen": "x"} for n, u in U.items()}))
page = lambda **kw: {"title": "T", "name": "T", "org": "home", "tags": [], "type": "project", "session": "", "status": "active", "board": [], "board_open": 0, **kw}
# no page lists the front agent: only the roster and the setting know it
(T / "store/projects.json").write_text(json.dumps({"pages": {
    "projects/delta": page(title="Delta", name="Delta", agents={BACK: "front", BUILD: "builds it"}, back_agents={BUILD: "builds it"})}}))
(T / "store/next-id").write_text("40"); (T / "store/anchors.json").write_text("{}")
# the roster as the board's own server holds it: the board is stackshot-dev, the front agent's entry is other-board's
(T / "roster.json").write_text(json.dumps({"board": "stackshot-dev", "agents": {
    FRONT: {"board": "other-board", "kind": "user", "front": True, "projects": []},
    BACK: {"board": "stackshot-dev", "kind": "project", "front": False, "projects": []},
    BUILD: {"board": "stackshot-dev", "kind": "project", "front": False, "projects": []}}}))
sys.path.insert(0, STACK)
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:600]}" if got is not None else ""))
def rd(g):
    g = str(g); g = g if not g[:1].isdigit() else "a" + g
    return json.loads((T / f"store/{g[0]}/{g[1:]}.json").read_text())

from stackshot.core import config as _cfg
from stackshot.core import roster as _roster
from stackshot.anchors import anchors as _anc
from stackshot.projects import roster_read as _roster_read
from stackshot.service import front_turn as _front_turn
from stackshot.service import gates
from stackshot.web import server  # noqa: F401  (installs the gates' hooks, as the real server does at its import)
from stackshot.web import publish as _web_publish
from stackshot.web import page_debts as _web_page_debts
from stackshot.web.tools import anchors as _wt_anchors
from stackshot.web.tools import route as _wt_route
from stackshot.web.tools import create as _wt_create
from fastmcp.exceptions import ToolError
_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
_web_page_debts._owing_note = lambda debtor: ""

def load_fixture_roster():
    """The roster of the fixture's roster.json, in the model's own types (what the roster build hands the readers on the real board)."""
    d = json.loads((T / "roster.json").read_text())
    return _roster.Roster(board=d["board"], entries={n: _roster.Entry(name=n, board=a["board"], kind=a["kind"], front=a["front"]) for n, a in d["agents"].items()})
_roster_read.load_roster = load_fixture_roster      # the one input the real board builds from its record, its pages and the other boards' roles

def refused(fn, *a, **k):
    try: fn(*a, **k)
    except ToolError as e: return str(e)
    return ""
def refusal(fn):
    try:
        return fn() and ""
    except Exception as e:  # noqa: BLE001
        return str(e)
def alive(v):
    _front_turn.door_alive = lambda b: v

# the settings file's own [front] table
check("0 the settings file's table is read", _cfg.get("front", "back") == BACK and _cfg.get("front", "agent") == FRONT, _cfg.CFG.get("front"))
check("0 the roster files the agent under another board", _anc._roster().board == "stackshot-dev" and _anc._roster().entries[FRONT].board == "other-board")

# ---- 1. sole_front
check("1 sole_front names the configured agent", _anc.sole_front() == FRONT, _anc.sole_front())
check("1 front_agents-style lookups stay as they were: no page lists it", FRONT not in _anc.front_agents(_anc.registry().get("projects/delta") or {}))
_cfg.CFG["front"] = {"back": BACK, "agent": "no-such-agent"}
check("1 a configured name the roster does not know stays none", _anc.sole_front() == "", _anc.sole_front())
_cfg.CFG["front"] = {"back": BACK, "agent": FRONT}

# ---- 2. door_refusal and the gates
alive(True)
for field in ("observers", "then", "needs", "mover"):
    why = _front_turn.door_refusal(field, [FRONT])
    check(f"2 door_refusal({field}) names the front agent and the back session", FRONT in why and BACK in why and field in why, why)
for field, call in (("observers", lambda: gates.gate_observers([FRONT])),
                    ("needs", lambda: gates.gate_needs_session(FRONT, "projects/delta", BUILD)),
                    ("then", lambda: gates.fix_front_mover("then", FRONT, BUILD, "projects/delta", "", {})),
                    ("mover", lambda: gates.fix_front_mover("mover", FRONT, BUILD, "projects/delta", BUILD, {}))):
    why = refused(call)
    check(f"2 a new {field} naming the front agent is refused, naming the back session", why.startswith("Refused: ") and BACK in why and FRONT in why, why)
check("2 a value already stored stays: observers", refused(gates.gate_observers, [FRONT], [FRONT]) == "")
check("2 the person's tell_him may name the front agent", BACK not in refused(gates.gate_tell_him, [FRONT], []))
check("2 another name passes: observers", refused(gates.gate_observers, [BUILD]) == "")

# ---- 3. the real create path
DESC = "- Goal: A thing\n- It lives here\n- Done when done"
before = sorted(p.name for p in (T / "store/a").glob("*.json"))
why = refusal(lambda: _wt_create.stackshot_create(subject="[home] observed by the front agent", description=DESC, project="projects/delta", sender=BUILD, mover=BUILD, next=f"{BUILD}: look at it", observers=[FRONT]))
check("3 a create with observers naming the front agent is refused", "Refused" in why and BACK in why and FRONT in why, why)
check("3 nothing was stored by the refused create", sorted(p.name for p in (T / "store/a").glob("*.json")) == before, sorted(p.name for p in (T / "store/a").glob("*.json")))
r = _wt_create.stackshot_create(subject="[home] observed by the back session", description=DESC, project="projects/delta", sender=BUILD, mover=BUILD, next=f"{BUILD}: look at it", observers=[BACK])
check("3 a create with observers naming the back session is stored", r.startswith("created") and BACK in json.dumps(rd(r.split()[1])["metadata"]), r)

# ---- 4. routing
check("4 a message for the front agent goes to the back session", _front_turn.door_for(FRONT) == BACK, _front_turn.door_for(FRONT))
check("4 the back session itself and another agent are left alone", _front_turn.door_for(BACK) == "" and _front_turn.door_for(BUILD) == "")
alive(False)
check("4 a back session that cannot take it leaves the door open", _front_turn.door_for(FRONT) == "")
alive(True)

# ---- 5. agent unset: as today
_cfg.CFG["front"] = {"back": BACK}
check("5 agent unset: sole_front names none", _anc.sole_front() == "", _anc.sole_front())
check("5 agent unset: no refusal", _front_turn.door_refusal("observers", [FRONT]) == "" and refused(gates.gate_observers, [FRONT]) == "" and _front_turn.door_for(FRONT) == "")
_cfg.CFG["front"] = {"back": BACK, "agent": FRONT}

# ---- 6. a swallowed fault is logged
class Grab(logging.Handler):
    def __init__(self): super().__init__(); self.lines = []
    def emit(self, record): self.lines.append(record.getMessage())
grab = Grab(); root = logging.getLogger(); root.addHandler(grab); old = root.level; root.setLevel(logging.DEBUG)
real = _anc.sole_front
def boom(*a, **k): raise RuntimeError("roster unreadable")
_anc.sole_front = boom
try:
    got = (_front_turn.door_refusal("observers", [FRONT]), _front_turn.door_for(FRONT))
finally:
    _anc.sole_front = real; root.removeHandler(grab); root.setLevel(old)
names = [l for l in grab.lines if "door_refusal" in l or "door_for" in l]
check("6 the faults still answer empty", got == ("", ""), got)
check("6 door_refusal's fault is logged in one line", sum("door_refusal" in l for l in names) == 1 and all("\n" not in l for l in names), grab.lines)
check("6 door_for's fault is logged in one line", sum("door_for" in l for l in names) == 1, grab.lines)
check("6 the line names the exception class, not its text", all("RuntimeError" in l and "roster unreadable" not in l for l in names), names)

# ---- 7. a board whose roster has no entry for the configured front agent (a founder board: every roster entry is a member's or a project's, none is the front's)
from stackshot.service import messaging as _msg
from stackshot.core import members as _members
OWNER = _cfg.owner()
def founder_roster():
    ents = {n: _roster.Entry(name=n, board="founder-board", kind="project", front=False) for n in ("founder-a", "founder-b", BACK, BUILD)}
    return _roster.Roster(board="founder-board", entries=ents)
_roster_read.load_roster = founder_roster
_cfg.CFG["front"] = {"back": BACK, "agent": FRONT}; alive(True)
check("7 the roster holds no entry for the front name", FRONT not in _anc._roster().entries, list(_anc._roster().entries))
check("7 sole_front stays empty (its other callers see no change)", _anc.sole_front() == "", _anc.sole_front())
for field in ("observers", "then", "needs", "mover"):
    why = _front_turn.door_refusal(field, [FRONT])
    check(f"7 door_refusal({field}) guards the configured name with no roster entry", FRONT in why and BACK in why and field in why, why)
for field, call in (("observers", lambda: gates.gate_observers([FRONT])),
                    ("needs", lambda: gates.gate_needs_session(FRONT, "projects/delta", BUILD)),
                    ("then", lambda: gates.fix_front_mover("then", FRONT, BUILD, "projects/delta", "", {})),
                    ("mover", lambda: gates.fix_front_mover("mover", FRONT, BUILD, "projects/delta", BUILD, {}))):
    why = refused(call)
    check(f"7 a new {field} naming the front agent is refused, naming the back session", why.startswith("Refused: ") and BACK in why and FRONT in why, why)
check("7 a value already stored stays: observers", refused(gates.gate_observers, [FRONT], [FRONT]) == "")
check("7 board members and the back session pass the gates", refused(gates.gate_observers, [BACK, BUILD]) == "", refused(gates.gate_observers, [BACK, BUILD]))
check("7 no name in the field, no refusal", _front_turn.door_refusal("observers", ["founder-a", BACK]) == "")
before = sorted(p.name for p in (T / "store/a").glob("*.json"))
why = refusal(lambda: _wt_create.stackshot_create(subject="[home] founder observed by the front agent", description=DESC, project="projects/delta", sender=BUILD, mover=BUILD, next=f"{BUILD}: look at it", observers=[FRONT]))
check("7 a create with observers naming the front agent is refused", "Refused" in why and BACK in why and FRONT in why, why)
check("7 nothing was stored by the refused create", sorted(p.name for p in (T / "store/a").glob("*.json")) == before)
r = _wt_create.stackshot_create(subject="[home] founder observed by the back session", description=DESC, project="projects/delta", sender=BUILD, mover=BUILD, next=f"{BUILD}: look at it", observers=[BACK])
check("7 a create naming the back session is stored", r.startswith("created"), r)
check("7 door_for routes a message for the front agent to the back session", _front_turn.door_for(FRONT) == BACK, _front_turn.door_for(FRONT))
check("7 the back session and a member are left alone", _front_turn.door_for(BACK) == "" and _front_turn.door_for("founder-a") == "")
check("7 an unmarked message for the front agent goes to the back session", _msg._door_back(FRONT, "the export ships Friday.", BUILD) == BACK)
check("7 the back session's own message passes", _msg._door_back(FRONT, "the export ships Friday.", BACK) == "")
check("7 the person's message passes", _msg._door_back(FRONT, "the export ships Friday.", OWNER) == "", OWNER)
check("7 an [answer] message passes", _msg._door_back(FRONT, "[answer]\nthe export ships Friday.", BUILD) == "")
alive(False)
check("7 a back session that cannot take it leaves the door open", _front_turn.door_for(FRONT) == "" and _msg._door_back(FRONT, "x", BUILD) == "")
alive(True)
_cfg.CFG["front"] = {"agent": FRONT}
check("7 no back session: nothing is refused or routed", _front_turn.door_refusal("observers", [FRONT]) == "" and _front_turn.door_for(FRONT) == "")

# ---- 8. no front at all: agent empty, no stored front, no roster entry
_cfg.CFG["front"] = {"back": BACK}
check("8 no front: sole_front and the door name none", _anc.sole_front() == "" and _anc.front_value() == "")
check("8 no front: nothing is refused", _front_turn.door_refusal("observers", [FRONT]) == "" and refused(gates.gate_observers, [FRONT]) == "" and BACK not in refused(gates.gate_needs_session, FRONT, "projects/delta", BUILD))
check("8 no front: nothing is routed", _front_turn.door_for(FRONT) == "" and _msg._door_back(FRONT, "x", BUILD) == "")

# ---- 9. sole_front's explicit-name rule: only `[front] agent` stands across boards
_roster_read.load_roster = load_fixture_roster      # FRONT is filed under another board here
(T / "store/project-record.json").write_text(json.dumps({"board": {"front": FRONT}}))
_cfg.CFG["front"] = {"back": BACK}
check("9 the stored front name is the board's record", _anc.front_value() == FRONT, _anc.front_value())
check("9 agent empty: a stored front name the roster files under another board is not resolved", _anc.sole_front() == "", _anc.sole_front())
_cfg.CFG["front"] = {"back": BACK, "agent": FRONT}
check("9 the explicit name resolves across boards", _anc.sole_front() == FRONT, _anc.sole_front())
check("9 a copy of the registry does not take the explicit-name step", _anc.sole_front(dict(_anc.registry())) == "", _anc.sole_front(dict(_anc.registry())))
(T / "store/project-record.json").unlink()
_cfg.CFG["front"] = {"back": BACK, "agent": FRONT}

# ---- 10. the door's own log line does not name the agent
check("10 door_for's logged line carries no agent name", all(FRONT not in l for l in names), names)

print(f"{len(ran)-len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
