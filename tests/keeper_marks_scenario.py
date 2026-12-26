"""The page keeper's marks: the marks on a page.

Each part below was a suite of its own; tests/_parts.py runs each in a child process of its own (a fresh interpreter, scratch folder and config), so no part sees another's state.

    tests/run-suite keeper_marks  -> exit 0 / 1"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _parts


def part_keeper_page_marks():
    """Scenario test for a sub-page's own keeper mark (`page_keepers` on the record entry of the project the page sits under): the shape the record checks, the marks that are ignored and said, what a mark does and
does not move. Fixture data, no live store, no network, no server process (a temporary config; the page store is a plain markdown folder, the record a file of it).

    tests/run-suite keeper_marks        → exit 0 / 1"""
    import json, logging, os, pathlib, re, sys
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _stored_roles
    tmp = _scratch.mkdtemp(prefix="keeperpagemarks-"); T = pathlib.Path(tmp)
    toml = _instance.apply(_instance.base_toml())
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml   # never the host's sala store (session links off)
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
    for d in ("store/a", "fleet/a", "state/cache", "brain/projects", "secrets"): (T / d).mkdir(parents=True)
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"})); (T / "fleet/a/sessions.json").write_text("{}")
    (T / "store/next-id").write_text("10"); (T / "store/anchors.json").write_text("{}")
    BRAIN = T / "brain"
    def page(rel, front):
        q = BRAIN / rel; q.parent.mkdir(parents=True, exist_ok=True); q.write_text("---\n" + front + "\n---\n\n# x\n", encoding="utf-8")

    # Neutral fixtures. forge: a project with a builder whose record marks the builder; loft: front agents only, its keeper derived.
    # forge/plan, forge/notes and forge/plain are sub-pages of the forge; forge/plan/detail sits under forge/plan; loft/side is a sub-page of the loft; named/own sits under a project that is not the forge.
    page("projects/forge.md", "type: project\ntitle: Forge\nagents:\n  forge-main: talks\n  background:\n    forge-builder: builds and merges\nstatus: active")
    page("projects/forge/plan.md", "type: note\ntitle: Forge plan")
    page("projects/forge/plan/detail.md", "type: note\ntitle: Forge plan detail")
    page("projects/forge/notes.md", "type: note\ntitle: Forge notes")
    page("projects/forge/plain.md", "type: note\ntitle: Forge plain")
    page("projects/loft.md", "type: project\ntitle: Loft\nagents:\n  loft-main: talks\n  loft-docs: keeps the docs\nstatus: active")
    page("projects/loft/side.md", "type: note\ntitle: Loft side")
    page("projects/named.md", "type: project\ntitle: Named\ndisplay-name: team-named\nstatus: active")
    page("projects/named/own.md", "type: note\ntitle: Named own")

    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))
    REC = T / "store/project-record.json"
    from stackshot.projects import pages as p; from stackshot.projects import projects as prj; from stackshot.projects import project_registry as pr; from stackshot.projects import keeper as kp
    _stored_roles.follow(p, T / "store", T / "brain")
    p.cmd_registry(quiet=True)
    def raw(): return json.loads((T / "store/projects.json").read_text())["pages"]
    ids = {k: e["id"] for k, e in raw().items()}
    def agent(front, mandate, **kw): return {**({"role": "front"} if front else {}), "mandate_line": mandate, **kw}
    def write_record(entries):
        d = json.loads(REC.read_text()) if REC.exists() else {}
        d.update({"projects": entries, "projects_schema": 1}); REC.write_text(json.dumps(d, indent=1) + "\n", encoding="utf-8"); pr._CACHE["sig"] = None
    def entry(key, **kw): return {"page": key, "status": "active", **kw}
    def R(): return prj.registry()

    F, LO = (ids[f"projects/{k}"] for k in ("forge", "loft"))
    ENTRIES = {
        F: entry("projects/forge", agents={"forge-main": agent(True, "talks"), "forge-builder": agent(False, "builds and merges", keeper=True)}),
        LO: entry("projects/loft", agents={"loft-main": agent(True, "talks"), "loft-docs": agent(True, "keeps the docs")}),
    }
    write_record(ENTRIES)
    rg0 = R()

    # ---- 1. the record field: its shape is checked, a bad shape is the record's usual refusal
    for bad_name, bad in (("not a map", ["projects/forge/plan"]), ("a value that is not a name", {"projects/forge/plan": 3}), ("an empty key", {"": "forge-main"})):
        try:
            pr.parse({pr.SECTION: {F: {**ENTRIES[F], "page_keepers": bad}}, pr.VERSION: 1}); raised = False
        except ValueError: raised = True
        check(f"parse: a page_keepers that is {bad_name} is refused like any malformed field", raised)
    check("parse: a map of page keys to names (an empty name included) reads", pr.parse({pr.SECTION: {F: {**ENTRIES[F], "page_keepers": {"projects/forge/plan": "forge-main", "projects/forge/notes": ""}}}, pr.VERSION: 1}) is not None)

    # ---- 2. a sub-page mark laid by hand: the row, what stays
    check("start: a sub-page with no mark follows the forge's mark (the builder)", (rg0["projects/forge/plain"]["keeper_agent"], rg0["projects/forge/plain"]["keeper_source"]) == ("forge-builder", "mark"), rg0["projects/forge/plain"])
    write_record({**ENTRIES, F: {**ENTRIES[F], "page_keepers": {"projects/forge/plan": "forge-main", "projects/forge/notes": "loft-main", "projects/forge/plain": "loft-docs"}}})
    rg1 = R()
    check("a sub-page mark names the agent of its own map: keeper_source mark, that agent as the page's session, role agent", (rg1["projects/forge/plan"]["keeper_agent"], rg1["projects/forge/plan"]["keeper_source"],
          rg1["projects/forge/plan"]["session"], rg1["projects/forge/plan"]["role"]) == ("forge-main", "mark", "forge-main", "agent"), rg1["projects/forge/plan"])
    check("a sub-page mark may name an agent that is not on the project's map: loft-main keeps forge/notes, and the forge's map does not list it", (rg1["projects/forge/notes"]["keeper_agent"], rg1["projects/forge/notes"]["keeper_source"],
          rg1["projects/forge/notes"]["session"], rg1["projects/forge/notes"]["role"]) == ("loft-main", "mark", "loft-main", "agent") and "loft-main" not in rg1["projects/forge"]["agents"], rg1["projects/forge/notes"])
    check("…the agent of another project keeps the page: the pages it keeps are that one, and the forge's own keeper is unchanged", p.keeper_pages("", "loft-main") == ["projects/forge/notes"]
          and rg1["projects/forge"]["session"] == rg0["projects/forge"]["session"], (p.keeper_pages("", "loft-main"), rg1["projects/forge"]["session"]))
    check("a mark on a page that followed the page above gives it a keeper of its own (role agent): loft-docs keeps forge/plain", (rg1["projects/forge/plain"]["session"], rg1["projects/forge/plain"]["role"],
          rg1["projects/forge/plain"]["keeper_source"]) == ("loft-docs", "agent", "mark") and p.keeper_pages("", "loft-docs") == ["projects/forge/plain"], rg1["projects/forge/plain"])
    check("the page under a marked sub-page does not inherit from it", rg1["projects/forge/plan/detail"] == rg0["projects/forge/plan/detail"], rg1["projects/forge/plan/detail"])
    check("a page with no mark answers exactly as before (additive)", all(rg1[k] == rg0[k] for k in ("projects/forge", "projects/loft", "projects/loft/side", "projects/named/own")), None)

    # ---- 3. a mark that cannot be read is ignored and said, never an error
    write_record({**ENTRIES, F: {**ENTRIES[F], "page_keepers": {"projects/forge/plan": "nobody-lists-me", "projects/loft/side": "forge-main", "projects/forge/gone": "forge-main", "projects/named/own": "forge-main",
                                                                    "projects/forge/plain": ""}}})
    rg2 = R()
    probs = rg2["projects/forge"].get("keeper_problems") or []
    check("a mark naming an agent no project lists is ignored: the page keeps the answer it had, and the project's row says so", rg2["projects/forge/plan"] == rg0["projects/forge/plan"] and any("forge/plan" in x and "nobody-lists-me" in x for x in probs), probs)
    check("a mark on a page that is not under the project is ignored and said", rg2["projects/loft/side"] == rg0["projects/loft/side"] and any("projects/loft/side" in x and "no page under the project" in x for x in probs), probs)
    check("a mark on a key that is no page is ignored and said", any("projects/forge/gone" in x for x in probs), probs)
    check("a mark held on a project's entry for a page under another project is ignored and said", rg2["projects/named/own"] == rg0["projects/named/own"] and any("projects/named/own" in x for x in probs), probs)
    check("an empty name on a page that follows the page above anyway changes nothing and says nothing", rg2["projects/forge/plain"] == rg0["projects/forge/plain"] and not any("forge/plain" in x for x in probs), probs)
    check("the problem lines do not read as a mark naming an unlisted agent of the page's own map (the registry check's debt)", kp.unlisted_lines(probs) == [], probs)
    write_record({**ENTRIES, LO: {**ENTRIES[LO], "page_keepers": {"projects/loft": "loft-docs"}}})
    check("a mark on the project's own page is no sub-page mark: ignored and said", R()["projects/loft"]["keeper_source"] == "derived" and any("projects/loft" in x for x in R()["projects/loft"].get("keeper_problems") or []), R()["projects/loft"])
    write_record(ENTRIES)
    check("with no page_keepers the registry is what it was before", R() == rg0, None)

    # ---- 4. more fixtures: a sub-project adopted under the flint, a retired project, a project with one agent, a sub-page marks pass; then the marks read from the wrong or from two entries, and the verbs that move them
    from stackshot.projects import project_verbs as pv
    from stackshot.router import page_debt
    from stackshot.tools import registry_report as rr
    IO = page_debt.PlainIO()
    page("projects/flint.md", "type: project\ntitle: Flint\nagents:\n  flint-main: talks\n  flint-docs: keeps the docs\nstatus: active")
    for k in ("a", "b", "c"): page(f"projects/flint/{k}.md", f"type: note\ntitle: Flint {k}")
    page("projects/flint/inner.md", "type: project\ntitle: Flint inner\nagents:\n  inner-main: talks\nstatus: active")
    page("projects/flint/inner/z.md", "type: note\ntitle: Flint inner z")
    page("projects/lone.md", "type: project\ntitle: Lone\nagents:\n  lone-docs: keeps the docs\nstatus: active")
    page("projects/lone/a.md", "type: note\ntitle: Lone a")
    page("projects/crew.md", "type: project\ntitle: Crew\nagents:\n  crew-main: talks\n  background:\n    crew-builder: builds and merges\n    crew-docs: keeps the docs\n    crew-ops: runs ops\nstatus: active")
    for k in ("a", "b", "c"): page(f"projects/crew/{k}.md", f"type: note\ntitle: Crew {k}")
    page("projects/twin.md", "type: project\ntitle: Twin\nagents:\n  twin-main: talks\n  crew-docs: keeps the docs\nstatus: active")
    page("projects/mover.md", "type: project\ntitle: Mover\nagents:\n  mover-main: talks\nstatus: active")
    page("projects/mover/a.md", "type: note\ntitle: Mover a")
    page("projects/old-one.md", "type: project\ntitle: Old one\nagents:\n  old-one-main: talks\nstatus: archived")
    page("projects/old-one/sub.md", "type: note\ntitle: Old sub")
    p.cmd_registry(quiet=True)
    ids = {k: e["id"] for k, e in raw().items()}
    FL, INNER, LONE, OLD, CREW, TWIN, MV = (ids[f"projects/{k}"] for k in ("flint", "flint/inner", "lone", "old-one", "crew", "twin", "mover"))
    FLAGS = {"flint-main": agent(True, "talks", keeper=True), "flint-docs": agent(True, "keeps the docs")}
    def rec(**extra):
        es = {**ENTRIES, FL: entry("projects/flint", agents=FLAGS), INNER: entry("projects/flint/inner", agents={"inner-main": agent(True, "talks")}),
              LONE: entry("projects/lone", agents={"lone-docs": agent(True, "keeps the docs")}), OLD: entry("projects/old-one", status="archived", agents={"old-one-main": agent(True, "talks")}),
              CREW: entry("projects/crew", agents={"crew-main": agent(True, "talks", keeper=True), "crew-builder": agent(False, "builds and merges"), "crew-docs": agent(False, "keeps the docs"), "crew-ops": agent(False, "runs ops")}),
              TWIN: entry("projects/twin", agents={"twin-main": agent(True, "talks"), "crew-docs": agent(False, "keeps the docs")}), MV: entry("projects/mover", agents={"mover-main": agent(True, "talks")})}
        for pid, fields in extra.items(): es[pid] = {**es[pid], **fields}
        write_record(es)
    def probs(key): return [x for x in (R().get(key) or {}).get("keeper_problems") or [] if x.startswith("page keeper of ")]
    def debts(): return [f for f in rr.keeper_debts(pr.entries(), prj.registry_raw(), R()) if f["line"] == rr.LINE_KEEPER_PAGE]

    rec(**{FL: {"page_keepers": {"projects/flint/inner/z": "flint-docs"}}})
    check("a mark for a page under an adopted sub-project, held on the outer project's entry, is ignored and said", R()["projects/flint/inner/z"]["session"] != "flint-docs"
          and any("nearest project above it is projects/flint/inner" in x for x in probs("projects/flint")), (R()["projects/flint/inner/z"], probs("projects/flint")))
    check("... and the registry check counts it as one debt for the project", len(debts()) == 1, debts())
    rec(**{FL: {"page_keepers": {"projects/flint/inner/z": "flint-docs"}}, INNER: {"page_keepers": {"projects/flint/inner/z": "flint-docs"}}})
    check("the same mark on the nearest entry is read, and the outer entry's copy is still reported (never a silent win)", (R()["projects/flint/inner/z"]["keeper_source"], R()["projects/flint/inner/z"]["session"]) == ("mark", "flint-docs") and len(probs("projects/flint")) == 1,
          (R()["projects/flint/inner/z"], probs("projects/flint")))
    rec(**{FL: {"page_keepers": {"projects/flint/b": "flint-main", "projects/flint/b.md": "flint-docs"}}})
    b = R()["projects/flint/b"]
    check("a page marked twice on one entry: the first rules and the second is reported as a problem", (b["session"], b["keeper_source"]) == ("flint-main", "mark") and any("marked twice" in x for x in probs("projects/flint")), (b, probs("projects/flint")))
    rec(**{OLD: {"page_keepers": {"projects/old-one/sub": "loft-main"}}})
    ob = R()["projects/old-one/sub"]
    check("a mark under a retired project is read: mark, role agent, the named agent, no problem line", (ob["keeper_source"], ob["role"], ob["session"]) == ("mark", "agent", "loft-main") and probs("projects/old-one") == [], (ob, probs("projects/old-one")))
    rec(**{FL: {"page_keepers": {"projects/flint/c": "ghost-zz", "projects/flint/a": "flint-docs"}}})
    dd = debts()
    check("registry check: a sub-page mark that is not read is the debt keeper-page-ignored, one per project, naming the page and the way to fix it", len(dd) == 1 and "projects/flint/c" in dd[0]["name"] and "page_keepers" in dd[0]["fix"], dd)
    rec(**{FL: {"page_keepers": {"projects/flint/a": "flint-docs"}}})
    check("registry check: a mark that is read is no debt", debts() == [], debts())

    # the verbs carry the marks the way the project's own mark moves
    rec(**{FL: {"page_keepers": {"projects/flint/a": "flint-docs", "projects/flint/b": "flint-main"}}, LONE: {"page_keepers": {"projects/lone/a": "lone-docs"}}})
    marks = lambda pid: pr.entries()[pid].get("page_keepers")
    r = pv.agent_rename("projects/flint", "flint-docs", "flint-notes", io=IO, by="lone-session")
    p.cmd_registry(quiet=True)
    check("agent-rename: the sub-page marks that name the old name name the new one, and the page reads as marked by it", marks(FL) == {"projects/flint/a": "flint-notes", "projects/flint/b": "flint-main"}
          and r.get("page_marks") == {"renamed": ["projects/flint/a"]} and (R()["projects/flint/a"]["session"], R()["projects/flint/a"]["keeper_source"]) == ("flint-notes", "mark") and probs("projects/flint") == [],
          (marks(FL), r.get("page_marks"), probs("projects/flint")))
    r = pv.agent_retire("projects/flint", "flint-notes", io=IO, by="lone-session")
    p.cmd_registry(quiet=True)
    check("agent-retire: the sub-page marks of the leaver go where the project's mark goes (the builder, else the -main agent), and the answer says so", marks(FL) == {"projects/flint/a": "flint-main", "projects/flint/b": "flint-main"}
          and r.get("page_marks") == {"moved": ["projects/flint/a"], "to": "flint-main"} and R()["projects/flint/a"]["session"] == "flint-main" and probs("projects/flint") == [], (marks(FL), r.get("page_marks")))
    r = pv.agent_rename("projects/flint", "flint-main", "flint-lead", io=IO, by="lone-session")
    p.cmd_registry(quiet=True)
    check("agent-rename of the project's keeper: the project mark and every sub-page mark follow the new name", marks(FL) == {"projects/flint/a": "flint-lead", "projects/flint/b": "flint-lead"}
          and pr.entries()[FL]["agents"]["flint-lead"].get("keeper") is True and probs("projects/flint") == [], (marks(FL), r.get("page_marks")))
    r = pv.agent_retire("projects/lone", "lone-docs", io=IO, by="lone-session")
    p.cmd_registry(quiet=True)
    check("agent-retire with no agent left: the sub-page marks are removed (never left naming a retired agent), and the answer and the warning say so", marks(LONE) is None
          and r.get("page_marks", {}).get("cleared") == ["projects/lone/a"] and "sub-page" in (r.get("warning") or "") and R()["projects/lone/a"]["keeper_source"] != "mark", (marks(LONE), r))

    # a retire where the agent is still listed by another project, one where the project has a builder, one of the project's keeper that sub-page marks also name
    rec(**{CREW: {"page_keepers": {"projects/crew/a": "crew-ops", "projects/crew/b": "crew-docs", "projects/crew/c": "crew-main"}}})
    r = pv.agent_retire("projects/crew", "crew-docs", io=IO, by="lone-session")
    p.cmd_registry(quiet=True)
    check("agent-retire of an agent another project still lists: its sub-page marks stay, and the answer reports none", marks(CREW)["projects/crew/b"] == "crew-docs" and "page_marks" not in r, (marks(CREW), r.get("page_marks")))
    r = pv.agent_retire("projects/crew", "crew-ops", io=IO, by="lone-session")
    p.cmd_registry(quiet=True)
    check("agent-retire in a project with a builder: the marks go to the builder, not the -main agent", marks(CREW)["projects/crew/a"] == "crew-builder" and r.get("page_marks") == {"moved": ["projects/crew/a"], "to": "crew-builder"}, (marks(CREW), r.get("page_marks")))
    r = pv.agent_retire("projects/crew", "crew-main", io=IO, by="lone-session")
    p.cmd_registry(quiet=True)
    check("agent-retire of the project's keeper that sub-page marks also name: the project mark and the sub-page marks both go to the builder", marks(CREW)["projects/crew/c"] == "crew-builder"
          and (r.get("keeper") or {}).get("to") == "crew-builder" and r.get("page_marks") == {"moved": ["projects/crew/c"], "to": "crew-builder"} and pr.entries()[CREW]["agents"]["crew-builder"].get("keeper") is True, (marks(CREW), r.get("keeper"), r.get("page_marks")))

    # move-page: the sub-page marks of the entry name the pages under the new key
    import shutil
    rec(**{MV: {"page_keepers": {"projects/mover/a": "mover-main"}}})
    def runner(args):
        ph, pair = args[0], args[1]; o, n = pair.split("=")
        if ph == "copy":
            for src in [BRAIN / (o + ".md"), *sorted((BRAIN / o).rglob("*.md"))]:
                dst = BRAIN / (n + str(src.relative_to(BRAIN))[len(o):])
                dst.parent.mkdir(parents=True, exist_ok=True); shutil.copy(src, dst)
        return 0, f"{ph} ok"
    r = pv.move_page("projects/mover", "projects/mover2", runner=runner, io=IO, by="lone-session")
    p.cmd_registry(quiet=True)
    check("move-page: the sub-page marks name the pages under the new key", marks(MV) == {"projects/mover2/a": "mover-main"} and r["moved"] is True, (marks(MV), r.get("moved")))
    m2 = R().get("projects/mover2/a") or {}
    check("move-page: the moved page reads as marked, and no problem line says a mark is ignored", (m2.get("keeper_source"), m2.get("session")) == ("mark", "mover-main") and probs("projects/mover2") == [], (m2, probs("projects/mover2")))

    if fails: print(f"FAILED: keeper page marks scenario, {len(ran)} checks, {len(fails)} failed"); sys.exit(1)
    print(f"ok: keeper page marks scenario, {len(ran)} checks")


_parts.main(__file__, "keeper_marks", [("keeper_page_marks", part_keeper_page_marks, [])])
