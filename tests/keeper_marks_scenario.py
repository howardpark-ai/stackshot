"""The page keeper's marks: the migration of the mark and the marks on a page.

Each part below was a suite of its own; tests/_parts.py runs each in a child process of its own (a fresh interpreter, scratch folder and config), so no part sees another's state.

    tests/run-suite keeper_marks  -> exit 0 / 1"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _parts


def part_keeper_mark_migrate():
    """Scenario test for the keeper-mark migration (stage 5 of the keeper as a mark on one agent): projects/keeper_mark.py — fixture data, no live store, no network, no server process (the page
store is the plain markdown folder of a temporary config, the record a file of it).

Covers, on crafted fixtures: a project with a builder (the mark goes on the builder), a -main agent only (on the -main agent), a one-session project (its name-line session is listed as its one front
agent, keeps its name and is marked), a project with background agents only (the name-line session loses its roles.json role: said, and `--apply` refuses until the session is named), a running old
name-line session (shown off the map), an archived project and an already marked one (untouched, byte for byte: the record's flag, and a page's own `keeper:` line), a project whose entry name serves
nothing once the mark replaced it (cleared) and one whose name is the prefix of its agents (kept), and a sub-page that keeps a stale name of its own (counted, never written). It checks that the dry run
writes nothing (every byte of the store, the pages and the state), that the summary carries the lines the pass promises, that `--apply` writes the record only and keeps an undo file that puts the
record back byte for byte, that a second apply is a no-op, that roles.json, the notice name, the stand-in and the keeper telling before and after match the design (the marked agent is the keeper,
no session loses a role but the one the fixture meant to), and the command line in a child process (a refusal exits 1, the accepted run exits 0).

    tests/run-suite keeper_marks        → exit 0 / 1"""
    import hashlib, json, logging, os, pathlib, re, subprocess, sys
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _stored_roles
    tmp = _scratch.mkdtemp(prefix="keepermigrate-"); T = pathlib.Path(tmp)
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

    # Neutral fixtures. forge: a split project with a builder and an old name line; loft: front agents only; lone-page: a one-session project; wing: background agents only (its name-line session is its only
    # front session); old-one: archived; orchard: a mark in the record; ember: a mark on the page's own `keeper:` line; wren: an entry name that serves nothing; loft/own: a sub-page whose name line is the loft's old one.
    page("projects/forge.md", "type: project\ntitle: Forge\ndisplay-name: team-forge\nagents:\n  team-forge-main: talks\n  team-forge-docs: keeps the docs\n  background:\n    team-forge-audit: reviews\n    team-forge-builder: builds and merges\nstatus: active")
    page("projects/loft/own.md", "type: project\ntitle: Loft own\ndisplay-name: team-loft\nstatus: active")
    page("projects/loft/other.md", "type: project\ntitle: Loft other\ndisplay-name: team-other\nstatus: active")
    page("projects/loft/kept.md", "type: note\ntitle: Loft kept\nagent: team-loft-docs")
    page("projects/forge/plain.md", "type: note\ntitle: Forge plain")
    page("projects/loft.md", "type: project\ntitle: Loft\ndisplay-name: team-loft\nagents:\n  team-loft-main: talks\n  team-loft-docs: keeps the docs\nstatus: active")
    page("projects/lone-page.md", "type: project\ntitle: Lone\ndisplay-name: lone-session\nstatus: active")
    page("projects/lone-page/sub.md", "type: note\ntitle: Lone sub")
    page("projects/wing.md", "type: project\ntitle: Wing\ndisplay-name: team-wing\nagents:\n  background:\n    team-wing-builder: builds and merges\nstatus: active")
    page("projects/old-one.md", "type: project\ntitle: Old one\ndisplay-name: team-old\nagents:\n  team-old-main: talks\n  background:\n    team-old-builder: builds\nstatus: archived")
    page("projects/orchard.md", "type: project\ntitle: Orchard\ndisplay-name: team-orchard\nagents:\n  team-orchard-main: talks\n  team-orchard-docs: keeps the docs\n  background:\n    team-orchard-builder: builds\nstatus: active")
    page("projects/ember.md", "type: project\ntitle: Ember\ndisplay-name: team-ember\nkeeper: team-ember-docs\nagents:\n  team-ember-main: talks\n  team-ember-docs: keeps the docs\n  background:\n    team-ember-builder: builds\nstatus: active")
    page("projects/wren.md", "type: project\ntitle: Wren\ndisplay-name: team-wren\nagents:\n  wren-main: talks\nstatus: active")

    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))
    REC = T / "store/project-record.json"
    from stackshot.projects import pages as p; from stackshot.projects import projects as prj; from stackshot.projects import project_registry as pr; from stackshot.projects import keeper as kp
    _stored_roles.follow(p, T / "store", T / "brain")
    from stackshot.projects import keeper_mark as km; from stackshot.projects import project_restore as rs; from stackshot.projects import project_verbs as pv
    from stackshot.anchors import anchors; from stackshot.router import router_live as rl; from stackshot.service import telling
    from stackshot import cli
    p.cmd_registry(quiet=True)
    def reg(): return json.loads((T / "store/projects.json").read_text())["pages"]
    ids = {k: e["id"] for k, e in reg().items()}
    def agent(front, mandate, **kw): return {**({"role": "front"} if front else {}), "mandate_line": mandate, **kw}
    def write_record(entries):
        d = json.loads(REC.read_text()) if REC.exists() else {}
        d.update({"projects": entries, "projects_schema": 1}); REC.write_text(json.dumps(d, indent=1) + "\n", encoding="utf-8"); pr._CACHE["sig"] = None
    def entry(key, **kw): return {"page": key, "status": "active", **kw}
    def R(): return prj.registry()
    def C(r): return {k: v for k, v in (r or {}).items() if k != "live"}
    def answers(key, rg):
        return {"notice": anchors.notice_name(key, rg), "stand_in": rl.stand_in(key, rg), "page_keeper": telling.page_keeper(key, rg)}
    def tree(*roots):
        """Every file under the roots, as {path: sha256}: what the dry run must leave exactly as it was."""
        out = {}
        for r in roots:
            for q in sorted(pathlib.Path(r).rglob("*")):
                if q.is_file(): out[str(q)] = hashlib.sha256(q.read_bytes()).hexdigest()
        return out
    def recbytes(): return REC.read_bytes()
    def tool(*args):
        r = subprocess.run([sys.executable, f"{STACK}/stackshot/projects/keeper_mark.py", *args], capture_output=True, text=True, env=os.environ, cwd=str(T))
        return r.returncode, r.stdout, r.stderr

    F, LO, LP, WI, OLD, ORC, EM, WR = (ids[f"projects/{k}"] for k in ("forge", "loft", "lone-page", "wing", "old-one", "orchard", "ember", "wren"))
    ENTRIES = {
        F: entry("projects/forge", name="team-forge", agents={"team-forge-main": agent(True, "talks"), "team-forge-docs": agent(True, "keeps the docs"), "team-forge-audit": agent(False, "reviews"),
                                                             "team-forge-builder": agent(False, "builds and merges")}),
        LO: entry("projects/loft", name="team-loft", agents={"team-loft-main": agent(True, "talks"), "team-loft-docs": agent(True, "keeps the docs")}),
        LP: entry("projects/lone-page", name="lone-session"),
        WI: entry("projects/wing", name="team-wing", agents={"team-wing-builder": agent(False, "builds and merges")}),
        OLD: entry("projects/old-one", name="team-old", status="archived", agents={"team-old-main": agent(True, "talks"), "team-old-builder": agent(False, "builds")}),
        ORC: entry("projects/orchard", name="team-orchard", agents={"team-orchard-main": agent(True, "talks"), "team-orchard-docs": agent(True, "keeps the docs", keeper=True), "team-orchard-builder": agent(False, "builds")}),
        EM: entry("projects/ember", name="team-ember", agents={"team-ember-main": agent(True, "talks"), "team-ember-docs": agent(True, "keeps the docs"), "team-ember-builder": agent(False, "builds")}),
        WR: entry("projects/wren", name="team-wren", agents={"wren-main": agent(True, "talks")}),
    }
    write_record(ENTRIES)
    ORIG = recbytes()
    RUN = T / "undo-runs"
    SPACE = [T / "store", T / "brain", T / "state", T / "fleet"]
    rg0 = R(); roles0 = anchors.file_roles(rg0, set()); sess0 = anchors.session_roles(rg0, set())
    A0 = {k: answers(k, rg0) for k in ("projects/forge", "projects/loft", "projects/lone-page", "projects/wing", "projects/orchard", "projects/ember", "projects/wren")}

    # ---- 0. the unmarked starting point the pass is measured from
    check("start: the keeper of a split project is derived (its builder), a -main-only one its -main agent, a one-session one none (its name line keeps no one), a marked one its mark",
          all((rg0[k]["keeper_agent"], rg0[k]["keeper_source"]) == v for k, v in {"projects/forge": ("team-forge-builder", "derived"), "projects/loft": ("team-loft-main", "derived"),
              "projects/lone-page": ("", ""), "projects/wing": ("team-wing-builder", "derived"), "projects/orchard": ("team-orchard-docs", "mark"),
              "projects/ember": ("team-ember-docs", "mark"), "projects/wren": ("wren-main", "derived")}.items()), {k: (rg0[k].get("keeper_agent"), rg0[k].get("keeper_source")) for k in rg0})
    check("start: a name line makes no session of the roles file, whatever the project lists",
          "team-wing" not in roles0 and "team-forge" not in roles0 and "lone-session" not in roles0, (roles0.get("team-wing"), roles0.get("team-forge")))

    # ---- 1. the dry run: the default, writes nothing at all
    before = tree(*SPACE)
    dry = km.run(live={"team-forge", "lone-session"}, now="2026-11-01T00:00:00Z", run_dir=RUN)
    check("dry run: not a byte of the store, the pages, the state or the fleet dir changes, and no undo file is made", tree(*SPACE) == before and not RUN.exists() and recbytes() == ORIG)
    check("dry run: written is False, nothing refused, no undo", dry["dry"] is True and dry["written"] is False and dry["refused"] == "" and dry["undo"] is None, {k: dry[k] for k in ("dry", "written", "refused", "undo")})
    c = dry["counts"]
    check("dry run counts: two on a builder (forge, wing), two on a -main agent (loft, wren), one one-session promotion, two marked already, one archived, one name cleared",
          (c["builder"], c["main"], c["promote"], c["marked"], c["archived"], c["skip"], c["names_cleared"], c["changed"]) == (2, 2, 1, 2, 1, 0, 1, 5), c)
    by = {r["key"]: r for r in dry["projects"]}
    check("dry run: each project says the agent marked and why",
          (by["projects/forge"]["agent"], by["projects/forge"]["kind"]) == ("team-forge-builder", "builder") and (by["projects/wing"]["agent"], by["projects/wing"]["kind"]) == ("team-wing-builder", "builder")
          and (by["projects/loft"]["agent"], by["projects/loft"]["kind"]) == ("team-loft-main", "main") and (by["projects/wren"]["agent"], by["projects/wren"]["kind"]) == ("wren-main", "main")
          and (by["projects/lone-page"]["agent"], by["projects/lone-page"]["kind"]) == ("lone-session", "one-session")
          and by["projects/orchard"]["action"] == "marked" and by["projects/ember"]["action"] == "marked" and by["projects/old-one"]["action"] == "archived" and all(r["why"] for r in dry["projects"]), by)
    check("dry run: the name cleared is wren's (it is no agent and no prefix of one) and no other; the forge keeps team-forge (its agents start with it), loft too",
          [r["key"] for r in dry["projects"] if r["cleared"]] == ["projects/wren"] and by["projects/wren"]["cleared"] == "team-wren", [(r["key"], r["cleared"]) for r in dry["projects"]])
    text = "\n".join(dry["lines"])
    for need in ("projects whose gating class flips: 1",
                 "marked non-builders that get held notices later: 3", "nothing written (add --apply)"):
        check(f"dry run summary says: {need}", need in text, text)
    check("dry run summary lists no roles.json entry for a name line (it was never a session of the roles file) and no session that loses a role", "sessions that lose a role: 0" in text and "roles.json: team-wing:" not in text, text)
    check("dry run summary names the marks per project", "projects/forge: mark team-forge-builder (builder" in text and "projects/lone-page: mark lone-session (one-session" in text and "name team-wren cleared" in text, text)
    check("the one-session promotion is the gating flip (one-session -> front agents), the only one", [(g["key"], g["from"], g["to"]) for g in dry["effects"]["gating"]] == [("projects/lone-page", "one-session", "front agents")], dry["effects"]["gating"])
    check("the marked non-builders are loft, wren and the promoted session", sorted((x["key"], x["agent"]) for x in dry["effects"]["non_builders"]) ==
          [("projects/loft", "team-loft-main"), ("projects/lone-page", "lone-session"), ("projects/wren", "wren-main")], dry["effects"]["non_builders"])
    check("a mark never moves a notice: every derived keeper is the agent marked, so no split project's notices change hands (only the one-session project's, which hear as a front agent now)",
          dry["effects"]["derived_moved"] == [], dry["effects"]["derived_moved"])
    check("the sub-page whose own line names the project's old name line is counted and listed; one that names another session, and one an `agent:` line keeps, are not; none is written", dry["sub_pages"]["count"] == 1 and dry["sub_pages"]["keys"] == ["projects/loft/own"], dry["sub_pages"])
    check("with no sala to read (live None), every old name-line session counts as running, and the summary says so",
          "sala could not be read" in "\n".join(km.run(live=None, run_dir=RUN)["lines"]) and tree(*SPACE) == before, None)

    # ---- 3. --apply with the session named: the record only
    brain_before = tree(BRAIN)
    ok = km.run(apply_=True, live={"team-forge"}, run_dir=RUN, now="2026-11-01T00:00:00Z")
    check("apply: written, an undo file named, nothing refused", ok["written"] is True and ok["refused"] == "" and ok["undo"] and pathlib.Path(ok["undo"]).is_file() and any("to undo: project.py restore --undo" in l for l in ok["lines"]), ok["lines"][-3:])
    check("apply writes the record only: the pages are byte for byte as they were", tree(BRAIN) == brain_before)
    new = json.loads(REC.read_text())["projects"]
    def flagged(pid): return [n for n, a in (new[pid].get("agents") or {}).items() if a.get("keeper") is True]
    check("apply: exactly one flag on each project that had none, on the agent the dry run said", flagged(F) == ["team-forge-builder"] and flagged(LO) == ["team-loft-main"] and flagged(WI) == ["team-wing-builder"]
          and flagged(WR) == ["wren-main"] and flagged(LP) == ["lone-session"], {k: flagged(k) for k in new})
    check("apply: the one-session project's session is listed as its one front agent, keeps its name, and is marked; the entry names a mandate and who and when",
          new[LP]["name"] == "lone-session" and list(new[LP]["agents"]) == ["lone-session"] and pr.agent_is_front(new[LP]["agents"]["lone-session"]) and "front" not in new[LP]["agents"]["lone-session"] and new[LP]["agents"]["lone-session"]["mandate_line"]
          and new[LP]["agents"]["lone-session"]["by"] == "keeper-mark" and new[LP]["agents"]["lone-session"]["at"] == "2026-11-01T00:00:00Z", new[LP])
    check("apply: an archived project, a project marked in the record and one marked by its page are left alone, entry for entry",
          new[OLD] == ENTRIES[OLD] and new[ORC] == ENTRIES[ORC] and new[EM] == ENTRIES[EM], (new[OLD], new[ORC], new[EM]))
    check("apply: the name that served nothing is cleared, and only after its project was marked; the names that are agents' prefixes stay",
          "name" not in new[WR] and flagged(WR) and new[F]["name"] == "team-forge" and new[LO]["name"] == "team-loft" and new[WI]["name"] == "team-wing", {k: v.get("name") for k, v in new.items()})
    def rest(e): return {k: v for k, v in e.items() if k not in ("agents", "name")}
    def lines_of(e): return {n: {k: v for k, v in a.items() if k != "keeper"} for n, a in (e.get("agents") or {}).items()}
    check("apply: nothing else of an entry changes (title, page, status, the agents' order, names and mandates, apart from the flag, the one promoted entry and the cleared name)",
          all(rest(new[k_]) == rest(ENTRIES[k_]) for k_ in ENTRIES) and all(list(lines_of(new[k_])) == list(lines_of(ENTRIES[k_])) and lines_of(new[k_]) == lines_of(ENTRIES[k_]) for k_ in ENTRIES if k_ != LP), None)

    # ---- 4. roles.json, the notice name, the stand-in and the keeper telling after, against the design
    rg1 = R(); roles1 = anchors.file_roles(rg1, set()); sess1 = anchors.session_roles(rg1, set())
    A1 = {k: answers(k, rg1) for k in A0}
    MARKED = {"projects/forge": "team-forge-builder", "projects/loft": "team-loft-main", "projects/lone-page": "lone-session", "projects/wing": "team-wing-builder", "projects/orchard": "team-orchard-docs",
              "projects/ember": "team-ember-docs", "projects/wren": "wren-main"}
    check("after: the marked agent is the keeper of every project (the registry's keeper_agent, source mark)", all((rg1[k]["keeper_agent"], rg1[k]["keeper_source"]) == (a, "mark") for k, a in MARKED.items()),
          {k: (rg1[k].get("keeper_agent"), rg1[k].get("keeper_source")) for k in MARKED})
    check("after: notice name, stand-in and the keeper telling answer are the marked agent for each project", all(A1[k] == {"notice": a, "stand_in": a, "page_keeper": a} for k, a in MARKED.items()), A1)
    check("after: no project with a front agent changes its stand-in or its keeper telling answer (the mark is what they derived); the notice address is the mark",
          all(A1[k]["stand_in"] == A0[k]["stand_in"] and A1[k]["page_keeper"] == A0[k]["page_keeper"] for k in ("projects/forge", "projects/loft", "projects/wren", "projects/orchard", "projects/ember")), (A0, A1))
    check("after: the one-session project gets a stand-in (its session): said in the summary, and only it and the background-only project hand notices over",
          (A0["projects/lone-page"]["stand_in"], A1["projects/lone-page"]["stand_in"]) == ("", "lone-session") and A1["projects/wing"]["page_keeper"] == "team-wing-builder"
          and sorted(x["key"] for x in dry["effects"]["notices"] if x["hands"]) == ["projects/lone-page", "projects/wing"], dry["effects"]["notices"])
    check("after: the marked agent carries the keeper flag in roles.json, with the role it had; the old name lines are no session of roles.json",
          all(roles1[a].get("keeper") is True for a in MARKED.values()) and roles1["team-forge-builder"]["role"] == "back" and roles1["team-loft-main"]["role"] == "front" and roles1["lone-session"]["role"] == "front"
          and "team-forge" not in roles1 and "team-wren" not in roles1, {a: roles1.get(a) for a in list(MARKED.values()) + ["team-forge", "team-loft"]})
    sala = lambda r: (r["role"], r["project"]) if r and r.get("role") in ("front", "back") and not r.get("retired") else None
    lost = sorted(n for n in roles0 if sala(roles0[n]) and not sala(roles1.get(n)))
    moved = sorted(n for n in set(roles0) | set(roles1) if sala(roles0.get(n)) != sala(roles1.get(n)))
    check("after: no session loses a role, and the only one that changes in what sala counts is the one-session project's, listed now as its front agent", lost == [] and moved == ["lone-session"], (lost, moved))
    check("the tool said the same: sessions that lose a role = the ones read back from roles.json before and after", dry["effects"]["lose"] == lost and [x["session"] for x in dry["effects"]["roles"] if x["lane_changes"]] == moved, (dry["effects"]["lose"], lost))
    check("the sessions that keep their entry keep it as it was (front stays front, back stays back, project stays)",
          all(C(roles1[n]).get("role") == C(roles0[n]).get("role") and C(roles1[n]).get("project") == C(roles0[n]).get("project") for n in roles0 if n in roles1 and sala(roles0[n])), None)
    check("after: a name line was never a session that keeps a page, so the running old name-line session (team-forge) was never on the map and no session leaves it", anchors.session_hubs("team-forge", rg0, {}) == [] and anchors.session_hubs("team-forge", rg1, {}) == []
          and [x["session"] for x in dry["effects"]["off_map"]] == [], (anchors.session_hubs("team-forge", rg1, {}), dry["effects"]["off_map"]))

    # ---- 5. a second apply is a no-op
    mid = tree(*SPACE); undo_dirs = sorted(RUN.iterdir())
    again = km.run(apply_=True, live={"team-forge"}, run_dir=RUN)
    check("a second apply writes nothing: the record, the pages and the state are as they were, no second undo file, and it says there is nothing to change",
          again["written"] is False and again["refused"] == "" and tree(*SPACE) == mid and sorted(RUN.iterdir()) == undo_dirs and again["counts"]["changed"] == 0 and any("nothing to change" in l for l in again["lines"]), again["lines"][-3:])
    check("a second dry run reports every live project as marked already, and nothing that would lose a role", km.run(live=set(), run_dir=RUN)["counts"]["marked"] == 7 and km.run(live=set(), run_dir=RUN)["effects"]["lose"] == [], None)

    # ---- 6. the undo file puts the record back byte for byte (and the whole undo changes nothing else)
    done = recbytes()
    und = rs.restore_undo(ok["undo"], apply=False)
    check("undo, dry run: says it would put the record back and writes nothing", recbytes() == done and und.get("changed") is True and "dry run" in "\n".join(und["lines"]), und)
    und = rs.restore_undo(ok["undo"], apply=True)
    check("undo --apply: the record is byte for byte what it was before the pass", recbytes() == ORIG and und.get("changed") is True, und)
    check("... and the pass applies again on it with the same result (idempotent from the same start)", (lambda r: r["written"] and json.loads(REC.read_text())["projects"] == new)(km.run(apply_=True, live=set(), run_dir=RUN, now="2026-11-01T00:00:00Z")), None)
    REC.write_bytes(ORIG); pr._CACHE["sig"] = None
    d = json.loads(pathlib.Path(ok["undo"]).read_text())
    check("the undo file is the project_restore format of a whole-record change (mode record, the file as it was kept whole, no per-project parts)", d["mode"] == "record" and d["project"] == "" and "prior" not in d and "restored" not in d
          and pathlib.Path(d["before"]).read_bytes() == ORIG and d["by"] == "keeper-mark", {k: d.get(k) for k in ("mode", "project", "by", "before")})

    # ---- 7. the command line, in a child process
    rc, out, err = tool()
    check("cli, dry run: exit 0, the summary on stdout, nothing written", rc == 0 and "dry run: keeper marks on 8 project entries" in out and "nothing written (add --apply)" in out and recbytes() == ORIG, (rc, out[-400:], err[-300:]))
    rc, out, err = tool("--apply", "--run-dir", str(T / "undo-cli"), "--json")
    got = json.loads(out) if out.strip().startswith("{") else {}
    check("cli, --apply: exit 0, written, an undo file", rc == 0 and got.get("written") is True and pathlib.Path(got.get("undo") or "/nope").is_file() and recbytes() != ORIG, (rc, out[-300:], err[-300:]))
    rc, out, err = tool("--apply", "--run-dir", str(T / "undo-cli"))
    check("cli, a second --apply: exit 0, nothing to change", rc == 0 and "nothing to change" in out, (rc, out[-300:]))
    check("cli: the program is listed (`stackshot keeper-mark`)", "keeper-mark" in cli.PROGRAMS and cli.PROGRAMS["keeper-mark"][0] == "stackshot.projects.keeper_mark", None)

    # ---- 8. a project whose page cannot take the mark is skipped and said, never half-written
    write_record({**ENTRIES, LP: entry("projects/lone-page", name="cse_abc")})
    r = km.run(live=set(), run_dir=RUN)
    check("a one-session project whose name line is a session id is skipped with the reason, not promoted", {x["key"]: x["action"] for x in r["projects"]}["projects/lone-page"] == "skip" and "list its session by hand" in "\n".join(r["lines"]), r["lines"])

    # ---- 9. the printed undo hint says what the undo is and is not
    hint = " ".join(l for l in ok["lines"] if l.startswith("to undo:"))
    check("the undo hint says the undo puts the whole file back, is refused (409) after a later record write, and names `restore --from-git` as the way after one",
          "restore --undo" in hint and "whole record file" in hint and "409" in hint and "later write" in hint and "restore --from-git" in hint, hint)

    # ---- 10. new pages for the fixtures below (their projects live in memory only: the record on disk is not touched by sections 10 to 13)
    page("projects/twin-a.md", "type: project\ntitle: Twin a\nstatus: active")
    page("projects/twin-b.md", "type: project\ntitle: Twin b\nstatus: active")
    page("projects/twin-c.md", "type: project\ntitle: Twin c\nstatus: active")
    page("projects/held.md", "type: project\ntitle: Held\ndisplay-name: team-held\nagents:\n  lone-held: talks\nstatus: active")
    page("projects/emptied.md", "type: project\ntitle: Emptied\ndisplay-name: team-emptied\nstatus: active")
    page("projects/emptied2.md", "type: project\ntitle: Emptied two\ndisplay-name: team-emptied2\nstatus: active")
    page("projects/marsh.md", "type: project\ntitle: Marsh\ndisplay-name: team-marsh\nagents:\n  marsh-main: talks\nstatus: active")
    page("projects/marsh/notes.md", "type: note\ntitle: Marsh notes")
    page("projects/dune.md", "type: project\ntitle: Dune\ndisplay-name: lone-dune\nstatus: active")
    page("projects/dune/own.md", "type: project\ntitle: Dune own\ndisplay-name: lone-dune\nstatus: active")
    p.cmd_registry(quiet=True)
    ids9 = {k: e["id"] for k, e in reg().items()}; raw9 = prj.registry_raw()
    TA, TB, TC, HE, EM1, EM2, MA, DU = (ids9[f"projects/{k}"] for k in ("twin-a", "twin-b", "twin-c", "held", "emptied", "emptied2", "marsh", "dune"))
    NOW9 = "2026-11-01T00:00:00Z"

    # one-session names that collide: one promotion, the other refused
    _, rows9 = km.build({TA: entry("projects/twin-a", name="lone-twin"), TB: entry("projects/twin-b", name="lone-twin")}, raw9, now=NOW9)
    act = {r["key"]: r for r in rows9}
    check("two one-session projects with the same name: the first (by page key) is promoted, the second is skipped with the reason that another project has the agent already",
          act["projects/twin-a"]["action"] == "promote" and act["projects/twin-b"]["action"] == "skip" and "an agent of another project already" in act["projects/twin-b"]["why"], rows9)
    new9, rows9 = km.build({TA: entry("projects/twin-a", name="lone-twin"), TB: entry("projects/twin-b", name="LONE-TWIN"), TC: entry("projects/twin-c", name="lone-twin")}, raw9, now=NOW9)
    check("... three of them, one of the names in another case: still one promotion, and only one entry lists the session",
          sum(1 for r in rows9 if r["action"] == "promote") == 1 and sum(1 for e in new9.values() if any(str(n).casefold() == "lone-twin" for n in (e.get("agents") or {}))) == 1, rows9)
    # a name an agent of another project has through that project's page (an entry with no agents field reads the page's map)
    _, rows9 = km.build({HE: entry("projects/held"), TC: entry("projects/twin-c", name="lone-held")}, raw9, now=NOW9)
    act = {r["key"]: r for r in rows9}
    check("a one-session name that an agent listed only on another project's page already has is refused (the names taken are read from the effective lists, not only the record's)",
          act["projects/held"]["action"] == "mark" and act["projects/held"]["agent"] == "lone-held" and act["projects/twin-c"]["action"] == "skip" and "an agent of another project already" in act["projects/twin-c"]["why"], rows9)

    # ---- 11. an entry that had agents (an empty map, or every agent retired) is not a one-session project: its name is the project's name
    new9, rows9 = km.build({EM1: entry("projects/emptied", name="team-emptied", agents={}, former_agents=["team-emptied-main"]), EM2: entry("projects/emptied2", name="team-emptied2", former_agents=["team-emptied2-main"])}, raw9, now=NOW9)
    act = {r["key"]: r for r in rows9}
    check("an entry with an empty agents map (all retired), or with only former agents, and a name that is a prefix of them: skipped with a reason line, nothing promoted, the entry unchanged",
          all(act[k]["action"] == "skip" and "list the session by hand" in act[k]["why"] and "had some" in act[k]["why"] for k in ("projects/emptied", "projects/emptied2"))
          and new9[EM1] == entry("projects/emptied", name="team-emptied", agents={}, former_agents=["team-emptied-main"]), rows9)
    check("... and the summary prints the skip", any("projects/emptied: skipped" in l for l in km._lines(km.summarize({EM1: entry("projects/emptied", name="team-emptied", agents={}, former_agents=["x"])}, raw9, live=set(), now=NOW9), True, set())), None)

    # ---- 12. name clearing: a sub-page that only the page registry has counts; a promoted project's own session on a sub-page is no stale line
    new9, rows9 = km.build({MA: entry("projects/marsh", name="team-marsh", agents={"marsh-main": agent(True, "talks")})}, raw9, now=NOW9)
    check("a name that serves nothing is kept while a page of the registry that has no entry of its own hangs below the project (a sub-page may use it)",
          rows9[0]["cleared"] == "" and new9[MA].get("name") == "team-marsh", rows9)
    new9, rows9 = km.build({MA: entry("projects/marsh", name="team-marsh", agents={"marsh-main": agent(True, "talks")})}, {k: v for k, v in raw9.items() if k != "projects/marsh/notes"}, now=NOW9)
    check("... and cleared when nothing hangs below it (the same project without that sub-page in the registry)", rows9[0]["cleared"] == "team-marsh" and "name" not in new9[MA], rows9)
    s9 = km.summarize({DU: entry("projects/dune", name="lone-dune")}, raw9, live=set(), now=NOW9)
    check("a promoted one-session project's own session on its sub-page is no stale line (the session is an agent of the project now)", s9["counts"]["promote"] == 1 and s9["sub_pages"] == {"count": 0, "keys": []}, s9["sub_pages"])
    s9 = km.summarize({DU: entry("projects/dune", name="lone-dune", agents={"dune-main": agent(True, "talks")})}, raw9, live=set(), now=NOW9)
    check("... while a project marked on other agents still counts a sub-page that names its old session (unchanged)", s9["counts"]["mark"] == 1 and s9["sub_pages"]["keys"] == ["projects/dune/own"], s9["sub_pages"])

    # ---- 13. the record changes between the plan and the write: what is printed and returned is the plan that was written
    write_record(ENTRIES); ORIG13 = recbytes()
    orig_plan = km.plan
    def racing_plan(**kw):
        out = orig_plan(**kw)
        d = json.loads(REC.read_text()); d["projects"][F]["agents"]["team-forge-docs"]["keeper"] = True       # somebody marks the forge after the plan was read
        REC.write_text(json.dumps(d, indent=1) + "\n", encoding="utf-8"); pr._CACHE["sig"] = None
        return out
    km.plan = racing_plan
    try:
        rr13 = km.run(apply_=True, live=set(), run_dir=T / "undo-race", now=NOW9)
    finally:
        km.plan = orig_plan
    text13 = "\n".join(rr13["lines"]); rec13 = json.loads(REC.read_text())["projects"]
    check("apply on a record that changed after the plan: written, and the forge is not marked a second time (the flag somebody put there stays the one)",
          rr13["written"] is True and [n for n, a in rec13[F]["agents"].items() if a.get("keeper") is True] == ["team-forge-docs"], rec13[F]["agents"])
    check("... the printed lines and the returned counts are the plan that was written (4 changes, no line for the forge), not the one read before the lock (5)",
          rr13["counts"]["changed"] == 4 and "projects/forge: mark" not in text13 and "projects/wing: mark team-wing-builder" in text13 and "marked already" in text13, text13)
    check("... and the output says the plan changed under it, and the result says so too", rr13["replanned"] is True and "the record changed between the plan and the write" in text13 and "5 changes" in text13, text13)
    write_record(ENTRIES)
    r13 = km.run(apply_=True, live=set(), run_dir=T / "undo-calm", now=NOW9)
    check("an apply on a record nobody touched says nothing of the kind and is not marked replanned", r13["written"] is True and r13["replanned"] is False and "the record changed between" not in "\n".join(r13["lines"]), r13["lines"][-3:])
    write_record(ENTRIES)
    def racing_all(**kw):
        out = orig_plan(**kw); km.plan = orig_plan                                                                 # somebody applies the same pass after the plan was read
        km.run(apply_=True, live=set(), run_dir=T / "undo-race2", now=NOW9)
        return out
    km.plan = racing_all
    try:
        z13 = km.run(apply_=True, live=set(), run_dir=T / "undo-race3", now=NOW9)
    finally:
        km.plan = orig_plan
    tz13 = "\n".join(z13["lines"])
    check("an apply whose re-plan under the lock has nothing left to do says plainly that nothing needed writing, not `the plan that was written (0 changes)`",
          z13["written"] is False and z13["replanned"] is True and "nothing needed writing any more" in tz13 and "(0 changes)" not in tz13 and "nothing to change: nothing written" in tz13, tz13)

    # ---- 13b. the role-loss refusal, with a role loss faked (no name line makes a session now, so no real plan loses one): the apply refuses and writes nothing, unless the session is named
    write_record(ENTRIES); ORIG13B = recbytes()
    orig_summarize = km.summarize
    def losing_summarize(*a, **kw):
        out = orig_summarize(*a, **kw); out["effects"] = {**out["effects"], "lose": ["gone-session"]}
        return out
    km.summarize = losing_summarize
    try:
        rf = km.run(apply_=True, live=set(), run_dir=T / "undo-lose", now=NOW9)
        rf_bytes = recbytes()
        ra = km.run(apply_=True, accept=("gone-session",), live=set(), run_dir=T / "undo-lose2", now=NOW9)
    finally:
        km.summarize = orig_summarize
    check("a session that would lose a role refuses the apply: nothing written, the refusal names it and --accept-role-loss", rf["written"] is False and "gone-session" in rf["refused"] and "--accept-role-loss" in rf["refused"] and rf_bytes == ORIG13B, (rf["refused"], rf["written"]))
    check("...and naming it in accept lets the same apply write", ra["written"] is True and ra["refused"] == "", (ra["refused"], ra["written"]))

    # ---- 15. a record entry with no page (or no usable key) is never promoted, marked or cleared
    write_record(ENTRIES)
    raw15 = prj.registry_raw()
    none15 = {"x1": {"name": "lone-nopage", "status": "active"}, "x2": {"name": "team-nopage", "status": "active", "page": "", "agents": {"team-nopage-main": agent(True, "talks")}},
              "x3": {"name": "team-link", "status": "active", "page": "https://example.invalid/team-link", "agents": {"team-link-builder": agent(False, "builds")}}, "x4": {"name": "lone-blank", "status": "active", "page": "  /  "}}
    new15, rows15 = km.build(none15, raw15, now=NOW9)
    check("entries with no page, an empty pointer, a pointer to another knowledge base and a blank pointer are skipped with the reason, and not one is changed",
          all(r["action"] == "skip" and "no page row" in r["why"] for r in rows15) and new15 == none15 and len(rows15) == 4, rows15)
    raw15b = {**raw15, "": {"session": "lone-nopage", "role": "name", "agents": {}}}
    new15, rows15 = km.build(none15, raw15b, now=NOW9)
    check("... also when the registry has a row filed under the empty key (an empty key matches no page)", all(r["action"] == "skip" for r in rows15) and new15 == none15, rows15)
    s15 = km.summarize({**{k: v for k, v in ENTRIES.items() if k == WR}, **none15}, raw15, live=set(), now=NOW9)
    check("a pageless entry beside a real one changes nothing of the real one's plan: it is marked, its name cleared, and the pageless ones count as skipped",
          s15["counts"]["skip"] == 4 and s15["counts"]["mark"] == 1 and s15["counts"]["names_cleared"] == 1, s15["counts"])

    # the recipient the summary reports is the keeper telling.page_keeper answers, for a project with no mark and no front agent too (a name line is no keeper: nobody) and for one with agents
    reg16 = pr.apply(raw9, {DU: entry("projects/dune", name="lone-dune"), MA: entry("projects/marsh", name="team-marsh", agents={"marsh-main": agent(True, "talks")})})
    check("the pass's recipient for a project with no mark and no front agent is the page keeper's answer: nobody (a name line keeps no one), with no error swallowed on the way",
          km._recipient("projects/dune", reg16) == telling.page_keeper("projects/dune", reg16) == "" and hasattr(anchors, "keeper_session") and not hasattr(anchors, "name_line"), (km._recipient("projects/dune", reg16), telling.page_keeper("projects/dune", reg16)))
    check("…and for a project that lists a front agent it is that agent, as telling.page_keeper answers", km._recipient("projects/marsh", reg16) == telling.page_keeper("projects/marsh", reg16) != "", (km._recipient("projects/marsh", reg16), telling.page_keeper("projects/marsh", reg16)))

    def _no_fallback(*_a, **_k): raise AssertionError("_recipient fell back to rl.stand_in_of")
    _real_fallback = rl.stand_in_of; rl.stand_in_of = _no_fallback
    try: direct = km._recipient("projects/dune", reg16); fell = None
    except Exception as e: direct, fell = None, e
    finally: rl.stand_in_of = _real_fallback
    check("the recipient of a project with no mark and no front agent is read through anchors.keeper_session, with no fall back to the router's stand-in (a swallowed error would hide a broken reader)", fell is None and direct == "", (direct, fell))

    if fails: print(f"FAILED: keeper mark migrate scenario, {len(ran)} checks, {len(fails)} failed"); sys.exit(1)
    print(f"ok: keeper mark migrate scenario, {len(ran)} checks")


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


_parts.main(__file__, "keeper_marks", [("keeper_mark_migrate", part_keeper_mark_migrate, []), ("keeper_page_marks", part_keeper_page_marks, [])])
