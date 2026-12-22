"""The roster: what it holds, how it is read and the roles it stores.

Each part below was a suite of its own; tests/_parts.py runs each in a child process of its own (a fresh interpreter, scratch folder and config), so no part sees another's state.

    tests/run-suite roster_lookups  -> exit 0 / 1"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _parts


def part_roster():
    """Scenario test: the per-board roster of agents (S1 of the board-roster migration, — read side only, fixture data, no sala, no network.

The roster (core/roster.py) is the project record's agents, the pages' own agent lines (only for a project whose record entry lists no agents map, as project_registry._overlay lays them) and the other boards' roles-own.json. Seeded with the facts of Dec 4th: lab-core-engineer is on a
page and not in the record; lab-cos-front is front and keeper of lab/cos (a project with a record entry and no page file); lab-cos-front-builder is on that project; lab-core-slack and
lab-hub-slack are surface agents.

  1  model      build_roster on the seed: every agent on the one board, kind and front as the stores say, the surface agents as surface, keeper as a role, nothing dropped
  2  drift      each disagreement is a drift line (page-only, front-differs, keeper-differs, board-conflict, role-missing; an agent the record lists and the page does not is the normal state once the page's copy is gone, so it is no drift), none of them settles in silence, and a project with no page is no drift
  2b record   a record entry that lists agents (even none left) is the project's members alone: the page's retired front is no member, still page-only drift; an entry with no agents map, or none, takes the page
  3  readers    front_of, agents_of, board_of, board_of_project, lead_of and builder_of; lead and builder are None where none is stored, never derived from mandate words or order
  4  other      an agent only another board's roles-own.json holds is on that board; one both hold stays on this board with a board-conflict line; an old name is an alias of the new one
  5  published  roster.json is written beside roles.json and projects.json by the same sync, with a board on every entry, not rewritten while unchanged, rewritten when a page or the record changes
  6  identical  roles.json and projects.json are byte for byte the same with the roster sync and without it
  7  report     `registry_report --roster-drift` lists every line and exits 0; the audit's read() is not touched by it
  8  pinned     exactly these modules name the roster: the model, its publisher, the report, board-create, the boards reader, roster_read, the client verb's reader and the off-the-map check
  9  create     board-create's apply writes an empty roster to the new board's state folder, and a board's own existing file is left as it is
  10 atomic     roster.json is written through a temp file beside it and os.replace; a failed write leaves the old file whole and no temp file
  11 one name   two boards, the home board reached by the other through [board_create] main_state: both rosters carry the same name for the home board's agents (its address), no drift line
                names the folder-derived `state`; with no address stored the name is as it was; the readers that name that board (other_roles, other_projects, live_holder) give the same bytes

    tests/run-suite roster_lookups        → exit 0 / 1"""
    import contextlib, io, json, os, pathlib, re, sys, logging, time
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance
    tmp = _scratch.mkdtemp(prefix="roster-"); T = pathlib.Path(tmp)            # removed, and locked while this runs, by _scratch
    os.environ["HOME"] = str(T / "home"); (T / "home").mkdir()
    base = _instance.apply(_instance.base_toml(), owner=True)
    base = base.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in base
    toml = base
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
    toml += f'\n[board_create]\nboards_dir = "{T / "boards"}"\n'
    for d in ("store", "state", "brain/projects", "secrets", "touch", "boards"): (T / d).mkdir(parents=True)
    (T / "store/next-id").write_text("10"); (T / "store/anchors.json").write_text("{}")
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    (T / "fleet/a").mkdir(parents=True); (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"})); (T / "fleet/a/sessions.json").write_text("{}")
    os.environ.update(STACKSHOT_CONFIG=str(T / "stackshot.toml"), STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=str(T / "fleet"), STACKSHOT_SALA=str(T / "no-such-sala")); os.environ.pop("STACKSHOT_URL", None)

    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))

    from stackshot.core import roster as R
    from stackshot.core import boards as B
    from stackshot.projects import pages as P
    from stackshot.projects import project_registry as PR
    from stackshot.tools import registry_report as RR

    # ---- the seed (Dec 4th)
    COS, STK, SALA = ("prj_%08x" % n for n in (0x1ab00001, 0x1ab00002, 0x1ab00003))   # fixture ids of the real shape, made up
    def ag(front, mandate="x", **kw): return {"front": front, **({"role": "front"} if front else {}), "mandate_line": mandate, **kw}
    RECORD = {
        COS: {"name": "lab-cos", "agents": {"lab-cos-front": ag(True, "front", keeper=True), "lab-cos-front-builder": ag(False, "builds the front", role="builder")}},      # no page file
        STK: {"name": "lab-core", "page": "projects/alpha", "agents": {"lab-core-main": ag(True, "main"), "lab-core-slack": ag(True, "slack", surface="slack")}},
        SALA: {"name": "lab-hub", "page": "projects/beta", "agents": {"lab-hub-main": ag(True, "main"), "lab-hub-slack": ag(True, "slack", surface="slack")}},
    }
    PAGES = {
        "projects/alpha": {"agents": {"lab-core-main": "main", "lab-core-slack": "slack", "lab-core-engineer": "builds"}, "back_agents": {"lab-core-engineer": "builds"}},
        "projects/beta": {"agents": {"lab-hub-main": "main", "lab-hub-slack": "slack"}, "back_agents": {}},
    }
    ros = R.build_roster("home", RECORD, PAGES)
    E = ros.entries
    def by(kind, agent): return [d for d in ros.drift if d.kind == kind and d.agent == agent]

    # ---- 1. model
    check("1: every agent the record lists, and a page-only project's page lists, is on the roster, on the one board; the page's extra line on a project whose entry lists agents is not", set(E) == {"lab-cos-front", "lab-cos-front-builder", "lab-core-main", "lab-core-slack",
          "lab-hub-main", "lab-hub-slack"} and {e.board for e in E.values()} == {"home"}, sorted(E))
    check("1: lab-cos-front is front, a user agent, and keeper of the project that has no page", E["lab-cos-front"].front and E["lab-cos-front"].kind == "user"
          and E["lab-cos-front"].projects == (R.Membership(COS, COS, True, ("keeper",)),), E["lab-cos-front"])
    check("1: lab-cos-front-builder is a project agent of it, not front", E["lab-cos-front-builder"].kind == "project" and not E["lab-cos-front-builder"].front
          and E["lab-cos-front-builder"].projects[0].project == COS, E["lab-cos-front-builder"])
    check("1: the two Slack agents are surface (and stay front for the gates that guard one)", E["lab-core-slack"].kind == "surface" and E["lab-hub-slack"].kind == "surface"
          and E["lab-core-slack"].front and E["lab-hub-slack"].front)
    check("1: lab-core-engineer is not a member: the record's entry of projects/alpha lists agents, so it alone gives the members (project_registry._overlay's rule), and the page's line is drift only",
          "lab-core-engineer" not in E and R.build_roster("home", RECORD, PAGES).front_of_project("projects/alpha") == ("lab-core-main", "lab-core-slack"))
    check("1: a project is keyed by its page, else by its id; both resolve", ros.board_of_project("projects/alpha") == "home" and ros.board_of_project(STK) == "home" and ros.board_of_project(COS) == "home")

    # ---- 2. drift
    check("2: the page-versus-record gap of lab-core-engineer is still a page-only drift line, though it is no member", len(by("page-only", "lab-core-engineer")) == 1
          and "projects/alpha" in by("page-only", "lab-core-engineer")[0].detail and by("page-only", "lab-core-engineer")[0].board == "home", ros.drift)
    check("2: the seed has that one page-only line and no role-missing line (every agent of the record stores a role; a project with no page is not drift, a Slack agent both list is not drift)",
          sorted((d.kind, d.agent) for d in ros.drift) == [("page-only", "lab-core-engineer")], [d.line() for d in ros.drift])
    rec2 = {**RECORD, STK: {**RECORD[STK], "agents": {**RECORD[STK]["agents"], "lab-core-ghost": ag(False), "lab-core-main": ag(False, "main")}}}
    r2 = R.build_roster("home", rec2, {**PAGES, "projects/alpha": {**PAGES["projects/alpha"], "role": "mark", "session": "lab-core-engineer"}})
    check("2: a record-only agent (listed by the record, not by the page that exists) is no drift line, and it stays a member", not [d for d in r2.drift if d.agent == "lab-core-ghost" and d.kind != "role-missing"]
          and "lab-core-ghost" in r2.entries and not [d for d in r2.drift if d.kind == "record-only"], [d.line() for d in r2.drift])
    r2b = R.build_roster("home", rec2, {**PAGES, "projects/alpha": {k: v for k, v in PAGES["projects/alpha"].items() if k not in ("agents", "back_agents")}})
    check("2: a page that lists no agent at all (its copy stripped) gives no record-only line for the record's agents, and no other line than the page-side ones vanish", not [d for d in r2b.drift if d.kind == "record-only"]
          and {"lab-core-main", "lab-core-ghost"} <= set(r2b.entries), [d.line() for d in r2b.drift])
    check("2: front-differs is a line, and the record's flag stands where its entry lists agents (background here, though the page says front), never silently one side", len(by_ := [d for d in r2.drift if d.kind == "front-differs"]) == 1 and by_[0].agent == "lab-core-main"
          and not r2.entries["lab-core-main"].front, [d.line() for d in r2.drift])
    rec3 = {**RECORD, STK: {**RECORD[STK], "agents": {**RECORD[STK]["agents"], "lab-core-main": ag(True, "main", keeper=True)}}}
    r3 = R.build_roster("home", rec3, {**PAGES, "projects/alpha": {**PAGES["projects/alpha"], "role": "mark", "session": "lab-core-engineer"}})
    check("2: keeper-differs when the record flags one agent and the page marks another; both keep the keeper role", [d.agent for d in r3.drift if d.kind == "keeper-differs"] == ["lab-core-engineer"]
          and "keeper" in r3.entries["lab-core-main"].projects[0].roles and "lab-core-engineer" not in r3.entries, [d.line() for d in r3.drift])
    r4 = R.build_roster("home", {**RECORD, STK: {**RECORD[STK], "status": "archived"}}, PAGES)
    check("2: an archived project, and its page, is left out", "lab-core-main" not in r4.entries and "projects/alpha" not in r4.projects and "lab-core-engineer" not in r4.entries, sorted(r4.entries))
    r5 = R.build_roster("home", {}, PAGES)
    check("2: a page with agents and no record entry lists every agent as page-only, with no project id", {d.agent for d in r5.drift} == set(PAGES["projects/alpha"]["agents"]) | set(PAGES["projects/beta"]["agents"])
          and all(d.kind == "page-only" and "no record entry" in d.detail for d in r5.drift) and r5.entries["lab-hub-main"].projects[0].id == "", [d.line() for d in r5.drift])
    check("2: build_roster does not change what it is given", RECORD[STK]["agents"].keys() == {"lab-core-main", "lab-core-slack"} and "lab-core-engineer" not in RECORD[STK]["agents"])

    # ---- 3. readers
    check("3: front_of lists the board's front agents, surface ones too, sorted", ros.front_of("home") == ("lab-core-main", "lab-core-slack", "lab-cos-front", "lab-hub-main", "lab-hub-slack"), ros.front_of("home"))
    check("3: agents_of lists every agent of the board; another board has none", len(ros.agents_of("home")) == 6 and ros.agents_of("elsewhere") == () and ros.front_of("elsewhere") == ())
    check("3: board_of and board_of_project answer None for what is not there", ros.board_of("lab-cos-front") == "home" and ros.board_of("nobody") is None and ros.board_of_project("projects/nothing") is None)
    check("3: lead_of and builder_of answer from the stored role only (None where none is stored), whatever the mandate says and whatever the order", ros.lead_of(COS) == "lab-cos-front-builder" == ros.builder_of(COS)
          and ros.builder_of("projects/alpha") is None and ros.lead_of("projects/alpha") is None and ros.builder_of("nope") is None)
    rec6 = {**RECORD, COS: {**RECORD[COS], "agents": {"lab-cos-front": ag(True, "front", keeper=True), "lab-cos-front-builder": ag(False, "builds the front", role="builder"),
                                                      "lab-cos-lead": ag(False, "leads", role="lead")}}}
    r6 = R.build_roster("home", rec6, PAGES)
    check("3: a stored builder or lead role is read, by id and by key", r6.builder_of(COS) == "lab-cos-front-builder" and r6.lead_of(COS) == "lab-cos-lead" and r6.builder_of("projects/alpha") is None
          and r6.builder_of("projects/beta") is None, (r6.builder_of(COS), r6.lead_of(COS)))

    # front_of_project: per project, by page key or by id
    check("3: front_of_project with two fronts lists both, sorted (a surface agent is one)", ros.front_of_project("projects/alpha") == ("lab-core-main", "lab-core-slack") and ros.front_of_project(STK) == ("lab-core-main", "lab-core-slack"), ros.front_of_project("projects/alpha"))
    check("3: front_of_project with one front lists it, by id (a project with no page)", ros.front_of_project(COS) == ("lab-cos-front",), ros.front_of_project(COS))
    rec_none = {**RECORD, STK: {**RECORD[STK], "agents": {"lab-core-main": ag(False, "main")}}}
    r_none = R.build_roster("home", rec_none, {"projects/alpha": {"agents": {"lab-core-main": "main"}, "back_agents": {"lab-core-main": "main"}}})
    check("3: front_of_project of a project that lists no front is empty, and its agent is still on the roster", r_none.front_of_project("projects/alpha") == () and "lab-core-main" in r_none.entries, r_none.front_of_project("projects/alpha"))
    check("3: front_of_project of a key no project has is empty", ros.front_of_project("projects/nothing") == () and ros.front_of_project("") == ())
    check("3: front_of_project does not count a front agent of another project", ros.front_of_project("projects/beta") == ("lab-hub-main", "lab-hub-slack") and "lab-core-main" not in ros.front_of_project("projects/beta"))

    # ---- 4. other boards, aliases
    others = {"dev": {"dev-eng": {"role": "front", "project": "projects/dev"}, "dev-bg": {"role": "back", "project": "projects/dev", "keeper": True}, "lab-cos-front": {"role": "front", "project": "projects/dev"},
                      "dev-slack": {"role": "front", "project": "projects/dev", "surface": "slack"}},
              "lab": {"dev-eng": {"role": "back", "project": "projects/lab"}}}
    r7 = R.build_roster("home", RECORD, PAGES, others, {"lab-cos-old": "lab-cos-front", "lab-cos-ancient": "nobody-now"})
    check("4: an agent only another board holds is on that board, with its project, front and keeper as that board wrote them", r7.board_of("dev-eng") == "dev" and r7.entries["dev-eng"].front
          and r7.entries["dev-bg"].projects == (R.Membership("projects/dev", "", False, ("keeper",)),) and r7.entries["dev-slack"].kind == "surface" and r7.board_of_project("projects/dev") == "dev", r7.entries.get("dev-eng"))
    check("4: the board's own list is as before, and front_of of the other board is its own", r7.agents_of("home") == ros.agents_of("home") and r7.front_of("dev") == ("dev-eng", "dev-slack"), (r7.agents_of("dev"), r7.front_of("dev")))
    check("4: front_of_project of a project on the other board only is that board's front agents, and the home board's front agent is not among them", r7.front_of_project("projects/dev") == ("dev-eng", "dev-slack")
          and r7.front_of_project("projects/lab") == () and r7.front_of_project("projects/alpha") == ("lab-core-main", "lab-core-slack"), (r7.front_of_project("projects/dev"), r7.front_of_project("projects/lab")))
    check("4: an agent both boards hold stays on this board and the clash is a board-conflict line", r7.board_of("lab-cos-front") == "home"
          and [d.agent for d in r7.drift if d.kind == "board-conflict"] == ["lab-cos-front", "dev-eng"], [d.line() for d in r7.drift])
    check("4: an old name is an alias of the new name's entry and finds it; an alias of an agent that is not there is dropped", r7.entries["lab-cos-front"].aliases == ("lab-cos-old",)
          and r7.board_of("lab-cos-old") == "home" and "lab-cos-ancient" not in {a for e in r7.entries.values() for a in e.aliases} and r7.board_of("lab-cos-ancient") is None)
    check("4: the empty roster has nothing and answers None", R.empty("lab").agents_of("lab") == () and R.empty("lab").board_of("x") is None and R.empty("lab").to_json()["agents"] == {})
    js = ros.to_json()
    check("4: the document carries a board on every entry and the drift", all(a["board"] == "home" for a in js["agents"].values()) and js["board"] == "home" and js["schema"] == 1
          and js["drift"] == [{"kind": "page-only", "agent": "lab-core-engineer", "board": "home", "detail": ros.drift[0].detail}] and json.loads(json.dumps(js)) == js, js["drift"])

    # ---- 5. published beside roles.json and projects.json
    STORE = T / "store"; STATE = T / "state"
    (T / "brain/projects/alpha.md").write_text("---\ntype: project\ntitle: Stackshot\ndisplay-name: lab-core\nagents:\n  lab-core-main: main\n  lab-core-slack: slack\n  background:\n    lab-core-engineer: builds\nstatus: active\n---\n\n# x\n", encoding="utf-8")
    (T / "brain/projects/beta.md").write_text("---\ntype: project\ntitle: Sala\ndisplay-name: lab-hub\nagents:\n  lab-hub-main: main\n  lab-hub-slack: slack\nstatus: active\n---\n\n# x\n", encoding="utf-8")
    P.cmd_registry(quiet=True)
    def write_record(rec): (STORE / "project-record.json").write_text(json.dumps({"projects_schema": 1, "projects": rec}, indent=1), encoding="utf-8")
    live = {**RECORD, STK: {**RECORD[STK], "page": "projects/alpha"}, SALA: {**RECORD[SALA], "page": "projects/beta"}}
    write_record(live)
    # ---- 2b. the record is authoritative for a project whose entry lists agents (S1d)
    GONE = "lab-core-retired"
    def entry(**kw): return {"name": "lab-core", "page": "projects/alpha", **kw}
    PG = {"projects/alpha": {"agents": {GONE: "was front", "lab-core-page": "page front"}, "back_agents": {}}}
    ra = R.build_roster("home", {STK: entry(agents={"lab-core-main": ag(True, "main")}, former_agents=[GONE])}, PG)
    check("2b: an entry that lists agents and former agents gives the members alone: the retired page front is no member and no front", set(ra.entries) == {"lab-core-main"}
          and ra.front_of_project("projects/alpha") == ("lab-core-main",) and ra.front_of("home") == ("lab-core-main",), (sorted(ra.entries), ra.front_of_project("projects/alpha")))
    check("2b: ...and both page names are still page-only drift, so the gap is reported", sorted(d.agent for d in ra.drift if d.kind == "page-only") == sorted([GONE, "lab-core-page"]), [d.line() for d in ra.drift])
    rb = R.build_roster("home", {STK: entry(agents={}, former_agents=[GONE, "lab-core-main"])}, PG)
    check("2b: an entry whose every agent was retired (an empty map) lists nobody: the page's lines add no member", not rb.entries and rb.front_of_project("projects/alpha") == () and rb.board_of_project("projects/alpha") == "home", sorted(rb.entries))
    rc_ = R.build_roster("home", {STK: entry(name="lab-core")}, PG)
    check("2b: an entry that never listed agents takes the page's agents", set(rc_.entries) == {GONE, "lab-core-page"} and rc_.front_of_project("projects/alpha") == ("lab-core-page", GONE), sorted(rc_.entries))
    rd = R.build_roster("home", {}, PG)
    check("2b: a project with no entry takes the page's agents, each a page-only line", set(rd.entries) == {GONE, "lab-core-page"} and len(rd.drift) == 2, [d.line() for d in rd.drift])
    re_ = R.build_roster("home", {STK: entry(agents={"lab-core-main": ag(True, "main"), "lab-core-page": ag(False, "b")}, former_agents=[GONE])}, {"projects/alpha": {**PG["projects/alpha"], "role": "mark", "session": GONE}})
    check("2b: a page mark on a non-member gives nobody a keeper role and makes a keeper-differs only against a record flag; the listed agents keep the record's own front flag", GONE not in re_.entries
          and all("keeper" not in m.roles for e in re_.entries.values() for m in e.projects) and re_.front_of_project("projects/alpha") == ("lab-core-main",), [d.line() for d in re_.drift])
    check("2b: a listed agent the record marks background stays background though the page marks it front (the record's flag alone says front); the gap is front-differs drift", "lab-core-page" in re_.entries and not re_.entries["lab-core-page"].front
          and re_.entries["lab-core-page"].kind == "project" and any(d.kind == "front-differs" and d.agent == "lab-core-page" for d in re_.drift), [d.line() for d in re_.drift])
    rf = R.build_roster("home", {STK: entry(agents={"lab-core-page": ag(True, "f")})}, {"projects/alpha": {"agents": {"lab-core-page": "page front"}, "back_agents": {}}})
    check("2b: where the record and the page both say front, it is front; an entry that lists no agents map still takes the page's front", rf.front_of_project("projects/alpha") == ("lab-core-page",) and rc_.front_of_project("projects/alpha") == ("lab-core-page", GONE))

    t = time.time()
    RJ, PJ, ROJ = STATE / "roles.json", STATE / "projects.json", STATE / "roster.json"
    def sync(now):
        PR._roles_sync_safe(now); PR._projects_sync(now)
    sync(t)
    check("5: roster.json is written by the same sync, beside roles.json and projects.json", ROJ.exists() and RJ.exists() and PJ.exists(), sorted(p.name for p in STATE.iterdir()))
    doc = json.loads(ROJ.read_text())
    check("5: it holds the roster of the disk's stores: board on every entry, the Dec 4th facts, the drift line", doc["board"] == "main" and all(a["board"] == "main" for a in doc["agents"].values())
          and doc["agents"]["lab-cos-front"]["kind"] == "user" and doc["agents"]["lab-cos-front"]["projects"][0]["roles"] == ["keeper"] and doc["agents"]["lab-hub-slack"]["kind"] == "surface"
          and "lab-core-engineer" not in doc["agents"] and [d["agent"] for d in doc["drift"]] == ["lab-core-engineer"], doc.get("drift"))
    check("5: every agent of the roster is on one board only, and every agent roles.json holds is on the roster except none", set(json.loads(RJ.read_text())["sessions"]) <= set(doc["agents"]), set(json.loads(RJ.read_text())["sessions"]) - set(doc["agents"]))
    m1 = ROJ.stat().st_mtime_ns; time.sleep(0.01)
    sync(t + 60)
    check("5: unchanged → not rewritten", ROJ.stat().st_mtime_ns == m1)
    (T / "brain/projects/alpha.md").write_text((T / "brain/projects/alpha.md").read_text().replace("    lab-core-engineer: builds\n", "    lab-core-engineer: builds\n    lab-core-new: also builds\n"))
    P.cmd_registry(quiet=True); sync(t + 120)
    doc2 = json.loads(ROJ.read_text())
    check("5: a page that changes rewrites it, and the new agent is a page-only line (no member: the record lists agents)", "lab-core-new" not in doc2["agents"] and any(d["agent"] == "lab-core-new" and d["kind"] == "page-only" for d in doc2["drift"]), doc2["drift"])
    sync(t + 120 + PR.ROLES_EVERY + 1)
    check("5: a file ROLES_EVERY old is rewritten with the same body", json.loads(ROJ.read_text())["generated"] != doc2["generated"] and {k: v for k, v in json.loads(ROJ.read_text()).items() if k != "generated"} == {k: v for k, v in doc2.items() if k != "generated"})
    dev = T / "boards/dev"; (dev / "state").mkdir(parents=True); (dev / "store").mkdir()
    (dev / "stackshot.toml").write_text(toml.replace(f'"{tmp}/store"', f'"{dev}/store"').replace(f'"{tmp}/state"', f'"{dev}/state"'), encoding="utf-8")
    (dev / "state/roles-own.json").write_text(json.dumps({"generated": "2026-12-09T00:00:00Z", "sessions": {"dev-eng": {"role": "front", "project": "projects/dev"}, "lab-hub-main": {"role": "back", "project": "projects/dev"}}}))
    sync(t + 4000)
    doc3 = json.loads(ROJ.read_text())
    check("5: another board's roles-own.json puts its agent on the roster under that board; a name both hold stays here and is a line", doc3["agents"]["dev-eng"]["board"] == "dev"
          and doc3["agents"]["lab-hub-main"]["board"] == "main" and any(d["kind"] == "board-conflict" and d["agent"] == "lab-hub-main" for d in doc3["drift"]), doc3["agents"].get("dev-eng"))
    check("5: B.other_roles_by_board keeps the board of each name and other_roles is as it was", B.other_roles_by_board().get("dev", {}).keys() == {"dev-eng", "lab-hub-main"} and set(B.other_roles()[0]) == {"dev-eng", "lab-hub-main"})
    (dev / "state/roles-own.json").write_text("{ not json"); check("5: a file that is not JSON adds nothing", B.other_roles_by_board() == {})

    # ---- 6. roles.json and projects.json are the same bytes with and without the roster sync
    def outputs(with_roster, now):
        for f in (RJ, PJ, ROJ, STATE / "roles-own.json", STATE / "projects-own.json"): f.unlink(missing_ok=True)
        keep = PR._roster_sync_safe
        if not with_roster: PR._roster_sync_safe = lambda *a, **k: None
        try: sync(now)
        finally: PR._roster_sync_safe = keep
        return {n: (STATE / n).read_bytes() for n in ("roles.json", "projects.json", "roles-own.json", "projects-own.json")}, ROJ.exists()
    (dev / "state/roles-own.json").unlink()
    without, had = outputs(False, t + 5000)
    with_, has = outputs(True, t + 5000)
    check("6: roles.json, projects.json and their -own files are byte for byte the same with and without the roster", without == with_ and not had and has, {k: (len(without[k]), len(with_[k])) for k in without})

    # ---- 7. the report
    rows = RR.roster_drift()
    check("7: the drift report lists every line", [r["agent"] for r in rows] == ["lab-core-engineer", "lab-core-new"] and all(set(r) == {"kind", "agent", "board", "detail"} for r in rows), rows)
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf): rc = RR.main(["--roster-drift"])
    out = buf.getvalue().splitlines()
    check("7: --roster-drift prints one line each and a count, and exits 0", rc == 0 and len(out) == 3 and out[0].startswith("page-only · lab-core-engineer · main · ") and out[-1] == "Roster drift: 2 line(s) on 2 agent(s)", out)
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf): rc = RR.main(["--roster-drift", "--json"])
    check("7: --json prints the list", rc == 0 and json.loads(buf.getvalue()) == rows)
    res = RR.read(sessions=lambda: None, items=[], pending={}, live_pages=False)
    check("7: the audit's read() carries no roster finding (the drift is not an audit finding and opens no item)", all("roster" not in json.dumps(f) and f["line"] not in {d["kind"] for d in rows} for f in res["findings"]) and "roster" not in json.dumps({k: v for k, v in res.items() if k != "findings"}), res["findings"])

    # ---- 8. no reader of membership uses it
    model = {"stackshot/core/roster.py", "stackshot/core/board_create.py", "stackshot/core/boards.py", "stackshot/projects/project_registry.py", "stackshot/tools/registry_report.py"}
    readers = {"stackshot/projects/roster_read.py", "stackshot/service/client_reads.py", "stackshot/anchors/anchors.py", "stackshot/tools/page_agent_report.py", "stackshot/service/request_item.py", "stackshot/fleet/client.py", "stackshot/tools/registry_agents_backfill.py"}      # The agents backfill builds each board's roster to check that the planned rows change no cell; nothing decides membership by it. S6a: the client's project-to-board lookup (Roster.board_of_project). S2a: the loader with the fallback call, and the `get roster` verb. S2c: the front, lead and builder lookups. The audit's off-the-map check builds the roster with every board's agents. request_item: the board and project of a hand-off's recipient. A later stage that adds a reader adds it here, in the same change.
    allowed = model | readers
    use = re.compile(r"import[^\n]*\broster\b|\broster\.(?:build_roster|empty|Roster|Entry)|\broster_build\b|\bROSTER\b|other_roles_by_board")
    users = sorted(str(p.relative_to(STACK)) for p in pathlib.Path(STACK, "stackshot").rglob("*.py") if use.search(p.read_text(encoding="utf-8")))
    check("8: exactly these modules name the roster: the model, its publisher, the report, board-create, the boards reader, roster_read.py, the client verb's reader, the off-the-map check and the agents backfill (no other reader without an update here)", set(users) == allowed, users)
    for f in ("anchors/anchors.py", "router/router_live.py", "service/audit_ticks.py"):
        check(f"8: {f} (the readers of membership) does not name roster.json or core.roster", not re.search(r"roster\.json|core import[^\n]*\broster\b|core\.roster", pathlib.Path(STACK, "stackshot", f).read_text(encoding="utf-8")), f)

    # ---- 9. board-create
    from stackshot.core import board_create as BC
    home = T / "boards/new"
    check("9: the plan's paths name the roster in the new board's state folder", BC.paths_of(home, "new")["roster"] == home / "state" / "roster.json")
    txt = BC._empty_roster_text("new"); d = json.loads(txt)
    check("9: an empty roster is a valid document of the new board with no agent and no project", d["board"] == "new" and d["agents"] == {} and d["projects"] == {} and d["drift"] == [] and d["schema"] == 1 and re.match(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$", d["generated"]), d)
    target = home / "state" / "roster.json"; BC._write_new(target, txt, 0o644)
    before = target.read_bytes(); BC._write_new(target, BC._empty_roster_text("other"), 0o644)
    check("9: written once; a file that is there is left as it is", target.read_bytes() == before and json.loads(before)["board"] == "new")

    # ---- 10. the write is atomic
    STATE_FILES = lambda: sorted(p.name for p in STATE.iterdir())
    write_record({**live, COS: {**live[COS], "agents": {**live[COS]["agents"], "lab-cos-new": ag(False, "new")}}})
    had_bytes, files_before = ROJ.read_bytes(), STATE_FILES()
    calls = []; real_replace = os.replace
    def spy_replace(a, b): calls.append((str(a), str(b))); return real_replace(a, b)
    os.replace = spy_replace
    try: wrote = PR._roster_sync(t + 9000)
    finally: os.replace = real_replace
    check("10: the roster is written through a temp file in the same folder and os.replace", wrote and len(calls) == 1 and calls[0][1] == str(ROJ) and os.path.dirname(calls[0][0]) == str(STATE) and calls[0][0] != str(ROJ), calls)
    check("10: the file is whole after the write and no temp file is left", "lab-cos-new" in json.loads(ROJ.read_text())["agents"] and STATE_FILES() == files_before, STATE_FILES())
    write_record({**live, COS: {**live[COS], "agents": {**live[COS]["agents"], "lab-cos-newer": ag(False, "newer")}}})
    had_bytes, files_before = ROJ.read_bytes(), STATE_FILES()
    def fail_replace(a, b): raise OSError("disk gone")
    os.replace = fail_replace
    try:
        try: PR._roster_sync(t + 9100); raised = False
        except OSError: raised = True
    finally: os.replace = real_replace
    check("10: a write whose os.replace fails raises, leaves the old roster.json byte for byte, and no temp file", raised and ROJ.read_bytes() == had_bytes and STATE_FILES() == files_before, STATE_FILES())
    real_write = pathlib.Path.write_text
    def torn_write(self, data, *a, **k): real_write(self, data[: len(data) // 2], *a, **k); raise OSError("disk full")
    pathlib.Path.write_text = torn_write
    try:
        try: PR._roster_sync(t + 9200); raised = False
        except OSError: raised = True
    finally: pathlib.Path.write_text = real_write
    check("10: a write that stops half way leaves the old roster.json whole and no temp file", raised and ROJ.read_bytes() == had_bytes and STATE_FILES() == files_before, STATE_FILES())
    write_record(live)

    # ---- 11. one name for the home board in every roster
    HB = T / "hb"; (HB / "state").mkdir(parents=True)                      # the home board's folders, as the other board reaches them (never listed in its boards_dir)
    (T / "noboards").mkdir()
    FD = T / "fd"; FD.mkdir()
    HOME_ROLES = {"lab-core-main": {"role": "front", "project": "projects/alpha"}, "lab-core-engineer": {"role": "back", "project": "projects/alpha"}}
    (HB / "state/roles-own.json").write_text(json.dumps({"generated": "2026-12-09T00:00:00Z", "sessions": HOME_ROLES}))
    (HB / "state/projects-own.json").write_text(json.dumps({"projects": {"x": {"id": "lab_proj_a1", "key": "projects/alpha", "name": "lab-core"}}}))
    CF = B._cfg.CFG
    def cfg_set(**tables):
        was = {k: CF.get(k) for k in tables}
        for k, v in tables.items(): CF[k] = v
        return was
    def cfg_back(was):
        for k, v in was.items():
            if v is None: CF.pop(k, None)
            else: CF[k] = v
    def readers():
        """what the readers that existed before the roster name (other_roles, other_projects, live_holder, other_board_of, the board of main_state) give, as text"""
        ms = B.main_state_board()
        return json.dumps({"roles": B.other_roles(), "projects": B.other_projects(), "holder": B.live_holder(["projects/alpha"]), "of": B.other_board_of("lab-core-main"),
                           "ms": [ms.name, str(ms.state)] if ms else None, "by": B.agent_boards(B.listing()[0])}, sort_keys=True, default=str)
    DEV_REC = {"lab_proj_d1": {"name": "lab-dev", "page": "projects/gamma", "agents": {"lab-dev-main": ag(True, "main"), "lab-core-engineer": ag(False, "also builds")}}}
    DEV_PAGES = {"projects/gamma": {"agents": {"lab-dev-main": "main", "lab-core-engineer": "also builds"}, "back_agents": {"lab-core-engineer": "also builds"}}}   # the dev board's page lists an agent the home board holds
    HOME_REC = {"lab_proj_h1": {"name": "lab-core", "page": "projects/alpha", "agents": {"lab-core-main": ag(True, "main"), "lab-core-engineer": ag(False, "builds")}}}
    HOME_PAGES = {"projects/alpha": {"agents": {"lab-core-main": "main", "lab-core-engineer": "builds"}, "back_agents": {"lab-core-engineer": "builds"}}}
    def both_rosters():
        """(the home board's roster, built as the home board; the dev board's roster, built as the dev board reading the home board through main_state)"""
        cfg_back(was_door); was2 = cfg_set(behind_frontdoor={"board_name": "main"})
        try: home_ros = PR.roster_build(ents=HOME_REC, pages=HOME_PAGES, others={}, renames={})
        finally: cfg_back(was2)
        CF["behind_frontdoor"] = {"board_name": "dev"}
        try: dev_ros = PR.roster_build(ents=DEV_REC, pages=DEV_PAGES, renames={})        # the other boards' roles are read from disk
        finally: CF.pop("behind_frontdoor", None)
        return home_ros, dev_ros
    was_door = {"behind_frontdoor": CF.get("behind_frontdoor")}
    bc = dict(CF.get("board_create") or {}); was = cfg_set(board_create={**bc, "boards_dir": str(T / "noboards"), "main_state": str(HB / "state"), "members_file": str(FD / "members.json")})
    try:
        # nothing stored: the main_state board is named as it always was (its folder's parent)
        h0, d0 = both_rosters()
        check("11: with no address stored the home board keeps today's names (main on its own roster, its folder's name on the other)", h0.board == "main" and d0.entries["lab-core-main"].board == "hb", (h0.board, d0.entries["lab-core-main"].board))
        base_out = readers()
        (FD / "board-addresses.json").write_text(json.dumps({"main": "home", "dev": "dev-lab"}))
        h1, d1 = both_rosters()
        names = {"home": {e.board for n, e in h1.entries.items() if n == "lab-core-main"}, "dev": {e.board for n, e in d1.entries.items() if n == "lab-core-main"}}
        check("11: the home board's agent (the one only it holds) carries the same name on both rosters (the address stored for the board), and it is the name of the home board's roster", names == {"home": {"home"}, "dev": {"home"}} and h1.board == "home" and d1.board == "dev-lab", (names, h1.board, d1.board))
        lines = [f"{d.kind} {d.agent} {d.board} {d.detail}" for d in d1.drift]
        check("11: the dev roster's drift names the home board by its name, one line at least, and none names `state`", any(d.kind == "board-conflict" and "also on board home:" in d.detail for d in d1.drift) and not any("state" in l.split() or "state" in l.lower() for l in lines), lines)
        check("11: no published text of either roster carries the folder-derived name", "hb" not in {e.board for e in d1.entries.values()} and "state" not in json.dumps(d1.to_json()) and "state" not in json.dumps(h1.to_json()), json.dumps(d1.to_json())[:400])
        check("11: the other board's own name is its address too, and both files name the same boards", {e.board for e in d1.entries.values()} == {"home", "dev-lab"} and {e.board for e in h1.entries.values()} == {"home"})
        check("11: the existing readers (other_roles, other_projects, live_holder, other_board_of, agent_boards, main_state_board) give the same bytes with the address stored and without", readers() == base_out, (readers()[:300], base_out[:300]))
        check("11: main_state_board is still named by its folder's parent (live_holder says so)", B.main_state_board().name == "hb" and B.live_holder(["projects/alpha"])[0] == "hb", B.live_holder(["projects/alpha"]))
        (FD / "board-addresses.json").write_text("{ not json")
        h2, d2 = both_rosters()
        check("11: an addresses file that cannot be read falls back to today's names", h2.board == "main" and d2.entries["lab-core-main"].board == "hb", d2.entries["lab-core-main"].board)
    finally:
        cfg_back(was)
        CF.pop("behind_frontdoor", None)

    print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.exit(1 if fails else 0)


def part_roster_read():
    """Scenario test: projects/roster_read.py (S2a of the board-boundaries migration), fixture data, no sala, no network.

  1  fallback   the roster has no front for the project: the caller's page-list answer is returned and exactly one stderr line `roster fallback: <reader> <project key>` is written
  2  answers    the roster has a front: its names are returned, the fallback is not called, no line is written
  3  raises     the roster path raises (the loader, or the roster's own call): fallback answer, one line, the exception class name after the key; the fallback's own error is not swallowed
  4  sink       the line goes to stderr by default (print to sys.stderr); a sink that fails costs the caller nothing
  5  loader     load_roster() is the board's roster from project_registry.roster_build, and answers per project on a two-board fixture (a project of the other board is the fallback with a line naming it, never the roster at hand's answer)

    tests/run-suite roster_lookups   → exit 0 / 1"""
    import contextlib, io, json, os, pathlib, re, sys, logging
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance
    tmp = _scratch.mkdtemp(prefix="rosterread-"); T = pathlib.Path(tmp)            # removed, and locked while this runs, by _scratch
    os.environ["HOME"] = str(T / "home"); (T / "home").mkdir()
    toml = _instance.apply(_instance.base_toml(), owner=True)
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1)
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    for d in ("store", "state", "brain/projects", "secrets", "touch"): (T / d).mkdir(parents=True)
    (T / "store/next-id").write_text("10"); (T / "store/anchors.json").write_text("{}")
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    (T / "fleet/a").mkdir(parents=True); (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"})); (T / "fleet/a/sessions.json").write_text("{}")
    os.environ.update(STACKSHOT_CONFIG=str(T / "stackshot.toml"), STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=str(T / "fleet"), STACKSHOT_SALA=str(T / "no-such-sala")); os.environ.pop("STACKSHOT_URL", None)

    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))

    from stackshot.core import roster as R
    from stackshot.projects import roster_read as RD
    from stackshot.projects import project_registry as PR

    ALPHA, GAMMA = ("prj_%08x" % n for n in (0x2ab00001, 0x2ab00002))        # fixture ids of the real shape, made up
    def ag(front, mandate="x"): return {"role": "front", "mandate_line": mandate} if front else {"mandate_line": mandate}
    RECORD = {ALPHA: {"name": "lab-alpha", "page": "projects/alpha", "agents": {"lab-front-1": ag(True, "front"), "lab-helper-1": ag(False, "helps")}},
              GAMMA: {"name": "lab-gamma", "page": "projects/gamma", "agents": {"lab-helper-2": ag(False, "helps")}}}
    PAGES = {"projects/alpha": {"agents": {"lab-front-1": "front"}, "back_agents": {}}, "projects/gamma": {"agents": {}, "back_agents": {"lab-helper-2": "helps"}}}
    OTHERS = {"other-board": {"other-front-1": {"role": "front", "project": "projects/other"}, "other-bg-1": {"role": "back", "project": "projects/other"}}}
    ros = R.build_roster("home", RECORD, PAGES, OTHERS)
    lines = []
    def sink(line): lines.append(line)
    def fb(answer, calls):
        def f(): calls.append(1); return answer
        return f

    # ---- 1. fallback
    calls = []; del lines[:]
    got = RD.front_with_fallback("projects/gamma", fb(["page-front"], calls), "lead-test", load=lambda: ros, emit=sink)
    check("1: no front in the roster: the page-list answer is returned", got == ["page-front"] and calls == [1], (got, calls))
    check("1: exactly one line, naming the reader and the project key", lines == ["roster fallback: lead-test projects/gamma"], lines)
    del lines[:]; RD.front_with_fallback("projects/nowhere", fb([], []), "r2", load=lambda: ros, emit=sink); RD.front_with_fallback("projects/nowhere", fb([], []), "r2", load=lambda: ros, emit=sink)
    check("1: one line per use of the fallback, a project the roster does not know included", lines == ["roster fallback: r2 projects/nowhere"] * 2, lines)

    # ---- 2. the roster answers
    calls = []; del lines[:]
    got = RD.front_with_fallback("projects/alpha", fb(["page-front"], calls), "lead-test", load=lambda: ros, emit=sink)
    check("2: a front in the roster is returned, as a list, not the page's", got == ["lab-front-1"] and calls == [], (got, calls))
    check("2: no line when the roster answers", lines == [], lines)
    got = RD.front_with_fallback(ALPHA, fb(["page-front"], calls), "lead-test", load=lambda: ros, emit=sink)
    check("2: the permanent id answers too", got == ["lab-front-1"] and lines == [], (got, lines))

    # ---- 3. the roster path raises
    class Boom(Exception): pass
    def bad_load(): raise Boom("no roster")
    calls = []; del lines[:]
    got = RD.front_with_fallback("projects/alpha", fb(["page-front"], calls), "lead-test", load=bad_load, emit=sink)
    check("3: a loader that raises: the fallback answer, no exception", got == ["page-front"] and calls == [1], (got, calls))
    check("3: one line, with the exception class name after the key", lines == ["roster fallback: lead-test projects/alpha: Boom"], lines)
    class BadRoster:
        board = "home"
        def board_of_project(self, key): return "home"
        def front_of_project(self, key): raise KeyError(key)
    del lines[:]
    got = RD.front_with_fallback("projects/alpha", fb(["page-front"], []), "r3", load=lambda: BadRoster(), emit=sink)
    check("3: a roster whose own call raises is the same", got == ["page-front"] and lines == ["roster fallback: r3 projects/alpha: KeyError"], (got, lines))
    def bad_fb(): raise ValueError("the page")
    try: RD.front_with_fallback("projects/gamma", bad_fb, "r4", load=lambda: ros, emit=sink); leaked = False
    except ValueError: leaked = True
    check("3: the fallback's own error reaches the caller (only the roster's faults are swallowed)", leaked)

    # ---- 4. the sink
    real_stderr = sys.stderr; buf = io.StringIO(); sys.stderr = buf
    try: RD.front_with_fallback("projects/gamma", fb(["x"], []), "r5", load=lambda: ros)
    finally: sys.stderr = real_stderr
    check("4: the default sink writes the one line to stderr", buf.getvalue() == "roster fallback: r5 projects/gamma\n", buf.getvalue())
    real_emit = RD.emit; seen = []; RD.emit = seen.append
    try: RD.front_with_fallback("projects/gamma", fb(["x"], []), "r6", load=lambda: ros)
    finally: RD.emit = real_emit
    check("4: a test can replace the module's emit and count the lines", seen == ["roster fallback: r6 projects/gamma"], seen)
    def broken_sink(line): raise OSError("stderr closed")
    check("4: a sink that fails costs the caller nothing", RD.front_with_fallback("projects/gamma", fb(["x"], []), "r7", load=lambda: ros, emit=broken_sink) == ["x"])

    # ---- 5. the loader
    real_build = PR.roster_build
    PR.roster_build = lambda: real_build(ents=RECORD, pages=PAGES, others=OTHERS, renames={}, board="home")
    try:
        loaded = RD.load_roster()
        del lines[:]
        home = RD.front_with_fallback("projects/alpha", fb(["page-front"], []), "r8", emit=sink)
        other = RD.front_with_fallback("projects/other", fb(["page-front"], []), "r8", emit=sink)
        none = RD.front_with_fallback("projects/gamma", fb(["page-front"], []), "r8", emit=sink)
    finally: PR.roster_build = real_build
    check("5: load_roster is the roster project_registry builds, of this board, with the other board's agents on theirs", isinstance(loaded, R.Roster) and loaded.board == "home"
          and loaded.board_of("other-front-1") == "other-board" and loaded.board_of("lab-front-1") == "home", loaded.board)
    check("5: a project of this board is answered from the roster; a project of the other board is never answered from the roster at hand (the fallback, the line ends `: other-board`); a silent one is the fallback", home == ["lab-front-1"] and other == ["page-front"] and lines == ["roster fallback: r8 projects/other: other-board", "roster fallback: r8 projects/gamma"] and none == ["page-front"], (home, other, none, lines))

    print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.exit(1 if fails else 0)


def part_roster_roles():
    """Scenario test for the stored role of an agent entry (S1c of the board-roster migration) — fixture data, no live store, no network.

Covers: the role (front | lead | builder) the record's own writers store (agent-add, the entry made from a page, agent-background, agent-rename, agent-mandate) and the verb that changes it (agent-role: the refusals, one lead and
one builder a project, the same role again changes nothing); the roster reading the stored role (lead_of, builder_of) and nothing else; an agent with no stored role as a `role-missing` drift line, never guessed; the
S1d membership rule unchanged by a stored role; and the one-time migration (tools/roles_migrate.py): a dry run writes nothing and prints the table, --apply fills the builder both old lookups name (the front agents hold their role already), leaves the ambiguous
and the builder-less projects unset and lists them, and a second run changes nothing.

    tests/run-suite roster_lookups        → exit 0 / 1"""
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
    check("2: agent-role stores the role on the listed agent and leaves its line and side", agents("projects/golf")[GB]["role"] == "builder" and agents("projects/golf")[GB]["mandate_line"] == "builds golf" and not pr.agent_is_front(agents("projects/golf")[GB]), r)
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
    check("3: agent-background takes the stored `front` off and stores nothing in its place", "role" not in agents("projects/golf")[GM] and "front" not in agents("projects/golf")[GM], agents("projects/golf")[GM])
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
            if a.get("role") != "front": a.pop("role", None)      # an old record: the front agents hold their role, no background agent holds one
    REC.write_text(json.dumps(doc), encoding="utf-8")
    for key, front in (("projects/amb", AM), ("projects/none", NM)):
        pv.keeper(key, front, apply=True, io=IO, by="cli", run_dir=T / "undo")                 # their entries are made from the pages
    doc = json.loads(REC.read_text(encoding="utf-8"))
    for e in doc["projects"].values():
        for a in (e.get("agents") or {}).values():
            if a.get("role") != "front": a.pop("role", None)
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
    check("6: the builder both lookups name gets builder, and no front agent is given a role (its `front` is stored already)", want[("projects/golf", GM)] == "" and want[("projects/golf", GB)] == "builder" and want[("projects/delta", DB)] == "builder"
          and want[("projects/delta", DM)] == "" and want[("projects/delta", DS)] == "", want)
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
    mand = agents("projects/golf")[GM]["mandate_line"]
    e = refused(lambda: pv.agent_add("projects/golf", GM, True, mand, io=IO, by="cli"))
    check("8: an entry that stores no role is a background agent: listing it again as a front agent is a 409, not the same listing", e is not None and e.status == 409 and "role" not in agents("projects/golf")[GM], e)
    r = pv.agent_add("projects/golf", GM, False, mand, io=IO, by="cli")
    check("8: agent-add of the same agent as a background agent is the same listing (nothing changes)", r.get("changed") is False and "role" not in agents("projects/golf")[GM], r)
    doc = json.loads(REC.read_text(encoding="utf-8"))
    doc["projects"][pid("projects/golf")]["agents"][GM]["role"] = "front"
    REC.write_text(json.dumps(doc), encoding="utf-8")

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


_parts.main(__file__, "roster_lookups", [("roster", part_roster, []), ("roster_read", part_roster_read, []), ("roster_roles", part_roster_roles, [])])
