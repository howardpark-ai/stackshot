"""Scenario test for the one reader of a record agent's side (project_registry.agent_is_front) — fixture data, no live store, no network, no server.

A record agent stores a role (`front`, `lead` or `builder`) or none, and no `front` flag. The readers ask `agent_is_front`: front exactly when the stored role is `front`. A leftover flag is never read:
a role-less agent with `front: true` is a background agent.

Covers: the helper (role front, role lead and builder, no role with the flag true or false reading background, a role the record does not know, a role that rules over any flag, anything that is no entry);
`parse` (a front-less entry with a valid role, a conflict either way refused, a role-less flag still accepted, neither accepted, a role that is not one still refused);
the readers that take a record's agents (the registry overlay's background map, the keeper's builder and successor, the roster's front flag and its front-differs drift, the registry report); and that
every writer of a front agent also stores `role: front` (the page seed, the pending fold, the board's front row).

    tests/run-suite front_role        → exit 0 / 1"""
import os, sys
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, STACK)
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))

from stackshot.core import board_fields as bf
from stackshot.core import roster as R
from stackshot.projects import keeper as kp
from stackshot.projects import project_registry as pr
from stackshot.projects import project_verbs as pv

X = "prj" + "_" + "0000000a"      # a made-up project id

# ---- 1. the helper
f = pr.agent_is_front
check("helper: role front is front, whatever the flag says", f({"role": "front"}) and f({"role": "front", "front": True}) and f({"role": "front", "front": False}))
check("helper: role lead and role builder are background, whatever the flag says", not f({"role": "lead"}) and not f({"role": "builder"}) and not f({"role": "builder", "front": True}) and not f({"role": "lead", "front": True}))
check("helper: no role is background, a stray flag true included (the flag is not read)", f({"front": True}) is False and f({"front": False}) is False and f({"role": "", "front": True}) is False and f({"role": None, "front": True}) is False)
check("helper: no role and no flag is a background agent (no default)", f({}) is False and f({"mandate_line": "m"}) is False and f({"role": ""}) is False)
check("helper: only the role is read, and f takes no default", f({"front": False}) is False and f({"front": True}) is False and f({"role": "builder"}) is False and f({"role": "front"}) is True and "default" not in pr.agent_is_front.__code__.co_varnames)
check("helper: a role the record does not know is not front, whatever the flag says", f({"role": "main", "front": True}) is False and f({"role": "main", "front": False}) is False and f({"role": "review"}) is False)
check("helper: anything that is no entry is not front", f(None) is False and f("x") is False and f([]) is False)
check("helper: the answer is a bool", all(isinstance(f(a), bool) for a in ({"front": 1}, {"front": "x"}, {"role": "front"}, {})))

# ---- 2. parse: front is optional where a role is stored
def entry(agents, **kw): return {"name": "demo-x", "agents": agents, **kw}
def err(agents):
    try: pr.parse({"projects": {X: entry(agents)}}); return ""
    except ValueError as e: return str(e)
check("parse: an agent with front and a matching role reads, unchanged", err({"a": {"front": True, "role": "front", "mandate_line": "m"}, "b": {"front": False, "role": "builder", "mandate_line": "m"}}) == "")
check("parse: front absent with role front reads", err({"a": {"role": "front", "mandate_line": "m"}}) == "")
check("parse: front absent with role lead or builder reads", err({"a": {"role": "lead", "mandate_line": "m"}, "b": {"role": "builder"}}) == "")
check("parse: front with no role still reads (one stray key never hides the board's record), and the agent is background", err({"a": {"front": True, "mandate_line": "m"}, "b": {"front": False}}) == "" and not f(pr.parse({"projects": {X: entry({"a": {"front": True, "mandate_line": "m"}})}})[X]["agents"]["a"]))
check("parse: front true with a background role is refused", "front" in err({"a": {"front": True, "role": "builder"}}) and "builder" in err({"a": {"front": True, "role": "lead"}}))
check("parse: front false with role front is refused", "front" in err({"a": {"front": False, "role": "front"}}))
check("parse: neither front nor a role reads (a plain background agent)", err({"a": {"mandate_line": "m"}}) == "" and err({"a": {}}) == "" and not f(pr.parse({"projects": {X: entry({"a": {"mandate_line": "m"}})}})[X]["agents"]["a"]))
check("parse: a front that is no bool is refused, even beside a role", err({"a": {"front": "yes", "role": "front"}}) != "" and err({"a": {"front": 1}}) != "" and err({"a": {"front": None}}) != "")
check("parse: a role that is none of the three is still refused", "role" in err({"a": {"front": True, "role": "boss"}}) and err({"a": {"role": "boss"}}) != "")
check("parse: the refusal names the entry and the agent, in the file's own style", err({"a": {"front": False, "role": "front"}}).startswith(f"projects entry {X!r}: ") and "agent a" in err({"a": {"front": False, "role": "front"}}), err({"a": {"front": False, "role": "front"}}))
check("parse: a conflicting agent is refused whichever order the agents come", err({"ok": {"front": True, "role": "front"}, "bad": {"front": True, "role": "builder"}}) != "")
check("parse: a front-less front agent on a slack surface reads; a front-less builder on a slack surface is refused", err({"s": {"role": "front", "surface": "slack"}}) == "" and "background" in err({"s": {"role": "builder", "surface": "slack"}}))

# ---- 3. the readers that take a record's agents
def overlay(agents): return pr._overlay({}, entry(agents), set())
ov = overlay({"m": {"front": True, "role": "front", "mandate_line": "main"}, "b": {"front": False, "role": "builder", "mandate_line": "builds"}, "l": {"front": False, "mandate_line": "legacy back"}, "n": {"role": "lead", "mandate_line": "no flag"},
              "o": {"role": "front", "mandate_line": "no flag front"}})
check("overlay: the background map holds the background agents (a flag, a role, or both) and no front one", ov.get("back_agents") == {"b": "builds", "l": "legacy back", "n": "no flag"}, ov.get("back_agents"))
check("overlay: the stored lead or builder role is kept, `front` is not", ov.get("role_agents") == {"b": "builder", "n": "lead"}, ov.get("role_agents"))
check("overlay: an entry with no flag and no role is a background agent, as one with front false", "x" in overlay({"x": {"mandate_line": "m"}}).get("back_agents", {}) and overlay({"x": {"mandate_line": "m"}}) == overlay({"x": {"front": False, "mandate_line": "m"}}))

check("keeper: builder_in reads the role, and a role-less agent with a stray flag true is a background agent like any other", kp.builder_in({"a": {"role": "front", "mandate_line": "builds it"}, "b": {"role": "builder", "mandate_line": "builds it"}}) == "b"
      and kp.builder_in({"a": {"front": True, "mandate_line": "builds it"}, "b": {"front": False, "mandate_line": "builds it"}}) == "a" and kp.builder_in({"a": {"role": "front", "mandate_line": "builds"}}) == "")
check("keeper: successor is the builder, else the front agent, and a role-less agent with a stray flag true is no front agent", kp.successor({"a-main": {"role": "front"}, "a-b": {"role": "builder", "mandate_line": "builds"}}) == "a-b"
      and kp.successor({"a-main": {"role": "front"}, "a-w": {"role": "lead", "mandate_line": "writes"}}) == "a-main" and kp.successor({"a-main": {"front": True}, "a-w": {"front": False, "mandate_line": "writes"}}) != "a-main"
      and kp.successor({"a-main": {"front": True, "role": "front", "surface": "slack"}, "a-x": {"role": "front"}}) == "a-x")

REC = {X: {"name": "lab-x", "page": "projects/x", "agents": {"lab-x-main": {"role": "front", "mandate_line": "main"}, "lab-x-old": {"front": True, "mandate_line": "legacy front"}, "lab-x-eng": {"role": "builder", "mandate_line": "builds"},
                                                           "lab-x-leg": {"front": False, "mandate_line": "legacy back"}}}}
PG = {"projects/x": {"agents": {"lab-x-main": "m", "lab-x-old": "m", "lab-x-eng": "b", "lab-x-leg": "b"}, "back_agents": {"lab-x-eng": "b", "lab-x-leg": "b"}}}
ros = R.build_roster("lab", REC, PG)
check("roster: a stored role says front (front-less agent too); a role-less agent with a stray flag true is background", ros.front_of_project("projects/x") == ("lab-x-main",) and not ros.entries["lab-x-old"].front and not ros.entries["lab-x-eng"].front and not ros.entries["lab-x-leg"].front, ros.front_of_project("projects/x"))
check("roster: the page marks the role-less flagged agent front, the record says background: front-differs drift for it alone, the record rules", [d.agent for d in ros.drift if d.kind == R.FRONT_DIFFERS] == ["lab-x-old"], [d for d in ros.drift if d.kind == R.FRONT_DIFFERS])
PG2 = {"projects/x": {"agents": PG["projects/x"]["agents"], "back_agents": {"lab-x-eng": "b", "lab-x-leg": "b", "lab-x-main": "m"}}}
check("roster: a page that calls a role-front agent background is front-differs drift, the record rules", [d.agent for d in R.build_roster("lab", REC, PG2).drift if d.kind == R.FRONT_DIFFERS] == ["lab-x-main", "lab-x-old"])

# ---- 4. every writer of a front agent stores role front
seed = pv.seed_agents({"agents": {"a-main": "m", "a-b": "b"}, "back_agents": {"a-b": "b"}})
check("writer: the page seed stores role front on a front agent and nothing else of the side; a background agent stores no role and no front key", seed["a-main"] == {"role": "front", "mandate_line": "m"} and seed["a-b"] == {"mandate_line": "b"}, seed)
ent = {"agents": {}}
pv.fold_pending(ent, {"p-main": {"front": True, "role": "main", "mandate_line": "m", "by": "x", "at": "t"}, "p-b": {"front": False, "role": "b", "mandate_line": "m"}})
check("writer: the pending fold stores role front on a front agent (not the pending's own name-cut role), none on a background one, and no front key on either", ent["agents"]["p-main"]["role"] == "front" and "front" not in ent["agents"]["p-main"]
      and "role" not in ent["agents"]["p-b"] and "front" not in ent["agents"]["p-b"], ent)
row = bf.lay_front_agent({X: {"name": "lab-x", "page": "projects/x", "agents": {}}}, {bf.FRONT_AGENT: {"name": "lab-x-main", "mandate_line": "m"}})
check("writer: the board's front row stores role front and no front key", row[X]["agents"]["lab-x-main"]["role"] == "front" and "front" not in row[X]["agents"]["lab-x-main"], row)

# the one-session promotion (keeper_mark) lists the session with role front and no flag
from stackshot.projects import keeper_mark as km
_e = {"name": "lone-session", "page": "projects/lone"}
_out = km._decide(X, _e, {X: _e}, {"projects/lone": {"title": "Lone", "agents": {}}}, set(), "keeper-mark", "2026-01-01T00:00:00Z")
check("writer: keeper_mark's promotion stores role front and no front key", _out["action"] == "promote" and _e["agents"]["lone-session"].get("role") == "front" and "front" not in _e["agents"]["lone-session"] and f(_e["agents"]["lone-session"]), (_out, _e))

# the roster answers for an agent with no role equal what they were with front false
RA = {"lab-x-main": {"role": "front", "mandate_line": "main"}, "lab-x-nr": {"mandate_line": "plain background"}}
RB = {"lab-x-main": {"role": "front", "mandate_line": "main"}, "lab-x-nr": {"front": False, "mandate_line": "plain background"}}
PGR = {"projects/x": {"agents": {"lab-x-main": "m", "lab-x-nr": "b"}, "back_agents": {"lab-x-nr": "b"}}}
ra, rb = R.build_roster("lab", {X: {"name": "lab-x", "page": "projects/x", "agents": RA}}, PGR), R.build_roster("lab", {X: {"name": "lab-x", "page": "projects/x", "agents": RB}}, PGR)
check("roster: a role-less agent with no flag is the roster entry it was with front false (background, same drift)", repr(ra.entries) == repr(rb.entries) and [repr(d) for d in ra.drift] == [repr(d) for d in rb.drift]
      and not ra.entries["lab-x-nr"].front and ra.front_of_project("projects/x") == ("lab-x-main",), (ra.front_of_project("projects/x"), ra.drift))
check("registry: a role-less agent is published as a background agent, as with front false", overlay(RA).get("back_agents") == overlay(RB).get("back_agents") == {"lab-x-nr": "plain background"})

# a demote drops the role and the flag: a plain background agent
demoted = {k: v for k, v in {"front": True, "role": "front", "mandate_line": "m"}.items() if k not in ("role", "front")}
check("a demoted agent (role and flag dropped) is background by the helper", f(demoted) is False)

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.stdout.flush()
os._exit(1 if fails else 0)
