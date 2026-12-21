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
  7. A board whose roster has no entry for the configured front agent: the door still guards the name (observers, then, needs, mover, create, message); the back session, members pass; an [answer] first line does not.
  8. No front at all: nothing refused or routed.
  9. sole_front's explicit-name rule: a stored front name another board owns is not resolved with `agent` empty; a copied registry skips the step.
  10. The door's log line names no agent.
  11. With `agent` empty and the board's record storing a front name the roster files under another board: door_refusal refuses it and door_for answers the back session.
  12. The replay of the founder-board case, a create by the front agent naming itself mover (and as the opener of its own step), on three board shapes: the roster lists the front on this board, files it under
      another board, has no entry for it. Each is refused, names the back session and stores nothing.
  13. Every slot and path: create, update and the request a message files refuse mover, then, needs, observers and a next line that opens with the front agent's name, whoever sends; a name the item holds stays;
      the front agent as sender, the back session and tell_him pass.
  15. The answer hand-over: a stored `then` naming the front agent, from before the door or any stored value, never makes it the mover (the back session or nobody takes the item); another session still does.
  16. A `next` line that names nobody, written by the front agent itself, is refused (it would be the front agent's own step); the same line from another session or the back session, and a line naming another session, pass.

    tests/run-suite front_door_board   -> exit 0 / 1"""
import contextlib, json, logging, os, pathlib, re, sys, time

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
from stackshot.web.tools import update as _wt_update
from stackshot.service import request_item as _ri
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
from stackshot.fleet import liveness as _liveness
@contextlib.contextmanager
def back_dead():
    """The back session's pane is gone: nothing runs it that could take a line."""
    real = _liveness.pane_dead
    _liveness.pane_dead = lambda r, *a, **k: "its pane is gone" if str((r or {}).get("name") or "") == BACK else real(r, *a, **k)
    try: yield
    finally: _liveness.pane_dead = real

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
with back_dead():
    check("4 a back session that cannot take it keeps the door shut", _front_turn.door_for(FRONT) == BACK, _front_turn.door_for(FRONT))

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
_cfg.CFG["front"] = {"back": BACK, "agent": FRONT}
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
check("7 an [answer] first line is no pass: it goes to the back session", _msg._door_back(FRONT, "[answer]\nthe export ships Friday.", BUILD) == BACK)
with back_dead():
    check("7 a back session that cannot take it keeps the door shut", _front_turn.door_for(FRONT) == BACK and _msg._door_back(FRONT, "x", BUILD) == BACK)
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

# ---- 11. pinned from the review of the configured-name change: `agent` empty, the record stores the front name, the roster files it under another board
_roster_read.load_roster = load_fixture_roster
(T / "store/project-record.json").write_text(json.dumps({"board": {"front": FRONT}}))
_cfg.CFG["front"] = {"back": BACK}
check("11 agent empty: sole_front does not resolve the other board's front", _anc.sole_front() == "", _anc.sole_front())
why = _front_turn.door_refusal("observers", [FRONT])
check("11 agent empty: the stored name is guarded (door_refusal answers a refusal naming the back session)", FRONT in why and BACK in why, why)
check("11 agent empty: door_for answers the back session", _front_turn.door_for(FRONT) == BACK, _front_turn.door_for(FRONT))
(T / "store/project-record.json").unlink()

# ---- 12. the replay of the founder-board case on three board shapes
def stored(): return sorted(f"{p.parent.name}{p.stem}" for p in (T / "store").glob("*/*.json") if p.parent.name.isalpha() and len(p.parent.name) == 1 and p.stem.isdigit())      # an item file is store/<letter>/<number>.json: its id is letter and number
SEQ = [0]
def subj(tag):
    SEQ[0] += 1
    return f"[home] {tag} number {SEQ[0]}"
def mk(tag, **kw):
    """stackshot_create with the defaults of a plain item: -> (refusal text or "", the reply, the files it stored)."""
    before = stored()
    args = dict(subject=subj(tag), description=DESC, project="projects/delta", sender=BUILD, mover=BUILD, next=f"{BUILD}: look at it"); args.update(kw)
    try:
        r = _wt_create.stackshot_create(**args); why = ""
    except Exception as e:  # noqa: BLE001
        r, why = "", str(e)
    return why, r, [x for x in stored() if x not in before]
def shape_roster(kind):
    if kind == "listed":      # the owner's main board: the roster lists the front on this board; `agent` empty, the record stores the name
        _roster_read.load_roster = lambda: _roster.Roster(board="stackshot-dev", entries={
            FRONT: _roster.Entry(name=FRONT, board="stackshot-dev", kind="user", front=True),
            BACK: _roster.Entry(name=BACK, board="stackshot-dev", kind="project", front=False), BUILD: _roster.Entry(name=BUILD, board="stackshot-dev", kind="project", front=False)})
        (T / "store/project-record.json").write_text(json.dumps({"board": {"front": FRONT}})); _cfg.CFG["front"] = {"back": BACK}
    elif kind == "other board":      # the dev board: the roster files the front under another board; `agent` set
        _roster_read.load_roster = load_fixture_roster; _cfg.CFG["front"] = {"back": BACK, "agent": FRONT}
    else:      # the founder board: the roster has no entry for the front; `agent` set
        _roster_read.load_roster = founder_roster; _cfg.CFG["front"] = {"back": BACK, "agent": FRONT}
def shape_off():
    p = T / "store/project-record.json"
    if p.exists(): p.unlink()
for kind in ("listed", "other board", "no entry"):
    shape_roster(kind)
    check(f"12 [{kind}] the door names the front agent", _front_turn._door_front() == FRONT, _front_turn._door_front())
    why, r, new = mk("the front moves it itself", sender=FRONT, mover=FRONT, next=f"{FRONT}: do it")
    check(f"12 [{kind}] a create by the front agent naming itself mover is refused, naming the back session", "Refused" in why and BACK in why and FRONT in why and not new, (why, new))
    why, r, new = mk("the front opens its own step", sender=FRONT, mover="", next=f"{FRONT}: do it")
    check(f"12 [{kind}] a create by the front agent whose next opens with its name (no mover given) is refused", "Refused" in why and BACK in why and not new, (why, new))
    for slot, kw in (("mover", dict(mover=FRONT, next=f"{FRONT}: do it")), ("then", dict(then=FRONT)), ("needs", dict(needs=[FRONT])), ("observers", dict(observers=[FRONT])),
                     ("next", dict(next=f"{BUILD}: look at it\n{FRONT}: and then this"))):
        why, r, new = mk(f"{kind} {slot}", **kw)
        check(f"12 [{kind}] a create by another session with {slot} naming the front agent is refused", "Refused" in why and BACK in why and not new, (why, new))
    for who, kw in (("the back session as sender", dict(sender=BACK)), ("the front agent as the sender of an item another session moves", dict(sender=FRONT)),
                    ("the back session in observers", dict(observers=[BACK]))):
        why, r, new = mk(f"{kind} allowed", **kw)
        check(f"12 [{kind}] a create with {who} is stored", r.startswith("created") and not why, (why, r))
    shape_off()

# ---- 13. every slot and path, on the dev board's shape
shape_roster("other board")
why, r, new = mk("kept item")
check("13 the item the updates work on is stored", bool(new), (why, r))
GID = new[0]
def meta_of(): return rd(GID)["metadata"]
def upd(sender, **kw):
    try: return "", _wt_update.stackshot_update(GID, sender=sender, **kw)
    except Exception as e: return str(e), ""  # noqa: BLE001
why, r, new2 = mk("closing item"); CLOSER = new2[0]      # a next line that hands the item on needs a check that closes it
was = json.dumps(rd(GID), sort_keys=True)
for slot, kw in (("mover", dict(mover=FRONT)), ("then", dict(then=FRONT)), ("needs", dict(needs=[BUILD, FRONT])), ("observers", dict(observers=[FRONT])),
                 ("next", dict(next=f"{BUILD}: look at it\n{FRONT}: and then this", check=f"item_closed {CLOSER}")),
                 ("next, a line only the front's name opens", dict(next=f"{FRONT}: take it from here", check=f"item_closed {CLOSER}"))):
    for sender in (BUILD, FRONT):
        why, r = upd(sender, **kw)
        check(f"13 an update by {'the front agent' if sender == FRONT else 'another session'} with {slot} naming the front agent is refused", "Refused" in why and BACK in why and FRONT in why, (why[-400:], r))
check("13 the refused updates changed nothing", json.dumps(rd(GID), sort_keys=True) == was)
why, r = upd(BUILD, observers=[BACK])
check("13 an update with observers naming the back session is stored", not why and BACK in meta_of().get("observers", []), (why, r))
why, r = upd(FRONT, observers=[BACK, BUILD]); check("13 the front agent as sender may set observers that are not itself", "Refused" not in why, why)
m = json.loads(was)
item_held = {"status": "open", "metadata": {**m["metadata"], "observers": [FRONT], "needs": [FRONT], "then": FRONT, "mover": FRONT, "next": f"{FRONT}: held"}}
check("13 gate_door_item: a name the item held before stays", refused(gates.gate_door_item, item_held, item_held) == "", refused(gates.gate_door_item, item_held, item_held))
for slot in ("mover", "then", "needs", "observers", "next"):
    probe = {"status": "open", "metadata": {"project": "projects/delta", **({"needs": [FRONT]} if slot == "needs" else {}), **({"observers": [FRONT]} if slot == "observers" else {}),
                                             **({"next": f"{FRONT}: x"} if slot == "next" else {}), **({"mover": FRONT} if slot == "mover" else {}), **({"then": FRONT} if slot == "then" else {})}}
    why = refused(gates.gate_door_item, probe, None)
    check(f"13 gate_door_item refuses a new {slot}, naming the back session", why.startswith("Refused: ") and BACK in why and slot in why, why)
check("13 gate_door_item passes an item that names no front agent", refused(gates.gate_door_item, {"status": "open", "metadata": {"mover": BUILD, "next": f"{BUILD}: x", "observers": [BACK]}}, None) == "")
_cfg.CFG["front"] = {"agent": FRONT}
check("13 no back session: gate_door_item refuses nothing", refused(gates.gate_door_item, {"status": "open", "metadata": {"mover": FRONT}}, None) == "")
_cfg.CFG["front"] = {"back": BACK, "agent": FRONT}
# the request a message files
before = stored()
try: _ri._create(subj("request"), BUILD, FRONT, "projects/delta", "m-1", {"by": BUILD, "to": FRONT}); why = ""
except ToolError as e: why = str(e)
check("13 the request item a message would file for the front agent is refused", "Refused" in why and BACK in why and stored() == before, (why, stored()))
check("13 for_handoff files none for the front agent and says nothing", _ri.for_handoff(FRONT, "please do this", BUILD, "m-2", {}) == ("", False) and stored() == before)
rid = _ri._create(subj("request"), BUILD, BACK, "projects/delta", "m-3", {"by": BUILD, "to": BACK})
check("13 the request item for the back session is filed", bool(rid) and stored() != before, rid)
# the front agent as the sender of its own messages
check("13 a message from the front agent to the back session is not rerouted", _front_turn.door_for(BACK) == "" and _msg._door_back(BACK, "the export ships Friday.", FRONT) == "")
check("13 the person's tell_him may name the front agent", BACK not in refused(gates.gate_tell_him, [FRONT], []))
shape_off()

# ---- 15. the answer hand-over: a `then` stored before the door existed (or any stored value) never makes the front agent the mover; on the three board shapes
from stackshot.service import answer_handover as ah
for kind in ("listed", "other board", "no entry"):
    shape_roster(kind)
    meta = {"project": "projects/delta", "mover": OWNER, "then": FRONT, "needs": ["decision"]}
    got = ah._decision_hand_over(meta, OWNER, FRONT)
    check(f"15 [{kind}] the owner's answer on an item whose stored then is the front agent does not make it the mover", got != FRONT and meta.get("mover") != FRONT and meta.get("then") != FRONT, (got, meta))
    check(f"15 [{kind}] …and the front agent is not named first in needs", not any(_anc.same_session(x, FRONT) for x in (meta.get("needs") or [])[:1]), meta)
    meta = {"project": "projects/delta", "mover": OWNER, "then": FRONT, "needs": ["decision"]}
    ah._hand_to_mover(meta, FRONT)
    check(f"15 [{kind}] the one hand-over itself hands the back session the item, or nobody, never the front agent", meta.get("mover") != FRONT and meta.get("mover") in (BACK, OWNER, None), meta)
    check(f"15 [{kind}] …and the front agent is not in its needs", not any(_anc.same_session(x, FRONT) for x in (meta.get("needs") or [])), meta)
    meta = {"project": "projects/delta", "mover": BUILD, "then": BUILD, "needs": ["decision"]}
    got = ah._decision_hand_over(meta, OWNER, BUILD)
    check(f"15 [{kind}] another session as then still takes the item", got == BUILD and meta.get("mover") == BUILD and "then" not in meta, (got, meta))
    shape_off()
shape_roster("other board"); _cfg.CFG["front"] = {"agent": FRONT}
meta = {"project": "projects/delta", "mover": OWNER, "then": FRONT, "needs": ["decision"]}
check("15 no back session: a stored then naming the front agent takes the item as before", ah._decision_hand_over(meta, OWNER, FRONT) == FRONT and meta.get("mover") == FRONT, meta)
shape_off()

# ---- 16. a bare sub-line of `next` (`- ...`) written by the front agent itself is its own step: the same door
for kind in ("listed", "other board", "no entry"):
    shape_roster(kind)
    why, r, new = mk(f"{kind} plain line", sender=FRONT, mover=BUILD, next=f"{BUILD}: look\n- do it")
    check(f"16 [{kind}] a create by the front agent with a bare sub-line (its own step, no actor) is refused, naming the back session", "Refused" in why and BACK in why and not new, (why, new))
    why, r, new = mk(f"{kind} plain line other", sender=BUILD, mover=BUILD, next=f"{BUILD}: look\n- do it")
    check(f"16 [{kind}] the same line from another session is stored", r.startswith("created") and not why, (why, r))
    why, r, new = mk(f"{kind} plain line, back", sender=BACK, mover=BUILD, next=f"{BUILD}: look\n- do it")
    check(f"16 [{kind}] the same line from the back session is stored", r.startswith("created") and not why, (why, r))
    why, r, new = mk(f"{kind} plain line to another", sender=FRONT, mover=BUILD, next=f"{BUILD}: do it")
    check(f"16 [{kind}] the front agent's line that names another session is stored", r.startswith("created") and not why, (why, r))
    shape_off()
shape_roster("other board")
why, r, new = mk("plain line updates"); GID2 = new[0]; why, r, new2 = mk("plain line closer"); CLOSER2 = new2[0]
was2 = json.dumps(rd(GID2), sort_keys=True)
try: r = _wt_update.stackshot_update(GID2, sender=FRONT, next=f"{BUILD}: look\n- do this too", check=f"item_closed {CLOSER2}"); why = ""
except Exception as e: r, why = "", str(e)  # noqa: BLE001
check("16 an update by the front agent that adds a next line naming nobody is refused, naming the back session", "Refused" in why and BACK in why, (why[-400:], r))
check("16 …and the refused update changed nothing", json.dumps(rd(GID2), sort_keys=True) == was2)
try: r = _wt_update.stackshot_update(GID2, sender=BUILD, next=f"{BUILD}: look at it\n- do this too", check=f"item_closed {CLOSER2}"); why = ""
except Exception as e: r, why = "", str(e)  # noqa: BLE001
check("16 the same update from another session is not refused by the door", BACK not in why, why[-400:])
shape_off()

# the tool texts: the new sentence sits at a sentence boundary and splits none of the old ones
_TXT = pathlib.Path(__file__).resolve().parent.parent / "stackshot" / "web" / "tools" / "text"
_NEW = "While `[front] back` is set, the board's front agent takes no part in mover, then, needs, observers or a next line"
for _f, _whole in (("create.md", ("by mover= or a step behind an open step.", "With no mover= an alive\nitem is moved by the project's builder")),
                   ("update.md", ("Every open item has a mover (the one party whose\nmove it is now:", "A list of waits still needs its until."))):
    _t = (_TXT / _f).read_text()
    _i = _t.find(_NEW)
    _before = _t[:_i].rstrip(" ")
    check(f"14 {_f}: the front-door sentence is there once", _t.count(_NEW) == 1, _t.count(_NEW))
    check(f"14 {_f}: it follows the end of a sentence or a line", _i > 0 and (_before.endswith((".", ")")) or _before.endswith("\n")), _before[-40:])
    check(f"14 {_f}: the old sentences it sits beside are whole", all(w in _t for w in _whole), _whole)
check("14 message.md: the sentence ends its paragraph line", "The same door holds on items:" in (_TXT / "message.md").read_text())

print(f"{len(ran)-len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
