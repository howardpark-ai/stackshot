"""Scenario test: one agent is renamed in a test roster, and the front, lead, contact, audit and keeper lookups, and the project's name as the prefix of its agents, answer the same under both names; fixture data, no sala, no network, no server process.

  1  the name a project's agents start with   a record's `agent_prefix` is that name, whatever its agents are called, and it wins over the page's name line; a record without it is derived as before
  2  one agent renamed     front, lead, contact, audit, keeper and the main of the record: each answers the new name where it answered the old one, and every other answer is the same
  3  the old name           resolves to the same agent (the roster's alias) and the same board
  4  the prefix             the prefix of the project's agents is the same before and after, with the page's name line left naming the old session; with no `agent_prefix` it is derived from the old name as before
  5  main_of                the project's main is its front agent as the record lists it (a -main name only breaks a tie)
  6  the board's fields    agent_rename writes the board's front, audit_agent, builder and front_agent name that name the agent with the rename; a retry takes ones an earlier rename left; history text is not touched
  7  a page with an `agents:` block   the rename is the record's: the block, the body and the timeline are left as they are, only the `agent:` line of a sub-page follows, and a repeat call changes nothing
  8  a registry rename     a session the registry sees renamed takes its project entry and keeper mark to the new name, a repeat and a failing rewrite change nothing but a log line
  9  board fields only     an agent no project lists (the board's front or back) has its field follow the registry rename; a name already held changes nothing

    tests/run-suite agent_rename          → exit 0 / 1"""
import json, logging, os, pathlib, re, sys
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _stored_roles, _env
tmp = _scratch.mkdtemp(prefix="agentrename-"); T = pathlib.Path(tmp)            # removed, and locked while this runs, by _scratch
toml = _instance.apply(_instance.base_toml())
_env.write(tmp, toml)
os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
for d in ("store/a", "fleet/a", "state/anchor-hub", "brain/projects", "brain/infra", "secrets"): (T / d).mkdir(parents=True)
(T / "store/next-id").write_text("10"); (T / "store/anchors.json").write_text("{}")

sys.path.insert(0, STACK); logging.disable(logging.INFO)
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))

from stackshot.projects import pages as p
_stored_roles.follow(p, T / "store", T / "brain")
from stackshot.projects import project_registry as pr
from stackshot.projects import projects as prj
from stackshot.web import server  # noqa: F401  — installs the item readers' hooks
from stackshot.anchors import anchors as A
from stackshot.audit import audit_run
from stackshot.core import config as cfg, roster as R
from stackshot.projects import roster_read as RD
from stackshot.router import router as RT

KEYS = ("projects/quartz", "projects/dune", "projects/slate", "projects/ridge")
IDS = {k: "prj_%08x" % (0x2e000000 + i) for i, k in enumerate(KEYS)}
MAIN = {"projects/quartz": "lab-quartz-main", "projects/dune": "lab-dune-main", "projects/slate": "lab-slate-main"}
HAND = {"projects/quartz": "lab-quartz-hand"}
OLD, NEW = MAIN["projects/quartz"], "ember-desk"          # the renamed agent: nothing in its new name says which project it is on
OLD_D, NEW_D = MAIN["projects/dune"], "ember-dune"
LEAD_OLD, LEAD_NEW = "lab-ridge-lead", "ember-lead"          # ridge: a background lead and no front agent
AUDIT_OLD, AUDIT_NEW = "lab-audit-old", "lab-audit-new"
lines = []
RD.emit = lines.append

def page(key, front, back, name_line):
    q = T / "brain" / (key + ".md"); q.parent.mkdir(parents=True, exist_ok=True)
    body = ["type: project", f"title: {key}", "status: active"] + ([f"display-name: {name_line}"] if name_line else []) + ["agents:"] + [f"  {n}: talks to the member" for n in front]
    if back:
        body += ["  background:"] + [f"    {n}: builds it" for n in back]
    q.write_text("---\n" + "\n".join(body) + "\n---\n\n# x\n", encoding="utf-8")

def world(main, dune_main, audit, dune_name_line, lead):
    """Write the test world: the pages, the project record and the roster's inputs; `main` is quartz's front agent, `dune_main` dune's."""
    page("projects/quartz", [main], [HAND["projects/quartz"]], None)
    page("projects/dune", [dune_main], [], dune_name_line)
    page("projects/slate", [MAIN["projects/slate"]], [], MAIN["projects/slate"])
    page("projects/ridge", [], [lead], None)
    rec = {
        IDS["projects/quartz"]: {"name": "lab-quartz", "page": "projects/quartz", "agents": {main: {"role": "front", "mandate_line": "talks to the member", "keeper": True}, HAND["projects/quartz"]: {"front": False, "mandate_line": "builds it", "role": "builder"}}},
        IDS["projects/dune"]: {"name": dune_name_line, "agent_prefix": "lab-dune", "page": "projects/dune", "agents": {dune_main: {"role": "front", "mandate_line": "talks to the member"}}},
        IDS["projects/slate"]: {"name": MAIN["projects/slate"], "page": "projects/slate", "agents": {MAIN["projects/slate"]: {"role": "front", "mandate_line": "talks to the member"}}},
        IDS["projects/ridge"]: {"name": "lab-ridge", "page": "projects/ridge", "agents": {lead: {"front": False, "mandate_line": "builds it", "role": "lead"}}},
    }
    doc = {"projects_schema": 1, "projects": rec, "board": {"audit_agent": audit}}
    (T / "store/project-record.json").write_text(json.dumps(doc), encoding="utf-8")
    return rec

def lookups(rec, renames, audit):
    RD.load_roster = lambda: R.build_roster("lab-home", rec, {k: {"agents": {}, "back_agents": {}} for k in KEYS}, {}, renames=renames, fields={"audit_agent": audit})
    p.cmd_registry(quiet=True)
    del lines[:]
    reg = A.registry(); genv = audit_run.Env(); genv.fallback = None
    out = {}
    for key in ("projects/quartz", "projects/dune", "projects/ridge"):
        row = reg[key]; ents = pr.entries()[IDS[key]]["agents"]
        out[key] = {"front fallback_main": A.fallback_main(key), "front contact_main": A.contact_main(key), "front has_front": A.has_front(key), "front main_of(row)": A.main_of(row),
                    "front router": RT.Context().main_agent(key), "front projects.main_of": prj.main_of({n: {"front": a.get("front", True)} for n, a in ents.items()}),
                    "lead": A.background_lead(key), "lead background_agent": A.background_agent(key), "audit chore agent": genv.main_of(key), "audit owner": genv.owner_main_of(key),
                    "keeper": A.keeper_session(key), "prefix": prj.agent_prefixes(key, row, reg, {n: {"front": a.get("front", True)} for n, a in ents.items()})[0]}
    out["audit agent"] = RD.load_roster().fields.get("audit_agent", "")
    out["roster lead"] = RD.load_roster().lead_of("projects/ridge")
    return out, list(lines)

def same_but_the_name(before, after, old_new):
    """`after` with every new name put back as the old one, equal to `before`?"""
    swap = lambda v: old_new.get(v, v) if isinstance(v, str) else v
    return {k: ({a: swap(b) for a, b in v.items()} if isinstance(v, dict) else swap(v)) for k, v in after.items()} == before

# ---- the world before the rename
rec0 = world(OLD, OLD_D, AUDIT_OLD, OLD_D, LEAD_OLD)
before, ln0 = lookups(rec0, None, AUDIT_OLD)
q0, d0 = before["projects/quartz"], before["projects/dune"]
check("1: (setup) before the rename every front lookup of quartz answers its one front agent", all(q0[k] == OLD for k in q0 if k.startswith("front") and k != "front has_front") and q0["front has_front"] is True, q0)
r0 = before["projects/ridge"]
check("1: (setup) the builder, the lead, the keeper and the audit agent answer the names the record holds", q0["lead background_agent"] == HAND["projects/quartz"] and r0["lead"] == LEAD_OLD and before["roster lead"] == LEAD_OLD and q0["keeper"] == OLD and before["audit agent"] == AUDIT_OLD, (q0, r0, before["audit agent"]))
check("1: the project's name is the record's own when the record holds no `agent_prefix`: the page's name, cut as before", q0["prefix"] == "lab-quartz", q0["prefix"])
check("1: a record's `agent_prefix` is the prefix of its agents (the name line names the session lab-dune-main)", d0["prefix"] == "lab-dune", d0["prefix"])
row_d = A.registry()["projects/dune"]
check("1: …it wins over a page name line that names an agent, and a page row carries it", row_d.get("agent_prefix") == "lab-dune" and prj._name_prefixes("projects/dune", row_d, A.registry()) == ["lab-dune"], row_d.get("agent_prefix"))

# ---- 2. the agent is renamed
rec1 = world(NEW, NEW_D, AUDIT_NEW, OLD_D, LEAD_NEW)           # dune's page keeps the old session as its name line: nothing rewrote it
after, ln1 = lookups(rec1, {OLD: NEW, OLD_D: NEW_D, LEAD_OLD: LEAD_NEW, AUDIT_OLD: AUDIT_NEW}, AUDIT_NEW)
q1, d1 = after["projects/quartz"], after["projects/dune"]
check("2: after the rename every front lookup of quartz answers the new name", all(q1[k] == NEW for k in q1 if k.startswith("front") and k != "front has_front") and q1["front has_front"] is True, q1)
r1 = after["projects/ridge"]
check("2: the builder is as before; the lead, the keeper and the audit agent answer the new names", q1["lead background_agent"] == q0["lead background_agent"] and r1["lead"] == after["roster lead"] == LEAD_NEW and q1["keeper"] == NEW and after["audit agent"] == AUDIT_NEW and q1["audit chore agent"] == NEW, (q1, r1, after["audit agent"]))
check("2: …no lookup of the project with a front agent fell back to a page list for a front lookup (dune has no builder, as it should not), and the front-less project's lines are the same under both names", not [l for l in ln0 + ln1 if ("projects/quartz" in l or "projects/dune" in l) and not any(w in l for w in ("builder", "background_agent"))] and ln0 == ln1, (ln0, ln1))
check("2: the same answers under both names but the name", same_but_the_name(before, after, {NEW: OLD, NEW_D: OLD_D, LEAD_NEW: LEAD_OLD, AUDIT_NEW: AUDIT_OLD}), (before, after))

# ---- 3. the old name resolves to the same agent
ros = R.build_roster("lab-home", rec1, {k: {"agents": {}, "back_agents": {}} for k in KEYS}, {}, renames={OLD: NEW, LEAD_OLD: LEAD_NEW, AUDIT_OLD: AUDIT_NEW}, fields={"audit_agent": AUDIT_NEW})
check("3: the old name is an alias of the renamed agent, on the same board", ros.entries[NEW].aliases == (OLD,) and ros.board_of(OLD) == ros.board_of(NEW) == "lab-home", ros.entries[NEW].aliases)
check("3: the front of the project is the one agent, and the old lead and audit names are aliases of the new ones", ros.front_of_project("projects/quartz") == (NEW,) and ros.board_of(LEAD_OLD) == ros.board_of(LEAD_NEW) == "lab-home" and ros.lead_of("projects/ridge") == LEAD_NEW, (ros.front_of_project("projects/quartz"), ros.lead_of("projects/ridge")))

# ---- 4. the prefix of the project's agents
check("4: with `agent_prefix` the prefix is the same after the rename, though the page's name line names the old session", d1["prefix"] == d0["prefix"] == "lab-dune", (d0["prefix"], d1["prefix"]))
rec_old_style = {"name_line": OLD_D}
check("4: a record with no `agent_prefix` is derived as before: a name line naming a session whose -main agent is listed, cut to the project's name", prj._name_prefixes("projects/x", {"name_line": "lab-x-main", "agents": {"lab-x-main": "m"}}, {}) == ["lab-x"], prj._name_prefixes("projects/x", {"name_line": "lab-x-main", "agents": {"lab-x-main": "m"}}, {}))
check("4: …and a record entry reads back the field it was given, with a bad one refused", pr.view(IDS["projects/dune"], pr.entries()[IDS["projects/dune"]])["agent_prefix"] == "lab-dune"
      and not any(pr.view(i, e)["agent_prefix"] for i, e in pr.entries().items() if i != IDS["projects/dune"]), pr.entries())
try:
    pr.parse({"projects": {IDS["projects/dune"]: {"name": "x", "agent_prefix": 5}}}); bad = ""
except ValueError as e:
    bad = str(e)
check("4: a record whose `agent_prefix` is not a string is refused", "agent_prefix is not a string" in bad, bad)

# ---- 5. main_of
check("5: a lone front agent not named -main is the main; a -main one goes first; a background agent never is",
      prj.main_of({"a-desk": {"front": True}}) == "a-desk" and prj.main_of({"a-desk": {"front": True}, "z-main": {"front": True}}) == "z-main"
      and prj.main_of({"a-main": {"front": False}, "b-x": {"front": True}}) == "b-x" and prj.main_of({"a-main": {"front": False}}) == "" and prj.main_of({}) == "")
check("5: a page's own front agent beats one only registered here, and a slack agent never is",
      prj.main_of({"a-x": {"front": True, "page_owed": True}, "z-y": {"front": True}}) == "z-y" and prj.main_of({"a-x": {"front": True, "page_owed": True}}) == "a-x"
      and prj.main_of({"a-main": {"front": True, "surface": "slack"}}) == "")

# ---- 6. the rename verb writes the board's fields with the rename (fixture record, the plain page folder; the real verb)
from stackshot.projects import project_verbs as pv
from stackshot.router import page_debt
from stackshot.core import board_fields as BF
REC = T / "store/project-record.json"
PID, PID2 = "prj_%08x" % 0x2e0000a0, "prj_%08x" % 0x2e0000a1
F0, B0, A0, O0 = "lab-fld-main", "lab-fld-hand", "lab-fld-audit", "lab-oth-main"          # the front and the builder of one project, the audit agent of another, a bystander
def fld_world(board, agents=None, former=None):
    page("projects/fld", [F0], [B0], None); page("projects/oth", [O0], [A0], None)
    ag = agents or {F0: {"front": True, "mandate_line": f"talks to the member; hands builds to {B0}", "keeper": True}, B0: {"front": False, "mandate_line": "builds it", "role": "builder"}}
    e1 = {"name": "lab-fld", "page": "projects/fld", "agents": ag, **({"former_agents": former} if former else {})}
    e2 = {"name": "lab-oth", "page": "projects/oth", "agents": {O0: {"role": "front", "mandate_line": "talks"}, A0: {"front": False, "mandate_line": f"audits; reports to {F0}", "role": "builder"}}}
    doc = {"projects_schema": 1, "projects": {PID: e1, PID2: e2}}
    if board is not None: doc["board"] = board
    REC.write_text(json.dumps(doc), encoding="utf-8")
def rec(): return json.loads(REC.read_text(encoding="utf-8"))
IOP = page_debt.PlainIO()
BOARD = {"front": F0, "builder": B0, "audit_agent": A0, "front_agent": {"name": F0, "mandate_line": "talks to the member", "keeper": False}}

fld_world(BOARD); raw0 = REC.read_bytes()
r = pv.agent_rename(PID, F0, "ember-front", io=IOP, dry=True)
check("6: a dry run says which board fields follow and writes nothing", r["result"] == "renamed" and r.get("board") == ["front", "front_agent"] and REC.read_bytes() == raw0, r.get("board"))
r = pv.agent_rename(PID, F0, "ember-front", io=IOP)
d = rec(); b = d["board"]
check("6: renaming the front moves the board's front and the front's own entry with it, in the same write, and the fields of other agents stay", r.get("board") == ["front", "front_agent"] and b["front"] == b["front_agent"]["name"] == "ember-front"
      and b["builder"] == B0 and b["audit_agent"] == A0 and b["front_agent"]["mandate_line"] == "talks to the member" and BF.parse(b) == b, b)
check("6: …the entry's own map holds the new name only, and a mandate line that names the old one is history and is not rewritten", F0 not in d["projects"][PID]["agents"] and F0 in d["projects"][PID2]["agents"][A0]["mandate_line"] and "ember-front" in d["projects"][PID]["agents"], d["projects"][PID])
raw1 = REC.read_bytes()
r = pv.agent_rename(PID, F0, "ember-front", io=IOP)
check("6: the same rename again is 'already renamed' and changes nothing", r["result"] == "already renamed" and not r["changed"] and "board" not in r and REC.read_bytes() == raw1, r)
r = pv.agent_rename(PID, B0, "ember-build", io=IOP); b = rec()["board"]
check("6: renaming the builder moves only the board's builder", r.get("board") == ["builder"] and b["builder"] == "ember-build" and b["front"] == "ember-front" and b["audit_agent"] == A0, (r.get("board"), b))
r = pv.agent_rename(PID2, A0, "ember-audit", io=IOP); b = rec()["board"]
check("6: renaming the audit agent (an agent of another project) moves only the board's audit_agent", r.get("board") == ["audit_agent"] and b["audit_agent"] == "ember-audit" and b["builder"] == "ember-build", (r.get("board"), b))
r = pv.agent_rename(PID2, O0, "ember-oth", io=IOP); raw2 = REC.read_bytes()
check("6: renaming an agent no board field names writes the rename and leaves the board section as it was", r["result"] == "renamed" and "board" not in r and rec()["board"] == b, r)
# a rename an older version made: the entry is renamed, the board field still names the old name; the retry takes it
fld_world({"builder": B0, "front": F0}, agents={F0: {"role": "front", "mandate_line": "talks", "keeper": True}, "ember-build": {"front": False, "mandate_line": "builds it", "role": "builder"}}, former=[B0])
r = pv.agent_rename(PID, B0, "ember-build", io=IOP); b = rec()["board"]
check("6: a retry of an earlier rename takes the board field it left on the old name, and nothing else", r["result"] == "already renamed" and r.get("board") == ["builder"] and b == {"builder": "ember-build", "front": F0}, (r, b))
raw3 = REC.read_bytes(); r = pv.agent_rename(PID, B0, "ember-build", io=IOP)
check("6: …and a third call changes nothing", r["result"] == "already renamed" and not r["changed"] and REC.read_bytes() == raw3, r)
# a field that names the old name in other letters follows; no board section, or a damaged one, never stops the rename
fld_world({"front": F0.upper(), "builder": B0}); r = pv.agent_rename(PID, F0, "ember-front", io=IOP)
check("6: a board field naming the agent in other letters follows it", r.get("board") == ["front"] and rec()["board"] == {"front": "ember-front", "builder": B0}, (r.get("board"), rec().get("board")))
fld_world(None); r = pv.agent_rename(PID, F0, "ember-front", io=IOP)
check("6: a record with no board section renames as before", r["result"] == "renamed" and "board" not in rec() and "board" not in r, r)
fld_world({"front": F0, "colour": "red"}); r = pv.agent_rename(PID, F0, "ember-front", io=IOP)
check("6: a damaged board section is left as it is, the rename is done and the answer warns", r["result"] == "renamed" and rec()["board"] == {"front": F0, "colour": "red"} and "board section is damaged" in r.get("warning", "") and "ember-front" in rec()["projects"][PID]["agents"], (r.get("warning"), rec()))

# ---- 7. a page that still carries an `agents:` block: the rename is the record's, the block is not read or written, and a sub-page's `agent:` line follows (fixture record and pages, the real verb)
P7, PID7 = "projects/pgo", "prj_%08x" % 0x2e0000b0
M7, E7, X7 = "lab-pgo-main", "lab-pgo-eng", "lab-pgo-tests"          # the renamed front agent, a record builder named as a prefix of another name, and an agent only the page lists
def pg7(rel, text): q = T / "brain" / (rel + ".md"); q.parent.mkdir(parents=True, exist_ok=True); q.write_text(text, encoding="utf-8")
def rd7(rel): return (T / "brain" / (rel + ".md")).read_text(encoding="utf-8")
BODY7 = f"\n# pgo\n\n{M7} keeps this page; {M7}: also in the body.\n\n## Timeline\n\n- 2026-01-01 | {M7} made it\n"
TOP7 = ("---\ntype: project\ntitle: pgo\nstatus: active\ndisplay-name: lab-pgo\nowner: " + M7 + "\nagents:\n"
        f"  {M7}: talks to the member\n  lab-pgo-engineer: second engineer of {M7}, not of {M7}-x or x{M7}; {M7}.\n  background:\n    {E7}: builds it\n    {X7}: tests what {M7} ships\n---\n" + BODY7)
SUB7 = "---\ntype: note\ntitle: sub\nagent: " + M7 + "\n---\n\nsub body names " + M7 + "\n"
OTHER7 = "---\ntype: note\ntitle: other\nagent: " + E7 + "\n---\n\nbody\n"
def w7(copy=True):
    pg7(P7, TOP7); pg7(P7 + "/sub", SUB7); pg7(P7 + "/other", OTHER7)
    ag = {M7: {"role": "front", "mandate_line": "talks to the member", "keeper": True}, E7: {"front": False, "mandate_line": "builds it", "role": "builder"}}
    REC.write_text(json.dumps({"projects_schema": 1, "projects": {PID7: {"name": "lab-pgo", "page": P7, "agents": ag}}}), encoding="utf-8")
    p.cmd_registry(quiet=True)                                       # the page registry the verb reads the sub-pages' keys from
w7()
page7 = rd7(P7)
r = pv.agent_rename(PID7, M7, "ember-pgo", io=IOP, dry=True)
check("7: a dry run writes neither the record nor any page, and reports", r["result"] == "renamed" and r["mirror"]["state"] == "would-write" and rd7(P7) == page7 and rd7(P7 + "/sub") == SUB7 and M7 in rec()["projects"][PID7]["agents"], r["mirror"])
r = pv.agent_rename(PID7, M7, "ember-pgo", io=IOP)
m, top, sub = r["mirror"], rd7(P7), rd7(P7 + "/sub")
check("7: the rename is written to the record, which gains no agent from the page", r["result"] == "renamed" and m["state"] == "written" and sorted(rec()["projects"][PID7]["agents"]) == sorted(["ember-pgo", E7]), (m, rec()))
check("7: the page's `agents:` block, body and timeline are left byte for byte, and no note speaks of them", top == page7 and X7 not in m["note"] and "lab-pgo-engineer" not in m["note"], (m, top))
check("7: a sub-page's `agent:` line that names the old agent follows it, its body is not rewritten, and a sub-page of another agent is not touched", sub == SUB7.replace("agent: " + M7, "agent: ember-pgo", 1) and rd7(P7 + "/other") == OTHER7 and "sub body names " + M7 in sub, sub)
raw7, top7, sub7 = REC.read_bytes(), rd7(P7), rd7(P7 + "/sub")
r = pv.agent_rename(PID7, M7, "ember-pgo", io=IOP)
check("7: the same rename again is 'already renamed' and changes no byte of the record or of any page", r["result"] == "already renamed" and r["mirror"]["state"] == "unchanged" and REC.read_bytes() == raw7 and rd7(P7) == top7 and rd7(P7 + "/sub") == sub7, r["mirror"])
w7(); r = pv.agent_mandate(PID7, M7, "talks to the person", io=IOP)
check("7: a mandate change is the record's: the page's `agents:` block neither stops it nor changes", r["mirror"]["state"] == "unchanged" and rd7(P7) == page7 and rec()["projects"][PID7]["agents"][M7]["mandate_line"] == "talks to the person", r["mirror"])
# a sub-page that cannot be written fails the answer, the record stays right
w7(); pg7(P7 + "/sub", "---\ntype: note\nagent: " + M7 + "\nagent: " + M7 + "\n---\n")
r = pv.agent_rename(PID7, M7, "ember-pgo", io=IOP)
check("7: a sub-page with two agent: lines is named in the answer as not written and the record is renamed", r["mirror"]["state"] == "failed" and P7 + "/sub" in r["mirror"]["note"] and "ember-pgo" in rec()["projects"][PID7]["agents"] and rd7(P7) == page7, r["mirror"])
# the plain mirror (copy_project_lines = false): no page line is written, the rename is the record's alone
w7(); cfg_orig = cfg.copy_project_lines; cfg.copy_project_lines = lambda: False
try:
    r = pv.agent_rename(PID7, M7, "ember-pgo", io=IOP)
finally:
    cfg.copy_project_lines = cfg_orig
check("7: with copy_project_lines off the rename is the record's alone: the page and its sub-pages are not written, as before", r["mirror"]["state"] == "retired" and rd7(P7) == TOP7 and rd7(P7 + "/sub") == SUB7 and "ember-pgo" in rec()["projects"][PID7]["agents"], r["mirror"])

# ---- 8. a session the registry sees renamed takes its project entry with it (the real server path: clients.register, the project verb, the plain page folder)
from stackshot.fleet import clients as CL
from stackshot.service import projects as psvc
psvc.PAGE_IO = IOP
M8, U8, U8B = "box-r", "8a000000-0000-4000-8000-00000000008a", "8b000000-0000-4000-8000-00000000008b"
def reg8(uuid, name): return CL.register(M8, {"uuid": uuid, "name": name, "name_source": "user"})
def ent8(): return rec()["projects"][PID]
def fld8():
    fld_world(BOARD); d_ = rec(); d_["ids"] = {PID: "projects/fld", PID2: "projects/oth"}; REC.write_text(json.dumps(d_), encoding="utf-8"); p.cmd_registry(quiet=True)
    reg8(U8, F0); reg8(U8B, B0)
fld8(); raw0 = REC.read_bytes()
reg8(U8, "ember-front"); d = rec(); ag = ent8()["agents"]; pg = (T / "brain/projects/fld.md").read_text(encoding="utf-8")
check("8: a registry rename moves the page-listed agent's record entry to the new name, with its mandate and its keeper mark",
      F0 not in ag and ag.get("ember-front", {}).get("keeper") is True and ag["ember-front"].get("front") is True and ag["ember-front"].get("mandate_line", "").startswith("talks to the member") and B0 in ag, ag)
check("8: …and the board's fields that name it follow, the front_agent entry too", d["board"]["front"] == d["board"]["front_agent"]["name"] == "ember-front", d["board"])
check("8: …the page's `agents:` block is not written", "  " + F0 + ":" in pg and "ember-front:" not in pg, pg)
raw1 = REC.read_bytes(); pg1 = pg
getattr(psvc, "follow_session_rename", lambda *a: None)(F0, "ember-front"); reg8(U8, "ember-front")
check("8: the same rename again changes nothing (record and page)", REC.read_bytes() == raw1 and (T / "brain/projects/fld.md").read_text(encoding="utf-8") == pg1)
fld8(); raw2 = REC.read_bytes(); pg2 = (T / "brain/projects/fld.md").read_text(encoding="utf-8")
reg8(U8B, F0)           # the second session takes a name its project already lists: today's alias behaviour, the map is as it was
check("8: a new name the project already lists leaves the record and the page as they were", REC.read_bytes() == raw2 and (T / "brain/projects/fld.md").read_text(encoding="utf-8") == pg2 and CL.sessions_on(M8)[U8B]["name"] == F0)
fld8(); raw3 = REC.read_bytes()
reg8(U8, "lab-oth-main")  # another project's agent: not this project's to take
check("8: a new name another project lists is not taken, the record is as it was", REC.read_bytes() == raw3 and CL.sessions_on(M8)[U8]["name"] == "lab-oth-main", ent8()["agents"])
fld8(); raw4 = REC.read_bytes(); seen8 = []
class H8(logging.Handler):
    def emit(self, r): seen8.append(r.getMessage())
h8 = H8(); lg8 = logging.getLogger("stackshot.service.projects"); lg8.addHandler(h8); lg8.setLevel(logging.WARNING)
agent_rename0 = pv.agent_rename
def boom(*a, **k): raise RuntimeError("page store down")
pv.agent_rename = boom
try:
    reg8(U8, "ember-boom")
finally:
    pv.agent_rename = agent_rename0; lg8.removeHandler(h8)
check("8: a rewrite that fails is logged in one line and the rename itself still lands", CL.sessions_on(M8)[U8]["name"] == "ember-boom" and REC.read_bytes() == raw4 and len([m for m in seen8 if "ember-boom" in m]) == 1, seen8)

# ---- 9. an agent no project lists, named only in the board's fields: the registry rename moves the fields
U9, U9B, U9C = ("9%s000000-0000-4000-8000-00000000009%s" % (c, c) for c in "abc")
FR9, BK9 = "lab-solo-desk", "lab-solo-back"
def fld9():
    fld_world({"front": FR9, "back": BK9, "builder": B0}); p.cmd_registry(quiet=True)
    reg8(U9, FR9); reg8(U9B, BK9)
def fields9(): return rec()["board"]
fld9()
reg8(U9, "ember-solo-desk")
check("9: a rename of a front named only in the board's front field moves it", fields9() == {"front": "ember-solo-desk", "back": BK9, "builder": B0}, fields9())
reg8(U9B, "ember-solo-back")
check("9: …and of the back agent named only in the board's back field", fields9() == {"front": "ember-solo-desk", "back": "ember-solo-back", "builder": B0}, fields9())
raw9 = REC.read_bytes(); psvc.follow_session_rename(BK9, "ember-solo-back")
check("9: the same rename again writes nothing", REC.read_bytes() == raw9)
FA9 = "lab-fld-desk"          # its name starts with the project's, so the board's front_agent is laid as that project's front while no map lists it
fld_world({"front": FA9, "front_agent": {"name": FA9, "mandate_line": "talks to the member", "keeper": False}}, agents={B0: {"front": False, "mandate_line": "builds it", "role": "builder"}})
p.cmd_registry(quiet=True); reg8(U9C, FA9)
reg8(U9C, "lab-fld-front")
check("9: a front with its own front_agent entry, on no map, moves in both places", fields9()["front"] == fields9()["front_agent"]["name"] == "lab-fld-front", fields9())
fld9(); reg8(U9, "ember-solo-desk"); reg8(U9B, "ember-solo-back")
# the sub-page marks and `agent:` lines of a front held only in front_agent follow it too
SUB9 = "---\ntype: note\ntitle: sub\nagent: " + FA9 + "\n---\n\nsub body names " + FA9 + "\n"
fld_world({"front": FA9, "front_agent": {"name": FA9, "mandate_line": "talks to the member", "keeper": False}}, agents={B0: {"front": False, "mandate_line": "builds it", "role": "builder"}})
d9 = rec(); d9["projects"][PID]["page_keepers"] = {"projects/fld/sub": FA9}; REC.write_text(json.dumps(d9), encoding="utf-8")
pg7("projects/fld/sub", SUB9); p.cmd_registry(quiet=True); reg8(U9C, FA9)
reg8(U9C, "lab-fld-front")
check("9: a sub-page mark that named the old front names the new one", ent8()["page_keepers"] == {"projects/fld/sub": "lab-fld-front"}, ent8().get("page_keepers"))
check("9: …and the sub-page's `agent:` line follows, its body not rewritten", rd7("projects/fld/sub") == SUB9.replace("agent: " + FA9, "agent: lab-fld-front", 1), rd7("projects/fld/sub"))
(T / "brain/projects/fld/sub.md").unlink()
fld_world({"front": FA9, "front_agent": {"name": FA9, "mandate_line": "talks to the member", "keeper": False}})          # a rename left behind: the map has the new name already
d9 = rec(); d9["projects"][PID]["page_keepers"] = {"projects/fld/sub": FA9}; REC.write_text(json.dumps(d9), encoding="utf-8"); p.cmd_registry(quiet=True)
r = pv.agent_rename(PID, FA9, F0, io=IOP)
check("9: a retry that takes the board's fields takes the sub-page mark too", r["result"] == "already renamed" and fields9()["front"] == F0 and ent8()["page_keepers"] == {"projects/fld/sub": F0}, (r.get("board"), ent8().get("page_keepers")))
for label, new9 in (("a name a project lists", O0), ("the board's back agent's name", "ember-solo-back")):
    raw9 = REC.read_bytes(); psvc.follow_session_rename("ember-solo-desk", new9)
    check(f"9: a board front renamed to {label} leaves the fields as they were", REC.read_bytes() == raw9, fields9())

print(f"agent_rename: {len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
