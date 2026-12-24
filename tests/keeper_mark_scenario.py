"""Scenario tests for the keeper as a mark on one agent, in three parts that each run in a process of their own (the last two formerly the suites keeper_gates and keeper_verbs): the readers of the mark (part `keeper_mark`), the gates, telling, router and roles that follow it (part `keeper_gates`) and the verbs that write it (part `keeper_verbs`). Fixture data, no live store, no network, no server process. The parts write their own pages and records and import the code under test with the module state they change, so each runs in a process of its own; the file runs them one after the other, adds their check counts and exits 1 when a part fails. The config and the page writer the parts share are written once below. `ONLY_UNMARKED=1` skips the marked sections of part `keeper_gates` (the unmarked ones must pass on the code before the mark's gates too); the other parts ignore it.

Part `keeper_mark` - Scenario test for the keeper as a mark on one agent (its readers; the verbs that write it are part `keeper_verbs`) — fixture data, no live store, no network, no server process.

Covers: the record's flag (`"keeper": true` on one agent entry; a second flag and a flag that is not a boolean are ignored and reported, never a crash) and the page's flat
`keeper: <agent>` line (it counts only when the name is an agent of that page's map; otherwise it is ignored and reported); the order the readers take (the page's line, then
the record's flag) and that the record wins where both exist; the derived keeper with no mark (the builder, else the -main agent; a one-session
page keeps its name line); an unnamed sub-page inheriting the keeper of the page above it, a mark included; the registry row and the published record (`keeper_agent`,
`keeper_source`, `legacy_session`, `keeper: true` on the marked agent's record, `keeper_problems`); that a page with no mark answers every old field exactly as it did; that a
mark moves neither the project's name nor any session's role; the sessions that keep a page by the mark, the old fields and a sub-page's `agent:`; and that the project's
name prefix reads a one-session project whose session does not start with its page's slug.

Part `keeper_gates` - Scenario test for the keeper mark in the gates, telling, router and roles (stage 2 of the keeper as a mark on one agent) — fixture data, no live store, no network, no server process.

Covers: that with no mark anywhere every result is what it was before (the roles files, the name the notices are addressed to, the router's stand-in, the keeper telling answers, the
sessions tool's labels), written out as fixed values; that a mark on a front agent that is not the builder, a mark on the builder, a one-session project that lists its session as a front agent
with a mark, a retired project with a mark, and the sub-pages under a mark each change who a notice falls to and what the roles files carry (the project's name line is no session, the marked
agent carries `keeper: true`); and the carried findings of the first stage's reviews, each with its test: a retired project's sub-page follows its marked parent; a status or hub change of the
record reads the keeper of the pages under it again; a sub-page with a name line and agents of its own derives from its own agents; an unnamed sub-page of a project with agents and no name line
takes the record's mark; a parent's mark does not reclassify a child's old `session:` line; a mark whose agent the record removed is reported.


Part `keeper_verbs` - Scenario test for the verbs that write the keeper mark (stage 3 of the keeper as a mark on one agent) — fixture data, no live store, no network, no server process (the page store is the plain
markdown folder of a temporary config).

Covers: `agent_add` marking a project's first agent (and no later one, and never a second mark on a project that has one, a mark held by the page's own `keeper:` line included); `agent_rename` of
the marked agent making the mark follow the new name (also when only the page held it), and of an unmarked agent leaving the mark where it is; `agent_retire` of the marked agent moving the mark to
the builder, else the -main agent, else clearing it with a problem line, and of an unmarked agent leaving it; the `keeper` verb (a dry run by default that writes nothing and names the old mark, the
new mark and the sessions whose roles move; `--apply` writing the record and an undo file that `restore --undo` takes back; the refusals: an agent the record does not list, a retired project, a
sub-page key; an agent that is the keeper already; a record with two flags coming out with one); the CLI in a child process; and the four keeper debts of the registry check (keeper-not-listed,
keeper-two-marks, keeper-retired, keeper-not-derived), each with its test, off by default and on with `[registry_audit] keeper_debts = true`; and that with no mark anywhere the verbs leave every
published field as it was; and the `page_keeper` verb (a sub-page's own mark, set on the entry of the project above it: nine pages at once, pages under different projects, one bad key refusing the
whole call, the same mark again, handing a page back, an unlisted or non-sala agent, a retired project, a project's own page, the undo file, a dry run, the readers, the CLI; the new record read
back against the registry's own answer, stored keys read as the registry reads them, the pre-read of a project with no entry, the call that changes nothing, a project inside another's page, a key that only starts like another's).

    tests/run-suite keeper_mark        -> exit 0 / 1"""
import hashlib, json, logging, os, pathlib, re, shutil, subprocess, sys
import _stored_roles
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)


# ================================================================ the set-up the parts share

def _boot(prefix):
    """A temporary config and page store with no session in the fleet and the connector pointed at it. Returns (tmp, T)."""
    import _scratch, _instance, _stored_roles
    tmp = _scratch.mkdtemp(prefix=prefix); T = pathlib.Path(tmp)
    toml = _instance.apply(_instance.base_toml())
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml   # never the host's sala store (session links off)
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    os.environ.pop("CLAUDE_CODE_SESSION_ID", None); os.environ.pop("KEEPER_CURRENCY", None)
    for d in ("store/a", "fleet/a", "state/cache", "brain/projects", "secrets"): (T / d).mkdir(parents=True)
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"})); (T / "fleet/a/sessions.json").write_text("{}")
    (T / "store/next-id").write_text("10"); (T / "store/anchors.json").write_text("{}")
    return tmp, T


def _pages(T):
    """The page writer: page(rel, front, body) writes brain/<rel> with `front` as its front matter."""
    def page(rel, front, body="# x\n"):
        q = T / "brain" / rel; q.parent.mkdir(parents=True, exist_ok=True); q.write_text("---\n" + front + "\n---\n\n" + body, encoding="utf-8")
    return page


def _checker():
    """The check recorder of a part: (ran, fails, check)."""
    ran = []; fails = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))
    return ran, fails, check


# ================================================================ part keeper_mark
def part_keeper_mark():
    import json, os, re, sys, pathlib, logging
    import _scratch, _instance, _stored_roles
    tmp, T = _boot("keepermark-")
    page = _pages(T)

    # Neutral fixtures. orchard: a page mark on a front agent; ghost: a page mark naming nobody; forge: a builder; loft: a -main agent only; lone-page: a one-session project
    # whose session does not start with the page's slug.
    page("projects/orchard.md", "type: project\ntitle: Orchard\ndisplay-name: team-orchard\nkeeper: team-orchard-docs\nagents:\n  team-orchard-main: talks to the owner\n  team-orchard-docs: keeps the docs\n"
                            "  background:\n    team-orchard-builder: builds and merges\nstatus: active")
    page("projects/orchard/notes.md", "type: note\ntitle: Orchard notes")
    page("projects/orchard/deeper/more.md", "type: note\ntitle: Orchard more")
    page("projects/orchard/owned.md", "type: project\ntitle: Owned\nagent: team-orchard-main")
    page("projects/ghost.md", "type: project\ntitle: Ghost\ndisplay-name: team-ghost\nkeeper: team-ghost-nobody\nagents:\n  team-ghost-main: talks\n  background:\n    team-ghost-builder: builds\nstatus: active")
    page("projects/forge.md", "type: project\ntitle: Forge\ndisplay-name: team-forge\nagents:\n  team-forge-main: talks\n  team-forge-docs: keeps the docs\n  background:\n    team-forge-audit: reviews\n    team-forge-builder: builds and merges\n"
                          "    team-forge-second: builds too\nstatus: active")
    page("projects/forge/sub.md", "type: project\ntitle: Forge sub")
    page("projects/satellite.md", "type: project\ntitle: Satellite\nhub: projects/forge")                 # names nobody, lists no agent: falls to its hub's builder
    page("projects/forge/named.md", "type: project\ntitle: Forge named\ndisplay-name: team-other")         # a sub-page with a name line of its own
    page("projects/hubbed.md", "type: project\ntitle: Hubbed\ndisplay-name: team-hubbed\nhub: projects/forge")   # a hub-linked page with a name line of its own
    page("projects/old-one.md", "type: project\ntitle: Old one\ndisplay-name: team-old\nagents:\n  team-old-main: talks\n  background:\n    team-old-builder: builds\nstatus: archived")
    page("projects/scoped.md", "type: project\ntitle: Scoped\ndisplay-name: home-scp\nagents:\n  home-scp-main: talks\n  work-scp-docs: keeps the docs\nstatus: active")
    page("projects/loft.md", "type: project\ntitle: Loft\ndisplay-name: team-loft\nagents:\n  team-loft-main: talks\nstatus: active")
    page("projects/lone-page.md", "type: project\ntitle: Lone\ndisplay-name: lone-session\nstatus: active")
    page("projects/lone-page/sub.md", "type: note\ntitle: Lone sub")
    page("projects/plain-note.md", "type: note\ntitle: A note")
    page("projects/nameless.md", "type: project\ntitle: Nameless\nagents:\n  team-nameless-main: talks\nstatus: active")
    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    ran, fails, check = _checker()
    def reg(): return json.loads((T / "store/projects.json").read_text())["pages"]
    REC = T / "store/project-record.json"
    from stackshot.projects import pages as p; from stackshot.projects import projects as prj; from stackshot.projects import project_registry as pr; from stackshot.projects import keeper as kp
    _stored_roles.follow(p, T / "store", T / "brain")
    from stackshot.anchors import anchors

    # ---- 1. the two readers of a mark, on their own
    check("record_mark: no flag, no mark", kp.record_mark({"a": {"role": "front"}, "b": {"front": False, "keeper": False}}) == ("", []) and kp.record_mark({}) == ("", []) and kp.record_mark(None) == ("", []))
    check("record_mark: one flag is the mark", kp.record_mark({"a": {"role": "front"}, "b": {"front": False, "keeper": True}}) == ("b", []))
    m, probs = kp.record_mark({"a": {"keeper": True}, "b": {"keeper": True}, "c": {"keeper": True}})
    check("record_mark: a second flag is ignored and reported (the first listed stays the mark), once for each extra", m == "a" and len(probs) == 2 and "b" in probs[0] and "c" in probs[1], (m, probs))
    m, probs = kp.record_mark({"a": {"keeper": "yes"}, "b": {"keeper": True}})
    check("record_mark: a flag that is neither true nor false is a problem, never a crash, and does not become the mark", m == "b" and len(probs) == 1 and "a" in probs[0], (m, probs))
    for v in (0, 0.0, "", "no", [], {}, 1, "yes"):
        m, probs = kp.record_mark({"a": {"keeper": v}})
        check(f"record_mark: a flag of {v!r} is not true or false: no mark, one problem line", m == "" and len(probs) == 1, (m, probs))
    check("record_mark: only None and False count as unset (no problem), and a missing key", kp.record_mark({"a": {"keeper": None}, "b": {"keeper": False}, "c": {}}) == ("", []))
    check("record_mark: garbage in the agents map never raises", kp.record_mark({"a": 5, "b": [1], "c": None}) == ("", []) and kp.record_mark("text") == ("", []))
    check("page_mark: a name on the map is the mark", kp.page_mark({"keeper": "x-main"}, {"x-main": "m"}) == ("x-main", []))
    m, probs = kp.page_mark({"keeper": "x-ghost"}, {"x-main": "m"})
    check("page_mark: a name not on the map is ignored and reported", m == "" and len(probs) == 1 and "x-ghost" in probs[0], (m, probs))
    check("page_mark: no line, an empty line and a value that is not one name give no mark (the last one is reported)",
          kp.page_mark({}, {"a": ""}) == ("", []) and kp.page_mark({"keeper": ""}, {"a": ""}) == ("", []) and kp.page_mark({"keeper": ["a", "b"]}, {"a": ""})[0] == ""
          and len(kp.page_mark({"keeper": ["a", "b"]}, {"a": ""})[1]) == 1 and kp.page_mark({"keeper": "a"}, None)[0] == "")

    # ---- 2. the readers: the page's line first, then the record's flag
    fms, rels, skipped = p.read_pages_ex()
    check("the fixture pages read", {"projects/orchard", "projects/orchard/notes", "projects/forge", "projects/lone-page"} <= set(fms), sorted(fms))
    p.cmd_registry(quiet=True)
    def ko(k): return (reg()[k].get("session", ""), reg()[k].get("role", ""))
    check("the registry row: a `keeper:` line naming an agent of the page's map is the mark, role mark", ko("projects/orchard") == ("team-orchard-docs", "mark"), ko("projects/orchard"))
    check("the registry row: an unnamed sub-page inherits the mark (role inherited), at any depth", ko("projects/orchard/notes") == ("team-orchard-docs", "inherited") and ko("projects/orchard/deeper/more") == ("team-orchard-docs", "inherited"))
    check("the registry row: a sub-page's own `agent:` line is not read: it inherits the mark above it", ko("projects/orchard/owned") == ("team-orchard-docs", "inherited"), ko("projects/orchard/owned"))
    check("the registry row: a `keeper:` line naming nobody on the map is ignored, no name line keeps anyone, and the problem is said",
          ko("projects/ghost")[0] == "" and len(p.keeper_problems("projects/ghost", fms, p.record_names())) == 1 and "team-ghost-nobody" in p.keeper_problems("projects/ghost", fms, p.record_names())[0] and p.keeper_problems("projects/forge", fms, p.record_names()) == [])
    check("the registry row: a page with no line has no mark, a name line (one-session page included) keeps no one, and a page with neither has nothing", ko("projects/forge")[0] == "" and ko("projects/lone-page")[0] == ""
          and reg()["projects/forge"].get("name_line") == "team-forge" and reg()["projects/lone-page"].get("name_line") == "lone-session" and ko("projects/plain-note")[0] == "" and ko("projects/nameless")[0] == "")
    check("split_agents is unchanged by the line: the map has no `keeper` agent", set(p.split_agents(fms["projects/orchard"].get("agents"))[0]) == {"team-orchard-main", "team-orchard-docs", "team-orchard-builder"})
    check("agent_listed still finds the project by its name line, not by the marked agent", p.agent_listed("team-orchard-docs", fms)[0] == 0 and p.agent_listed("team-orchard-newcomer", fms)[0] == 3, (p.agent_listed("team-orchard-docs", fms), p.agent_listed("team-orchard-newcomer", fms)))

    # ---- 3. the registry row
    p.cmd_registry(quiet=True); R = prj.registry()      # the record laid over the published rows, as every reader reads them
    ids = {k: e["id"] for k, e in R.items()}
    OLD_KEYS = {"title", "name", "org", "tags", "type", "session", "status", "board", "board_row", "updated", "mirror", "id", "key", "agent_records"}
    row = R["projects/orchard"]
    check("row, page mark: session is the marked agent, role mark, and the name line sits beside it", row["session"] == "team-orchard-docs" and row["role"] == "mark" and row["name_line"] == "team-orchard" and "legacy_session" not in row and "legacy_role" not in row, row)
    check("row, page mark: keeper_agent is the marked agent, source mark; the agent's record carries `keeper: true` and no other agent does",
          row["keeper_agent"] == "team-orchard-docs" and row["keeper_source"] == "mark" and row["agent_records"]["team-orchard-docs"].get("keeper") is True
          and not any("keeper" in r for n, r in row["agent_records"].items() if n != "team-orchard-docs"), row)
    sub = R["projects/orchard/notes"]
    check("row, sub-page under a mark: the same agent, role inherited; keeper_agent follows",
          sub["session"] == "team-orchard-docs" and sub["role"] == "inherited" and sub["keeper_agent"] == "team-orchard-docs" and sub["keeper_source"] == "mark" and "legacy_session" not in sub, sub)
    check("row, a sub-page's own `agent:` line is not read: it inherits the mark above it", R["projects/orchard/owned"]["session"] == "team-orchard-docs" and R["projects/orchard/owned"]["role"] == "inherited"
          and R["projects/orchard/owned"]["keeper_source"] == "mark" and R["projects/orchard/owned"]["keeper_agent"] == "team-orchard-docs")
    row = R["projects/ghost"]
    check("row, a mark naming nobody: ignored, no session, derived keeper is the builder, the problem is on the row",
          row.get("session", "") == "" and row.get("role", "") == "" and row["name_line"] == "team-ghost" and row["keeper_agent"] == "team-ghost-builder" and row["keeper_source"] == "derived" and len(row["keeper_problems"]) == 1, row)
    row = R["projects/forge"]
    check("row, no mark, a builder: the derived keeper is the first builder (a background agent whose mandate says build); the name line keeps no one",
          row["keeper_agent"] == "team-forge-builder" and row["keeper_source"] == "derived" and row.get("session", "") == "" and row["name_line"] == "team-forge" and not ({"legacy_session", "legacy_role", "keeper_problems"} & set(row)), row)
    check("row, no mark, only a -main agent: the derived keeper is the -main agent", R["projects/loft"]["keeper_agent"] == "team-loft-main" and R["projects/loft"]["keeper_source"] == "derived")
    check("row, no mark, no name line, a -main agent: derived too, and `session` stays empty", R["projects/nameless"]["keeper_agent"] == "team-nameless-main" and R["projects/nameless"]["keeper_source"] == "derived" and R["projects/nameless"].get("session", "") == "")
    check("row, a one-session page (a name line and no agent): no keeper, and a sub-page under it has none either",
          R["projects/lone-page"]["keeper_agent"] == "" and R["projects/lone-page"]["keeper_source"] == "" and R["projects/lone-page/sub"]["keeper_agent"] == "" and R["projects/lone-page/sub"]["keeper_source"] == "" and R["projects/lone-page"]["name_line"] == "lone-session")
    check("row, an unnamed sub-page under a project with a builder inherits the derived keeper", R["projects/forge/sub"]["keeper_agent"] == "team-forge-builder" and R["projects/forge/sub"]["keeper_source"] == "derived", R["projects/forge/sub"])
    check("row, a sub-page with a name line of its own, and a hub-linked page with one: the name line keeps no one, so each reads the keeper above it (the hub's builder)",
          (R["projects/forge/named"]["keeper_agent"], R["projects/forge/named"]["keeper_source"]) == ("team-forge-builder", "derived") and (R["projects/hubbed"]["keeper_agent"], R["projects/hubbed"]["keeper_source"]) == ("team-forge-builder", "derived"),
          (R["projects/forge/named"], R["projects/hubbed"]))
    check("row, a page that names nobody and lists no agent, linked to a hub that has a builder: the hub's derived keeper", (R["projects/satellite"]["keeper_agent"], R["projects/satellite"]["keeper_source"]) == ("team-forge-builder", "derived"), R["projects/satellite"])
    check("row, a retired (archived) project with agents and no mark: no keeper, both fields empty",
          (R["projects/old-one"]["keeper_agent"], R["projects/old-one"]["keeper_source"]) == ("", "") and R["projects/old-one"].get("session", "") == "", R["projects/old-one"])
    check("row, a page nothing keeps: both fields are empty strings", R["projects/plain-note"]["keeper_agent"] == "" and R["projects/plain-note"]["keeper_source"] == "")
    unmarked = [k for k in R if k not in ("projects/orchard", "projects/orchard/notes", "projects/orchard/deeper/more", "projects/orchard/owned", "projects/ghost")]
    check("no mark: every row has exactly the page's own fields (the id, the key, the agent records, the name line when the page has one) plus the two keeper fields, and no problem or keeper flag",
          all(set(R[k]) - {"role", "hub", "agents", "back_agents", "lead_agents", "role_agents", "name_line"} == OLD_KEYS | {"keeper_agent", "keeper_source"} and not ({"legacy_session", "legacy_role", "keeper_problems"} & set(R[k]))
              and not any("keeper" in r for r in R[k]["agent_records"].values()) for k in unmarked), [k for k in unmarked if set(R[k]) - {"role", "hub", "agents", "back_agents", "lead_agents", "role_agents", "name_line"} != OLD_KEYS | {"keeper_agent", "keeper_source"}])
    check("no mark: session and role are empty on every row (a name line, a sub-page's `agent:` line and the hub keep no one)", all(not R[k].get("session") and not R[k].get("role") or R[k].get("role") == "inherited" and not R[k].get("session") for k in unmarked),
          {k: (R[k].get("session", ""), R[k].get("role", "")) for k in unmarked})

    # the start-time backfill: a registry file written before the keeper fields gets them, once
    doc = json.loads((T / "store/projects.json").read_text()); want = {k: {f: e[f] for f in ("keeper_agent", "keeper_source")} for k, e in doc["pages"].items()}
    for e in doc["pages"].values(): e.pop("keeper_agent", None); e.pop("keeper_source", None)
    (T / "store/projects.json").write_text(json.dumps(doc), encoding="utf-8")
    _stored_roles.backfill((T / "store/projects.json").parent)
    check("stamp_registry: a file with no keeper fields is rewritten once, and every page gets the fields cmd_registry gives it", prj.stamp_registry() is True and {k: {f: e[f] for f in ("keeper_agent", "keeper_source")} for k, e in reg().items()} == want)
    check("stamp_registry: the second call changes nothing", prj.stamp_registry() is False)

    # ---- 4. what keeps a page
    check("keepers_any / keeper_pages: the marked agent keeps the page and the pages under it", p.keepers_any(["team-orchard-docs"]) and p.keeper_pages("x", "team-orchard-docs") == ["projects/orchard", "projects/orchard/deeper/more", "projects/orchard/notes", "projects/orchard/owned"], p.keeper_pages("x", "team-orchard-docs"))
    check("… the name line keeps nothing, and a sub-page's `agent:` line keeps nothing (neither is read)", not p.keepers_any(["team-orchard"]) and p.keeper_pages("x", "team-orchard") == [] and p.keeper_pages("x", "team-orchard-main") == [], p.keeper_pages("x", "team-orchard-main"))
    check("… a derived keeper keeps nothing by it (a builder is told what moved, it does not keep every page): no change for a page with no mark", not p.keepers_any(["team-forge-builder"]) and p.keeper_pages("x", "team-forge-builder") == [] and p.keeper_pages("x", "team-forge") == [])
    check("… a session that keeps nothing is not a keeper", not p.keepers_any(["team-nobody"]))

    # ---- 5. the project record: the flag, laid over the registry
    def agent(front, mandate, **kw): return {**({"role": "front"} if front else {}), "mandate_line": mandate, **kw}
    BASE = {}
    def write_record(entries):
        d = json.loads(REC.read_text()) if REC.exists() else {}
        if not BASE:                       # the record as the pages were first published: a page no entry below names keeps the agents it has there
            BASE.update(d.get("projects") or {})
        taken = {e.get("page") for e in entries.values()}
        entries = {**{i: e for i, e in BASE.items() if e.get("page") not in taken}, **entries}
        d.update({"projects": entries, "projects_schema": 1}); REC.write_text(json.dumps(d), encoding="utf-8"); pr._CACHE["sig"] = None
    def entry(key, **kw): return {"page": key, "status": "active", **kw}
    F, L, O, G = (ids[k] for k in ("projects/forge", "projects/loft", "projects/orchard", "projects/ghost"))
    S_roles0 = anchors.session_roles(prj.registry(), set()); F_roles0 = anchors.file_roles(prj.registry(), set()); name0 = {k: prj.fields(k)["display_name"] for k in ("projects/forge", "projects/loft", "projects/orchard", "projects/lone-page")}
    write_record({F: entry("projects/forge", name="team-forge", agents={"team-forge-main": agent(True, "talks"), "team-forge-docs": agent(True, "keeps the docs", keeper=True),
                                                                       "team-forge-audit": agent(False, "reviews"), "team-forge-builder": agent(False, "builds and merges", keeper=True)}),
                  L: entry("projects/loft", name="team-loft", agents={"team-loft-main": agent(True, "talks", keeper="yes")}),
                  O: entry("projects/orchard", name="team-orchard", agents={"team-orchard-main": agent(True, "talks to the owner", keeper=True), "team-orchard-docs": agent(True, "keeps the docs"),
                                                                           "team-orchard-builder": agent(False, "builds and merges")})})
    check("the record parses with the flag on agent entries (a flag is no schema error: the entries still read)", not pr.record_error() and {F, L, O} <= set(pr.entries()), pr.record_error())
    RR = prj.registry()
    row = RR["projects/forge"]
    check("record, two flags: the first flagged agent is the mark, the second is ignored and reported", row["session"] == "team-forge-docs" and row["role"] == "mark" and row["keeper_agent"] == "team-forge-docs" and row["keeper_source"] == "mark"
          and row["name_line"] == "team-forge" and len(row["keeper_problems"]) == 1 and "team-forge-builder" in row["keeper_problems"][0], row)
    check("record, the marked agent's record carries `keeper: true`, and only it", [n for n, r in row["agent_records"].items() if r.get("keeper")] == ["team-forge-docs"], row["agent_records"])
    check("record, a sub-page under the marked page takes the mark (role inherited)", RR["projects/forge/sub"]["session"] == "team-forge-docs" and RR["projects/forge/sub"]["role"] == "inherited"
          and RR["projects/forge/sub"]["keeper_agent"] == "team-forge-docs" and RR["projects/forge/sub"]["keeper_source"] == "mark", RR["projects/forge/sub"])
    row = RR["projects/loft"]
    check("record, a flag that is not a boolean: no mark, reported, the name overlay and the derived keeper as without it", row.get("session", "") == "" and row["name_line"] == "team-loft" and row["keeper_agent"] == "team-loft-main" and row["keeper_source"] == "derived"
          and len(row["keeper_problems"]) == 1 and "legacy_session" not in row, row)
    row = RR["projects/orchard"]
    check("record + page, both mark: the record's flag wins (it is laid over the page's row, as every record field is); the page's name line is still the name line", row["session"] == "team-orchard-main" and row["role"] == "mark"
          and row["keeper_agent"] == "team-orchard-main" and row["name_line"] == "team-orchard" and RR["projects/orchard/notes"]["session"] == "team-orchard-main" and RR["projects/orchard/notes"]["keeper_agent"] == "team-orchard-main"
          and RR["projects/orchard/deeper/more"]["session"] == "team-orchard-main", (row, RR["projects/orchard/notes"]))
    check("record + page: the page's own `agent:` line is not read: the sub-page inherits the mark", RR["projects/orchard/owned"]["session"] == "team-orchard-main" and RR["projects/orchard/owned"]["role"] == "inherited")
    check("record, an entry that flags nobody leaves the page's mark in force", (write_record({O: entry("projects/orchard", name="team-orchard", agents={"team-orchard-main": agent(True, "talks to the owner"), "team-orchard-docs": agent(True, "keeps the docs"),
                                                                                                                                                      "team-orchard-builder": agent(False, "builds and merges")})}), prj.registry()["projects/orchard"]["session"] == "team-orchard-docs")[1])
    check("record, an entry whose agents no longer list the page's marked agent: the mark is gone, and the name line keeps no one: sub-pages too",
          (write_record({O: entry("projects/orchard", name="team-orchard", agents={"team-orchard-main": agent(True, "talks to the owner")})}),
           prj.registry()["projects/orchard"].get("session", "") == "" and prj.registry()["projects/orchard"]["name_line"] == "team-orchard" and "legacy_session" not in prj.registry()["projects/orchard"]
           and prj.registry()["projects/orchard/notes"].get("session", "") == "" and "legacy_session" not in prj.registry()["projects/orchard/notes"])[1], prj.registry()["projects/orchard"])
    write_record({F: entry("projects/forge", name="team-forge", agents={"team-forge-main": agent(True, "talks"), "team-forge-docs": agent(True, "keeps the docs", keeper=True), "team-forge-audit": agent(False, "reviews"),
                                                                       "team-forge-builder": agent(False, "builds and merges")}),
                  L: entry("projects/loft", name="team-loft", agents={"team-loft-main": agent(True, "talks")}), G: entry("projects/ghost", name="team-ghost", agents={"team-ghost-main": agent(True, "talks"), "team-ghost-builder": agent(False, "builds")})})
    RR = prj.registry()

    # ---- 6. the published record
    B = prj.build()["projects"]
    rec = B[F]
    check("published, a mark: keeper and keeper_agent are the marked agent, source mark, the agent's record carries `keeper: true`, and legacy_session holds the old value",
          rec["keeper"] == "team-forge-docs" and rec["keeper_agent"] == "team-forge-docs" and rec["keeper_source"] == "mark" and rec["legacy_session"] == "team-forge"
          and [n for n, a in rec["agents"].items() if a.get("keeper")] == ["team-forge-docs"] and rec["agents"]["team-forge-docs"]["role"] == "docs", rec)
    check("published, the project's name and prefix stay the name line: the agents' roles are cut from it, and fields() says the same display name as without the mark",
          rec["agents"]["team-forge-builder"]["role"] == "builder" and rec["agents"]["team-forge-main"]["role"] == "main" and prj.fields("projects/forge")["display_name"] == "team-forge" == name0["projects/forge"], (rec["agents"], prj.fields("projects/forge")["display_name"]))
    check("published, a sub-page under the mark: its keeper is the marked agent too", B[ids["projects/forge/sub"]]["keeper"] == "team-forge-docs" and B[ids["projects/forge/sub"]]["keeper_source"] == "mark")
    rec = B[G]
    check("published, a project whose page mark names nobody: keeper is empty, keeper_agent is derived, no flag on any agent, no legacy_session, the ignored mark is reported",
          rec["keeper"] == "" and rec["keeper_agent"] == "team-ghost-builder" and rec["keeper_source"] == "derived" and not any("keeper" in a for a in rec["agents"].values()) and "legacy_session" not in rec and len(rec["keeper_problems"]) == 1, rec)
    check("published, a one-session project (a name line, no agent): no keeper", B[ids["projects/lone-page"]]["keeper_agent"] == "" and B[ids["projects/lone-page"]]["keeper_source"] == "" and B[ids["projects/lone-page"]]["keeper"] == "")
    check("published, a project the registry file holds no fields for yet (a file from before the keeper fields) is read now: same answer",
          (lambda r0: prj._record("projects/ghost", {k: v for k, v in r0.items() if k not in ("keeper_agent", "keeper_source")}, {**prj.registry(), "projects/ghost": {k: v for k, v in r0.items() if k not in ("keeper_agent", "keeper_source")}}, G, {})["keeper_agent"])(prj.registry()["projects/ghost"]) == "team-ghost-builder")

    # ---- 7. a mark moves nothing else: the project's name, the roles
    write_record({F: entry("projects/forge", name="team-forge2", agents={"team-forge-main": agent(True, "talks"), "team-forge-docs": agent(True, "keeps the docs"), "team-forge-audit": agent(False, "reviews"),
                                                                        "team-forge-builder": agent(False, "builds and merges")}),
                  L: entry("projects/loft", name="team-loft", agents={"team-loft-main": agent(True, "talks")})})
    S_unmarked = anchors.session_roles(prj.registry(), set()); F_unmarked = anchors.file_roles(prj.registry(), set())
    check("section 7's fixture: the record's name (team-forge2) differs from the page's display-name (team-forge), and the page's name is no name line any more, and neither keeps a session", prj.registry()["projects/forge"]["name_line"] == "team-forge2" and "team-forge" not in S_unmarked and "team-forge2" not in S_unmarked, sorted(S_unmarked))
    write_record({F: entry("projects/forge", name="team-forge2", agents={"team-forge-main": agent(True, "talks"), "team-forge-docs": agent(True, "keeps the docs", keeper=True), "team-forge-audit": agent(False, "reviews"),
                                                                        "team-forge-builder": agent(False, "builds and merges")}),
                  L: entry("projects/loft", name="team-loft", agents={"team-loft-main": agent(True, "talks", keeper=True)})})
    check("a record mark: the sub-page reads the marked agent, role inherited", "legacy_session" not in prj.registry()["projects/forge/sub"]
          and prj.registry()["projects/forge/sub"]["role"] == "inherited" and prj.registry()["projects/forge/sub"]["session"] == "team-forge-docs", prj.registry()["projects/forge/sub"])
    S_marked = anchors.session_roles(prj.registry(), set()); F_marked = anchors.file_roles(prj.registry(), set())
    def _same_but_mark(a, b, flagged):      # the maps with and without the mark: the marked pages' entries differ (the legacy name line is no session; the marked agent carries the flag), every other entry is the same
        return {n: r for n, r in a.items() if r.get("project") not in flagged} == {n: r for n, r in b.items() if r.get("project") not in flagged}
    check("a mark changes no other session's role (stage 2: the marked page's old name line is no session, the marked agent carries `keeper: true`): session_roles and file_roles are the same with the mark as without it for every other project",
          _same_but_mark(S_marked, S_unmarked, {"projects/forge", "projects/loft"}) and _same_but_mark(F_marked, F_unmarked, {"projects/forge", "projects/loft"}))
    check("… the marked projects: the old name line (team-forge, team-loft) offers no role, the marked agent keeps its role and carries the flag, every other agent of the project is as it was",
          "team-forge2" not in S_marked and "team-loft" not in S_marked and S_marked["team-forge-docs"].get("keeper") is True and S_marked["team-loft-main"].get("keeper") is True
          and {n: {k: v for k, v in r.items() if k != "keeper"} for n, r in S_marked.items() if r["project"] in ("projects/forge", "projects/loft")} == {n: r for n, r in S_unmarked.items() if r["project"] in ("projects/forge", "projects/loft") and n not in ("team-forge2", "team-loft")},
          ({n: r for n, r in S_marked.items() if r["project"] in ("projects/forge", "projects/loft")}, {n: r for n, r in S_unmarked.items() if r["project"] in ("projects/forge", "projects/loft")}))
    check("… and the project's name: fields() reads the name line the mark took the place of (here the record's, which differs from the page's)", prj.fields("projects/forge")["display_name"] == "team-forge2" and prj.fields("projects/loft")["display_name"] == "team-loft" and prj.fields("projects/forge")["main"] == "team-forge-main")
    check("… a project's scope and the agent_gap test read the same (a marked front agent is not a gap)", prj.agent_gap("projects/forge", prj.registry()["projects/forge"], prj.registry()) is None)

    # a mark moves no scope: the marked agent's own prefix (work-) is not the project's
    cfgps = prj._cfg.CFG.get("project_scopes", "absent"); prj._cfg.CFG["project_scopes"] = {"order": ["home", "work"], "default": "home"}
    SC = ids["projects/scoped"]
    try:
        write_record({SC: entry("projects/scoped", name="home-scp", agents={"home-scp-main": agent(True, "talks"), "work-scp-docs": agent(True, "keeps the docs")})})
        reg0 = prj.registry(); sc0 = (prj.derive_scope("projects/scoped", reg0["projects/scoped"], reg0), prj.build()["projects"][SC]["scope"])
        write_record({SC: entry("projects/scoped", name="home-scp", agents={"home-scp-main": agent(True, "talks"), "work-scp-docs": agent(True, "keeps the docs", keeper=True)})})
        reg1 = prj.registry(); sc1 = (prj.derive_scope("projects/scoped", reg1["projects/scoped"], reg1), prj.build()["projects"][SC]["scope"])
        check("a mark moves no scope: the marked agent (work-scp-docs) has another scope's prefix, and derive_scope and the published scope are what they were without the mark", reg1["projects/scoped"]["session"] == "work-scp-docs"
              and sc0 == ("home", "home") and sc1 == sc0, (sc0, sc1))
    finally:
        if cfgps == "absent": prj._cfg.CFG.pop("project_scopes", None)
        else: prj._cfg.CFG["project_scopes"] = cfgps
        page("projects/scoped.md", "type: project\ntitle: Scoped\ndisplay-name: home-scp\nagents:\n  home-scp-main: talks\n  work-scp-docs: keeps the docs\nstatus: active"); p.cmd_registry(quiet=True)

    # a record change that changes a hub's agents reaches the pages that fall to it (the registry file holds their old derived keeper)
    SAT = "projects/satellite"
    check("hub: the registry file gives the satellite the hub's builder as its derived keeper", prj.registry()[SAT]["keeper_agent"] == "team-forge-builder")
    write_record({F: entry("projects/forge", name="team-forge2", agents={"team-forge-main": agent(True, "talks"), "team-forge-docs": agent(True, "keeps the docs")})})
    check("hub: the record drops the hub's builder: the satellite's derived keeper follows the hub's -main agent without a registry rebuild", (prj.registry()[SAT]["keeper_agent"], prj.registry()[SAT]["keeper_source"]) == ("team-forge-main", "derived"), prj.registry()[SAT])
    write_record({})
    check("hub: the record gone, the satellite is back on the hub's builder", prj.registry()[SAT]["keeper_agent"] == "team-forge-builder")

    # a mark on a project with no page is not read: it is reported
    NOPAGE = prj.ensure_ids(["projects/no-page-at-all"])["projects/no-page-at-all"]       # an id the code mints: a record key whose entry names no page
    write_record({NOPAGE: {"status": "active", "name": "team-pageless", "agents": {"team-pageless-main": agent(True, "talks", keeper=True)}}})
    pl = prj.fields(NOPAGE)
    check("a mark on a record with no page: reported as a problem line, nothing crashes, and the agent's record is as listed", pl and len(pl.get("keeper_problems", [])) == 1 and "team-pageless-main" in pl["agents"], pl)
    write_record({NOPAGE: {"status": "active", "name": "team-pageless", "agents": {"team-pageless-main": agent(True, "talks")}}})
    check("… and a pageless record with no flag carries no problem", "keeper_problems" not in prj.fields(NOPAGE))
    write_record({})

    # apply reads nothing but the rows it is given: the registry file readers raise while it lays a marked record over a registry
    import contextlib, io
    write_record({F: entry("projects/forge", name="team-forge2", agents={"team-forge-main": agent(True, "talks"), "team-forge-docs": agent(True, "keeps the docs", keeper=True), "team-forge-builder": agent(False, "builds")})})
    raw = prj.registry_raw(); saved = (anchors.registry, anchors.pilot_roots, p.load_registry)
    def _trap(*a, **k): raise AssertionError("apply read the registry file")
    anchors.registry = anchors.pilot_roots = p.load_registry = _trap
    buf = io.StringIO()
    try:
        with contextlib.redirect_stderr(buf): laid = pr.apply(raw)
    finally:
        anchors.registry, anchors.pilot_roots, p.load_registry = saved
    check("apply: no read of the registry file (the readers raise): the marked record is laid and the derived keepers are computed from the rows", laid["projects/forge"]["keeper_source"] == "mark" and laid[SAT]["keeper_source"] == "derived"
          and "not laid" not in buf.getvalue() and "no derived keeper" not in buf.getvalue(), (buf.getvalue()[:300], laid["projects/forge"].get("keeper_source"), laid[SAT].get("keeper_source")))
    write_record({})

    # ---- 8. the project's name prefix of a one-session project (its session need not start with the page's slug)
    write_record({})
    lone = prj.registry()["projects/lone-page"]
    check("name prefix: a one-session page whose session does not start with its slug (lone-session on projects/lone-page) has its session as the project's name", prj._name_prefixes("projects/lone-page", lone, prj.registry()) == ["lone-session"], prj._name_prefixes("projects/lone-page", lone, prj.registry()))
    check("… and an agent named for it is that project's agent (role cut from the name)", prj.role_of("lone-session-helper", prj._name_prefixes("projects/lone-page", lone, prj.registry())) == "helper")
    sole = {**lone, "agents": {"lone-session": "its one session"}}
    check("… listed as its own one front agent (the stage-5 shape), the name line is a session: the project name is the session's name minus its last part, as for any name line naming an agent",
          prj._name_prefixes("projects/lone-page", sole, {"projects/lone-page": sole}) == ["lone"], prj._name_prefixes("projects/lone-page", sole, {"projects/lone-page": sole}))
    write_record({prj.ensure_ids(["projects/lone-page"])["projects/lone-page"]: entry("projects/lone-page", name="lone-session", agents={"lone-session": agent(True, "its one session", keeper=True)})})
    lr = prj.registry()["projects/lone-page"]
    check("… the one-session project made explicit (its session listed as the front agent and marked): the mark names it, the name line sits beside it, and its keeper is that session",
          lr["session"] == "lone-session" and lr["role"] == "mark" and lr["name_line"] == "lone-session" and lr["keeper_agent"] == "lone-session" and lr["keeper_source"] == "mark" and prj.name_line(lr) == "lone-session", lr)

    # ---- the fixture helper: it takes away only the entries it made. A project id is random, so a real one can look like one of the helper's
    other = T / "helper-check"; other.mkdir(); kept = {"projects": {"prj_7e-not-ours": {"page": "projects/x/y", "status": "active"}}}
    for keep_changed in (False, True):
        (other / "project-record.json").write_text(json.dumps(kept), encoding="utf-8")
        _stored_roles.forget(other, keep_changed=keep_changed)
        got = json.loads((other / "project-record.json").read_text(encoding="utf-8"))
        check(f"_stored_roles.forget(keep_changed={keep_changed}) keeps an entry it did not make, whatever its id", got == kept, got)

    # ---- 9. nothing here raises on a damaged record
    REC.write_text("{not json", encoding="utf-8"); pr._CACHE["sig"] = None
    check("a record that cannot be read: the pages answer, and the marks of the pages still apply", prj.registry()["projects/orchard"]["session"] == "team-orchard-docs" and prj.registry()["projects/forge"].get("session", "") == "")
    return ran, fails



# ================================================================ part keeper_gates
def part_keeper_gates():
    import json, os, re, sys, pathlib, logging
    import _scratch, _instance, _stored_roles
    tmp, T = _boot("keepergates-")
    page = _pages(T)

    ONLY_UNMARKED = bool(os.environ.get("ONLY_UNMARKED"))

    # Neutral fixtures. forge: a split project (agents, a builder, no mark); lone-page: a one-session project; old-one: a retired project; ember: a page mark with a child whose old `session:` line names the
    # project; nameless: agents and no name line, with sub-pages; own: a sub-page of forge with a name line and agents of its own; orchard: a page mark on a front agent.
    page("projects/forge.md", "type: project\ntitle: Forge\ndisplay-name: team-forge\nagents:\n  team-forge-main: talks\n  team-forge-docs: keeps the docs\n  background:\n    team-forge-audit: reviews\n    team-forge-builder: builds and merges\nstatus: active")
    page("projects/forge/sub.md", "type: project\ntitle: Forge sub")
    page("projects/forge/sub/deep.md", "type: note\ntitle: Forge deep")
    page("projects/forge/own.md", "type: project\ntitle: Forge own\ndisplay-name: team-own\nagents:\n  team-own-main: talks\n  background:\n    team-own-builder: builds\nstatus: active")
    page("projects/forge/owned.md", "type: project\ntitle: Forge owned\nagent: team-forge-docs")
    page("projects/satellite.md", "type: project\ntitle: Satellite\nhub: projects/forge")
    page("projects/satellite/note.md", "type: note\ntitle: Satellite note")
    page("projects/named-sat.md", "type: project\ntitle: Named satellite\ndisplay-name: lone-satellite\nhub: projects/forge")
    page("projects/loft.md", "type: project\ntitle: Loft\ndisplay-name: team-loft\nagents:\n  team-loft-main: talks\nstatus: active")
    page("projects/lone-page.md", "type: project\ntitle: Lone\ndisplay-name: lone-session\nstatus: active")
    page("projects/lone-page/sub.md", "type: note\ntitle: Lone sub")
    page("projects/old-one.md", "type: project\ntitle: Old one\ndisplay-name: team-old\nagents:\n  team-old-main: talks\n  background:\n    team-old-builder: builds\nstatus: archived")
    page("projects/old-one/sub.md", "type: note\ntitle: Old one sub")
    page("projects/old-one/sub/deep.md", "type: note\ntitle: Old one deep")
    page("projects/old-one/cos.md", "type: note\ntitle: Old one cos")
    page("projects/old-one/ops.md", "type: note\ntitle: Old one ops")
    page("projects/ember.md", "type: project\ntitle: Ember\ndisplay-name: team-ember\nkeeper: team-ember-main\nagents:\n  team-ember-main: talks\n  background:\n    team-ember-builder: builds\nstatus: active")
    page("projects/ember/legacy.md", "type: project\ntitle: Ember legacy\nsession: team-ember")
    page("projects/ember/legacy/deep.md", "type: note\ntitle: Ember deep")
    page("projects/ember/plain.md", "type: note\ntitle: Ember plain")
    page("projects/nameless.md", "type: project\ntitle: Nameless\nagents:\n  team-nameless-main: talks\n  team-nameless-docs: keeps the docs\nstatus: active")
    page("projects/nameless/note.md", "type: note\ntitle: Nameless note")
    page("projects/nameless/note/deep.md", "type: note\ntitle: Nameless deep")
    page("projects/orchard.md", "type: project\ntitle: Orchard\ndisplay-name: team-orchard\nkeeper: team-orchard-docs\nagents:\n  team-orchard-main: talks\n  team-orchard-docs: keeps the docs\n  background:\n    team-orchard-builder: builds\nstatus: active")
    page("projects/orchard/notes.md", "type: note\ntitle: Orchard notes")
    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    ran, fails, check = _checker()
    REC = T / "store/project-record.json"
    from stackshot.projects import pages as p; from stackshot.projects import projects as prj; from stackshot.projects import project_registry as pr; from stackshot.projects import keeper as kp
    _stored_roles.follow(p, T / "store", T / "brain")
    from stackshot.anchors import anchors; from stackshot.router import router_live as rl
    from stackshot.service import telling
    from stackshot.web import server      # installs the telling's hooks (web/wiring.py), as front_quiet does
    if ONLY_UNMARKED:      # the page's own mark of the ember and orchard fixtures is a mark: this run leaves them out of the pages
        for rel in ("projects/ember.md", "projects/orchard.md"):
            txt = (T / "brain" / rel).read_text(); (T / "brain" / rel).write_text(re.sub(r"keeper: [^\n]+\n", "", txt))
    p.cmd_registry(quiet=True)
    _stored_roles.backfill(T / "store")
    def reg(): return json.loads((T / "store/projects.json").read_text())["pages"]
    ids = {k: e["id"] for k, e in reg().items()}
    def agent(front, mandate, **kw): return {**({"role": "front"} if front else {}), "mandate_line": mandate, **kw}
    BASE = {}
    def write_record(entries):
        d = json.loads(REC.read_text()) if REC.exists() else {}
        if not BASE:                       # the record as the pages were first published: a page no entry below names keeps the agents it has there
            BASE.update(d.get("projects") or {})
        taken = {e.get("page") for e in entries.values()}
        entries = {**{i: e for i, e in BASE.items() if e.get("page") not in taken}, **entries}
        d.update({"projects": entries, "projects_schema": 1}); REC.write_text(json.dumps(d), encoding="utf-8"); pr._CACHE["sig"] = None
    def entry(key, **kw): return {"page": key, "status": "active", **kw}
    def R(): return prj.registry()
    def C(r): return {k: v for k, v in (r or {}).items() if k != "live"}      # a role entry without its liveness (the fixture has no running sessions)
    def answers(key, rg=None):
        """What a project answers: the name its notices are addressed to, its stand-in, the keeper telling answers, and whether the router rules a notice to its keeper."""
        rg = R() if rg is None else rg
        return {"notice": anchors.notice_name(key, rg), "stand_in": rl.stand_in(key, rg), "page_keeper": telling.page_keeper(key, rg), "holds_notice": rl.holds(key, anchors.notice_name(key, rg))}

    # ---- 1. no mark anywhere: every result is what it was (fixed values, written out; this section passes on the code before this stage)
    UM = [k for k in ("projects/forge", "projects/forge/sub", "projects/forge/sub/deep", "projects/loft", "projects/lone-page", "projects/lone-page/sub", "projects/old-one", "projects/nameless", "projects/nameless/note")]
    if ONLY_UNMARKED:
        UM += ["projects/ember", "projects/ember/legacy", "projects/ember/legacy/deep", "projects/orchard", "projects/orchard/notes"]
    rg = R()
    A = {k: answers(k, rg) for k in UM}
    check("unmarked, split project: notices are addressed to the -main agent (the name line keeps no one; held for the router), the stand-in is the builder, telling answers the builder",
          A["projects/forge"] == {"notice": "team-forge-main", "stand_in": "team-forge-builder", "page_keeper": "team-forge-builder", "holds_notice": True}, A["projects/forge"])
    check("unmarked, a sub-page and a deeper one answer as their project", A["projects/forge/sub"] == A["projects/forge"] and A["projects/forge/sub/deep"] == A["projects/forge"])
    check("unmarked, a -main agent only: the stand-in and the keeper are the -main agent", A["projects/loft"] == {"notice": "team-loft-main", "stand_in": "team-loft-main", "page_keeper": "team-loft-main", "holds_notice": True}, A["projects/loft"])
    check("unmarked, a one-session project (a name line and no agent): nobody keeps it, no notice is addressed, and a sub-page follows",
          A["projects/lone-page"]["notice"] == "" and A["projects/lone-page"]["page_keeper"] == "" and A["projects/lone-page/sub"]["page_keeper"] == "", A["projects/lone-page"])
    check("unmarked, no name line: the notices go to the -main agent", A["projects/nameless"]["notice"] == "team-nameless-main" and A["projects/nameless"]["page_keeper"] == "team-nameless-main", A["projects/nameless"])
    S0 = anchors.session_roles(rg, set()); F0 = anchors.file_roles(rg, set())
    check("unmarked, roles: a name line is no session of the roles, the agents are front or back, nobody carries a keeper flag",
          "team-forge" not in S0 and "team-forge" not in F0 and S0["team-forge-builder"]["role"] == "back" and S0["team-forge-main"]["role"] == "front" and not any("keeper" in r for r in S0.values() if r["project"] not in ("projects/ember", "projects/orchard")), S0.get("team-forge"))
    check("unmarked, roles: a one-session project's session is no session of the roles either", "lone-session" not in F0 and "lone-session" not in S0, (F0.get("lone-session"), S0.get("lone-session")))
    check("unmarked, no entry carries the keeper flag (the sessions tool's `and keeper` label never shows)", not any("keeper" in r for r in S0.values() if r["project"] not in ("projects/ember", "projects/orchard")) and not any("keeper" in r for r in F0.values() if r["project"] not in ("projects/ember", "projects/orchard")), [(k, r) for k, r in S0.items() if "keeper" in r])
    check("unmarked, front_keeper: a front agent is front and tells the stand-in; the project's own name line is not front", telling.front_keeper("team-forge-main", "projects/forge") == (True, "team-forge-builder") and telling.front_keeper("team-forge", "projects/forge")[0] is False,
          (telling.front_keeper("team-forge-main", "projects/forge"), telling.front_keeper("team-forge", "projects/forge")))
    check("unmarked, the retired project: no keeper agent, and its name line is no session of the roles", R()["projects/old-one"]["keeper_agent"] == "" and "team-old" not in S0, (A["projects/old-one"], S0.get("team-old")))
    if ONLY_UNMARKED:
        check("unmarked, a page's `keeper:` line left out: the name line answers nothing", A["projects/ember"]["notice"] != "team-ember" and A["projects/orchard"]["notice"] != "team-orchard", (A["projects/ember"], A["projects/orchard"]))
        print(f"ok: keeper gates scenario (unmarked only), {len(ran)} checks" if not fails else f"FAILED: {len(fails)} of {len(ran)}")
        return ran, fails

    # ---- 2. a mark on a front agent that is not the builder (the record's flag on team-forge-docs)
    F = ids["projects/forge"]
    FORGE = {"team-forge-main": agent(True, "talks"), "team-forge-docs": agent(True, "keeps the docs"), "team-forge-audit": agent(False, "reviews"), "team-forge-builder": agent(False, "builds and merges", role="builder")}
    def forge(mark=None, **kw):
        ag = {n: dict(a) for n, a in FORGE.items()}
        if mark: ag[mark]["keeper"] = True
        return entry("projects/forge", name="team-forge", agents=ag, **kw)
    write_record({F: forge("team-forge-docs")})
    rg = R()
    M = answers("projects/forge", rg)
    check("mark on a front agent that is not the builder: notices are addressed to it, the stand-in and the keeper telling answers are it (the builder is not), and the router rules a notice to it",
          M == {"notice": "team-forge-docs", "stand_in": "team-forge-docs", "page_keeper": "team-forge-docs", "holds_notice": True}, M)
    check("… the sub-pages under the mark answer the same, at any depth", answers("projects/forge/sub", rg) == M and answers("projects/forge/sub/deep", rg) == M, (answers("projects/forge/sub", rg), answers("projects/forge/sub/deep", rg)))
    check("… the keeper agent field of the pages, with the mark as its source", rg["projects/forge"]["keeper_agent"] == "team-forge-docs" and rg["projects/forge/sub/deep"]["keeper_agent"] == "team-forge-docs" and rg["projects/forge/sub"]["keeper_source"] == "mark")
    check("… a sub-page an agent keeps (`agent:`) still names that agent as its keeper, and a page that falls to this one by its `hub:` line answers the mark as its stand-in",
          telling.project_keeper("projects/forge/owned") == "team-forge-docs" and answers("projects/satellite", rg)["stand_in"] == "team-forge-docs", (telling.project_keeper("projects/forge/owned"), answers("projects/satellite", rg)))
    S = anchors.session_roles(rg, set()); Fr = anchors.file_roles(rg, set())
    check("roles: the marked agent keeps its role (front) and carries `keeper: true`; the project's name line is no session any more; no other agent is flagged",
          C(S["team-forge-docs"]) == {"role": "front", "project": "projects/forge", "keeper": True} and "team-forge" not in S and "team-forge" not in Fr
          and [n for n, r in S.items() if r.get("keeper") and r["project"] == "projects/forge"] == ["team-forge-docs"] and S["team-forge-builder"] == S0["team-forge-builder"] and S["team-forge-main"] == S0["team-forge-main"], {k: v for k, v in S.items() if "forge" in k})
    check("roles.json (file_roles) carries the same entries as session_roles for a marked project", Fr["team-forge-docs"] == S["team-forge-docs"] and Fr["team-forge-builder"] == S["team-forge-builder"])
    check("front_keeper: the marked front agent is front and tells nobody about its own (it is the keeper); the other front agent tells it", telling.front_keeper("team-forge-docs", "projects/forge") == (True, "") and telling.front_keeper("team-forge-main", "projects/forge") == (True, "team-forge-docs"),
          (telling.front_keeper("team-forge-docs", "projects/forge"), telling.front_keeper("team-forge-main", "projects/forge")))
    check("keeper_words: the marked agent is `the keeper of` its project, by its roles entry", telling.keeper_words("projects/forge", "team-forge-docs") == "the keeper of projects/forge", telling.keeper_words("projects/forge", "team-forge-docs"))
    from stackshot.web.tools import sessions as ws
    ws_roles = anchors.file_roles(rg, set())
    check("the sessions tool labels a marked agent `front agent and keeper of`, other agents as before", ws._ROLE_LABEL["front"] == "front agent" and ws_roles["team-forge-docs"].get("keeper") is True)

    # ---- 3. a mark on the builder
    write_record({F: forge("team-forge-builder")})
    rg = R(); M = answers("projects/forge", rg); S = anchors.session_roles(rg, set())
    check("mark on the builder: notices are addressed to the builder (the name line is no longer the address), the stand-in and the keeper are the builder, keeper_source is mark",
          M == {"notice": "team-forge-builder", "stand_in": "team-forge-builder", "page_keeper": "team-forge-builder", "holds_notice": True} and rg["projects/forge"]["keeper_source"] == "mark", M)
    check("… roles: the builder stays back and carries `keeper: true`, the name line is gone", C(S["team-forge-builder"]) == {"role": "back", "project": "projects/forge", "keeper": True} and "team-forge" not in S)
    check("… a builder keeper is not front (front_keeper), and a front agent tells it", telling.front_keeper("team-forge-builder", "projects/forge")[0] is False and telling.front_keeper("team-forge-main", "projects/forge") == (True, "team-forge-builder"))

    # ---- 4. a one-session project listed as a front agent with a mark
    LONE = ids["projects/lone-page"]
    write_record({LONE: entry("projects/lone-page", name="lone-session", agents={"lone-session": agent(True, "its one session", keeper=True)})})
    rg = R(); M = answers("projects/lone-page", rg); S = anchors.session_roles(rg, set()); Fr = anchors.file_roles(rg, set())
    check("one-session project, its session listed as the front agent and marked: the notices, the stand-in and the keeper are that session, and a sub-page follows",
          M == {"notice": "lone-session", "stand_in": "lone-session", "page_keeper": "lone-session", "holds_notice": True} and answers("projects/lone-page/sub", rg) == M, M)
    check("… roles: one entry, a front agent with the keeper flag, in session_roles and in roles.json alike (no promotion needed: the file and the gates agree)",
          C(S["lone-session"]) == {"role": "front", "project": "projects/lone-page", "keeper": True} and Fr["lone-session"] == S["lone-session"], (S.get("lone-session"), Fr.get("lone-session")))
    check("… front_keeper: the session is front (the gates now see what the file says)", telling.front_keeper("lone-session", "projects/lone-page") == (True, ""), (telling.front_keeper("lone-session", "projects/lone-page"), anchors.session_roles().get("lone-session")))

    # ---- 5. a retired project with a mark (finding: a sub-page of a retired MARKED project follows its parent; and the unnamed one of it)
    OLD = ids["projects/old-one"]
    write_record({OLD: entry("projects/old-one", name="team-old", status="archived", agents={"team-old-main": agent(True, "talks"), "team-old-builder": agent(False, "builds", keeper=True)})})
    rg = R()
    check("retired marked project: the row, its sub-page and the page under that all keep the mark (a mark is read in a retired project, and a sub-page follows its parent)",
          all((rg[k]["keeper_agent"], rg[k]["keeper_source"]) == ("team-old-builder", "mark") for k in ("projects/old-one", "projects/old-one/sub", "projects/old-one/sub/deep")), {k: (rg[k].get("keeper_agent"), rg[k].get("keeper_source")) for k in rg if "old-one" in k})
    write_record({OLD: entry("projects/old-one", name="team-old", status="archived", agents={"team-old-main": agent(True, "talks"), "team-old-builder": agent(False, "builds")})})
    rg = R()
    check("retired project, no mark: no keeper for the row and for the sub-pages under it (as before)", all((rg[k]["keeper_agent"], rg[k]["keeper_source"]) == ("", "") for k in ("projects/old-one", "projects/old-one/sub", "projects/old-one/sub/deep")))
    check("retired marked project: the name line is no session, and no role carries `retired` for a marked agent; the marked builder is a back agent with the flag",
          (write_record({OLD: entry("projects/old-one", name="team-old", status="archived", agents={"team-old-main": agent(True, "talks"), "team-old-builder": agent(False, "builds", keeper=True)})}),
           C(anchors.session_roles(R(), set()).get("team-old-builder")) == {"role": "back", "project": "projects/old-one", "keeper": True} and "team-old" not in anchors.session_roles(R(), set()))[1])

    # ---- 5b. the page debt of a sub-page of a retired project goes to the background agent whose mandate names the page, not to the front agent
    COS = "prj_" + "9a1c4e73"
    def retired_rec(old_agents, cos_agents=None, **cos_kw):
        ents = {OLD: entry("projects/old-one", name="team-old", status="archived", agents=old_agents)}
        if cos_agents is not None:
            ents[COS] = entry("projects/old-one/cos", **cos_kw, agents=cos_agents)
        write_record(ents)
    OLD_AG = {"team-old-main": agent(True, "talks"), "team-old-builder": agent(False, "builds")}
    def keeper_of(key): return telling.pilot_keeper(key)
    # (2) nothing names the page: the project's front agent, as before
    retired_rec(OLD_AG)
    check("retired project, no mandate names the sub-page: its debt goes to the project's -main agent as before", keeper_of("projects/old-one/cos") == ("team-old-main", "name"), keeper_of("projects/old-one/cos"))
    # (1a) the sub-page's own entry lists a lead
    retired_rec(OLD_AG, {"team-old-cos": agent(False, "handles outside events for this project")})
    check("retired project, the sub-page's own entry lists a lead with no mark: its debt goes to that lead, never the front agent", keeper_of("projects/old-one/cos") == ("team-old-cos", "agent") and keeper_of("projects/old-one/ops") == ("team-old-main", "name"), (keeper_of("projects/old-one/cos"), keeper_of("projects/old-one/ops")))
    # (1b) a mandate of the retired project's own agents names the page
    retired_rec({**OLD_AG, "team-old-ops": agent(False, "keeps projects/old-one/ops current and answers its mail")})
    check("retired project, a lead's mandate names the sub-page: its debt goes to that lead; a page it does not name still goes to the -main agent; a longer key is not named by a shorter one",
          keeper_of("projects/old-one/ops") == ("team-old-ops", "agent") and keeper_of("projects/old-one/cos") == ("team-old-main", "name") and kp.named_lead("projects/old-one/ops2", {**R(), "projects/old-one/ops2": {"status": "x"}}) == "", (keeper_of("projects/old-one/ops"), keeper_of("projects/old-one/cos")))
    retired_rec({**OLD_AG, "team-old-ops": agent(False, "keeps projects/old-one/ops current")})
    check("... and a mandate that names the page above it serves the pages under it (the nearest ancestor), never the front agent", keeper_of("projects/old-one/ops") == ("team-old-ops", "agent") and kp.named_lead("projects/old-one/ops/deep", R()) == "team-old-ops", kp.named_lead("projects/old-one/ops/deep", R()))
    # the debt's relay when the audit's page call could not write: the same agent
    from stackshot.service import page_debt as pdebt2
    sent2 = []
    _relay2, _rule2, _forget2 = pdebt2._telling.pilot_relay_many, pdebt2._routing.rule, pdebt2.page_debt_forget
    pdebt2._telling.pilot_relay_many = lambda keeper, rows, head="": (sent2.append(keeper) or ["n1"]); pdebt2._routing.rule = lambda nid, how, **kw: None; pdebt2.page_debt_forget = lambda *a, **k: None
    try:
        to_ops = pdebt2.page_debt_fallback("projects/old-one/ops", {}, [("a1", "changed", "someone")], "the call failed", 0.0)
        to_cos = pdebt2.page_debt_fallback("projects/old-one/cos", {}, [("a1", "changed", "someone")], "the call failed", 0.0)
    finally:
        pdebt2._telling.pilot_relay_many, pdebt2._routing.rule, pdebt2.page_debt_forget = _relay2, _rule2, _forget2
    check("page debt fallback: a retired project's sub-page goes to the lead its mandate names, a page nothing names to the project's builder as before", (to_ops, to_cos) == ("team-old-ops", "team-old-builder"), (to_ops, to_cos, sent2))
    # (4) a mark wins: the project's own, and a sub-page's own mark
    retired_rec({**OLD_AG, "team-old-builder": agent(False, "builds", keeper=True), "team-old-ops": agent(False, "keeps projects/old-one/ops current")})
    check("retired project with a mark: the mark still wins over a mandate that names the sub-page", keeper_of("projects/old-one/ops") == ("team-old-builder", "name") and kp.named_lead("projects/old-one/ops", R()) == "", keeper_of("projects/old-one/ops"))
    retired_rec({**OLD_AG, "team-old-ops": agent(False, "keeps projects/old-one/ops current")}); ent = json.loads(REC.read_text())
    ent["projects"][OLD]["page_keepers"] = {"projects/old-one/ops": "team-old-main"}; REC.write_text(json.dumps(ent), encoding="utf-8"); pr._CACHE["sig"] = None
    check("retired project, a sub-page with a mark of its own: the mark wins over the mandate", keeper_of("projects/old-one/ops") == ("team-old-main", "agent"), keeper_of("projects/old-one/ops"))
    # (3) a live project is read as before
    write_record({F: forge(), **{COS: entry("projects/forge/sub", agents={"team-sub-lead": agent(False, "keeps projects/forge/sub current")})}})
    check("live project: a lead whose mandate names the sub-page changes nothing (the debt goes to the project's -main agent, as before)", keeper_of("projects/forge/sub") == ("team-forge-main", "name") and kp.named_lead("projects/forge/sub", R()) == "", keeper_of("projects/forge/sub"))
    write_record({})

    # ---- 6. a status or hub change of the record reads the keeper of the pages under it again (also while the page's own lines still say what they said: the mirror has not been written)
    write_record({F: forge(status="archived")})
    rg = R()
    check("record archives a project (the page still says active): its sub-pages have no keeper, the pages that fall to it by `hub:` too", all((rg[k]["keeper_agent"], rg[k]["keeper_source"]) == ("", "") for k in ("projects/forge", "projects/forge/sub", "projects/forge/sub/deep")),
          {k: (rg[k].get("keeper_agent"), rg[k].get("keeper_source"), rg[k].get("status")) for k in rg if "forge" in k})
    write_record({F: forge()})
    rg = R()
    check("record un-archives it again: the sub-pages derive their keeper once more", all((rg[k]["keeper_agent"], rg[k]["keeper_source"]) == ("team-forge-builder", "derived") for k in ("projects/forge/sub", "projects/forge/sub/deep")))
    SAT = ids["projects/satellite"]
    write_record({SAT: entry("projects/satellite", name="", hub="projects/loft")})
    rg = R()
    check("record re-hubs a page (hub only): the sub-page under it reads the new hub's -main agent, not the old hub's builder", (rg["projects/satellite/note"]["keeper_agent"], rg["projects/satellite/note"]["keeper_source"]) == ("team-loft-main", "derived"), rg["projects/satellite/note"])
    write_record({})

    # ---- 7. known limit (docs/projects.md): a sub-page with a name line and agents of its own is still given the top project's derived keeper, as before the keeper mark; its own agents are not read for the field
    rg = R()
    check("known limit: a sub-page with its own name line and own agents keeps the top project's derived keeper in keeper_agent (as before the keeper mark), the same agent the gates answer for it",
          (rg["projects/forge/own"]["keeper_agent"], rg["projects/forge/own"]["keeper_source"]) == ("team-forge-builder", "derived") and rl.stand_in("projects/forge/own", rg) == "team-forge-builder", rg["projects/forge/own"])

    # ---- 8. an unnamed sub-page of a project with agents and no name line takes the record's mark
    NL = ids["projects/nameless"]
    write_record({NL: entry("projects/nameless", agents={"team-nameless-main": agent(True, "talks"), "team-nameless-docs": agent(True, "keeps the docs", keeper=True)})})
    rg = R()
    check("record mark on a project with agents and no name line: the unnamed sub-pages take it, at any depth, with the old (empty) value kept",
          all((rg[k]["session"], rg[k]["role"], rg[k]["keeper_agent"], rg[k]["keeper_source"]) == ("team-nameless-docs", "inherited", "team-nameless-docs", "mark") for k in ("projects/nameless/note", "projects/nameless/note/deep"))
          and answers("projects/nameless/note", rg)["stand_in"] == "team-nameless-docs", {k: rg[k] for k in rg if "nameless/" in k})
    write_record({NL: entry("projects/nameless", agents={"team-nameless-main": agent(True, "talks"), "team-nameless-docs": agent(True, "keeps the docs")})})
    rg = R()
    check("… and the mark gone from the record, they are what they were: no session, no role, the derived keeper",
          all(("session" not in rg[k] or rg[k].get("session", "") == "") and "role" not in rg[k] and "legacy_role" not in rg[k] and (rg[k]["keeper_agent"], rg[k]["keeper_source"]) == ("team-nameless-main", "derived") for k in ("projects/nameless/note", "projects/nameless/note/deep")),
          {k: rg[k] for k in rg if "nameless/" in k})
    write_record({})

    # ---- 9. a child's old `session:` line is not read: the mark above it reaches every page under it
    EMR = {k: (R()[k].get("session", ""), R()[k].get("role", "")) for k in ("projects/ember", "projects/ember/legacy", "projects/ember/legacy/deep", "projects/ember/plain")}
    check("page mark above, a child with an old `session:` line naming the project: the line is not read, so the child and everything under it take the mark",
          EMR["projects/ember/legacy"] == ("team-ember-main", "inherited") and EMR["projects/ember/legacy/deep"] == ("team-ember-main", "inherited") and EMR["projects/ember/plain"] == ("team-ember-main", "inherited") and EMR["projects/ember"] == ("team-ember-main", "mark"), EMR)

    # ---- 10. a mark whose agent the record removed publishes why the page's visible line was ignored
    OR = ids["projects/orchard"]
    check("page mark, record untouched: the mark is read, nothing reported", R()["projects/orchard"]["keeper_agent"] == "team-orchard-docs" and "keeper_problems" not in R()["projects/orchard"])
    write_record({OR: entry("projects/orchard", name="team-orchard", agents={"team-orchard-main": agent(True, "talks"), "team-orchard-builder": agent(False, "builds")})})
    rg = R(); B = prj.build()["projects"]
    check("record removes the agent the page marks: the name line keeps no one, the row and the published record say the visible `keeper:` line was ignored, naming it and why",
          rg["projects/orchard"].get("session", "") == "" and rg["projects/orchard"]["keeper_source"] == "derived" and len(rg["projects/orchard"].get("keeper_problems", [])) == 1 and "team-orchard-docs" in rg["projects/orchard"]["keeper_problems"][0]
          and "record" in rg["projects/orchard"]["keeper_problems"][0] and len(B[OR].get("keeper_problems", [])) == 1, (rg["projects/orchard"], B[OR].get("keeper_problems")))
    write_record({})

    # ---- 12. a page that falls to a marked hub: notice_name, stand_in, page_keeper and keeper_agent all name the hub's mark (page and sub-page)
    write_record({F: forge("team-forge-docs")})
    rg = R()
    A12 = {k: answers(k, rg) for k in ("projects/satellite", "projects/satellite/note")}
    check("hub-linked page of a marked project (and its sub-page): notice_name, stand_in and page_keeper are the hub's marked agent, and the router rules a notice to it",
          all(a == {"notice": "team-forge-docs", "stand_in": "team-forge-docs", "page_keeper": "team-forge-docs", "holds_notice": True} for a in A12.values()), A12)
    check("… and the registry says the same (keeper_agent, source mark)", all(rg[k]["keeper_agent"] == "team-forge-docs" for k in ("projects/satellite", "projects/satellite/note")), {k: (rg[k]["keeper_agent"], rg[k]["keeper_source"]) for k in ("projects/satellite", "projects/satellite/note")})
    write_record({})
    rg = R()
    check("… no mark: the satellite's notices go to the hub's -main agent and its stand-in is the hub's builder, as before",
          anchors.notice_name("projects/satellite", rg) == "team-forge-main" and rl.stand_in("projects/satellite", rg) == "team-forge-builder", (anchors.notice_name("projects/satellite", rg), rl.stand_in("projects/satellite", rg)))

    # ---- 13. the page debts the audit's call could not write go to the marked agent first
    from stackshot.service import page_debt as pdebt
    sent = []
    _relay, _rule, _forget = pdebt._telling.pilot_relay_many, pdebt._routing.rule, pdebt.page_debt_forget
    pdebt._telling.pilot_relay_many = lambda keeper, rows, head="": (sent.append((keeper, head)) or ["n1"]); pdebt._routing.rule = lambda nid, how, **kw: None
    pdebt.page_debt_forget = lambda *a, **k: None
    write_record({F: forge()})
    try:
        to0 = pdebt.page_debt_fallback("projects/forge", {}, [("a1", "changed", "someone")], "the call failed", 0.0)
        write_record({F: forge("team-forge-docs")})
        to1 = pdebt.page_debt_fallback("projects/forge", {}, [("a1", "changed", "someone")], "the call failed", 0.0)
        write_record({F: forge("team-forge-builder")})
        to2 = pdebt.page_debt_fallback("projects/forge", {}, [("a1", "changed", "someone")], "the call failed", 0.0)
    finally:
        pdebt._telling.pilot_relay_many, pdebt._routing.rule, pdebt.page_debt_forget = _relay, _rule, _forget
        write_record({})
    check("page debt fallback: no mark → the builder (as before); a mark on a front agent that is not the builder → that agent, told that it keeps the page (unmarked, as the builder is); a mark on the builder → the builder",
          (to0, to1, to2) == ("team-forge-builder", "team-forge-docs", "team-forge-builder") and [k for k, _h in sent] == ["team-forge-builder", "team-forge-docs", "team-forge-builder"]
          and "you keep this page" not in sent[0][1] and "you keep this page" in sent[1][1] and sent[1][1].startswith("[board] ") and sent[0][1].startswith("[board] ") and "[for " not in sent[0][1] + sent[1][1], (to0, to1, to2, sent))

    # ---- 14. the keeper flag follows the agent over all its projects
    L = ids["projects/loft"]
    write_record({F: forge(), L: entry("projects/loft", name="team-loft", agents={"team-loft-main": agent(True, "talks", keeper=True), "team-forge-docs": agent(True, "also a front agent of the loft")})})
    S14 = anchors.session_roles(R(), set())
    check("an agent that keeps the loft carries the flag, and an agent whose role elsewhere is front only does not", S14["team-loft-main"].get("keeper") is True and S14["team-forge-docs"].get("keeper") is not True, (S14["team-loft-main"], S14["team-forge-docs"]))
    write_record({F: forge(), L: entry("projects/loft", name="team-loft", agents={"team-loft-main": agent(True, "talks"), "team-forge-docs": agent(True, "also keeps the loft docs", keeper=True)})})
    S14 = anchors.session_roles(R(), set())
    check("an agent that is the marked keeper of the loft and a front agent of the forge (its best role on the forge) still carries the flag, and its project stays the best one", S14["team-forge-docs"].get("keeper") is True and S14["team-forge-docs"]["project"] == "projects/forge", S14["team-forge-docs"])
    write_record({F: forge("team-forge-docs"), L: entry("projects/loft", name="team-loft", agents={"team-loft-main": agent(True, "talks"), "team-forge-docs": agent(True, "also keeps the loft docs", keeper=True)})})
    S14 = anchors.session_roles(R(), set())
    check("an agent that is the marked keeper of two projects carries the flag on its one entry", S14["team-forge-docs"].get("keeper") is True and [n for n, r in S14.items() if r.get("keeper") and "forge" in n or "loft" in n and r.get("keeper")] == ["team-forge-docs"], {n: r for n, r in S14.items() if r.get("keeper")})
    write_record({})

    # ---- 11. the readers of a page's name line see the project's name for a marked page, not the marked agent
    write_record({F: forge("team-forge-docs")})
    import types
    check("a name-line reader (project_verbs: the name an entry made from a marked page gets) reads the line the mark took the place of",
          prj.name_line(R()["projects/forge"]) == "team-forge" and anchors.keeper_session("projects/forge", R()) == "team-forge-docs")
    write_record({})

    # ---- 15. carried from the stage 2 reviews (S3-a, S3-b, S3-c)
    # S3-a: a hub-linked page with its OWN display-name and no agents keeps its own line as its keeper (as keeper.fields reads it); the hub's mark does not take it over, and the unnamed satellite still follows the hub
    write_record({F: forge("team-forge-docs")})
    rg = R()
    check("S3-a: a named satellite of a marked hub: its name line keeps no one, so it follows the hub's mark like an unnamed satellite",
          anchors.notice_name("projects/named-sat", rg) == "team-forge-docs" and rg["projects/named-sat"]["keeper_agent"] == "team-forge-docs"
          and anchors.notice_name("projects/satellite", rg) == "team-forge-docs", (anchors.notice_name("projects/named-sat", rg), rg["projects/named-sat"].get("keeper_agent"), anchors.notice_name("projects/satellite", rg)))
    write_record({})
    rg = R()
    check("S3-a: with no mark the named satellite follows the hub's -main agent (its name line keeps no one)", anchors.notice_name("projects/named-sat", rg) == "team-forge-main", anchors.notice_name("projects/named-sat", rg))
    # S3-b: an agent marked by one project alone is described as the keeper of that project, not of the project where its best role is
    write_record({F: forge(), L: entry("projects/loft", name="team-loft", agents={"team-loft-main": agent(True, "talks"), "team-forge-docs": agent(True, "also keeps the loft docs", keeper=True)})})
    rg = R()
    check("S3-b: the pages that mark an agent are named by keeper_pages (the loft, though the agent's best role is on the forge)",
          anchors.keeper_pages("team-forge-docs", rg) == ["projects/loft"] and anchors.session_roles(rg, set())["team-forge-docs"]["project"] == "projects/forge", (anchors.keeper_pages("team-forge-docs", rg), anchors.session_roles(rg, set())["team-forge-docs"]))
    check("S3-b: telling.keeper_words names the loft for it, not the forge where its best role is",
          telling.keeper_words("projects/forge", "team-forge-docs") == "the keeper of projects/loft", telling.keeper_words("projects/forge", "team-forge-docs"))
    # ... and the sessions tool's own label says both: the project of its best role and the project it keeps
    from stackshot.web.tools import sessions as _wts
    (T / "fleet/a/sessions.json").write_text(json.dumps({"00000000-0000-4000-8000-000000000001": {"name": "team-forge-docs", "machine": "a"}, "00000000-0000-4000-8000-000000000002": {"name": "team-loft-main", "machine": "a"},
                                                         "00000000-0000-4000-8000-000000000003": {"name": "team-forge-main", "machine": "a"}}))
    if _wts._fleet_names is None: _wts._fleet_names = lambda: {"a": "testbox"}
    ls = _wts._sessions_listing("").split("\n"); rowof = lambda n: next((x for x in ls if x.startswith(f"- {n} — ")), "")
    check("S3-b: the sessions tool says front agent of the forge, and keeper of the loft, for an agent marked on another project than its best role; a plain agent reads as before",
          rowof("team-forge-docs").endswith(" · front agent of projects/forge, and keeper of projects/loft") and rowof("team-forge-main").endswith(" · front agent of projects/forge"), [x for x in ls if x.startswith("- ")])
    write_record({F: forge("team-forge-docs")})
    ls = _wts._sessions_listing("").split("\n")
    check("S3-b: the sessions tool keeps its one-project wording when the agent keeps the project its best role is on (front agent and keeper of the forge)",
          next((x for x in ls if x.startswith("- team-forge-docs — ")), "").endswith(" · front agent and keeper of projects/forge"), [x for x in ls if x.startswith("- ")])
    write_record({F: forge("team-forge-docs"), L: entry("projects/loft", name="team-loft", agents={"team-loft-main": agent(True, "talks"), "team-forge-docs": agent(True, "also keeps the loft docs", keeper=True)})})
    ls = _wts._sessions_listing("").split("\n")
    check("S4-d: an agent that keeps two projects, its best role's own among them, is said as the keeper of both (none is left out)",
          next((x for x in ls if x.startswith("- team-forge-docs — ")), "").endswith(" · front agent and keeper of projects/forge and projects/loft"), [x for x in ls if x.startswith("- ")])
    write_record({})
    # S3-c: the entry made from a marked page, and the name check, read the page's name line (the line the mark took the place of), never the marked agent
    from stackshot.projects import project_verbs as pv
    orow = prj.registry_raw()["projects/orchard"]
    check("S3-c: a page that marks an agent in its own `keeper:` line has role mark, the marked agent as its session and its name line beside it",
          orow["role"] == "mark" and orow["session"] == "team-orchard-docs" and orow["name_line"] == "team-orchard", orow)
    ent_o = pv.derive_entry(ids["projects/orchard"], "projects/orchard", orow, prj.registry_raw(), None, "2026-11-01T00:00:00Z")
    check("S3-c: derive_entry names the project by the page's name line, not by the marked agent", ent_o.get("name") == "team-orchard", ent_o)
    ctx = pv.Ctx(json.loads(REC.read_text()) if REC.exists() else {}, {}, "2026-11-01T00:00:00Z", "")
    nt = pv._name_taken(ctx, "team-orchard", ids["projects/loft"]); nt2 = pv._name_taken(ctx, "team-orchard-docs", ids["projects/loft"])
    check("S3-c: the name check treats a marked page's name line as taken by that page, and the marked agent's name as no name line",
          "name line of projects/orchard" in nt and nt2 == "", (nt, nt2))

    # ---- 16. the page debt of a sub-page that is a project of its own with a marked keeper goes to that keeper, never to the keeper of the project above it
    SUB = "prj_" + "5c2d" + "8e14"
    write_record({F: forge("team-forge-docs"), SUB: entry("projects/forge/sub", agents={"team-sub-keeper": agent(False, "handles outside events for this page", keeper=True)})})
    subs = ("projects/forge/sub", "projects/forge/sub/deep")
    check("a sub-page's own keeper changes its item: no page debt for anyone", all(telling.pilot_charge(k, "team-sub-keeper") == ("", "") for k in subs), [telling.pilot_charge(k, "team-sub-keeper") for k in subs])
    check("another session changes it: the debt is the sub-page keeper's, and the writer owes it first as on any project", all(telling.pilot_charge(k, "someone") == ("team-sub-keeper", "name") for k in subs), [telling.pilot_charge(k, "someone") for k in subs])
    sent16 = []
    pdebt._telling.pilot_relay_many = lambda keeper, rows, head="": (sent16.append(keeper) or ["n1"]); pdebt._routing.rule = lambda nid, how, **kw: None
    pdebt.page_debt_forget = lambda *a, **k: None
    try:
        to16 = pdebt.page_debt_fallback("projects/forge/sub", {}, [("a1", "changed", "someone")], "the call failed", 0.0)
    finally:
        pdebt._telling.pilot_relay_many, pdebt._routing.rule, pdebt.page_debt_forget = _relay, _rule, _forget
    check("page debt fallback of that sub-page: its own keeper, not the mark of the project above", (to16, sent16) == ("team-sub-keeper", ["team-sub-keeper"]), (to16, sent16))
    check("the project above keeps its own debts", telling.pilot_charge("projects/forge", "someone") == (telling._hooks().session_id("team-forge-docs"), "name"), telling.pilot_charge("projects/forge", "someone"))
    write_record({})
    return ran, fails



# ================================================================ part keeper_verbs
def part_keeper_verbs():
    import hashlib, json, logging, os, pathlib, re, shutil, subprocess, sys
    import _scratch, _instance, _stored_roles
    tmp, T = _boot("keeperverbs-")
    BRAIN = T / "brain"
    page = _pages(T)
    def text(rel): return (BRAIN / (rel + ".md")).read_text(encoding="utf-8")

    # Neutral fixtures. forge: a split project (agents, a builder, no mark); hollow: a project with no agent yet; ember: a mark held by the page's own `keeper:` line; solo: a one-session project;
    # nobuild: a front agent and a background agent that builds nothing; old: a retired project; wide: two front agents and a builder, for the rename and retire rules.
    page("projects/forge.md", "type: project\ntitle: Forge\ndisplay-name: team-forge\nagents:\n  team-forge-main: talks\n  team-forge-docs: keeps the docs\n  background:\n    team-forge-audit: reviews\n    team-forge-builder: builds and merges\nstatus: active")
    page("projects/forge/sub.md", "type: note\ntitle: Forge sub")
    page("projects/hollow.md", "type: project\ntitle: Hollow\ndisplay-name: team-hollow\nstatus: active")
    page("projects/ember.md", "type: project\ntitle: Ember\ndisplay-name: team-ember\nkeeper: team-ember-main\nagents:\n  team-ember-main: talks\n  team-ember-docs: keeps the docs\n  background:\n    team-ember-builder: builds\nstatus: active")
    page("projects/solo.md", "type: project\ntitle: Solo\ndisplay-name: lone-session\nstatus: active")
    page("projects/nobuild.md", "type: project\ntitle: Nobuild\ndisplay-name: team-nobuild\nagents:\n  team-nobuild-main: talks\n  background:\n    team-nobuild-watch: watches the weather\nstatus: active")
    page("projects/old.md", "type: project\ntitle: Old\ndisplay-name: team-old\nagents:\n  team-old-main: talks\nstatus: archived")
    page("projects/wide.md", "type: project\ntitle: Wide\ndisplay-name: team-wide\nagents:\n  team-wide-front: talks\n  team-wide-main: also talks\n  background:\n    team-wide-builder: builds and merges\nstatus: active")
    page("projects/ember2.md", "type: project\ntitle: Ember two\ndisplay-name: team-ember2\nkeeper: team-ember2-main\nagents:\n  team-ember2-main: talks\n  team-ember2-docs: keeps the docs\nstatus: active")
    page("projects/loner.md", "type: project\ntitle: Loner\ndisplay-name: lone-two\nstatus: active")
    page("projects/loner2.md", "type: project\ntitle: Loner two\ndisplay-name: lone-three\nstatus: active")
    page("projects/nameless.md", "type: project\ntitle: Nameless\nstatus: active")
    page("projects/old3.md", "type: project\ntitle: Old three\ndisplay-name: team-old3\nstatus: archived")
    page("projects/gone.md", "type: project\ntitle: Gone\ndisplay-name: team-gone\nagents:\n  team-gone-main: talks\n  team-gone-docs: docs\nstatus: active")
    # sub-pages for the `page_keeper` verb: forge/p1..p9 (p1 and p2 are kept by an `agent:` line, the others name nobody), pages under two more projects, a sub-page that has a name line of its own, one with a `keeper:` line of
    # its own, a page that reaches the forge only through a `hub:` line, and a page under a retired project
    for i in range(1, 10): page(f"projects/forge/p{i}.md", "type: note\ntitle: Forge page " + str(i) + ("\nagent: team-forge-audit" if i < 3 else ""))
    page("projects/forge/sub/deep.md", "type: note\ntitle: Forge deep")
    page("projects/forge/named.md", "type: note\ntitle: Forge named\ndisplay-name: team-forge-named")
    page("projects/forge/own.md", "type: note\ntitle: Forge own\nkeeper: team-own-x\nagents:\n  team-own-x: talks")
    page("projects/hubby.md", "type: note\ntitle: Hubby\nhub: projects/forge")
    page("projects/wide/w1.md", "type: note\ntitle: Wide one"); page("projects/wide/w2.md", "type: note\ntitle: Wide two")
    page("projects/gone/g1.md", "type: note\ntitle: Gone one")
    page("projects/old/o1.md", "type: note\ntitle: Old one")

    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    ran, fails, check = _checker()
    REC = T / "store/project-record.json"
    def recfile(): return json.loads(REC.read_text()) if REC.exists() else {}
    def recsha(): return hashlib.sha256(REC.read_bytes()).hexdigest() if REC.exists() else ""
    def tool(script, *args):
        r = subprocess.run([sys.executable, f"{STACK}/{script}"] + list(args), capture_output=True, text=True, env=os.environ, cwd=str(T))
        return r.returncode, r.stdout, r.stderr

    from stackshot.projects import pages as p; from stackshot.projects import projects as prj; from stackshot.projects import project_registry as pr; from stackshot.projects import project_verbs as pv
    _stored_roles.follow(p, T / "store", T / "brain")
    from stackshot.projects import keeper as kp; from stackshot.router import page_debt; from stackshot.anchors import anchors; from stackshot.tools import registry_report as rr
    from stackshot.core import config as cfg
    p.cmd_registry(quiet=True)
    IO = page_debt.PlainIO()
    def R(): return prj.registry()
    def reg(): return json.loads((T / "store/projects.json").read_text())["pages"]
    ids = {k: e["id"] for k, e in reg().items()}
    LONER, LONER2, OLD3 = (ids[f"projects/{k}"] for k in ("loner", "loner2", "old3"))
    FORGE, HOLLOW, EMBER, SOLO, NOBUILD, OLD, WIDE, GONE, EMBER2 = (ids[f"projects/{k}"] for k in ("forge", "hollow", "ember", "solo", "nobuild", "old", "wide", "gone", "ember2"))
    def ents(): return pr.entries()
    def flags(pid): return [n for n, a in ((ents().get(pid) or {}).get("agents") or {}).items() if a.get("keeper") is True]
    def refresh(): p.cmd_registry(quiet=True)
    def fields_of(key): refresh(); r = R()[key]; return r["keeper_agent"], r["keeper_source"]
    def mirror_lines(rel): return [x for x in text(rel).split("\n") if x.startswith("keeper")]

    # ---- 0. with no mark anywhere, nothing the verbs have not touched changes: every project answers as before
    A0 = {k: fields_of(k) for k in ("projects/forge", "projects/hollow", "projects/solo", "projects/nobuild", "projects/old", "projects/wide", "projects/gone")}
    check("no mark: the derived keepers are the builder or the -main agent, a name line keeps no one, and a retired project has none",
          A0["projects/forge"] == ("team-forge-builder", "derived") and A0["projects/nobuild"] == ("team-nobuild-main", "derived") and A0["projects/solo"] == ("", "") and A0["projects/gone"] == ("team-gone-main", "derived") and A0["projects/old"] == ("", "")
          and A0["projects/wide"] == ("team-wide-builder", "derived") and fields_of("projects/ember") == ("team-ember-main", "mark"), A0)
    check("no mark: no entry of the record flags a keeper", not any(flags(pid) for pid in ents()))

    # ---- 1. agent_add marks the first agent
    r = pv.agent_add("projects/hollow", "team-hollow-main", True, "talks to the user", io=IO, by="lone-session")
    check("agent_add: the first agent of a project with none is marked (the flag on its entry, the answer says so)", flags(HOLLOW) == ["team-hollow-main"] and r.get("keeper_marked") == "team-hollow-main" and ents()[HOLLOW]["agents"]["team-hollow-main"]["keeper"] is True, (r, ents()[HOLLOW]))
    check("... the registry reads it as the mark and the page mirror carries no keeper line (the mirror writes three lines only)", fields_of("projects/hollow") == ("team-hollow-main", "mark") and mirror_lines("projects/hollow") == [] and "team-hollow-main" not in text("projects/hollow"), (fields_of("projects/hollow"), text("projects/hollow")))
    r = pv.agent_add("projects/hollow", "team-hollow-docs", True, "keeps the docs", io=IO, by="lone-session")
    r2 = pv.agent_add("projects/hollow", "team-hollow-builder", False, "builds and merges", io=IO, by="lone-session")
    check("agent_add: a later agent, front or background, is not marked and the first stays the mark", flags(HOLLOW) == ["team-hollow-main"] and "keeper_marked" not in r and "keeper_marked" not in r2, (flags(HOLLOW), r, r2))
    r = pv.agent_add("projects/hollow", "team-hollow-main", True, "talks to the user", io=IO, by="lone-session")
    check("agent_add: the same agent again changes nothing and marks nothing more", r["changed"] is False and flags(HOLLOW) == ["team-hollow-main"], r)
    r = pv.agent_add("projects/forge", "team-forge-extra", True, "one more", io=IO, by="lone-session")
    check("agent_add: a project that lists agents and has no mark does not get one on a later agent (no mark appears from adding)", flags(FORGE) == [] and "keeper_marked" not in r and fields_of("projects/forge") == ("team-forge-builder", "derived"), (flags(FORGE), r))
    r = pv.agent_add("projects/ember", "team-ember-extra", False, "extra", io=IO, by="lone-session")
    check("agent_add: a project whose page holds the mark never gets a second one", flags(EMBER) == [] and fields_of("projects/ember") == ("team-ember-main", "mark") and "keeper_marked" not in r, (flags(EMBER), r))
    r = pv.agent_add("projects/solo", "lone-session", True, "the one session", io=IO, by="lone-session")
    check("agent_add: the one session of a one-session project listed as its first agent is marked", flags(SOLO) == ["lone-session"] and fields_of("projects/solo") == ("lone-session", "mark"), (flags(SOLO), r))
    r = pv.agent_add("projects/hollow", "team-hollow-other", True, "dry", io=IO, dry=True)
    check("agent_add, dry run: a first agent would be marked in the answer and nothing is written", r["dry"] is True and "team-hollow-other" not in (ents()[HOLLOW]["agents"]), r)

    # ---- 2. agent_rename: the mark follows the new name
    r = pv.agent_rename("projects/hollow", "team-hollow-main", "team-hollow-lead", io=IO, by="lone-session")
    check("agent_rename of the marked agent: the flag is on the new name, on no other, and the answer says where it went", flags(HOLLOW) == ["team-hollow-lead"] and r["keeper"] == {"from": "team-hollow-main", "to": "team-hollow-lead"}, (flags(HOLLOW), r.get("keeper")))
    check("... the registry's keeper is the new name, source mark", fields_of("projects/hollow") == ("team-hollow-lead", "mark"), (fields_of("projects/hollow"), ents()[HOLLOW]))
    r = pv.agent_rename("projects/hollow", "team-hollow-docs", "team-hollow-notes", io=IO, by="lone-session")
    check("agent_rename of an agent that is not marked: the mark stays where it was and the answer names no keeper move", flags(HOLLOW) == ["team-hollow-lead"] and "keeper" not in r, (flags(HOLLOW), r))
    r = pv.agent_rename("projects/ember", "team-ember-main", "team-ember-lead", io=IO, by="lone-session")
    check("agent_rename of the agent only the page marks: the record gets the flag on the new name (the record wins; the page's own line still names the old name and is for whoever edits the page to change)",
          flags(EMBER) == ["team-ember-lead"] and r["keeper"]["to"] == "team-ember-lead" and fields_of("projects/ember") == ("team-ember-lead", "mark"), (flags(EMBER), r.get("keeper"), fields_of("projects/ember")))
    r = pv.agent_rename("projects/forge", "team-forge-audit", "team-forge-review", io=IO, by="lone-session")
    check("agent_rename in a project with no mark: no mark appears", flags(FORGE) == [] and "keeper" not in r, (flags(FORGE), r))

    # ---- 3. agent_retire: the mark moves to the builder, else the -main agent, else clears
    for ag in ("team-wide-front", "team-wide-main"):         # a record entry first (the first verb on the project makes it), then a mark on a front agent
        pass
    pv.keeper("projects/wide", "team-wide-front", apply=True, io=IO, by="lone-session", run_dir=T / "undo-wide")
    check("setup: the wide project's mark is on its first front agent", flags(WIDE) == ["team-wide-front"], flags(WIDE))
    r = pv.agent_retire("projects/wide", "team-wide-main", io=IO, by="lone-session")
    check("agent_retire of an agent that is not the marked one: the mark stays", flags(WIDE) == ["team-wide-front"] and "keeper" not in r, (flags(WIDE), r))
    pv.agent_add("projects/wide", "team-wide-main", True, "also talks", io=IO, by="lone-session")
    r = pv.agent_retire("projects/wide", "team-wide-front", io=IO, by="lone-session")
    check("agent_retire of the marked agent: the mark goes to the project's builder (before its -main agent)", flags(WIDE) == ["team-wide-builder"] and r["keeper"] == {"from": "team-wide-front", "to": "team-wide-builder"} and "warning" not in r, (flags(WIDE), r.get("keeper"), r.get("warning")))
    check("... never left naming the retired agent: the registry's keeper is the builder, source mark, and no problem line", fields_of("projects/wide") == ("team-wide-builder", "mark") and "keeper_problems" not in R()["projects/wide"], R()["projects/wide"])
    pv.keeper("projects/gone", "team-gone-docs", apply=True, io=IO, by="lone-session", run_dir=T / "undo-gone")
    r = pv.agent_retire("projects/gone", "team-gone-docs", io=IO, by="lone-session")
    check("agent_retire of the marked agent in a project with no builder: the mark goes to its -main agent", flags(GONE) == ["team-gone-main"] and r["keeper"]["to"] == "team-gone-main", (flags(GONE), r.get("keeper")))
    pv.keeper("projects/nobuild", "team-nobuild-watch", apply=True, io=IO, by="lone-session", run_dir=T / "undo-nobuild")
    r = pv.agent_retire("projects/nobuild", "team-nobuild-main", io=IO, by="lone-session")
    check("agent_retire of an unmarked agent: the mark stays (the background agent that watches is the mark)", flags(NOBUILD) == ["team-nobuild-watch"] and "keeper" not in r, (flags(NOBUILD), r))
    pv.keeper("projects/nobuild", "team-nobuild-watch", apply=True, io=IO, by="lone-session", run_dir=T / "undo-nobuild")
    pv.agent_add("projects/nobuild", "team-nobuild-main", True, "talks", io=IO, by="lone-session")
    pv.keeper("projects/nobuild", "team-nobuild-main", apply=True, io=IO, by="lone-session", run_dir=T / "undo-nobuild")
    r = pv.agent_retire("projects/nobuild", "team-nobuild-main", io=IO, by="lone-session")
    check("agent_retire of the marked agent with no builder and no front agent left: the mark is cleared and a problem line says so (the answer's warning and its keeper)",
          flags(NOBUILD) == [] and r["keeper"]["to"] == "" and "no agent is left to take the mark" in r["keeper"]["problem"] and "no agent is left" in r["warning"], (flags(NOBUILD), r.get("keeper"), r.get("warning")))
    check("... the record then names no retired agent: no flag on the map and the retired agent is no agent of the project", all("keeper" not in a for a in ents()[NOBUILD]["agents"].values()) and "team-nobuild-main" not in ents()[NOBUILD]["agents"], ents()[NOBUILD])
    r = pv.agent_retire("projects/hollow", "team-hollow-lead", io=IO, by="lone-session", dry=True)
    check("agent_retire, dry run: the answer says where the mark would go and the record is untouched", flags(HOLLOW) == ["team-hollow-lead"] and r["keeper"]["to"] == "team-hollow-builder" and r["dry"] is True, (flags(HOLLOW), r.get("keeper")))
    r = pv.agent_retire("projects/hollow", "team-hollow-lead", io=IO, by="lone-session")
    check("agent_retire: with a background builder and a notes agent left the mark goes to the builder", flags(HOLLOW) == ["team-hollow-builder"], (flags(HOLLOW), r.get("keeper")))
    r = pv.agent_retire("projects/hollow", "team-hollow-nobody", io=IO, by="lone-session")
    check("agent_retire of a name that is not listed changes nothing and moves no mark", r["result"] == "not listed" and flags(HOLLOW) == ["team-hollow-builder"], r)

    # ---- 3b. the answer names the session that stops being the keeper, and what it loses
    r = pv.agent_add("projects/loner", "lone-two-main", True, "talks to the user", io=IO, by="lone-session", dry=True)
    W = r.get("warning", "")
    check("agent_add, dry run, first agent of a project with only a name line: it would be marked, the lines print its roles.json entry, and no one is said to lose a keeper standing (a name line kept no one)",
          r["dry"] is True and flags(LONER) == [] and "stops being the keeper" not in (r.get("warning") or "") and r["lines"][0] == f"keeper of {LONER}: none -> lone-two-main (the mark)"
          and any(x.startswith("roles.json: lone-two-main: None -> ") and "'keeper': True" in x for x in r["lines"]), (r.get("warning"), r.get("lines")))
    r = pv.agent_add("projects/loner", "lone-two-main", True, "talks to the user", io=IO, by="lone-session")
    check("agent_add, applied: the first agent is marked and the `lines` print the new keeper's roles.json entry",
          flags(LONER) == ["lone-two-main"] and r["lines"][0] == f"keeper of {LONER}: none -> lone-two-main (the mark)" and any(x.startswith("roles.json: lone-two-main: None -> ") and "'keeper': True" in x for x in r["lines"]), (r.get("warning"), r["lines"]))
    r = pv.agent_add("projects/loner2", "lone-three-builder", False, "builds and merges", io=IO, by="lone-session")
    check("agent_add, a first agent that is a background agent: it is marked, with no demotion words", flags(LONER2) == ["lone-three-builder"] and "stops being the keeper" not in (r.get("warning") or ""), r.get("warning"))
    r = pv.agent_add("projects/loner", "lone-two-docs", True, "keeps the docs", io=IO, by="lone-session")
    check("agent_add, a later agent: no keeper words in the answer", "warning" not in r and "lines" not in r and "keeper_marked" not in r, r)
    r = pv.agent_add("projects/solo", "lone-session", True, "the one session", io=IO, by="lone-session")
    check("agent_add, the first agent is the name-line session itself (already listed, nothing changes): no demotion words", "stops being the keeper" not in r.get("warning", ""), r.get("warning"))
    r = pv.agent_retire("projects/loner", "lone-two-main", io=IO, by="lone-session")
    check("agent_retire of the marked agent: the answer says where the mark goes and prints the roles.json entries that move",
          r["keeper"]["to"] in ("lone-two-docs",) and r["lines"][0].startswith(f"keeper of {LONER}: lone-two-main (the mark) -> lone-two-docs (the mark)") and any(x.startswith("roles.json: ") for x in r["lines"][1:]), (r.get("keeper"), r.get("lines")))
    r = pv.agent_retire("projects/loner2", "lone-three-builder", io=IO, by="lone-session")
    check("agent_retire of the only marked agent of a project with a name line: the project has no keeper agent until one is listed and marked (a name line keeps no one)",
          r["keeper"]["to"] == "" and "the project has no keeper agent until one is listed and marked" in r["keeper"]["problem"] and "is its keeper again" not in r["keeper"]["problem"]
          and r["lines"][0] == f"keeper of {LONER2}: lone-three-builder (the mark) -> none", (r.get("keeper"), r.get("lines"), r.get("warning")))
    pv.agent_add("projects/nameless", "team-nameless-main", True, "talks", io=IO, by="lone-session")
    r = pv.agent_retire("projects/nameless", "team-nameless-main", io=IO, by="lone-session")
    check("... and a project with no name line says it has no keeper agent, as before", r["keeper"]["to"] == "" and "the project has no keeper agent until one is listed and marked" in r["keeper"]["problem"] and "is its keeper again" not in r["keeper"]["problem"], r.get("keeper"))

    # a retired project: the verbs change the agent list and leave the mark alone, with the `keeper` verb's line
    RETIRED_LINE = "is a retired project: its keeper is not moved (reopen it first)"
    r = pv.agent_add("projects/old3", "team-old3-main", True, "talks", io=IO, by="lone-session")
    check("agent_add on a retired project's first agent: listed, not marked, and the answer carries the keeper verb's refusal line", flags(OLD3) == [] and "team-old3-main" in ents()[OLD3]["agents"] and RETIRED_LINE in r.get("warning", "") and "keeper_marked" not in r, (flags(OLD3), r.get("warning")))
    pv.agent_add("projects/old", "team-old-docs", True, "keeps the docs", io=IO, by="lone-session")
    d = recfile(); d["projects"][OLD]["agents"]["team-old-main"]["keeper"] = True; REC.write_text(json.dumps(d), encoding="utf-8"); pr._CACHE["sig"] = None
    r = pv.agent_rename("projects/old", "team-old-main", "team-old-lead", io=IO, by="lone-session")
    check("agent_rename of the marked agent of a retired project: renamed, no mark move reported, the answer carries the refusal line", "team-old-lead" in ents()[OLD]["agents"] and "keeper" not in r and RETIRED_LINE in r.get("warning", ""), (r.get("keeper"), r.get("warning")))
    r = pv.agent_retire("projects/old", "team-old-lead", io=IO, by="lone-session")
    check("agent_retire of the marked agent of a retired project: the agent leaves, no successor is marked, the answer carries the refusal line",
          "team-old-lead" not in ents()[OLD]["agents"] and flags(OLD) == [] and "keeper" not in r and "lines" not in r and RETIRED_LINE in r.get("warning", ""), (flags(OLD), r.get("keeper"), r.get("warning")))
    r = pv.agent_retire("projects/old", "team-old-docs", io=IO, by="lone-session")
    check("agent_retire of an agent that is not the marked one in a retired project: no refusal line", RETIRED_LINE not in r.get("warning", ""), r.get("warning"))

    # ---- 4. the keeper verb
    before = recsha()
    r = pv.keeper("projects/forge", "team-forge-main", io=IO, by="lone-session")
    check("keeper: a dry run by default writes nothing (the record file is the same bytes, no undo file)", recsha() == before and r["dry"] is True and r["undo"] is None and flags(FORGE) == [], (r, flags(FORGE)))
    check("... it names the old keeper (derived: the builder), the new mark and the sessions whose roles move",
          r["old"] == "" and r["new"] == "team-forge-main" and any(m["session"] == "team-forge-main" and m["to"] and m["to"].get("keeper") is True for m in r["roles"]) and any("team-forge-builder" in x or "team-forge-main" in x for x in r["lines"])
          and r["lines"][0].startswith("dry run:") and "nothing written (add --apply)" in r["lines"][-1], (r["old"], r["new"], r["roles"], r["lines"]))
    undo_dir = T / "undo-forge"
    r = pv.keeper("projects/forge", "team-forge-main", apply=True, io=IO, by="lone-session", run_dir=undo_dir)
    check("keeper --apply: the flag is on the one agent and on no other, the answer names the undo file and it exists", flags(FORGE) == ["team-forge-main"] and r["changed"] is True and r["undo"] and pathlib.Path(r["undo"]).is_file(), (flags(FORGE), r.get("undo")))
    check("... the registry reads it as the mark; roles.json (file_roles) carries it", fields_of("projects/forge") == ("team-forge-main", "mark") and anchors.file_roles(R(), set())["team-forge-main"].get("keeper") is True, fields_of("projects/forge"))
    sha_after = recsha()
    u = pv.restore_undo(r["undo"], apply=False)
    check("... `restore --undo` is a dry run by default and says what it would do", u["dry"] is True and u["changed"] is True and recsha() == sha_after, u)
    u = pv.restore_undo(r["undo"], apply=True)
    check("... `restore --undo --apply` takes the change back: the record has no flag on the forge again", u["changed"] is True and flags(FORGE) == [] and fields_of("projects/forge") == ("team-forge-builder", "derived"), (u, flags(FORGE)))
    r = pv.keeper("projects/forge", "team-forge-docs", apply=True, io=IO, by="lone-session", run_dir=undo_dir)
    r = pv.keeper("projects/forge", "team-forge-builder", apply=True, io=IO, by="lone-session", run_dir=undo_dir)
    check("keeper: it moves the mark (never adds one): after two moves one agent carries the flag", flags(FORGE) == ["team-forge-builder"] and r["old"] == "team-forge-docs" and r["new"] == "team-forge-builder", (flags(FORGE), r["old"], r["new"]))
    r = pv.keeper("projects/forge", "team-forge-builder", io=IO, by="lone-session")
    check("keeper: an agent that is the mark already: nothing to change, no roles move", r["same"] is True and r["changed"] is False and r["roles"] == [], r)
    r = pv.keeper("projects/forge", "TEAM-FORGE-MAIN", io=IO, by="lone-session")
    check("keeper: the agent name is matched without case", r["new"] == "team-forge-main", r)
    for what, call, status in (("an agent the record does not list", lambda: pv.keeper("projects/forge", "team-forge-nobody", apply=True, io=IO, run_dir=undo_dir), 404),
                               ("a retired project", lambda: pv.keeper("projects/old", "team-old-main", apply=True, io=IO, run_dir=undo_dir), 409),
                               ("a sub-page's key", lambda: pv.keeper("projects/forge/sub", "team-forge-main", apply=True, io=IO, run_dir=undo_dir), 400),
                               ("a project nobody knows", lambda: pv.keeper("projects/nowhere", "team-forge-main", apply=True, io=IO, run_dir=undo_dir), 404)):
        sha0 = recsha()
        try:
            call(); got = None
        except pv.VerbError as e:
            got = e.status
        check(f"keeper: {what} is refused ({status}) and nothing is written", got == status and recsha() == sha0, (got, status))
    d = recfile(); ag = d["projects"][FORGE]["agents"]; ag["team-forge-main"]["keeper"] = True; REC.write_text(json.dumps(d), encoding="utf-8"); pr._CACHE["sig"] = None
    check("setup: a record with two flags reads one mark and a problem line", len(flags(FORGE)) == 2 and fields_of("projects/forge")[1] == "mark" and len(R()["projects/forge"]["keeper_problems"]) == 1, (flags(FORGE), R()["projects/forge"].get("keeper_problems")))
    r = pv.keeper("projects/forge", "team-forge-docs", apply=True, io=IO, by="lone-session", run_dir=undo_dir)
    check("keeper: a record with two flags comes out with exactly one, on the agent asked for", flags(FORGE) == ["team-forge-docs"] and "keeper_problems" not in (refresh() or R()["projects/forge"]), (flags(FORGE), R()["projects/forge"].get("keeper_problems")))
    d = recfile(); ag = d["projects"][FORGE]["agents"]
    for n in ag: ag[n].pop("keeper", None)
    ag["team-forge-main"]["keeper"] = True; ag["team-forge-docs"]["keeper"] = True; REC.write_text(json.dumps(d), encoding="utf-8"); pr._CACHE["sig"] = None
    r = pv.keeper("projects/forge", "team-forge-main", io=IO, by="lone-session")
    check("keeper, a record with two flags, asked for the agent that is the effective mark: the answer says it repairs two marks to one (kept X, cleared Y), not `X -> X`",
          r["lines"][0] == f"dry run: keeper of {FORGE}: repaired 2 marks to one (kept team-forge-main, cleared team-forge-docs)" and "-> team-forge-main (the mark)" not in r["lines"][0], r["lines"])
    r = pv.keeper("projects/forge", "team-forge-main", apply=True, io=IO, by="lone-session", run_dir=undo_dir)
    check("... applied: one flag is left, on the agent kept, and the line says so", flags(FORGE) == ["team-forge-main"] and r["lines"][0] == f"keeper of {FORGE}: repaired 2 marks to one (kept team-forge-main, cleared team-forge-docs)" and r["changed"] is True, (flags(FORGE), r["lines"]))
    # a malformed flag on ANOTHER agent (not true, not false) is no mark to the reader, and the verb still repairs it: asked for the agent that is the mark already, it must not answer `already the keeper`
    d = recfile(); ag = d["projects"][FORGE]["agents"]
    for n in ag: ag[n].pop("keeper", None)
    ag["team-forge-main"]["keeper"] = True; ag["team-forge-docs"]["keeper"] = "yes"; REC.write_text(json.dumps(d), encoding="utf-8"); pr._CACHE["sig"] = None
    r = pv.keeper("projects/forge", "team-forge-main", io=IO, by="lone-session")
    check("keeper, a malformed flag on another agent, asked for the agent that is the mark: not `already the keeper`; a dry run says it repairs the flag (kept X, cleared Y) and writes nothing",
          r["same"] is False and r["lines"][0] == f"dry run: keeper of {FORGE}: repaired 2 marks to one (kept team-forge-main, cleared team-forge-docs)" and recfile()["projects"][FORGE]["agents"]["team-forge-docs"]["keeper"] == "yes", r["lines"])
    r = pv.keeper("projects/forge", "team-forge-main", apply=True, io=IO, by="lone-session", run_dir=undo_dir)
    check("... applied: the malformed flag is gone, one flag is left on the mark, and the registry reads no problem line any more",
          flags(FORGE) == ["team-forge-main"] and "keeper" not in recfile()["projects"][FORGE]["agents"]["team-forge-docs"] and r["changed"] is True and "keeper_problems" not in (refresh() or R()["projects/forge"]), (flags(FORGE), r["lines"]))
    r = pv.keeper("projects/forge", "team-forge-main", apply=True, io=IO, by="lone-session", run_dir=undo_dir)
    check("... and a second ask is the plain `already the keeper`, nothing written", r["same"] is True and r["changed"] is False and r["lines"] == [f"team-forge-main is the keeper of {FORGE} already; nothing to change"], r["lines"])
    r = pv.keeper("projects/ember2", "team-ember2-docs", apply=True, io=IO, by="lone-session", run_dir=undo_dir)
    check("keeper: a project whose page names another agent in its own `keeper:` line gets the record's flag and a warning that the page line is for whoever edits the page to change (the record wins)",
          flags(EMBER2) == ["team-ember2-docs"] and "keeper:" in r.get("warning", "") and fields_of("projects/ember2") == ("team-ember2-docs", "mark") and r["old"] == "team-ember2-main", (flags(EMBER2), r.get("warning"), r["old"], fields_of("projects/ember2")))
    check("keeper: the page's mirror lines are not changed by a keeper move (the page keeps its own `keeper:` line and writes none)", "keeper: team-ember2-main" in text("projects/ember2") and "keeper: true" not in text("projects/ember2"), text("projects/ember2"))
    # the keeper verb writes the record only: a page whose mirrored lines drifted from the record (a mandate edited by hand) is left byte for byte as it is, and no timeline line is added to it
    FP = BRAIN / "projects/forge.md"; fp_orig = FP.read_bytes()
    FP.write_text(FP.read_text(encoding="utf-8").replace("keeps the docs", "keeps the docs and the notes", 1), encoding="utf-8"); fp_drift = FP.read_bytes()
    r = pv.keeper("projects/forge", "team-forge-builder", apply=True, io=IO, by="lone-session", run_dir=undo_dir)
    check("keeper --apply writes the record only: the drifted mirrored line on the page is not rewritten, no timeline line is added, and the answer's mirror says skipped",
          r["changed"] is True and flags(FORGE) == ["team-forge-builder"] and FP.read_bytes() == fp_drift and r["mirror"]["state"] == "skipped" and "record only" in r["mirror"]["note"], (r["mirror"], FP.read_text(encoding="utf-8")))
    r = pv.keeper("projects/forge", "team-forge-main", io=IO, by="lone-session")
    check("keeper, a dry run: the page is not touched and the mirror says skipped too", FP.read_bytes() == fp_drift and r["dry"] is True and r["mirror"]["state"] == "skipped", r["mirror"])
    rc, out, err = tool("stackshot/tools/project.py", "keeper", "projects/forge", "team-forge-docs", "--apply", "--run-dir", str(T / "undo-drift"))
    check("cli keeper --apply: the same, in a child process (the page's bytes are the drifted ones, the record has the mark)", rc == 0 and FP.read_bytes() == fp_drift and flags(FORGE) == ["team-forge-docs"], (rc, out, err))
    FP.write_bytes(fp_orig); pv.keeper("projects/forge", "team-forge-main", apply=True, io=IO, by="lone-session", run_dir=undo_dir)      # back to the mark the sections below read
    dbt =rr.keeper_debts(ents(), reg(), R())
    check("debts: that page line and the record's flag name different agents, which the check names as keeper-two-marks", [f["line"] for f in dbt if f["page"] == "projects/ember2"] == ["keeper-two-marks"], dbt)

    # ---- 5. the CLI
    sha0 = recsha()
    rc, out, err = tool("stackshot/tools/project.py", "keeper", "projects/wide", "team-wide-main")
    check("cli keeper: a dry run (no --apply): exit 0, says dry run, writes nothing", rc == 0 and "dry run" in out and recsha() == sha0, (rc, out, err))
    rc, out, err = tool("stackshot/tools/project.py", "--dry-run", "keeper", "projects/wide", "team-wide-main", "--apply")
    check("cli keeper: --apply with --dry-run contradict (exit 2)", rc == 2 and "contradict" in err and recsha() == sha0, (rc, err))
    rc, out, err = tool("stackshot/tools/project.py", "keeper", "projects/wide", "team-wide-nobody", "--apply")
    check("cli keeper: an agent the record does not list: exit 1, the 404 on stderr, nothing written", rc == 1 and "[404]" in err and recsha() == sha0, (rc, err))
    rc, out, err = tool("stackshot/tools/project.py", "keeper", "projects/wide", "team-wide-main", "--apply", "--run-dir", str(T / "undo-cli"))
    check("cli keeper --apply: exit 0, the record carries the flag, the undo command is printed", rc == 0 and flags(WIDE) == ["team-wide-main"] and "restore --undo" in out, (rc, out, err, flags(WIDE)))
    undo_file = re.search(r"--undo (\S+)", out).group(1)
    rc, out, err = tool("stackshot/tools/project.py", "restore", "--undo", undo_file, "--apply")
    check("cli: the printed undo command takes it back", rc == 0 and flags(WIDE) == ["team-wide-builder"], (rc, out, err, flags(WIDE)))

    # ---- 5b. page_keeper: a sub-page's own mark
    PK = [f"projects/forge/p{i}" for i in range(1, 10)]
    def pmarks(pid): return dict((ents().get(pid) or {}).get("page_keepers") or {})
    def brain_tree(): return {str(q): hashlib.sha256(q.read_bytes()).hexdigest() for q in sorted(BRAIN.rglob("*")) if q.is_file()}
    def status_of(call):
        try: call(); return None, ""
        except pv.VerbError as e: return e.status, e.message
    pv.agent_add("projects/hollow", "team-hollow-slack", True, "answers the chat app", surface="slack", io=IO, by="lone-session")     # an agent that is listed and is no sala session
    pv.keeper("projects/forge", "team-forge-builder", apply=True, io=IO, by="lone-session", run_dir=T / "undo-pk-setup")
    check("page_keeper setup: before any page mark the forge's pages answer by the project's keeper (an `agent:` line is not read) and the forge has no page marks",
          fields_of("projects/forge/p1") == ("team-forge-builder", "mark") and fields_of("projects/forge/p5") == ("team-forge-builder", "mark") and pmarks(FORGE) == {}, (fields_of("projects/forge/p1"), fields_of("projects/forge/p5"), pmarks(FORGE)))
    sha0, tree0 = recsha(), brain_tree(); pkdir = T / "undo-pk-dry"
    r = pv.page_keeper(PK, "team-forge-docs", io=IO, by="lone-session", run_dir=pkdir)
    check("page_keeper: a dry run (the default) writes nothing: the record is the same bytes, no undo file or folder, no page is touched", recsha() == sha0 and brain_tree() == tree0 and r["dry"] is True and r["undo"] is None and not pkdir.exists() and pmarks(FORGE) == {}, (r, pmarks(FORGE)))
    check("... it names, for each of the nine pages, the keeper before and after, and says `dry run` and `nothing written (add --apply)`",
          len(r["pages"]) == 9 and all(x["new"] == "team-forge-docs" and x["new_source"] == "mark" and x["same"] is False for x in r["pages"]) and r["pages"][0]["old"] == "team-forge-builder" and r["pages"][0]["old_source"] == "mark"
          and r["pages"][4]["old"] == "team-forge-builder" and r["lines"][0] == f"dry run: keeper of {PK[0]}: team-forge-builder (the mark) -> team-forge-docs (the mark)" and r["lines"][-1] == "nothing written (add --apply)" and r["same"] is False, (r["lines"], r["pages"][:2]))
    r = pv.page_keeper(PK, "team-forge-docs", apply=True, io=IO, by="lone-session", run_dir=T / "undo-pk")
    check("page_keeper --apply: nine pages marked in one write, on the one entry that holds them; the answer names the undo file and it exists",
          r["changed"] is True and r["dry"] is False and pmarks(FORGE) == {k: "team-forge-docs" for k in PK} and r["undo"] and pathlib.Path(r["undo"]).is_file() and [x["project"] for x in r["projects"]] == [FORGE], (r.get("undo"), pmarks(FORGE)))
    check("... the record only: no page is written (the bytes of every page are the same) and the mirror answers skipped", brain_tree() == tree0 and r["mirror"]["state"] == "skipped" and "record only" in r["mirror"]["note"], r["mirror"])
    check("... a reader answers the new mark for each page (keeper.fields, the registry row and keeper.names_of): the agent, source mark, page_mark true",
          all(fields_of(k) == ("team-forge-docs", "mark") and kp.fields(k, R()) == {"keeper_agent": "team-forge-docs", "keeper_source": "mark"} and "team-forge-docs" in kp.names_of(R()[k]) and R()[k]["page_mark"] is True for k in PK), [fields_of(k) for k in PK])
    check("... and the pages the call did not name are as they were (the project's own mark, a page that is not marked)", fields_of("projects/forge") == ("team-forge-builder", "mark") and fields_of("projects/forge/sub") == ("team-forge-builder", "mark") and "page_mark" not in R()["projects/forge/sub"], (fields_of("projects/forge"), fields_of("projects/forge/sub")))
    sha_applied = recsha()
    u = pv.restore_undo(r["undo"], apply=True)
    check("... `restore --undo --apply` takes it back: the record is the same bytes as before the call, and the pages answer as they did", u["changed"] is True and recsha() == sha0 and pmarks(FORGE) == {} and fields_of(PK[0]) == ("team-forge-builder", "mark") and fields_of(PK[4]) == ("team-forge-builder", "mark"), (u, pmarks(FORGE)))
    r = pv.page_keeper(PK, "TEAM-FORGE-DOCS", apply=True, io=IO, by="lone-session", run_dir=T / "undo-pk")
    check("page_keeper: the agent name is matched without case and written as it is listed", pmarks(FORGE) == {k: "team-forge-docs" for k in PK} and r["name"] == "team-forge-docs" and recsha() == sha_applied, (pmarks(FORGE), r["name"]))

    # the same mark again changes nothing; a call that is part change, part the same
    sha1 = recsha(); nodir = T / "undo-pk-same"
    r = pv.page_keeper([PK[0], PK[1]], "team-forge-docs", apply=True, io=IO, by="lone-session", run_dir=nodir)
    check("page_keeper: pages that have the mark already change nothing: no write (same bytes), no undo file, every page says same, and the lines say so",
          r["changed"] is False and r["same"] is True and r["undo"] is None and recsha() == sha1 and not nodir.exists() and all(x["same"] for x in r["pages"])
          and r["lines"] == [f"{PK[0]}: team-forge-docs is its keeper mark already; nothing to change", f"{PK[1]}: team-forge-docs is its keeper mark already; nothing to change"], (r["lines"], r["changed"]))
    r = pv.page_keeper([PK[0], "projects/forge/sub/deep"], "team-forge-docs", apply=True, io=IO, by="lone-session", run_dir=T / "undo-pk-part")
    check("... a call with one page that has the mark and one that has not: the one is `same`, the other is marked, and only the other moves",
          r["changed"] is True and [x["same"] for x in r["pages"]] == [True, False] and pmarks(FORGE)["projects/forge/sub/deep"] == "team-forge-docs" and fields_of("projects/forge/sub/deep") == ("team-forge-docs", "mark"), (r["pages"], pmarks(FORGE)))
    pv.page_keeper(["projects/forge/sub/deep"], "", apply=True, io=IO, by="lone-session", run_dir=T / "undo-pk-part")

    # pages under different projects: each mark is held on the entry of its own project, and the change is one write
    mixed = [PK[0], "projects/wide/w1", "projects/gone/g1", "projects/wide/w2"]
    sha2 = recsha()
    r = pv.page_keeper(mixed, "team-forge-main", apply=True, io=IO, by="lone-session", run_dir=T / "undo-pk-mixed")
    check("page_keeper, pages under different projects: each mark is on the entry of the project above its page, all in one write",
          pmarks(WIDE) == {"projects/wide/w1": "team-forge-main", "projects/wide/w2": "team-forge-main"} and pmarks(GONE) == {"projects/gone/g1": "team-forge-main"} and pmarks(FORGE)[PK[0]] == "team-forge-main"
          and sorted(x["project"] for x in r["projects"]) == sorted([FORGE, WIDE, GONE]) and [x["project"] for x in r["pages"]] == [FORGE, WIDE, GONE, WIDE], (pmarks(WIDE), pmarks(GONE), r["projects"]))
    check("... an agent of another project keeps the page (a cross-project keeper) and every page reads it as its mark", all(fields_of(k) == ("team-forge-main", "mark") for k in (PK[0], "projects/wide/w1", "projects/gone/g1")), [fields_of(k) for k in mixed])
    umeta = json.loads(pathlib.Path(r["undo"]).read_text(encoding="utf-8"))
    check("... the undo file of a call that moves several entries is a whole-record one (mode record, no single project)", (umeta.get("mode"), umeta.get("project")) == ("record", ""), umeta.get("mode"))
    u = pv.restore_undo(r["undo"], apply=True)
    check("... one undo file takes the three entries back whole: the record is the same bytes as before the call", u["changed"] is True and recsha() == sha2 and pmarks(WIDE) == {} and pmarks(GONE) == {} and pmarks(FORGE)[PK[1]] == "team-forge-docs", (u, pmarks(WIDE)))

    # one bad key refuses the whole call and nothing is written (the good keys before and after it too)
    # the sub-page with a `keeper:` line of its own has the named agent in the record, so the line is read
    OWN_PID = "prj_" + "0a1b2c3d"
    pr.update(lambda e: e.update({OWN_PID: {"page": "projects/forge/own", "status": "active", "agents": {"team-own-x": {"role": "front", "mandate_line": "talks"}}}})); refresh()
    for n, (what, keys, agent_, status, word) in enumerate((
            ("a key that is no page", [PK[2], "projects/forge/nowhere", PK[3]], "team-forge-main", 404, "projects/forge/nowhere"),
            ("a project nobody knows", [PK[2], "projects/nowhere/x"], "team-forge-main", 404, "projects/nowhere/x"),
            ("a project's own page (top level), which names `keeper`", [PK[2], "projects/wide"], "team-forge-main", 400, "`keeper`"),
            ("a page with a `keeper:` line of its own", [PK[2], "projects/forge/own"], "team-forge-main", 400, "projects/forge/own has a `keeper:` line of its own, which rules; edit the page"),
            ("a page that reaches the forge only through a `hub:` line", [PK[2], "projects/hubby"], "team-forge-main", 400, "hub:"),
            ("a page of a retired project", [PK[2], "projects/old/o1"], "team-forge-main", 409, "retired project"),
            ("an agent no project lists", [PK[2], PK[3]], "team-forge-nobody", 404, "team-forge-nobody"),
            ("an agent that is no sala session", [PK[2], PK[3]], "team-hollow-slack", 400, "not a sala session"),
            ("no key at all", [], "team-forge-main", 400, "at least one"),
            ("an agent that is no text", [PK[2]], None, 400, "agent ="))):
        sha_b, tree_b, bad_dir = recsha(), brain_tree(), T / f"undo-pk-bad-{n}"
        st, msg = status_of(lambda: pv.page_keeper(keys, agent_, apply=True, io=IO, run_dir=bad_dir))
        check(f"page_keeper: {what} is refused ({status}), naming it, and nothing is written (no key of the call is marked, no undo file)", st == status and word in msg and recsha() == sha_b and brain_tree() == tree_b and not bad_dir.exists(), (st, msg))
    st, msg = status_of(lambda: pv.page_keeper([PK[2], "projects/nowhere/x"], "team-forge-main", io=IO))
    check("... a dry run refuses a bad key just as an apply does", st == 404, (st, msg))
    st, msg = status_of(lambda: pv.page_keeper([PK[2]], "team-forge-nobody", apply=True, io=IO, run_dir=T / "undo-pk-bad"))
    check("... the 404 for an agent no project lists names the agents that are listed, and leaves out the one that is no sala session", "team-forge-main" in msg and "team-forge-docs" in msg and "team-hollow-slack" not in msg, msg)
    check("... the refusals left the forge's marks as the earlier calls made them", pmarks(FORGE) == {k: "team-forge-docs" for k in PK}, pmarks(FORGE))

    # an empty name hands the page back to the keeper above it
    pr.update(lambda e: e.pop(OWN_PID, None)); refresh()
    r = pv.page_keeper([PK[0], PK[4]], "", apply=True, io=IO, by="lone-session", run_dir=T / "undo-pk-back")
    check("page_keeper with an empty name: a marked page just loses its mark and follows the keeper above it",
          PK[0] not in pmarks(FORGE) and PK[4] not in pmarks(FORGE) and r["changed"] is True and [x["new_mark"] for x in r["pages"]] == [None, None], (pmarks(FORGE), [x["new_mark"] for x in r["pages"]]))
    check("... the readers: the pages follow the project's keeper, p5 as any unmarked page, p1 by the mark above it (role inherited)",
          fields_of(PK[4]) == ("team-forge-builder", "mark") and fields_of(PK[0]) == ("team-forge-builder", "mark") and R()[PK[0]]["role"] == "inherited" and R()[PK[0]].get("page_mark") is not True, (fields_of(PK[0]), R()[PK[0]]))
    check("... the answer's lines say who keeps each page before and after", r["lines"][0] == f"keeper of {PK[0]}: team-forge-docs (the mark) -> team-forge-builder (the mark)", r["lines"])
    sha4 = recsha()
    r = pv.page_keeper([PK[0], PK[4], "projects/forge/sub"], "", apply=True, io=IO, by="lone-session", run_dir=T / "undo-pk-back")
    check("... handing back again, and handing back a page that never had a mark, change nothing", r["changed"] is False and r["same"] is True and recsha() == sha4 and r["undo"] is None, (r["lines"], r["changed"]))
    pv.restore_undo(pv.page_keeper([PK[0]], "team-forge-docs", apply=True, io=IO, run_dir=T / "undo-pk-back")["undo"], apply=True)
    check("... and the undo of a mark set after a hand-back puts the hand-back back", PK[0] not in pmarks(FORGE) and recsha() == sha4, pmarks(FORGE))

    # a project's own page, and a retired project's page, for an agent that exists
    st, msg = status_of(lambda: pv.page_keeper(["projects/old/o1"], "team-old-docs", apply=True, io=IO, run_dir=T / "undo-pk-old"))
    check("page_keeper: a retired project's page is refused (409) even for an agent it lists, and the answer says to reopen", st == 409 and "reopen" in msg, (st, msg))
    st, msg = status_of(lambda: pv.page_keeper(["projects/forge"], "team-forge-main", io=IO))
    check("page_keeper: the project's own page is a 400 that names `keeper`, a dry run too", st == 400 and "`keeper`" in msg, (st, msg))

    # the CLI
    sha5 = recsha()
    rc, out, err = tool("stackshot/tools/project.py", "page-keeper", PK[5], PK[6], "--agent", "team-forge-main")
    check("cli page-keeper: a dry run (no --apply): exit 0, says dry run, names each page, writes nothing", rc == 0 and "dry run" in out and PK[5] in out and PK[6] in out and recsha() == sha5, (rc, out, err))
    rc, out, err = tool("stackshot/tools/project.py", "--dry-run", "page-keeper", PK[5], "--agent", "team-forge-main", "--apply")
    check("cli page-keeper: --apply with --dry-run contradict (exit 2)", rc == 2 and "contradict" in err and recsha() == sha5, (rc, err))
    rc, out, err = tool("stackshot/tools/project.py", "page-keeper", PK[5])
    check("cli page-keeper: an agent or --hand-back is needed (exit 2), and so is only one of them", rc == 2 and recsha() == sha5 and tool("stackshot/tools/project.py", "page-keeper", PK[5], "--agent", "x", "--hand-back")[0] == 2, (rc, err))
    rc, out, err = tool("stackshot/tools/project.py", "page-keeper", PK[5], "projects/forge/nowhere", "--agent", "team-forge-main", "--apply")
    check("cli page-keeper: a bad key among good ones: exit 1, the 404 on stderr, nothing written", rc == 1 and "[404]" in err and recsha() == sha5, (rc, err))
    rc, out, err = tool("stackshot/tools/project.py", "page-keeper", PK[5], PK[6], "--agent", "team-forge-main", "--apply", "--run-dir", str(T / "undo-pk-cli"))
    check("cli page-keeper --apply: exit 0, both pages carry the mark, the undo command is printed", rc == 0 and pmarks(FORGE).get(PK[5]) == "team-forge-main" and pmarks(FORGE).get(PK[6]) == "team-forge-main" and "restore --undo" in out, (rc, out, err))
    rc, out, err = tool("stackshot/tools/project.py", "restore", "--undo", re.search(r"--undo (\S+)", out).group(1), "--apply")
    check("cli: the printed undo command takes it back", rc == 0 and recsha() == sha5, (rc, out, err))
    rc, out, err = tool("stackshot/tools/project.py", "--json", "page-keeper", "projects/forge/sub", "--hand-back")
    check("cli page-keeper --hand-back --json: a dry run of a page with no mark of its own: the whole answer as JSON, the page says same", rc == 0 and json.loads(out)["pages"][0]["same"] is True and json.loads(out)["mirror"]["state"] == "skipped", (rc, out[:300], err))
    # ---- 5c. page_keeper: the registry's own answer is what counts (the new record is read back), stored keys are read as the registry reads them, the pre-read, the call that changes nothing
    ents_before = set(ents())
    def put_record(fn):
        d = recfile(); fn(d); REC.write_text(json.dumps(d), encoding="utf-8"); pr._CACHE["sig"] = None; refresh()
    def set_marks(pid, marks):
        def f(d):
            if marks: d["projects"][pid]["page_keepers"] = dict(marks)
            else: d["projects"][pid].pop("page_keepers", None)
        put_record(f)
    def attempt(call):
        try: return call(), None, ""
        except pv.VerbError as e: return None, e.status, e.message
    class CountIO(page_debt.PlainIO):
        """The plain page store, noting each page it is asked for."""
        def __init__(self): self.gets = []
        def get(self, slug): self.gets.append(slug); return super().get(slug)
    # fixtures, made here and taken away at the end of the section: nest (a project that has no entry yet) with a project of its own inside its page (nest/inner) and a page under each; foo and foo-bar (a page whose
    # key starts with foo's but is no page under it: it has a `hub:` line); ghosty (an entry whose page is not in the registry, with pages under it)
    page("projects/nest.md", "type: project\ntitle: Nest\ndisplay-name: team-nest\nagents:\n  team-nest-main: talks\nstatus: active")
    page("projects/nest/y.md", "type: note\ntitle: Nest y"); page("projects/nest/inner.md", "type: note\ntitle: Nest inner"); page("projects/nest/inner/x.md", "type: note\ntitle: Nest inner x")
    page("projects/foo.md", "type: project\ntitle: Foo\ndisplay-name: team-foo\nagents:\n  team-foo-main: talks\nstatus: active"); page("projects/foo/z.md", "type: note\ntitle: Foo z")
    page("projects/foo-bar.md", "type: note\ntitle: Foo bar\nhub: projects/foo"); page("projects/foo-bar/x.md", "type: note\ntitle: Foo bar x")
    page("projects/ghosty/g1.md", "type: note\ntitle: Ghost one"); page("projects/ghosty/g2.md", "type: note\ntitle: Ghost two\nagent: team-forge-main")
    refresh()
    NEST, INNER = reg()["projects/nest"]["id"], reg()["projects/nest/inner"]["id"]; GHOST = "prj_" + "9a1c4e72"
    def add_ents(d):
        d["projects"][INNER] = {"page": "projects/nest/inner", "status": "active", "name": "team-inner", "agents": {"team-inner-main": {"role": "front", "mandate_line": "talks"}}}
        d["projects"][GHOST] = {"page": "projects/ghosty", "status": "active", "name": "team-ghosty", "agents": {"team-ghosty-main": {"role": "front", "mandate_line": "talks"}}}
    put_record(add_ents)
    d = recfile(); d["projects"].pop(NEST, None); REC.write_text(json.dumps(d), encoding="utf-8"); pr._CACHE["sig"] = None      # the page was never adopted: taken off with no refresh, which would write it back
    check("5c setup: nest has no entry, the project inside its page has one, and the ghost's page is not in the registry while its sub-pages are",
          NEST not in ents() and INNER in ents() and "projects/ghosty" not in reg() and "projects/ghosty/g1" in reg() and "projects/foo-bar/x" in reg(), (NEST in ents(), INNER in ents(), sorted(k for k in reg() if "ghost" in k)))

    # a call that changes nothing, under a project that has no entry yet: nothing is written and no entry is made
    sha_c = recsha(); nd = T / "undo-pk-noop"
    r = pv.page_keeper(["projects/nest/y"], "", apply=True, io=IO, by="lone-session", run_dir=nd)
    check("page_keeper, nothing to change under a project with no entry yet: changed false, no write (same bytes), no undo file or folder, no entry made, the lines say so, and the answer still names the project",
          r["changed"] is False and r["same"] is True and r["undo"] is None and recsha() == sha_c and not nd.exists() and NEST not in ents() and r["lines"] == ["projects/nest/y: it follows the keeper above it already; nothing to change"]
          and r["project"] == NEST and r["key"] == "projects/nest", (r["changed"], r["undo"], r["lines"], r["project"]))
    # the page of a project that has no entry yet is read before the lock, once, whatever the call says about it
    cio = CountIO()
    r = pv.page_keeper(["projects/nest/y"], "team-forge-main", apply=True, io=cio, by="lone-session", run_dir=T / "undo-pk-nest")
    check("page_keeper under a project with no entry yet: its page is read once before the record is written (the pre-read), and the entry made from it holds the mark and none of the page's agents",
          cio.gets == ["projects/nest"] and pmarks(NEST) == {"projects/nest/y": "team-forge-main"} and not ents()[NEST].get("agents") and r["changed"] is True, (cio.gets, pmarks(NEST)))

    # a project inside the page of another: the nearest project holds the mark
    r, st, msg = attempt(lambda: pv.page_keeper(["projects/nest/inner/x"], "team-forge-main", apply=True, io=IO, by="lone-session", run_dir=T / "undo-pk-inner"))
    check("page_keeper, a page under a project that sits inside another's page: the mark is held on the entry of the nearest project (the inner one), not the topmost, and the registry reads it",
          st is None and pmarks(INNER) == {"projects/nest/inner/x": "team-forge-main"} and "projects/nest/inner/x" not in pmarks(NEST) and r["pages"][0]["project"] == INNER and r["pages"][0]["holder"] == "projects/nest/inner"
          and fields_of("projects/nest/inner/x") == ("team-forge-main", "mark"), (st, msg, pmarks(INNER), pmarks(NEST)))
    r, st, msg = attempt(lambda: pv.page_keeper(["projects/nest/y", "projects/nest/inner/x"], "", io=IO))
    check("... and a call over a page of each holds each on its own entry (the outer project's page: the outer entry)", st is None and [x["project"] for x in r["pages"]] == [NEST, INNER], (st, msg))

    # a page whose key starts with a project's key but sits under another page: the whole-segment prefix decides
    sha_c = recsha(); fb = T / "undo-pk-foobar"
    r, st, msg = attempt(lambda: pv.page_keeper(["projects/foo-bar/x"], "team-forge-main", apply=True, io=IO, run_dir=fb))
    check("page_keeper: a page under `projects/foo-bar` is not held by `projects/foo` (a whole-segment prefix, not a string one): it reaches foo by a `hub:` line, so it is refused for that, and nothing is written",
          st == 400 and "hub:" in msg and recsha() == sha_c and not fb.exists(), (st, msg))
    r, st, msg = attempt(lambda: pv.page_keeper(["projects/foo/z"], "team-forge-main", io=IO))
    check("... while a page under `projects/foo` is held by foo", st is None and r["pages"][0]["holder"] == "projects/foo", (st, msg))

    # a mark the registry would not read is refused before anything is written
    sha_c = recsha(); gd = T / "undo-pk-ghost"
    for what, keys, who, word in (("a set", ["projects/ghosty/g1"], "team-forge-docs", "not team-forge-docs (the mark)"),
                                  ("a set among pages that are fine", [PK[2], "projects/ghosty/g1", PK[3]], "team-forge-docs", "not team-forge-docs (the mark)")):
        for apply_ in (True, False):
            r, st, msg = attempt(lambda: pv.page_keeper(keys, who, apply=apply_, io=IO, run_dir=gd))
            check(f"page_keeper: {what} on a page whose entry's page is not in the registry is refused (400, {'--apply' if apply_ else 'a dry run'}): the page is named, the answer says what the registry gives instead and why, nothing is written, no undo file",
                  st == 400 and "projects/ghosty/g" in msg and "the registry would answer" in msg and word in msg and "projects/ghosty is no page the registry holds" in msg and "nothing was changed" in msg and recsha() == sha_c and not gd.exists(), (st, msg))
    r, st, msg = attempt(lambda: pv.page_keeper(["projects/ghosty/g2"], "team-forge-main", apply=True, io=IO, run_dir=gd))
    check("... a set of the agent the page's old `agent:` line names is refused too (the line is not read; the registry would answer no keeper for it)",
          st == 400 and "would answer no keeper for it, not team-forge-main (the mark)" in msg and recsha() == sha_c and not gd.exists(), (st, msg))
    r, st, msg = attempt(lambda: pv.page_keeper(["projects/ghosty/g1"], "", apply=True, io=IO, run_dir=gd))
    check("... a hand-back of a page that has no mark has nothing to take back, and is no refusal", st is None and r["same"] is True and r["changed"] is False and recsha() == sha_c, (st, msg))

    # stored keys are read the way the registry reads them: a slash at the end or `.md` is the page
    K8, K9 = PK[7], PK[8]
    set_marks(FORGE, {K8 + "/": "team-forge-docs"})
    check("5c setup: a mark stored under a key with a slash at its end is read as the page's mark", fields_of(K8) == ("team-forge-docs", "mark"), fields_of(K8))
    sha_c = recsha()
    r = pv.page_keeper([K8], "", io=IO)
    check("page_keeper --hand-back of a page whose mark is stored under a key with a slash: it sees that mark (not `nothing to change`), says the keeper goes from the mark to the project's, and a dry run writes nothing",
          r["same"] is False and r["changed"] is True and r["pages"][0]["old"] == "team-forge-docs" and r["pages"][0]["old_source"] == "mark" and r["pages"][0]["old_mark"] == "team-forge-docs" and r["pages"][0]["new_source"] == "mark" and r["pages"][0]["new"] == "team-forge-builder"
          and recsha() == sha_c, (r["lines"], r["pages"]))
    r = pv.page_keeper([K8], "", apply=True, io=IO, by="lone-session", run_dir=T / "undo-pk-slash")
    check("... applied: every stored key of the page is gone and the page answers the project's keeper", pmarks(FORGE) == {} and fields_of(K8) == ("team-forge-builder", "mark") and "page_mark" not in R()[K8] and r["undo"] and pathlib.Path(r["undo"]).is_file(), (pmarks(FORGE), fields_of(K8)))
    set_marks(FORGE, {K8 + "/": "team-forge-docs", K8 + ".md": "team-forge-main", K8: "team-forge-docs", K9: "team-forge-docs"})
    check("5c setup: a page marked under three spellings is read as marked twice (the first key rules, the others are ignored and said on the project's row)",
          fields_of(K8) == ("team-forge-docs", "mark") and len([x for x in R()["projects/forge"].get("keeper_problems", []) if "marked twice" in x]) == 2, R()["projects/forge"].get("keeper_problems"))
    r = pv.page_keeper([K8], "team-forge-main", apply=True, io=IO, by="lone-session", run_dir=T / "undo-pk-three")
    check("page_keeper: a set removes every other stored key of the page and writes one under the page's key (the other page's mark stays as it was), so the registry reads no `marked twice`",
          pmarks(FORGE) == {K8: "team-forge-main", K9: "team-forge-docs"} and fields_of(K8) == ("team-forge-main", "mark") and not [x for x in R()["projects/forge"].get("keeper_problems", []) if "marked twice" in x], (pmarks(FORGE), R()["projects/forge"].get("keeper_problems")))
    set_marks(FORGE, {K8 + "/": "team-forge-docs"})
    r = pv.page_keeper([K8], "team-forge-docs", apply=True, io=IO, by="lone-session", run_dir=T / "undo-pk-rekey")
    check("page_keeper: the same agent under a key that is not the page's key is a change (the key is rewritten), and the call after it changes nothing",
          r["changed"] is True and r["pages"][0]["same"] is False and pmarks(FORGE) == {K8: "team-forge-docs"} and pv.page_keeper([K8], "team-forge-docs", apply=True, io=IO, run_dir=T / "undo-pk-rekey2")["changed"] is False, (pmarks(FORGE), r["lines"]))
    set_marks(FORGE, {K8: "team-forge-docs", K8 + "/": "team-forge-docs"})
    r = pv.page_keeper([K8], "team-forge-docs", apply=True, io=IO, by="lone-session", run_dir=T / "undo-pk-dup")
    check("page_keeper: a stray second key of a page that has the mark already is taken away (not `same`)", r["changed"] is True and pmarks(FORGE) == {K8: "team-forge-docs"}, (pmarks(FORGE), r["lines"]))
    set_marks(FORGE, {PK[7]: "team-forge-docs", PK[2]: "team-forge-docs", K9: "team-forge-docs"})
    pv.page_keeper([PK[2]], "team-forge-main", apply=True, io=IO, by="lone-session", run_dir=T / "undo-pk-order")
    check("page_keeper: a mark stored under the page's own key is overwritten, and the marks of the other pages are as they were", pmarks(FORGE) == {PK[7]: "team-forge-docs", PK[2]: "team-forge-main", K9: "team-forge-docs"}, pmarks(FORGE))
    set_marks(FORGE, {})

    # a key named twice, or in another spelling, is one page
    sha_c = recsha()
    r = pv.page_keeper([K8, K8, K8 + "/", K8 + ".md", "  " + K8 + "  "], "team-forge-docs", io=IO)
    check("page_keeper: a key named twice, or as `KEY/`, `KEY.md` or with spaces round it, is one page: one row, one line", [x["key"] for x in r["pages"]] == [K8] and len([ln for ln in r["lines"] if ln.startswith("dry run: keeper of")]) == 1, (r["pages"], r["lines"]))
    r = pv.page_keeper([K8 + "/", K8 + ".md"], "team-forge-docs", apply=True, io=IO, by="lone-session", run_dir=T / "undo-pk-spell")
    check("... and a page named only as `KEY/` or `KEY.md` is marked under its own key", pmarks(FORGE) == {K8: "team-forge-docs"} and len(r["pages"]) == 1, (pmarks(FORGE), r["pages"]))
    set_marks(FORGE, {})

    # the registry check says where a mark that is not read can be mended, and where it cannot
    set_marks(FORGE, {PK[2]: "team-nobody-listed"})
    dd = [f for f in rr.keeper_debts(pr.entries(), prj.registry_raw(), R()) if f["line"] == rr.LINE_KEEPER_PAGE]
    check("registry check: the fix text of an ignored page mark names `page-keeper` (set and hand back) for a mark on the right holder, and says a mark on a page that no longer exists, or on another entry, is for whoever maintains the record to edit",
          len(dd) == 1 and "`tools/project.py page-keeper <page> --agent <agent>`" in dd[0]["fix"] and "`--hand-back` removes it" in dd[0]["fix"] and "no longer exists" in dd[0]["fix"] and "whoever maintains the record" in dd[0]["fix"]
          and "nearest above it" in dd[0]["fix"], dd)
    set_marks(FORGE, {})

    # the command line refuses an empty agent name
    sha_c = recsha()
    for bad in ("", "   "):
        rc, out, err = tool("stackshot/tools/project.py", "page-keeper", PK[5], "--agent", bad, "--apply")
        check(f"cli page-keeper: --agent {bad!r} is refused (exit 2) and names `--hand-back`, and nothing is written", rc == 2 and "--hand-back" in err and recsha() == sha_c, (rc, out, err))
    rc, out, err = tool("stackshot/tools/project.py", "page-keeper", PK[5], "--hand-back")
    check("cli page-keeper: --hand-back is the way (a page with no mark has nothing to hand back)", rc == 0 and "nothing to change" in out and recsha() == sha_c, (rc, out, err))

    # take the fixtures away
    def drop_ents(d):
        for pid in [x for x in d["projects"] if x not in ents_before]: del d["projects"][pid]
    put_record(drop_ents)
    for rel in ("projects/nest", "projects/foo", "projects/foo-bar", "projects/ghosty"):
        shutil.rmtree(BRAIN / rel, ignore_errors=True); (BRAIN / (rel + ".md")).unlink(missing_ok=True)
    refresh()

    # leave the forge as the sections below read it: no page marks, and the project's mark where it was
    d = recfile()
    for pid in (FORGE, WIDE, GONE): d["projects"][pid].pop("page_keepers", None)
    REC.write_text(json.dumps(d), encoding="utf-8"); pr._CACHE["sig"] = None
    pv.keeper("projects/forge", "team-forge-main", apply=True, io=IO, by="lone-session", run_dir=T / "undo-pk-setup")

    # ---- 6. the four debts of the registry check
    def ent(agents, former=(), **kw): return {"page": kw.pop("page", "projects/debtx"), "status": "active", "name": "team-debtx", "agents": agents, "former_agents": list(former), **kw}
    def ag(*names, mark=(), back=()):
        return {n: {**({"role": "front"} if n not in back else {}), "mandate_line": "builds" if n in back else "talks", **({"keeper": True} if n in mark else {})} for n in names}
    def kinds(es, rg): return sorted({(f["line"], f["page"]) for f in rr.keeper_debts(es, rg, R())})
    row = lambda **kw: {"type": "project", "role": "name", "session": "team-debtx", **kw}
    none_ = kinds({"prj_debtx": ent(ag("team-debtx-main", "team-debtx-docs", mark=["team-debtx-main"]))}, {"projects/debtx": row(agents={"team-debtx-main": "", "team-debtx-docs": ""})})
    check("debts: a healthy mark (one flag, a listed agent) is no debt", none_ == [], none_)
    two = rr.keeper_debts({"prj_debtx": ent(ag("team-debtx-main", "team-debtx-docs", mark=["team-debtx-main", "team-debtx-docs"]))}, {"projects/debtx": row(agents={"team-debtx-main": "", "team-debtx-docs": ""})}, R())
    check("keeper-two-marks: two flagged agents in the record, with the fix `keeper`", [f["line"] for f in two] == ["keeper-two-marks"] and "tools/project.py keeper prj_debtx" in two[0]["fix"], two)
    two_b = rr.keeper_debts({"prj_debtx": ent(ag("team-debtx-main", "team-debtx-docs", mark=["team-debtx-main"]))}, {"projects/debtx": row(role="mark", session="team-debtx-docs", agents={"team-debtx-main": "", "team-debtx-docs": ""})}, R())
    check("keeper-two-marks: the record's flag and the page's `keeper:` line name different agents", [f["line"] for f in two_b] == ["keeper-two-marks"], two_b)
    nl = rr.keeper_debts({"prj_debtx": ent(ag("team-debtx-main"))}, {"projects/debtx": row(role="mark", session="team-debtx-docs", agents={"team-debtx-main": ""}, keeper_problems=["`keeper: team-debtx-docs` names no agent on the page's `agents:` map; ignored"])}, R())
    check("keeper-not-listed: the page's `keeper:` line names an agent the record does not list", [f["line"] for f in nl if f["line"] == "keeper-not-listed"] == ["keeper-not-listed"], nl)
    check("keeper-not-listed: a stale page `keeper:` line is fixed by editing or removing the line, never by the keeper verb (which writes the record's flag only)",
          "edit the page's `keeper:` line" in nl[0]["fix"] and "remove the line" in nl[0]["fix"] and "tools/project.py keeper prj_debtx" not in nl[0]["fix"], nl)
    bad = rr.keeper_debts({"prj_debtx": ent({"team-debtx-main": {"role": "front", "mandate_line": "talks", "keeper": "yes"}})}, {"projects/debtx": row(agents={"team-debtx-main": ""})}, R())
    check("keeper-not-listed: a flag that is neither true nor false is reported (and is no mark)", [f["line"] for f in bad if f["line"] == "keeper-not-listed"] == ["keeper-not-listed"], bad)
    rt = rr.keeper_debts({"prj_debtx": ent(ag("team-debtx-docs", "team-debtx-gone", mark=["team-debtx-gone"]), former=["team-debtx-gone"])}, {"projects/debtx": row(agents={"team-debtx-docs": "", "team-debtx-gone": ""})}, R())
    check("keeper-retired: a flag on an agent the entry lists as retired", [f["line"] for f in rt] == ["keeper-retired"], rt)
    check("... a flag (a malformed one, a retired one) keeps the verb as its fix: only a page's own line is edited by hand", "tools/project.py keeper prj_debtx" in bad[0]["fix"] and "tools/project.py keeper prj_debtx" in rt[0]["fix"], (bad[0]["fix"], rt[0]["fix"]))
    rt2 = rr.keeper_debts({"prj_debtx": ent(ag("team-debtx-docs"), former=["team-debtx-gone"])}, {"projects/debtx": row(agents={"team-debtx-docs": ""}, keeper_problems=["`keeper: team-debtx-gone` names no agent on the page's `agents:` map; ignored"])}, R())
    check("keeper-retired: the page's `keeper:` line names an agent the record retired", [f["line"] for f in rt2] == ["keeper-retired"], rt2)
    nd = rr.keeper_debts({"prj_debtx": ent(ag("team-debtx-w", back=["team-debtx-w"]))}, {"projects/debtx": row(agents={"team-debtx-w": "watches"}, back_agents={"team-debtx-w": ""})}, {"projects/debtx": {"keeper_agent": "", "keeper_source": ""}})
    check("keeper-not-derived: agents listed, no mark, and no keeper to derive", [f["line"] for f in nd] == ["keeper-not-derived"], nd)
    nd2 = rr.keeper_debts({"prj_debtx": ent(ag("team-debtx-w", back=["team-debtx-w"]))}, {"projects/debtx": row(agents={"team-debtx-w": "watches"}, back_agents={"team-debtx-w": ""})}, {"projects/debtx": {"keeper_agent": "team-debtx-w", "keeper_source": "derived"}})
    check("keeper-not-derived: not reported when the derivation names a keeper", nd2 == [], nd2)
    arch = rr.keeper_debts({"prj_debtx": ent(ag("team-debtx-main", "team-debtx-docs", mark=["team-debtx-main", "team-debtx-docs"]), status="archived")}, {"projects/debtx": row(agents={"team-debtx-main": "", "team-debtx-docs": ""})}, R())
    check("debts: a retired project is not reported", arch == [], arch)
    LIVE = sorted((f["page"], f["line"]) for f in rr.keeper_debts(ents(), reg(), R()))
    check("debts: after the verbs, the only debts are the two page lines that name another agent than the record's mark (a page-held mark whose agent was renamed, and a record flag over a page line), and the project whose one listed agent builds nothing and no one keeps",
          LIVE == [("projects/ember", "keeper-retired"), ("projects/ember2", "keeper-two-marks"), ("projects/nobuild", "keeper-not-derived")], LIVE)
    es = {"prj_debtx": ent(ag("team-debtx-main", "team-debtx-docs", mark=["team-debtx-main", "team-debtx-docs"]))}; rg1 = {"projects/debtx": row(agents={"team-debtx-main": "", "team-debtx-docs": ""})}
    off = rr.scan(ents=es, reg=rg1, sessions=None, items=None, pending={}, page_get=None)
    on = rr.scan(ents=es, reg=rg1, sessions=None, items=None, pending={}, page_get=None, debts=True, ov=R())
    check("debts are off by default: the scan reports none unless `[registry_audit] keeper_debts` is true (or debts=True)", cfg.registry_keeper_debts() is False and not [f for f in off["findings"] if f["line"].startswith("keeper-")] and [f["line"] for f in on["findings"] if f["line"].startswith("keeper-")] == ["keeper-two-marks"], (off["findings"], on["findings"]))
    # the key missing from the config (an instance whose toml predates it: the config is one file with no defaults merged in): every path reads false
    _saved = cfg.CFG.get("registry_audit", {}).pop("keeper_debts", "<absent>")
    try:
        miss_scan = rr.scan(ents=es, reg=rg1, sessions=None, items=None, pending={}, page_get=None, ov=R())
        miss_read = rr.read(ents=es, reg=rg1, ov=R(), sessions=lambda: None, items=[], pending={}, page_get=lambda k: (None, None))
        check("debts: with the key missing from the config the flag reads false, and neither the scan nor the check (the audit run, the registry_report command and the page-debt call all go through them) reports a keeper debt",
              _saved is not None and cfg.registry_keeper_debts() is False and not [f for f in miss_scan["findings"] if f["line"].startswith("keeper-")] and not [f for f in miss_read["findings"] if f["line"].startswith("keeper-")],
              (_saved, cfg.registry_keeper_debts(), miss_scan["findings"], miss_read["findings"]))
        cfg.CFG.setdefault("registry_audit", {})["keeper_debts"] = "yes"
        check("debts: a value that is not the boolean true (a string) reads false", cfg.registry_keeper_debts() is False)
    finally:
        cfg.CFG.setdefault("registry_audit", {}).pop("keeper_debts", None)
        if _saved != "<absent>": cfg.CFG["registry_audit"]["keeper_debts"] = _saved
    tt = (T / "stackshot.toml").read_text(); assert tt.count("keeper_debts = false") == 1
    (T / "stackshot.toml").write_text(tt.replace("keeper_debts = false", "keeper_debts = true"), encoding="utf-8"); cfg.reload()
    on2 = rr.scan(ents=es, reg=rg1, sessions=None, items=None, pending={}, page_get=None, ov=R())
    check("debts: with `keeper_debts = true` in the config the scan reports them", cfg.registry_keeper_debts() is True and [f["line"] for f in on2["findings"] if f["line"].startswith("keeper-")] == ["keeper-two-marks"], (cfg.registry_keeper_debts(), on2["findings"]))
    return ran, fails



PARTS = {"keeper_mark": part_keeper_mark, "keeper_gates": part_keeper_gates, "keeper_verbs": part_keeper_verbs}
MARK = "@@keeper_mark part"
if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--part":
        name = sys.argv[2]; assert name in PARTS, name
        ran, fails = PARTS[name]()
        print(f"{MARK} {name} {len(ran)} {len(fails)}"); sys.stdout.flush()
        os._exit(0)      # as the suites always ended: nothing a thread of the part left behind holds the process; _scratch removes the folders first
    total = bad = 0
    for name in PARTS:
        r = subprocess.run([sys.executable, os.path.abspath(__file__), "--part", name], stdout=subprocess.PIPE, text=True)
        seen = [l for l in r.stdout.splitlines() if l.startswith(MARK + " ")]
        print("\n".join(l for l in r.stdout.splitlines() if not l.startswith(MARK + " ")))
        if r.returncode != 0 or len(seen) != 1:
            print(f"FAIL part {name} did not end cleanly (exit {r.returncode})"); bad += 1; continue
        _, _, _, n, f = seen[0].split(); total += int(n); bad += int(f)
        print(f"part {name}: {int(n) - int(f)}/{n} checks passed")
    if bad:
        print(f"\n{bad} failures in {total} checks"); sys.exit(1)
    print(f"ok: keeper mark scenario, {total} checks")
