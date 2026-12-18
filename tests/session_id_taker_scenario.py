"""Scenario test: a session is told apart by its permanent id, never by the name it goes by. An item's mover, the board's operator and the fallback order's rungs may be stored as an id, an old name or the name now;
a rename and a retirement must not change who is called. Fixture registry, heartbeats and agent-state snapshot; no network, no pane.

  1  a mover stored as a permanent id: when its session is retired the wake falls to the next awake rung (before: the id read as a session that is awake); live and awake, it is woken as ever
  2  a mover stored as the name it had before a rename: followed to the session, so a retirement of the session (marked on its page under the new name) is seen, and a live one is woken
  3  a mover stored as an old name of a retired session is passed over; the rung is named by its present name in the reason
  4  the operator stored as an id (live, renamed, retired): fleet_builder names the session by its present name, a retired one is replaced by the keeper
  5  registry.retired answers for an id, a short id and a transcript id as for a name; False for what it does not know
  6  [client] session_links set empty: no registry reads, and the session-id migration says that is why

    tests/run-suite session_id_taker         -> exit 0 / 1"""
import json, os, pathlib, re, sys, time

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="waketaken-"); T = pathlib.Path(tmp)
sys.path.insert(0, STACK)

toml = pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8")
toml, n = re.subn(r'(?m)^session_links = "[^"]*"', f'session_links = "{tmp}/links"', toml); assert n == 1
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"), ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"),
                 ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml = _instance.set_person(toml)
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "home/.claude/sessions").mkdir(parents=True)
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", HOME=str(T / "home"), STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "brain/projects", "fleet/a", "links/a", "state", "secrets", "touch"): (T / d).mkdir(parents=True)
(T / "store/anchors.json").write_text("{}"); (T / "store/projects.json").write_text(json.dumps({"pages": {}})); (T / "store/next-id").write_text("1")
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0", "online": {"ok": True, "since": "2026-01-01T00:00:00Z"}}))

from stackshot.core import config as _cfg
from stackshot.fleet import sessions_registry as _sr
from stackshot.fleet import retired_recipient as rr
from stackshot.web import server          # installs the hooks the passes read
from stackshot.service import fleet_events as FE
from stackshot.service import telling as _telling
from stackshot.service import wake_route as _wake_route
from stackshot.service import pane_recovery as PR
from stackshot.anchors import anchors as _anc
from stackshot.audit import agent_state as AS
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))

NAMES = ("mover", "keeper", "lead", "ops", "front")
ID = {n: f"0000000{i}-0000-4000-8000-000000000000" for i, n in enumerate(NAMES, 1)}
ASLEEP_SINCE = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 15 * 3600))
def fleet(asleep=(), gone=()):
    """Every name has a registered session and a heartbeat; the names in `asleep` carry the sleeping mark, those in `gone` are retired."""
    (T / "links/a/session-registry.json").write_text(json.dumps({"schema": 1, "sessions": {ID[n]: {"id": ID[n], "name": n, "state": "retired" if n in gone else "live", "aliases": [], "transcripts": []} for n in NAMES}}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({ID[n]: {"name": n, "machine": "a", **({"sleeping": ASLEEP_SINCE} if n in asleep else {})} for n in NAMES if n not in gone}))
    _sr.reset()
SNAP: list = [None]
AS.snapshot = lambda: SNAP[0]
def snapshot(**agents):
    """agents: name → ("idle"|"busy", pane) for a read entry, or "no pane" for the sender's own line of a session that has no pane."""
    out = {}
    for n, v in agents.items():
        out[n] = ({"state": "unknown", "since": 0, "why": AS.NO_PANE, "pane": "", "read": False, "subagents": []} if v == "no pane"
                  else {"state": v[0], "since": time.time() - 60, "why": "", "pane": v[1], "read": True, "subagents": []})
    SNAP[0] = {"written": time.time(), "agents": out}
def operator(v): _cfg.CFG.setdefault("fleet", {})["operator_session"] = v
KEEPER, LEAD, FRONT = {}, {}, [""]
_telling.page_keeper = lambda p, reg=None: KEEPER.get(p, "")
_anc.chore_main = lambda p, *a, **k: LEAD.get(p, "")
_anc.front_only = lambda p, reg=None: False
_anc.sole_front = lambda reg=None: FRONT[0]
_anc.front_value = lambda: FRONT[0]
_telling._hold_project = lambda target, gid="": "projects/x"
_telling.front_gate = lambda *a, **k: False
_telling.door_target = lambda *a, **k: ""
def chain(keeper="", lead="", ops="", front=""):
    KEEPER.clear(); LEAD.clear()
    if keeper: KEEPER["projects/x"] = keeper
    if lead: LEAD["projects/x"] = lead
    operator(ops); FRONT[0] = front



ROLES = {}
_anc.session_roles = lambda *a, **k: ROLES
OLD = "mover-old"
def registry(retired=(), renamed=False):
    """The fixture of fleet() with `mover` renamed to mover2 (its old name kept as an alias) when `renamed`."""
    rows = {}
    for n in NAMES:
        nm = "mover2" if (renamed and n == "mover") else n
        rows[ID[n]] = {"id": ID[n], "name": nm, "state": "retired" if n in retired else "live", "aliases": [OLD] if n == "mover" and renamed else [], "transcripts": [{"id": "11111111-1111-4111-8111-11111111111%d" % NAMES.index(n), "at": "2026-01-01T00:00:00Z"}]}
    (T / "links/a/session-registry.json").write_text(json.dumps({"schema": 1, "sessions": rows}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({ID[n]: {"name": "mover2" if (renamed and n == "mover") else n, "machine": "a"} for n in NAMES if n not in retired}))
    _sr.reset()
MOVER_ID = ID["mover"]

# ---- 1. a mover stored as its permanent id
registry(); snapshot(mover=("idle", "idle"), keeper=("idle", "idle")); chain(keeper="keeper")
check("1 a live, awake mover stored as an id is woken as ever", FE.wake_taker("projects/x", MOVER_ID)[0] == MOVER_ID, FE.wake_taker("projects/x", MOVER_ID))
registry(retired=("mover",)); snapshot(keeper=("idle", "idle")); chain(keeper="keeper")
who, tried = FE.wake_taker("projects/x", MOVER_ID)
check("1 a mover stored as the id of a retired session is passed over: the keeper has the wake", who == "keeper", (who, tried))
check("1 the reason names the retired session by its name", tried and tried[0].startswith("session mover:") and "retired" in tried[0], tried)
check("1 awake() says retired for the id", FE.awake(MOVER_ID)[0] is False, FE.awake(MOVER_ID))

# ---- 2. the same session renamed: stored by its old name, by its id, by its name now
registry(renamed=True); snapshot(mover2=("idle", "idle"), keeper=("idle", "idle")); chain(keeper="keeper")
for ref in (OLD, MOVER_ID, "mover2"):
    check(f"2 a live renamed mover stored as {ref!r} is woken", FE.wake_taker("projects/x", ref)[0] == ref, FE.wake_taker("projects/x", ref))
ROLES.clear(); ROLES["mover2"] = {"retired": True, "project": "projects/x"}
for ref in (OLD, MOVER_ID, "mover2"):
    check(f"2 a renamed mover whose page marks it retired, stored as {ref!r}, is passed over", FE.wake_taker("projects/x", ref)[0] == "keeper", FE.wake_taker("projects/x", ref))
ROLES.clear()

# ---- 3. an old name of a retired session
registry(retired=("mover",), renamed=True); snapshot(keeper=("idle", "idle")); chain(keeper="keeper")
for ref in (OLD, "mover2", MOVER_ID):
    who, tried = FE.wake_taker("projects/x", ref)
    check(f"3 {ref!r} (a retired session) is passed over", who == "keeper" and tried and "mover2" in tried[0], (who, tried))

# ---- 4. the operator stored as an id
registry(renamed=True); snapshot(mover2=("idle", "idle"), keeper=("idle", "idle")); chain(keeper="keeper", ops=MOVER_ID)
check("4 an operator stored as an id is named by its present name", FE.fleet_builder() == "mover2", FE.fleet_builder())
chain(keeper="keeper", ops=OLD)
check("4 an operator stored as an old name is named by its present name", FE.fleet_builder() == "mover2", FE.fleet_builder())
registry(retired=("mover",), renamed=True); chain(keeper="keeper", ops=MOVER_ID); LEAD["projects/x"] = "lead"
ROLES["mover2"] = {"project": "projects/x"}
check("4 an operator stored as the id of a retired session is replaced by its project's keeper", FE.fleet_builder() == "keeper", FE.fleet_builder())
ROLES.clear()

# ---- 5. registry.retired for every kind of reference
registry(retired=("mover",), renamed=True)
check("5 retired(id)", _sr.retired(MOVER_ID) is True)
check("5 retired(short id)", _sr.retired(MOVER_ID.replace("-", "")[:8]) is True)
check("5 retired(transcript id)", _sr.retired("11111111-1111-4111-8111-111111111110") is True)
check("5 retired(old name)", _sr.retired(OLD) is True)
check("5 a live id, an unknown id and an empty string are not retired", not _sr.retired(ID["keeper"]) and not _sr.retired("00000000-0000-4000-8000-0000000000ff") and not _sr.retired(""))

# ---- 6. a board whose [client] session_links is set empty reads no registry, and the migration says why
from stackshot.fleet import session_ids as _sid
was = _cfg.CFG["client"]["session_links"]
try:
    _cfg.CFG["client"]["session_links"] = ""; _sr.reset()
    check("6 an empty [client] session_links reads no registry", not _sr.available())
    rep = _sid.scan(T / "store")
    check("6 the migration's error names the empty setting", rep["errors"] and "session_links is empty" in rep["errors"][0][1], rep["errors"])
    _cfg.CFG["client"]["session_links"] = f"{tmp}/nowhere"; _sr.reset()
    check("6 a store with no registry file is told apart", "session-registry.json" in _sid.no_registry_why() and "empty" not in _sid.no_registry_why(), _sid.no_registry_why())
finally:
    _cfg.CFG["client"]["session_links"] = was; _sr.reset()
print(f"{len(ran) - len(fails)}/{len(ran)} checks passed"); sys.exit(1 if fails else 0)
