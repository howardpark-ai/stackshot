"""Scenario test for the stored role of an agent entry (S1c of the board-roster migration) — fixture data, no live store, no network.

Covers: the role (front | lead | builder) the record's own writers store (agent-add, the entry made from a page, agent-background, agent-rename, agent-mandate) and the verb that changes it (agent-role: the refusals, one lead and
one builder a project, the same role again changes nothing); the roster reading the stored role (lead_of, builder_of) and nothing else; an agent with no stored role as a `role-missing` drift line, never guessed; the
S1d membership rule unchanged by a stored role; and the one-time migration (tools/roles_migrate.py): a dry run writes nothing and prints the table, --apply fills front and the builder both old lookups name, leaves the ambiguous
and the builder-less projects unset and lists them, and a second run changes nothing.

    tests/run-suite roster_roles        → exit 0 / 1"""
import contextlib, hashlib, io, json, logging, os, pathlib, re, sys
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="rosterroles-"); T = pathlib.Path(tmp)
toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml   # never the host's fleet store
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/transcripts"]', toml); assert n == 1   # never the host's transcripts
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
for d in ("store/a", "fleet/a", "state/cache", "brain/projects", "secrets"): (T / d).mkdir(parents=True)
GM, GB, GX = "home-golf-main", "home-golf-builder", "home-golf-extra"            # golf: one front, a builder, an agent that builds nothing
DM, DB, DS = "home-delta-main", "home-delta-builder", "home-delta-side"           # delta: a front, a builder, a second front
AM, AZ, AA = "home-amb-main", "home-amb-zeta", "home-amb-alpha"                   # amb: two background agents that both build (the lookups name two different agents)
NM, NT = "home-none-main", "home-none-tidy"                                       # none: a background agent that builds nothing
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
NAMES = (GM, GB, GX, DM, DB, DS, AM, AZ, AA, NM, NT, "home-golf-new")
(T / "fleet/a/sessions.json").write_text(json.dumps({f"00000000-0000-4000-8000-0000000000{i:02d}": {"name": n, "machine": "a", "url": "", "seen": "x"} for i, n in enumerate(NAMES, 1)}))
(T / "store/next-id").write_text("40"); (T / "store/anchors.json").write_text("{}")
def page(key, agents=""):
    (T / f"brain/{key}.md").parent.mkdir(parents=True, exist_ok=True)
    (T / f"brain/{key}.md").write_text(f"---\ntype: project\ntitle: {key[9:].title()}\n" + (f"agents:\n{agents}\n" if agents else "") + "status: active\n---\n\n# x\n", encoding="utf-8")
page("projects/golf", f"  {GM}: talks to the owner about golf\n  background:\n    {GB}: builds golf\n    {GX}: answers questions")
page("projects/delta", f"  {DM}: talks to the owner\n  {DS}: answers at the side desk\n  background:\n    {DB}: builds delta")
page("projects/amb", f"  {AM}: talks to the owner\n  background:\n    {AZ}: builds the amb parts\n    {AA}: builds the amb docs")
page("projects/none", f"  {NM}: talks to the owner\n  background:\n    {NT}: tidies up")
sys.path.insert(0, STACK); logging.disable(logging.INFO)
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))

from stackshot.web import server, wiring  # noqa: F401  (installs the hooks)
from stackshot.projects import pages, projects as prj, project_registry as pr, project_verbs as pv
from stackshot.router import page_debt
from stackshot.anchors import anchors
from stackshot.core import roster as R
from stackshot.tools import roles_migrate as RM
pages.cmd_registry(quiet=True)
IO = page_debt.PlainIO()
REC = T / "store/project-record.json"
sha = lambda: hashlib.sha256(REC.read_bytes()).hexdigest() if REC.exists() else ""
pid = lambda key: anchors.registry()[key]["id"]
def refused(fn):
    try:
        fn(); return None
    except pv.VerbError as e:
        return e
def agents(key): return pr.entries()[pid(key)]["agents"]
def roster(): return R.build_roster("home", pr.entries(), prj.registry_raw())
def drift(kind, ros=None): return sorted(d.agent for d in (ros or roster()).drift if d.kind == kind)

# ---- 1. the writers store the role
pv.keeper("projects/golf", GM, apply=True, io=IO, by="cli", run_dir=T / "undo")            # the entry is made from the page: its front agent gets `front`
ag = agents("projects/golf")
check("1: an entry made from a page stores `front` on its front agent and nothing on a background one", ag[GM].get("role") == "front" and "role" not in ag[GB] and "role" not in ag[GX], ag)
r = pv.agent_add("projects/golf", "home-golf-new", False, "reviews golf", role="builder", io=IO, by="cli")
check("1: agent-add stores the role it is given on a background agent", agents("projects/golf")["home-golf-new"].get("role") == "builder", r)
e = refused(lambda: pv.agent_add("projects/golf", "home-golf-second", False, "builds too", role="builder", io=IO, by="cli"))
check("1: a second builder is a 409 and nothing is listed", e is not None and e.status == 409 and "home-golf-second" not in agents("projects/golf"), e)
e = refused(lambda: pv.agent_add("projects/golf", "home-golf-second", True, "talks", role="builder", io=IO, by="cli"))
check("1: a front agent given another role than front is a 400", e is not None and e.status == 400, e)
pv.agent_retire("projects/golf", "home-golf-new", io=IO, by="cli")
r = pv.agent_add("projects/golf", "home-golf-new", False, "reviews golf", io=IO, by="cli")
check("1: agent-add without a role on a background agent stores none", "role" not in agents("projects/golf")["home-golf-new"], agents("projects/golf")["home-golf-new"])
pv.agent_retire("projects/golf", "home-golf-new", io=IO, by="cli")
r = pv.agent_add("projects/golf", "home-golf-new", True, "talks about golf too", io=IO, by="cli")
check("1: agent-add of a front agent stores `front`", agents("projects/golf")["home-golf-new"].get("role") == "front", agents("projects/golf")["home-golf-new"])
pv.agent_retire("projects/golf", "home-golf-new", io=IO, by="cli")

# ---- 2. agent-role
was = sha()
r = pv.agent_role("projects/golf", GB, "builder", io=IO, by="cli", dry=True)
check("2: agent-role, dry run: says the change and writes nothing", r["dry"] and r["role"] == "builder" and r["previous"] == "" and sha() == was, r)
r = pv.agent_role("projects/golf", GB, "builder", io=IO, by="cli")
check("2: agent-role stores the role on the listed agent and leaves its line and side", agents("projects/golf")[GB]["role"] == "builder" and agents("projects/golf")[GB]["mandate_line"] == "builds golf" and agents("projects/golf")[GB]["front"] is False, r)
was = sha(); r = pv.agent_role("projects/golf", GB, "builder", io=IO, by="cli")
check("2: the same role again changes nothing", not r["changed"] and sha() == was, r)
for what, fn, status in (("a role the agent's side cannot hold (front agent as builder)", lambda: pv.agent_role("projects/golf", GM, "builder", io=IO, by="cli"), 400),
                         ("a background agent as front", lambda: pv.agent_role("projects/golf", GX, "front", io=IO, by="cli"), 400),
                         ("an unknown role", lambda: pv.agent_role("projects/golf", GX, "boss", io=IO, by="cli"), 400),
                         ("an agent not on the map", lambda: pv.agent_role("projects/golf", "home-nobody", "lead", io=IO, by="cli"), 404),
                         ("a second builder", lambda: pv.agent_role("projects/golf", GX, "builder", io=IO, by="cli"), 409)):
    e = refused(fn)
    check(f"2: agent-role refuses {what}", e is not None and e.status == status, e)
pv.agent_role("projects/golf", GX, "lead", io=IO, by="cli")
check("2: a project has one lead and one builder, held by two agents", agents("projects/golf")[GX]["role"] == "lead" and agents("projects/golf")[GB]["role"] == "builder")
bad = {**pr.entries()[pid("projects/golf")], "agents": {**agents("projects/golf"), GX: {**agents("projects/golf")[GX], "role": "boss"}}}
try:
    pr.parse({"projects_schema": 1, "projects": {pid("projects/golf"): bad}}); parsed = True
except ValueError:
    parsed = False
check("2: a record with a role that is not front, lead or builder is not read", not parsed)

# ---- 3. the other writers keep it
pv.agent_mandate("projects/golf", GB, "builds golf and its docs", io=IO, by="cli")
check("3: agent-mandate keeps the role", agents("projects/golf")[GB]["role"] == "builder")
pv.agent_rename("projects/golf", GB, "home-golf-maker", io=IO, by="cli")
check("3: agent-rename moves the role with the entry", agents("projects/golf")["home-golf-maker"]["role"] == "builder" and GB not in agents("projects/golf"))
pv.agent_rename("projects/golf", "home-golf-maker", GB, io=IO, by="cli")
pv.agent_background("projects/golf", GM, io=IO, by="cli")
check("3: agent-background takes the stored `front` off and stores nothing in its place", "role" not in agents("projects/golf")[GM] and agents("projects/golf")[GM]["front"] is False, agents("projects/golf")[GM])
pv.agent_retire("projects/golf", GM, io=IO, by="cli")
pv.agent_add("projects/golf", GM, True, "talks to the owner about golf", io=IO, by="cli")

# ---- 4. the roster reads the stored role, and nothing else
ros = roster()
check("4: builder_of and lead_of answer from the stored role, by key and by id", ros.builder_of("projects/golf") == GB and ros.lead_of("projects/golf") == GX and ros.builder_of(pid("projects/golf")) == GB, (ros.builder_of("projects/golf"), ros.lead_of("projects/golf")))
check("4: a mandate that says build is no builder where no role is stored (the page's mandates, the order and the words are not read)", ros.builder_of("projects/delta") is None and ros.lead_of("projects/delta") is None)
check("4: the entry's membership carries the roles", "builder" in ros.entries[GB].projects[0].roles and "builder" not in ros.entries[GM].projects[0].roles and "lead" in ros.entries[GX].projects[0].roles, ros.entries[GB])
# role-missing: the record lists the agent, no role stored (delta's entry is made from the page, its builder has none)
pv.keeper("projects/delta", DM, apply=True, io=IO, by="cli", run_dir=T / "undo")
check("4: an agent the record lists with no stored role is a role-missing line of its own, one per agent, naming the project", drift("role-missing") == [DB], [d.line() for d in roster().drift])
check("4: the line is its own kind: it is not page-only, record-only or front-differs, and nobody is given the role", [d.kind for d in roster().drift if d.agent == DB] == ["role-missing"] and roster().builder_of("projects/delta") is None)
check("4: a front agent made by the record's writers is not role-missing", DM not in drift("role-missing") and DS not in drift("role-missing"))
pv.agent_role("projects/delta", DB, "builder", io=IO, by="cli")
check("4: the line goes once the role is stored, and the builder is read", drift("role-missing") == [] and roster().builder_of("projects/delta") == DB, [d.line() for d in roster().drift])
check("4: the published roster file text names the line (to_json drift)", all(set(x) == {"kind", "agent", "board", "detail"} for x in roster().to_json()["drift"]))

# ---- 5. the membership rule (S1d) is unchanged by a stored role
P1, P2, P3 = ("prj_" + "1ab0000" + n for n in "123")
REC_S = {P1: {"name": "lab-x", "page": "projects/x", "agents": {"lab-x-main": {"front": True, "role": "front", "mandate_line": "m"}}},
         P2: {"name": "lab-y", "page": "projects/y", "agents": {}},
         P3: {"name": "lab-z", "page": "projects/z"}}
PAGES_S = {"projects/x": {"agents": {"lab-x-main": "m", "lab-x-build": "builds"}, "back_agents": {"lab-x-build": "builds"}},
           "projects/y": {"agents": {"lab-y-build": "builds"}, "back_agents": {"lab-y-build": "builds"}},
           "projects/z": {"agents": {"lab-z-build": "builds"}, "back_agents": {"lab-z-build": "builds"}}}
rs = R.build_roster("home", REC_S, PAGES_S)
check("5: where the record lists agents it alone gives the members (a page's extra agent is no member, still page-only), an empty map gives none", "lab-x-build" not in rs.entries and "lab-y-build" not in rs.entries
      and "lab-x-build" in {d.agent for d in rs.drift if d.kind == "page-only"} and rs.front_of_project("projects/x") == ("lab-x-main",), [d.line() for d in rs.drift])
check("5: a project whose entry lists no agents map takes the page's agents, with no stored role: no builder, and no role-missing (it is not the record's agent)", "lab-z-build" in rs.entries and rs.builder_of("projects/z") is None
      and drift("role-missing", rs) == [], [d.line() for d in rs.drift])
REC_T = {**REC_S, P1: {**REC_S[P1], "agents": {"lab-x-main": {"front": True, "role": "front", "mandate_line": "m"}, "lab-x-old": {"front": False, "role": "builder", "mandate_line": "builds"}}}}
rt = R.build_roster("home", REC_T, PAGES_S)
check("5: a stored role makes no one a member who the record does not list: the page's lab-x-build stays out, the listed lab-x-old is the builder", rt.builder_of("projects/x") == "lab-x-old" and "lab-x-build" not in rt.entries, (rt.builder_of("projects/x"), sorted(rt.entries)))

# ---- 6. the migration: an old record has no roles at all
doc = json.loads(REC.read_text(encoding="utf-8"))
for e in doc["projects"].values():
    for a in (e.get("agents") or {}).values():
        a.pop("role", None)
REC.write_text(json.dumps(doc), encoding="utf-8")
for key, front in (("projects/amb", AM), ("projects/none", NM)):
    pv.keeper(key, front, apply=True, io=IO, by="cli", run_dir=T / "undo")                 # their entries are made from the pages
doc = json.loads(REC.read_text(encoding="utf-8"))
for e in doc["projects"].values():
    for a in (e.get("agents") or {}).values():
        a.pop("role", None)
REC.write_text(json.dumps(doc), encoding="utf-8")
def run(*argv):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = RM.main(list(argv))
    return rc, buf.getvalue()
was = sha()
rc, out = run()
check("6: the dry run writes nothing and prints the table with the old answers and the role it would store", rc == 0 and sha() == was and f"{GB}" in out and "roles to write: " in out and "old lead" in out, out)
rows, unsettled = RM.plan(pr.entries(), anchors.registry(), anchors.builder_of)
want = {(r["project"], r["agent"]): r["role"] for r in rows}
check("6: front agents get front, the builder both lookups name gets builder", want[("projects/golf", GM)] == "front" and want[("projects/golf", GB)] == "builder" and want[("projects/delta", DB)] == "builder"
      and want[("projects/delta", DM)] == "front" and want[("projects/delta", DS)] == "front", want)
check("6: an agent the lookups name nothing for stays unset (golf's extra agent, no role)", want[("projects/golf", GX)] == "")
check("6: the ambiguous project (two builders, the lookups name two agents) and the one with no builder are listed, their background agents left unset",
      {u["project"] for u in unsettled} == {"projects/amb", "projects/none"} and want[("projects/amb", AZ)] == "" and want[("projects/amb", AA)] == "" and want[("projects/none", NT)] == "", (unsettled, want))
amb = next(u for u in unsettled if u["project"] == "projects/amb")
check("6: the listing says what each lookup answered", AA in amb["why"] and AZ in amb["why"], amb)
check("6: the dry run lists them too", "unsettled" in out and "projects/amb" in out and "projects/none" in out, out)
rc, out = run("--apply")
check("6: --apply writes the roles and exits 0", rc == 0 and agents("projects/golf")[GB]["role"] == "builder" and agents("projects/golf")[GM]["role"] == "front" and agents("projects/delta")[DB]["role"] == "builder"
      and "role" not in agents("projects/amb")[AZ] and "role" not in agents("projects/none")[NT] and "role" not in agents("projects/golf")[GX], out)
after = sha()
rc, out = run("--apply")
check("6: a second --apply changes nothing (roles to write: 0, the record byte for byte the same)", rc == 0 and sha() == after and "roles to write: 0" in out, out)
ros = roster()
check("6: the roster now reads the migrated roles and lists the agents left unset as role-missing", ros.builder_of("projects/golf") == GB and ros.builder_of("projects/delta") == DB and ros.builder_of("projects/amb") is None
      and drift("role-missing", ros) == sorted([GX, AZ, AA, NT]), (ros.builder_of("projects/golf"), drift("role-missing", ros)))
# a role stored by hand is never changed by the migration
pv.agent_role("projects/amb", AZ, "builder", io=IO, by="cli")
rows, unsettled = RM.plan(pr.entries(), anchors.registry(), anchors.builder_of)
check("6: a stored role is never changed or taken: with a builder stored the other lookups are not asked, and the stored one is shown as it is", {u["project"] for u in unsettled} == {"projects/none"}
      and next(r for r in rows if r["agent"] == AZ)["stored"] == "builder" and next(r for r in rows if r["agent"] == AZ)["role"] == "" and next(r for r in rows if r["agent"] == AA)["role"] == "", (unsettled, rows))

# ---- 7. the lead of a project is its builder (the old lookups named one agent for both)
ros = roster()
settled = sorted({r["project"] for r in RM.plan(pr.entries(), anchors.registry(), anchors.builder_of)[0] if r["stored"] == "builder"} - {"projects/golf"})
check("7: for every migrated project with a builder and no stored lead, lead_of equals builder_of", bool(settled) and all(ros.lead_of(k) == ros.builder_of(k) is not None for k in settled), [(k, ros.lead_of(k), ros.builder_of(k)) for k in settled])
check("7: lead_of and builder_of agree with the old lookup (one agent) on every project the migration settled", ros.lead_of("projects/delta") == anchors.builder_of("projects/delta", anchors.registry())[0] == ros.builder_of("projects/delta"), anchors.builder_of("projects/delta", anchors.registry()))
pv.agent_role("projects/golf", GX, "lead", io=IO, by="cli")
ros = roster()
check("7: a stored lead wins over a builder on the same project", ros.lead_of("projects/golf") == GX and ros.builder_of("projects/golf") == GB, (ros.lead_of("projects/golf"), ros.builder_of("projects/golf")))
check("7: the entry's roles stay as stored: the builder carries builder, not lead", "lead" not in ros.entries[DB].projects[0].roles and "builder" in ros.entries[DB].projects[0].roles, ros.entries[DB])
check("7: a project with neither a lead nor a builder stored answers None for both", ros.lead_of("projects/none") is None and ros.builder_of("projects/none") is None)

# ---- 8. the writers again: the folds, and a second agent-add on an entry that stores no role
f = {"agents": {}}
pv.fold_pending(f, {"home-fold-front": {"front": True, "mandate_line": "talks", "at": "2026-01-01T00:00:00Z"}, "home-fold-back": {"front": False, "mandate_line": "builds", "at": "2026-01-02T00:00:00Z"}})
check("8: a pending front agent folded into an entry is stored with `front`, a background one with no role", f["agents"]["home-fold-front"].get("role") == "front" and "role" not in f["agents"]["home-fold-back"], f)
doc = json.loads(REC.read_text(encoding="utf-8"))
doc["projects"][pid("projects/golf")]["agents"][GM].pop("role", None)
REC.write_text(json.dumps(doc), encoding="utf-8")
r = pv.agent_add("projects/golf", GM, True, agents("projects/golf")[GM]["mandate_line"], io=IO, by="cli")
check("8: agent-add of the same front agent on an entry that stores no role is the same listing (nothing changes, no 409)", r.get("changed") is False and "role" not in agents("projects/golf")[GM], r)
e = refused(lambda: pv.agent_add("projects/golf", GM, True, agents("projects/golf")[GM]["mandate_line"], role="lead", io=IO, by="cli"))
check("8: a role the entry does not store, asked for by name, is still not the same listing", e is not None and e.status in (400, 409), e)
pv.agent_role("projects/golf", GM, "front", io=IO, by="cli")

# ---- 9. a role outside front, lead, builder makes the record unreadable, as a bad surface does (parse raises)
bad = json.loads(REC.read_text(encoding="utf-8"))
bad["projects"][pid("projects/golf")]["agents"][GB]["role"] = "boss"
try:
    pr.parse({pr.SECTION: bad["projects"]}); parsed = True
except ValueError as e:
    parsed = False; why = str(e)
check("9: parse raises on a stored role that is none of front, lead, builder, naming the agent", not parsed and GB in why and "role" in why, locals().get("why"))

print(f"roster_roles: {len(ran) - len(fails)} of {len(ran)} checks passed")
sys.exit(1 if fails else 0)
