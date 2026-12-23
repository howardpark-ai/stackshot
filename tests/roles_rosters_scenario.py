"""The roles file: the agents of every board it lists, what it takes from the board's roster and how it matches what sala runs.

Each part below was a suite of its own; tests/_parts.py runs each in a child process of its own (a fresh interpreter, scratch folder and config), so no part sees another's state.

    tests/run-suite roles_rosters  -> exit 0 / 1"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _parts


def part_roles_all_boards():
    """Scenario test: the roles.json the fleet reads lists the agents of every board kept on the machine, so an agent that sits only on another board keeps its role entry.

The boards are real folders in a temp dir (this board's stackshot.toml, and a second board in its `[board_create] boards_dir` with its own store and state); the second board's server is stood in
for by the `<state>/roles-own.json` it would write. No sala is run (none is reachable, so no entry carries `live`), no network.

  1  alone      with no other board the file is what file_roles gives, as before (no `ids` key when the registry resolves none), and no read of another folder changes it
  2  merged     a name only the second board holds gets its entry (role, project, keeper, live as that board wrote it) and its id; a name both boards hold keeps this board's entry and id;
                a name this board holds is never touched; the file is rewritten when the second board's file changed (the 60-s pass), and not when nothing changed
  3  gone       a name that leaves the second board's file leaves this board's; a missing file, a file that is not JSON, one with no `sessions`, an entry that is no object or has no string
                role, and a board whose store is unreadable add nothing and break nothing
  4  keeps      the merge reads the second board's roles-own.json only (a record, an item or a page of that board is never read: planted with a name that must not appear)
  5  overlap    board-check's one-board check still reports an agent on the record of both boards
  6  three      with three boards each publishes its own entries apart (roles-own.json, nothing merged in) and reads only the others' own files: an agent a board dropped from its merged
                roles.json is not brought back, and the own file of a board that is not rewritten for over an hour (a retired board) adds nothing
  7  main_state  a board with no folder for main reads main's roles-own.json by the path `[board_create] main_state` names: unset, a missing folder, its own state folder, a stale, missing or non-JSON
                file add nothing; a name both hold keeps this board's entry

    tests/run-suite roles_rosters       → exit 0 / 1"""
    import json, os, re, sys, pathlib, logging, time
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _stored_roles
    tmp = _scratch.mkdtemp(prefix="rolesboards-"); T = pathlib.Path(tmp)       # removed, and locked while this runs, by _scratch (on a pass, a failing check or an exception)
    os.environ["HOME"] = str(T / "home"); (T / "home").mkdir()                  # nothing of the host's boards folder
    base = _instance.apply(_instance.base_toml(), owner=True)
    base = base.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in base


    def toml_of(root, extra=""):
        t = base
        for key, val in (("repo", root), ("store", f"{root}/store"), ("markdown", f"{root}/board.md"), ("brain", f"{root}/brain"),
                         ("state", f"{root}/state"), ("secrets", f"{root}/secrets"), ("project_touch", f"{root}/touch"), ("rules", f"{root}/RULES.md"), ("timezone", "Asia/Dubai")):
            t, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', t); assert n == 1, key
        t, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', t); assert n == 1
        return t + extra


    main = T / "main"; dev = T / "boards/dev"
    for root in (main, dev):
        for d in ("store/a", "state", "brain/projects", "secrets", "touch"): (root / d).mkdir(parents=True)
        (root / "store/next-id").write_text("10"); (root / "store/anchors.json").write_text("{}")
    (main / "stackshot.toml").write_text(toml_of(main, f'\n[board_create]\nboards_dir = "{T / "boards"}"\n'), encoding="utf-8")
    (dev / "stackshot.toml").write_text(toml_of(dev), encoding="utf-8")
    (main / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    (T / "fleet/a").mkdir(parents=True); (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"})); (T / "fleet/a/sessions.json").write_text("{}")
    os.environ.update(STACKSHOT_CONFIG=str(main / "stackshot.toml"), STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=str(T / "fleet"), STACKSHOT_SALA=str(T / "no-such-sala")); os.environ.pop("STACKSHOT_URL", None)
    (main / "brain/projects/mine.md").write_text("---\ntype: project\ntitle: Mine\ndisplay-name: home-mine\nagents:\n  home-mine: talks\n  home-shared: also here\n  background:\n    home-mine-bg: builds\nstatus: active\n---\n\n# x\n", encoding="utf-8")

    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))

    from stackshot.projects import pages as p
    _stored_roles.follow(p, main / "store", main / "brain")
    from stackshot.anchors import anchors as A
    from stackshot.projects import project_registry as PR
    from stackshot.core import boards as B
    p.cmd_registry(quiet=True)
    RJ = main / "state/roles.json"; DJ = dev / "state/roles-own.json"
    def mine(): return json.loads(RJ.read_text())
    def theirs(sessions, ids=None): DJ.write_text(json.dumps({"generated": "2026-12-03T00:00:00Z", "sessions": sessions, **({"ids": ids} if ids else {})}))
    t = time.time()

    # ---- 1. alone
    own = A.file_roles()
    check("1: (setup) this board's own roles hold its agents", {"home-mine", "home-shared", "home-mine-bg"} <= set(own), own)
    check("1: no other board's file → the file is written and `sessions` is file_roles, nothing added", PR._roles_sync(now=t) is True and mine()["sessions"] == own, mine())
    check("1: …unchanged → not rewritten", PR._roles_sync(now=t + 60) is False)

    # ---- 2. merged
    theirs({"infra-eng": {"role": "front", "project": "projects/dev", "live": True}, "infra-eng-bg": {"role": "back", "project": "projects/dev", "keeper": True},
            "home-shared": {"role": "back", "project": "projects/dev"}},
           {"infra-eng": "id-eng", "home-shared": "id-theirs"})
    check("2: the second board's file changes the roles → rewritten at the next pass", PR._roles_sync(now=t + 120) is True)
    S = mine()["sessions"]
    check("2: a name only the second board holds has its entry as that board wrote it", S.get("infra-eng") == {"role": "front", "project": "projects/dev", "live": True} and S.get("infra-eng-bg") == {"role": "back", "project": "projects/dev", "keeper": True}, S)
    check("2: a name both boards hold keeps this board's entry", S["home-shared"] == own["home-shared"] and S["home-shared"] != {"role": "back", "project": "projects/dev"}, S.get("home-shared"))
    check("2: …and this board's other entries are as they were", all(S[n] == own[n] for n in own), S)
    check("2: the id of a name only the second board holds is kept; a shared name takes none from the second board", mine().get("ids", {}).get("infra-eng") == "id-eng" and "home-shared" not in mine().get("ids", {}), mine().get("ids"))
    check("2: …unchanged → not rewritten", PR._roles_sync(now=t + 180) is False)
    theirs({"infra-eng": {"role": "front", "project": "projects/dev2"}})
    check("2: the second board's entry changes → rewritten with the new one", PR._roles_sync(now=t + 240) is True and mine()["sessions"]["infra-eng"]["project"] == "projects/dev2")

    # ---- 3. gone and broken
    check("3: a name that leaves the second board's file leaves this file", "infra-eng-bg" not in mine()["sessions"] and "infra-eng" in mine()["sessions"], list(mine()["sessions"]))
    DJ.write_text("{ not json"); PR._roles_sync(now=t + 300)
    check("3: a file that is not JSON adds nothing and breaks nothing", mine()["sessions"] == own, mine()["sessions"])
    for bad in ('{"generated": "x"}', '{"sessions": []}', '{"sessions": {"a": 1, "b": {"role": 3}, "c": {"project": "p"}, "d": null}}', "[]", ""):
        DJ.write_text(bad); PR._roles_sync(now=t + 310)
        check(f"3: a file {bad[:40]!r} adds nothing", mine()["sessions"] == own, mine()["sessions"])
    theirs({"infra-eng": {"role": "front", "project": "projects/dev"}}); PR._roles_sync(now=t + 320)
    DJ.unlink(); PR._roles_sync(now=t + 330)
    check("3: no file → nothing added, the earlier names are gone", mine()["sessions"] == own, mine()["sessions"])
    (T / "boards/broken").mkdir(); (T / "boards/broken/stackshot.toml").write_text("[paths\nstore = ")
    (T / "boards/nostore").mkdir(); (T / "boards/nostore/stackshot.toml").write_text(toml_of(T / "boards/nostore").replace(f"{T}/boards/nostore/store", f"{T}/boards/nostore/missing"))
    theirs({"infra-eng": {"role": "front", "project": "projects/dev"}}); PR._roles_sync(now=t + 340)
    check("3: a broken board and a board with no store beside it stop nothing: the readable one is still merged", mine()["sessions"].get("infra-eng") == {"role": "front", "project": "projects/dev"} and set(mine()["sessions"]) - set(own) == {"infra-eng"}, list(mine()["sessions"]))

    # ---- 4. only roles.json is read
    (dev / "brain/projects").mkdir(parents=True, exist_ok=True)
    (dev / "store/project-record.json").write_text(json.dumps({"projects": {"x": {"page": "projects/dev", "agents": {"only-in-record": "talks"}}}}))
    (dev / "store/a/1.json").write_text(json.dumps({"id": "1", "subject": "[home] only-in-item", "status": "open", "metadata": {"owner": "only-in-item"}}))
    PR._roles_sync(now=t + 350)
    check("4: a name only in the second board's record or an item of it is not merged (its roles-own.json is the one thing read)", not ({"only-in-record", "only-in-item"} & set(mine()["sessions"])), list(mine()["sessions"]))

    # ---- 5. the one-board check still sees the overlap
    kept = (main / "store/project-record.json").read_bytes()       # this board's own agents, put back after the check
    (main / "store/project-record.json").write_text(json.dumps({"projects": {"m": {"page": "projects/mine", "agents": {"home-shared": "talks"}}}}))
    (dev / "store/project-record.json").write_text(json.dumps({"projects": {"x": {"page": "projects/dev", "agents": {"home-shared": "talks"}}}}))
    got = B.agent_boards(B.listing()[0])
    check("5: an agent on the record of both boards is still listed under both (board-check reports it)", {b for b, _ in got.get("home-shared", [])} == {"main", "dev"}, got)
    (main / "store/project-record.json").write_bytes(kept)

    # ---- 6. three boards: the own-entries file, and the age cutoff
    dev2 = T / "boards/dev2"
    for d in ("store/a", "state", "brain/projects", "secrets", "touch"): (dev2 / d).mkdir(parents=True)
    (dev2 / "store/next-id").write_text("10"); (dev2 / "store/anchors.json").write_text("{}"); (dev2 / "stackshot.toml").write_text(toml_of(dev2), encoding="utf-8")
    def put(root, name, sessions, age=0.0):
        f = root / "state" / name; f.write_text(json.dumps({"generated": "2026-12-03T00:00:00Z", "sessions": sessions})); os.utime(f, (time.time() - age,) * 2); return f
    for root in (dev, dev2):
        for gone in ("roles.json", "roles-own.json"): (root / "state" / gone).unlink(missing_ok=True)
    put(dev, "roles-own.json", {"infra-eng": {"role": "front", "project": "projects/dev"}})
    put(dev2, "roles-own.json", {"ops-eng": {"role": "front", "project": "projects/dev2"}})
    put(dev, "roles.json", {"infra-eng": {"role": "front", "project": "projects/dev"}, "ops-eng": {"role": "front", "project": "projects/dev2"}, "ghost-eng": {"role": "front", "project": "projects/gone"}})
    put(dev2, "roles.json", {"ops-eng": {"role": "front", "project": "projects/dev2"}, "ghost-eng": {"role": "front", "project": "projects/gone"}})
    PR._roles_sync(now=t + 400)
    S = mine()["sessions"]
    check("6: the own files of both other boards are merged", S.get("infra-eng") == {"role": "front", "project": "projects/dev"} and S.get("ops-eng") == {"role": "front", "project": "projects/dev2"}, list(S))
    check("6: an agent that is only in another board's merged roles.json (it dropped the agent) is not brought back", "ghost-eng" not in S, list(S))
    OWN = main / "state/roles-own.json"
    check("6: this board publishes its own entries apart, with none of the others' names", OWN.exists() and json.loads(OWN.read_text())["sessions"] == own, OWN.read_text() if OWN.exists() else "no file")
    put(dev2, "roles-own.json", {"ops-eng": {"role": "front", "project": "projects/dev2"}}, age=30 * 60)
    PR._roles_sync(now=t + 410)
    check("6: an own file 30 minutes old still counts", "ops-eng" in mine()["sessions"], list(mine()["sessions"]))
    put(dev2, "roles-own.json", {"ops-eng": {"role": "front", "project": "projects/dev2"}}, age=2 * 3600)
    PR._roles_sync(now=t + 420)
    check("6: an own file over an hour old (a board that retired) adds nothing", "ops-eng" not in mine()["sessions"] and "infra-eng" in mine()["sessions"], list(mine()["sessions"]))

    # ---- 7. a board with no folder for main: [board_create] main_state names the folder that holds main's roles-own.json
    from stackshot.core import config as _cfg
    import _door
    nofolders = T / "empty-boards"; nofolders.mkdir()
    other_main = T / "other-main/state"; other_main.mkdir(parents=True)           # the state folder of a board this board has no folder for (its roles-own.json by path)
    BC = _cfg.CFG.setdefault("board_create", {}); BC["boards_dir"] = str(nofolders)  # nothing in boards_dir: the board of 2 to 6 is not listed any more
    MF = other_main / "roles-own.json"
    def main_file(sessions, age=0.0):
        MF.write_text(json.dumps({"generated": "2026-12-03T00:00:00Z", "sessions": sessions, "ids": {"far-eng": "id-far"}})); os.utime(MF, (time.time() - age,) * 2)
    FAR = {"far-eng": {"role": "front", "project": "projects/far"}, "home-shared": {"role": "back", "project": "projects/far"}}
    main_file(FAR)
    BC.pop("main_state", None); PR._roles_sync(now=t + 500)
    check("7: main_state unset → nothing of that folder is read", mine()["sessions"] == own, list(mine()["sessions"]))
    BC["main_state"] = str(other_main); PR._roles_sync(now=t + 510)
    S = mine()["sessions"]
    check("7: main_state set → a name only that file holds is added, as written, with its id", S.get("far-eng") == FAR["far-eng"] and mine().get("ids", {}).get("far-eng") == "id-far", mine())
    check("7: …a name both hold keeps this board's entry, and this board's other entries are as they were", S["home-shared"] == own["home-shared"] and all(S[n] == own[n] for n in own) and set(S) - set(own) == {"far-eng"}, S)
    BC["main_state"] = str(T / "no-such-folder"); PR._roles_sync(now=t + 520)
    check("7: main_state naming a folder that does not exist adds nothing and breaks nothing", mine()["sessions"] == own, list(mine()["sessions"]))
    BC["main_state"] = str(main / "state"); PR._roles_sync(now=t + 530)
    check("7: main_state naming this board's own state folder adds nothing", mine()["sessions"] == own, list(mine()["sessions"]))
    BC["main_state"] = str(other_main); main_file(FAR, age=2 * 3600); PR._roles_sync(now=t + 540)
    check("7: a file over an hour old is skipped", mine()["sessions"] == own, list(mine()["sessions"]))
    MF.unlink(); PR._roles_sync(now=t + 550)
    check("7: a missing file is skipped without a crash", mine()["sessions"] == own, list(mine()["sessions"]))
    MF.write_text("{ not json"); PR._roles_sync(now=t + 560)
    check("7: a file that is not JSON is skipped", mine()["sessions"] == own, list(mine()["sessions"]))

    print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.exit(1 if fails else 0)


def part_roles_file_roster():
    """Scenario test: roles.json takes front, back and the project from the board's roster, and the page lists answer only for an agent the roster does not list. Fixture data, no sala, no network, no server process.

The roster and the page lists differ in two ways here: the roster leaves an archived project out, and it lists the agents of a project that has a record entry and no page.

  1  roster answers   an agent front on an archived page and background on an active one is background on the active one; an agent background on a page and front on a pageless project is front there;
                      a Slack agent the roster alone lists is front with its `surface`; no entry has a field the file did not have before
  2  not listed       an agent only an archived page lists is in no board's roster: it has no entry, and nothing is printed
  3  gates            session_roles(), which the server's gates read, still answers from the pages
  4  renamed          the new name of a renamed agent gets what the roster says of the old one
  5  no roster        a roster that cannot be built leaves the file as it was, saying so at each pass; a roster that lists nobody removes no entry
  6  other boards     an agent of another board takes that board's roster; one in no roster stays while some other board's roster was not read; an owed claim stays

    tests/run-suite roles_rosters      → exit 0 / 1"""
    import contextlib, io, json, logging, os, pathlib, re, sys, time
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _stored_roles
    tmp = _scratch.mkdtemp(prefix="rolesfileroster-"); T = pathlib.Path(tmp)       # removed, and locked while this runs, by _scratch
    os.environ["HOME"] = str(T / "home"); (T / "home").mkdir()
    toml = _instance.apply(_instance.base_toml())
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet", STACKSHOT_SALA=f"{tmp}/no-such-sala"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/a", "fleet/a", "state", "brain/projects", "secrets", "touch"): (T / d).mkdir(parents=True)
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text("{}")
    (T / "store/next-id").write_text("10"); (T / "store/anchors.json").write_text("{}")
    MAIN, CLERK, MOVER, ATTIC, CHAT = "demo-shop-main", "demo-shop-clerk", "demo-shop-mover", "demo-attic-only", "demo-desk-chat"
    DESK = "prj_%08x" % 0x2b000009
    def page(key, status, agents):
        (T / f"brain/{key}.md").write_text(f"---\ntype: project\ntitle: {key[9:].title()}\nagents:\n{agents}\nstatus: {status}\n---\n\n# x\n", encoding="utf-8")
    page("projects/shop", "active", f"  {MAIN}: talks to the member\n  background:\n    {CLERK}: keeps the books\n    {MOVER}: moves things")
    page("projects/attic", "archived", f"  {MOVER}: talked about the attic\n  {ATTIC}: sorted the attic")

    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))

    from stackshot.projects import pages as p
    _stored_roles.follow(p, T / "store", T / "brain")
    from stackshot.anchors import anchors as A
    from stackshot.projects import project_registry as PR
    p.cmd_registry(quiet=True)
    record = json.loads((T / "store/project-record.json").read_text(encoding="utf-8"))      # beside the pages' own entries: a project with no page
    record["projects"][DESK] = {"name": "demo-desk", "agents": {
        CLERK: {"role": "front", "mandate_line": "answers at the desk"},
        CHAT: {"role": "front", "mandate_line": "answers in chat", "surface": "slack"}}}
    (T / "store/project-record.json").write_text(json.dumps(record), encoding="utf-8")
    RJ = T / "state/roles.json"
    t = time.time()
    def passes(*at):
        """Run the writer once for each time in `at` → (the file's sessions after the last, the `roster fallback: roles` lines printed)."""
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            for x in at:
                PR._roles_sync(now=x)
        return json.loads(RJ.read_text())["sessions"], [l for l in err.getvalue().splitlines() if l.startswith(("roster fallback:", "roster unread:", "roles.json:"))]

    pages_say = A.file_roles()
    check("0: (setup) the pages call the mover front on the archived page, the clerk background, and do not know the chat agent",
          pages_say.get(MOVER) == {"role": "front", "project": "projects/attic"} and pages_say.get(CLERK) == {"role": "back", "project": "projects/shop"} and CHAT not in pages_say, pages_say)

    S, lines = passes(t, t + 20)
    check("1: front on an archived page, background on a live one → background on the live one", S.get(MOVER) == {"role": "back", "project": "projects/shop"}, S.get(MOVER))
    check("1: front on a pageless project the roster lists → front there", S.get(CLERK) == {"role": "front", "project": DESK}, S.get(CLERK))
    check("1: a Slack agent only the roster lists is front, with its surface", S.get(CHAT) == {"role": "front", "project": DESK, "surface": "slack"}, S.get(CHAT))
    check("1: an agent both agree on is as it was", S.get(MAIN) == {"role": "front", "project": "projects/shop"}, S.get(MAIN))
    check("1: no entry has a new field", all(set(e) <= {"role", "project", "surface", "keeper", "page_owed", "live", "renamed_to"} for e in S.values()), S)
    check("2: an agent no roster lists has no entry", ATTIC not in S, S.get(ATTIC))
    check("2: …and nothing is printed", lines == [], lines)
    listed = S
    gates = A.session_roles()
    check("3: session_roles() is the pages' answer still", gates.get(MOVER) == pages_say[MOVER] and gates.get(CLERK) == pages_say[CLERK] and CHAT not in gates, gates)

    try:
        ren = {MOVER: "demo-shop-porter"}
        got = A.file_roles(None, None, ren, PR.roster_build(others={}, renames=ren))
    except TypeError as e:
        got = {"error": str(e)}
    check("4: the new name of a renamed agent gets the roster's answer for the old one", got.get("demo-shop-porter") == {"role": "back", "project": "projects/shop"} and got.get(MOVER, {}).get("renamed_to") == "demo-shop-porter", got)

    real = PR.roster_build
    def broken(*a, **k): raise RuntimeError("no roster today")
    try:
        PR.roster_build = broken
        S, lines = passes(t + 40, t + 60)
        check("5: a roster that cannot be built leaves the file as it was", S == listed, S)
        check("5: …and each pass says so", lines == ["roles.json: not rewritten, the roster cannot be built (RuntimeError)"] * 2, lines)
        PR.roster_build = lambda *a, **k: real({}, {}, {}, {})
        S, lines = passes(t + 4000, t + 4020)
        check("5: a roster that lists nobody removes no entry: the file is as the pages give it", S == pages_say and lines == [], (S, lines))
    finally:
        PR.roster_build = real

    mine = PR.roster_build(others={}, renames={})
    theirs = {ATTIC: {"board": "dev", "projects": [{"project": "projects/shop", "id": DESK, "front": True}]}}
    got = A.file_roles(None, None, {}, mine, others=(theirs, True))
    check("6: an agent of another board takes front and the project from that board's roster", got.get(ATTIC) == {"role": "front", "project": "projects/shop"}, got.get(ATTIC))
    got = A.file_roles(None, None, {}, mine, others=({}, False))
    check("6: in no roster while another board's was not read: it stays as the pages offer it", got.get(ATTIC) == pages_say[ATTIC], got.get(ATTIC))
    record = json.loads((T / "store/project-record.json").read_text())
    record["pending_agents"] = {"prj_%08x" % 0x2b00000a: {"demo-shop-owed": {"front": True, "role": "front", "mandate_line": "new"}}}
    record["ids"] = {"prj_%08x" % 0x2b00000a: "projects/shop"}
    (T / "store/project-record.json").write_text(json.dumps(record), encoding="utf-8")
    got = A.file_roles(None, None, {}, mine, others=({}, True))
    check("6: an owed claim the roster does not list yet keeps its entry", (got.get("demo-shop-owed") or {}).get("page_owed") is True and ATTIC not in got, got)

    print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.exit(1 if fails else 0)


def part_roles_match_sala():
    """Scenario test: the roles list matches what sala runs.

  2  the name-line session of a finished page (status among the retired ones) is marked retired, as is one of a page with user-facing agents; an active page's
     one session is not;
  3  a name line held by several pages is placed on an active page: a page whose status retires it never outranks an active one, however shallow its key; among
     pages that are all finished one is still chosen;
  4  every roles entry carries `live`: whether `sala sessions --json` lists the name; the field is left out (not false) when sala cannot be read (no store, bad exit,
     bad output, a slow read, no executable); sala is read once per build; every other key and entry stays; the roles.json the server writes carries it, and a
     change in who is listed rewrites the file; readers that take extra keys (the hub repo's) still find role and project.

A fake `sala` script stands in for the real one (STACKSHOT_SALA); fixture pages, no network.    tests/run-suite roles_rosters        → exit 0 / 1"""
    import json, os, re, sys, pathlib, logging, stat, time
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _stored_roles
    tmp = _scratch.mkdtemp(prefix="rolessala-"); T = pathlib.Path(tmp)
    toml = _instance.apply(_instance.base_toml(), owner=True)
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml   # never the host's sala store
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/a", "fleet/a", "links", "state/anchor-hub", "brain/projects", "brain/infra", "bin"): (T / d).mkdir(parents=True)
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text("{}")
    (T / "store/next-id").write_text("10"); (T / "store/anchors.json").write_text("{}")

    # the fake sala: mode and listed names come from files beside it; each run is counted
    FAKE = T / "bin/sala"
    FAKE.write_text(f"""#!/usr/bin/env python3
import json, sys, time
d = {str(T / "bin")!r}
open(d + "/calls", "a").write(" ".join(sys.argv[1:]) + "\\n")
mode = open(d + "/mode").read().strip()
if mode == "slow": time.sleep(3)
if mode == "fail": sys.exit(3)
if mode == "garbage": print("not json"); sys.exit(0)
if mode == "nolist": print(json.dumps({{"schema": 1}})); sys.exit(0)
if mode == "child":
    import subprocess
    c = subprocess.Popen(["sleep", "30"], stdout=sys.stdout)
    open(d + "/child.pid", "w").write(str(c.pid))
    time.sleep(30)
names = json.load(open(d + "/names.json"))
al = json.load(open(d + "/aliases.json"))
print(json.dumps({{"schema": 1, "sessions": [{{"id": "id-" + n, "name": n, "state": ("idle" if i % 2 else "live"), "aliases": al.get(n, [])}} for i, n in enumerate(names)]}}))
""", encoding="utf-8")
    FAKE.chmod(FAKE.stat().st_mode | stat.S_IXUSR)
    def sala(mode="ok", names=(), aliases=None):
        (T / "bin/mode").write_text(mode); (T / "bin/names.json").write_text(json.dumps(list(names))); (T / "bin/aliases.json").write_text(json.dumps(aliases or {}))
    def calls():
        f = T / "bin/calls"; return len(f.read_text().splitlines()) if f.exists() else 0
    os.environ["STACKSHOT_SALA"] = str(FAKE)
    sala("ok", [])

    def page(rel, front):
        q = T / "brain" / rel; q.parent.mkdir(parents=True, exist_ok=True); q.write_text("---\n" + front + "\n---\n\n# x\n", encoding="utf-8")
    # a finished page and an active one-session page; a page with a front agent; a name held by several pages
    page("projects/fin.md", "type: project\ntitle: Fin\ndisplay-name: home-fin\nagents:\n  home-fin: talks\nstatus: done")
    page("projects/act.md", "type: project\ntitle: Act\ndisplay-name: home-act\nagents:\n  home-act: talks\nstatus: active")
    page("projects/line-only.md", "type: project\ntitle: Line only\ndisplay-name: home-line-only\nstatus: active")
    page("projects/served.md", "type: project\ntitle: Served\ndisplay-name: home-served\nagents:\n  home-served-main: talks\n  background:\n    home-served-bg: builds\nstatus: active")
    page("projects/multi-old.md", "type: project\ntitle: Multi old\ndisplay-name: home-multi\nagents:\n  home-multi: talks\nstatus: completed")
    page("ops/multi-new.md", "type: note\ntitle: Multi new\ndisplay-name: home-multi\nhub: projects/act\nagents:\n  home-multi: talks\nstatus: active")
    page("projects/multi-note/sub.md", "type: project\ntitle: Multi sub\ndisplay-name: home-multi\nagents:\n  home-multi: talks\nstatus: archived")
    page("projects/gone-a.md", "type: project\ntitle: Gone a\ndisplay-name: home-gone\nagents:\n  home-gone: talks\nstatus: retired")
    page("ops/gone-b/deep.md", "type: note\ntitle: Gone b\ndisplay-name: home-gone\nagents:\n  home-gone: talks\nstatus: closed")
    # a project that marks its keeper (a docs agent, not the builder); the same agent is also a front agent of a project that sorts first, so its best role is on the other project
    page("projects/marked.md", "type: project\ntitle: Marked\ndisplay-name: home-marked\nkeeper: home-marked-docs\nagents:\n  home-marked-main: talks\n  home-marked-docs: keeps the docs\n  background:\n    home-marked-bg: builds\nstatus: active")
    page("projects/aaa-other.md", "type: project\ntitle: Other\ndisplay-name: home-aaa\nagents:\n  home-marked-docs: also talks here\nstatus: active")
    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))
    from stackshot.projects import pages as p
    _stored_roles.follow(p, T / "store", T / "brain")
    from stackshot.anchors import anchors as A
    from stackshot.fleet import clients as C
    from stackshot.web import server
    from stackshot.projects import project_registry as _projects_registry
    p.cmd_registry(quiet=True); R = A.registry()      # the published page rows with the record laid over them, as the server reads them
    check("(setup) the fixture registry lists the pages and their statuses", R["projects/fin"].get("status") == "done" and R["ops/multi-new"].get("hub") == "projects/act", {k: (v.get("status"), v.get("session")) for k, v in R.items()})

    # ---- 2. a name line holds no role; a listed agent keeps its role on a finished page too
    RL = A.session_roles(R)
    check("2: the display-name line of a page is no session: a one-session page, a finished page and a page with agents have no entry for it", not any(n in RL or n in A.file_roles(R) for n in ("home-line-only", "home-served")), (RL.get("home-line-only"), RL.get("home-served")))
    check("2: …an agent listed on a finished page keeps its front role, project the page, and is not retired", RL.get("home-fin") == {"role": "front", "project": "projects/fin"} and A.file_roles(R).get("home-fin") == RL.get("home-fin"), RL.get("home-fin"))
    check("2: …an agent of an active page is front in session_roles and in file_roles alike", RL.get("home-act") == {"role": "front", "project": "projects/act"} and A.file_roles(R).get("home-act") == RL.get("home-act"), RL.get("home-act"))
    check("2: …agents are unchanged: a front and a background agent of the served page", RL.get("home-served-main") == {"role": "front", "project": "projects/served"} and RL.get("home-served-bg") == {"role": "back", "project": "projects/served"},
          (RL.get("home-served-main"), RL.get("home-served-bg")))

    # ---- 3. the project of a name held by several pages
    check("3: a name listed on a finished page, a finished sub-page and an active page is placed on the active one", RL.get("home-multi") == {"role": "front", "project": "ops/multi-new"}, RL.get("home-multi"))
    check("3: …a finished page never outranks an active one, even when it has the shallower key and no hub (the active page has a hub line)", R["projects/multi-old"].get("status") == "completed" and "hub" not in R["projects/multi-old"]
          and RL["home-multi"]["project"] != "projects/multi-old", RL.get("home-multi"))
    check("3: …a name held only by finished pages still gets one project (the shallower key)", RL.get("home-gone") == {"role": "front", "project": "projects/gone-a"}, RL.get("home-gone"))
    R2 = {k: dict(v) for k, v in R.items()}; R2["projects/multi-old"]["status"] = "active"
    check("3: …two active pages: the usual ranking (no hub, shallower key) still decides", A.session_roles(R2).get("home-multi", {}).get("project") == "projects/multi-old", A.session_roles(R2).get("home-multi"))
    R3 = {k: dict(v) for k, v in R.items()}; R3["ops/multi-new"] = dict(R3["ops/multi-new"], agents={}, back_agents={"home-multi": "builds"})
    check("3: …a front agent listed on a finished page still outranks a background listing on an active one (the role order is unchanged)", A.session_roles(R3).get("home-multi", {}).get("role") == "front"
          and A.session_roles(R3)["home-multi"]["project"] == "projects/multi-old", A.session_roles(R3).get("home-multi"))

    # ---- 4. the live flag
    check("4: no `live` field when no live set is given (existing callers)", all("live" not in e for e in RL.values()) and all("live" not in e for e in A.file_roles(R).values()))
    LV = {"home-act", "home-served-main", "home-other-session"}
    RLL = A.session_roles(R, LV); FRL = A.file_roles(R, LV)
    check("4: with a live set every entry carries live true/false by whether the set lists its name", all(isinstance(e.get("live"), bool) for e in RLL.values()) and {n for n, e in RLL.items() if e["live"]} == {"home-act", "home-served-main"},
          {n: e["live"] for n, e in RLL.items()})
    check("4: …the same in file_roles, whose front upgrade still applies", FRL["home-act"] == {"role": "front", "project": "projects/act", "live": True} and FRL["home-fin"]["live"] is False, (FRL.get("home-act"), FRL.get("home-fin")))
    check("4: …nothing else changes: every entry minus live equals the entry without a live set, and no entry is added or dropped",
          set(RLL) == set(RL) and {n: {k: v for k, v in e.items() if k != "live"} for n, e in RLL.items()} == RL and {n: {k: v for k, v in e.items() if k != "live"} for n, e in FRL.items()} == A.file_roles(R))
    check("4: …an empty live set (sala lists nobody) reads false for everyone, not omitted", all(e["live"] is False for e in A.session_roles(R, set()).values()))

    # sala_live: gated on the fleet store; reads the fake sala
    check("4: sala_live reads nothing when no fleet store is configured ([client] session_links empty): None, sala not run", A.sala_live() is None and calls() == 0, calls())
    C._links_dir = lambda: T / "links"               # a configured store: the reader may run sala
    sala("ok", ["home-act", "home-served-main", "home-idle"])
    check("4: sala_live → the set of names `sala sessions --json` lists (any state), one run, with the args sessions --json", A.sala_live() == {"home-act", "home-served-main", "home-idle"} and calls() == 1
          and (T / "bin/calls").read_text().strip() == "sessions --json", ((T / "bin/calls").read_text(), calls()))
    for mode in ("fail", "garbage", "nolist"):
        sala(mode, ["home-act"])
        check(f"4: sala_live → None when sala answers badly ({mode})", A.sala_live() is None)
    sala("slow", ["home-act"]); t0 = time.time()
    check("4: sala_live → None when the read is slower than the timeout, and returns at the timeout", A.sala_live(timeout=0.5) is None and time.time() - t0 < 2.5, time.time() - t0)
    # aliases: a roles key that is an alias of a live session reads live
    sala("ok", ["home-act", "home-served-main"], {"home-act": ["home-act-old", "home-act-older"], "home-served-main": []})
    check("4: sala_live → each session's name and every alias of it", A.sala_live() == {"home-act", "home-act-old", "home-act-older", "home-served-main"}, A.sala_live())
    AL = A.session_roles(R, A.sala_live())
    check("4: an entry named by an alias of a live session reads live: true; a name sala knows neither way reads false", AL["home-act"]["live"] is True and AL["home-fin"]["live"] is False, (AL["home-act"], AL["home-fin"]))
    sala("ok", ["home-live-name"], {"home-live-name": ["home-act"]})
    check("4: …a roles key that is only an alias (sala lists the session under a newer name) reads live: true", A.session_roles(R, A.sala_live())["home-act"]["live"] is True)
    sala("ok", ["home-live-name"], {"home-live-name": ["home-fin"]})
    # a child holding the output pipe: the timeout kills sala's whole process group and returns at the timeout
    sala("child", ["home-act"]); t0 = time.time(); cp = T / "bin/child.pid"
    try:
        got = A.sala_live(timeout=0.5); took = time.time() - t0
        time.sleep(0.3)
        pid = int(cp.read_text()) if cp.exists() else 0
        alive = False
        if pid:
            try: os.kill(pid, 0); alive = not (pathlib.Path(f"/proc/{pid}/stat").read_text().split(")")[-1].split()[0] == "Z")
            except OSError: alive = False
        check("4: sala_live → None at the timeout when sala started a child that keeps the output open, and the child is killed with it", got is None and took < 2.5 and pid > 0 and not alive, (got, took, pid, alive))
    finally:
        try:
            pid = int(cp.read_text())
            if os.readlink(f"/proc/{pid}/exe").endswith("/sleep"): os.kill(pid, 9)      # only the fake's own sleep child
        except (OSError, ValueError): pass
    sala("ok", ["home-act"]); os.environ["STACKSHOT_SALA"] = str(T / "bin/no-such-sala")
    check("4: sala_live → None when there is no executable (never raises)", A.sala_live() is None)
    os.environ["STACKSHOT_SALA"] = str(FAKE)

    # the server's roles.json: live on every entry, sala read once per build, a change in who is listed rewrites it
    RJ = T / "state/roles.json"; t1 = time.time()
    sala("ok", ["home-act", "home-served-main"]); c0 = calls()
    check("roles.json: written, with live on every entry; sala was read exactly once for the build", _projects_registry._roles_sync(now=t1) is True and calls() == c0 + 1, (calls() - c0))
    j = json.loads(RJ.read_text()); S = j["sessions"]
    check("roles.json: …each entry holds role, project and live; the live ones are the names sala lists", all({"role", "project", "live"} <= set(e) for e in S.values()) and {n for n, e in S.items() if e["live"]} == {"home-act", "home-served-main"},
          {n: e for n, e in S.items()})
    unrostered = {"home-fin", "home-gone"}                      # listed on finished pages only, which the board's roster leaves out
    check("roles.json: …entries minus live are what file_roles gives, but for the agents no roster lists", {n: {k: v for k, v in e.items() if k not in ("live", "id")} for n, e in S.items()} == {n: e for n, e in A.file_roles(R).items() if n not in unrostered},
          S)
    check("roles.json: …unchanged and fresh → not rewritten", _projects_registry._roles_sync(now=t1 + 60) is False)
    sala("ok", ["home-act", "home-served-main", "home-served-bg"])
    check("roles.json: …a session starting in sala rewrites it (live flips)", _projects_registry._roles_sync(now=t1 + 80) is True and json.loads(RJ.read_text())["sessions"]["home-served-bg"]["live"] is True)
    sala("fail", [])
    check("roles.json: …sala unreadable → the file is rewritten without the field on any entry (not false for everyone), every other key kept", _projects_registry._roles_sync(now=t1 + 100) is True
          and all("live" not in e for e in json.loads(RJ.read_text())["sessions"].values()) and set(json.loads(RJ.read_text())["sessions"]) == set(S), json.loads(RJ.read_text())["sessions"].get("home-act"))

    # the start's read, begun before the roles build (anchors.sala_rows_later): the build takes its rows, and sala is run once, by the earlier read
    sala("ok", ["home-act"]); c0 = calls(); later = A.sala_rows_later()
    rows0 = later()
    sala("ok", ["home-act", "home-served-main"])               # sala changed after the early read: the build that is handed it goes by the early rows
    check("start read: the early read gives the rows sala_rows gives, and a second ask gives the same rows without running sala again", rows0 is not None and [r["name"] for r in rows0] == ["home-act"] and later() == rows0 and calls() == c0 + 1, (rows0, calls() - c0))
    check("start read: the roles build handed it writes the file from those rows and runs sala no more", _projects_registry._roles_sync(now=t1 + 1000, rows_of=later) is True
          and {n for n, e in json.loads(RJ.read_text())["sessions"].items() if e["live"]} == {"home-act"} and calls() == c0 + 1, calls() - c0)
    check("start read: with no early read the build reads sala itself, as before", _projects_registry._roles_sync(now=t1 + 2000) is True
          and {n for n, e in json.loads(RJ.read_text())["sessions"].items() if e["live"]} == {"home-act", "home-served-main"} and calls() == c0 + 2, calls() - c0)
    sala("fail", [])
    check("start read: sala unreadable → the early read gives None (the roles go without live), never raises", A.sala_rows_later()() is None)

    # the readers in the hub repo take an entry by .get("role"), .get("project"), .get("retired"); an extra key changes none of them
    S = json.loads((sala("ok", ["home-act"]), _projects_registry._roles_sync(now=t1 + 120), RJ.read_text())[2])["sessions"]
    check("readers: an entry with `live` still has role, project and (where it applies) retired as strings/booleans of the same shape",
          all(isinstance(e["role"], str) and isinstance(e["project"], str) and set(e) <= {"role", "project", "retired", "page_owed", "live", "keeper", "id"} for e in S.values()), S)

    # a marked keeper: the entry carries `"keeper": true`, and sala's parser (lib/sessions.py load_roles: only a front or back role that is not retired, with its project) reads every entry as it does without the key
    def sala_reads(sessions):      # the rule of sala's load_roles, written out: a front or back entry that is not retired → (role, project)
        return {n: (e["role"], e["project"] if isinstance(e.get("project"), str) and e["project"].strip() else None) for n, e in sessions.items() if isinstance(e, dict) and e.get("role") in ("front", "back") and e.get("retired") is not True}
    sala("ok", ["home-act"]); _projects_registry._roles_sync(now=t1 + 140)
    MS = json.loads(RJ.read_text())["sessions"]
    check("keeper: a marked agent's roles.json entry carries keeper true and keeps its front role; its project's name line is no entry; no other agent of the project is flagged",
          MS["home-marked-docs"].get("keeper") is True and MS["home-marked-docs"]["role"] == "front" and "home-marked" not in MS and not any(e.get("keeper") for n, e in MS.items() if n.startswith("home-marked-") and n != "home-marked-docs"), {n: e for n, e in MS.items() if "marked" in n})
    check("keeper: an agent that is the marked keeper of one project and a front agent of another (its best role on the project that sorts first) still carries the flag, and the project stays the best one",
          MS["home-marked-docs"]["project"] == "projects/aaa-other" and MS["home-marked-docs"].get("keeper") is True, MS["home-marked-docs"])
    check("keeper: sala's parser reads every entry the same with the key as without it (the key is ignored), and reads the marked agent as front on its project",
          sala_reads(MS) == sala_reads({n: {k: v for k, v in e.items() if k != "keeper"} for n, e in MS.items()}) and sala_reads(MS)["home-marked-docs"] == ("front", "projects/aaa-other") and sala_reads(MS)["home-marked-bg"][0] == "back", sala_reads(MS))
    check("keeper: the keys an entry carries are the known ones (role, project, retired, page_owed, live, id, and keeper)", all(set(e) <= {"role", "project", "retired", "page_owed", "live", "keeper", "id"} for e in MS.values()), MS)

    print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.exit(1 if fails else 0)


def part_roster_pin():
    """Characterization: what the front lookups answer and what roles.json holds, for agents of two boards, as it stood with the page lists behind the roster. Fixture data, no sala, no network, no server process.

  1  front lookups    a project the roster lists a front agent of: every lookup answers that agent
  2  two boards       roles.json holds this board's agents and the second board's (its roles-own.json, its roster.json and the stub page its projects-own.json fills), each as the pages offer it
  3  front door       with the board's `back` field set, a line for the board's front agent goes to the back session, any other agent's to itself
  4  other unread     no roles-own.json of the second board, and its roster.json missing, over an hour old or not a roster: its agents keep their entries

    tests/run-suite roles_rosters      → exit 0 / 1"""
    import json, logging, os, pathlib, re, sys, time
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _stored_roles
    tmp = _scratch.mkdtemp(prefix="rosterpin-"); T = pathlib.Path(tmp)       # removed, and locked while this runs, by _scratch
    os.environ["HOME"] = str(T / "home"); (T / "home").mkdir()
    base = _instance.apply(_instance.base_toml(), owner=True)
    base = base.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in base
    def toml_of(root, extra=""):
        t = base
        for key, val in (("repo", root), ("store", f"{root}/store"), ("markdown", f"{root}/board.md"), ("brain", f"{root}/brain"),
                         ("state", f"{root}/state"), ("secrets", f"{root}/secrets"), ("project_touch", f"{root}/touch"), ("rules", f"{root}/RULES.md"), ("timezone", "Asia/Dubai")):
            t, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', t); assert n == 1, key
        t, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', t); assert n == 1
        return t + extra
    main = T / "main"; dev = T / "boards/dev"
    for root in (main, dev):
        for d in ("store/a", "state", "brain/projects", "secrets", "touch"): (root / d).mkdir(parents=True)
        (root / "store/next-id").write_text("10"); (root / "store/anchors.json").write_text("{}")
    (main / "stackshot.toml").write_text(toml_of(main, f'\n[board_create]\nboards_dir = "{T / "boards"}"\n'), encoding="utf-8")
    (dev / "stackshot.toml").write_text(toml_of(dev), encoding="utf-8")
    (main / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    (T / "fleet/a").mkdir(parents=True); (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"})); (T / "fleet/a/sessions.json").write_text("{}")
    os.environ.update(STACKSHOT_CONFIG=str(main / "stackshot.toml"), STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=str(T / "fleet"), STACKSHOT_SALA=str(T / "no-such-sala")); os.environ.pop("STACKSHOT_URL", None)
    (main / "brain/projects/mine.md").write_text("---\ntype: project\ntitle: Mine\nagents:\n  home-desk: talks\n  background:\n    home-hand: builds\nstatus: active\n---\n\n# x\n", encoding="utf-8")
    (main / "brain/projects/moved.md").write_text("---\ntype: project\ntitle: Moved\nstatus: active\n---\n\nmoved to the other board\n", encoding="utf-8")
    PID = "prj_%08x" % 0x2c000001
    def put(name, doc, age=0.0):
        f = dev / "state" / name; f.write_text(doc if isinstance(doc, str) else json.dumps(doc)); os.utime(f, (time.time() - age,) * 2)
    ROSTER = {"schema": 1, "board": "dev", "agents": {n: {"board": "dev", "kind": "session", "front": fr, "aliases": [], "projects": [{"project": "projects/moved", "id": PID, "front": fr, "roles": []}]}
                                                     for n, fr in (("dev-desk", True), ("dev-hand", False))}}
    DEV = {"dev-desk": {"role": "front", "project": "projects/moved"}, "dev-hand": {"role": "back", "project": "projects/moved"}}
    put("projects-own.json", {"projects": {PID: {"id": PID, "key": "projects/moved", "agents": {"dev-desk": {"role": "front", "front": True, "mandate_line": "talks"}, "dev-hand": {"role": "builder", "front": False, "mandate_line": "builds"}}}}})
    put("roles-own.json", {"generated": "2026-12-03T00:00:00Z", "sessions": DEV})
    put("roster.json", ROSTER)

    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))
    from stackshot.projects import pages as p
    _stored_roles.follow(p, T / "store", T / "brain")
    from stackshot.web import server  # noqa: F401  — installs the item readers' hooks
    from stackshot.anchors import anchors as A
    from stackshot.core import config as _cfg
    import _door
    from stackshot.fleet import front_door as FD
    from stackshot.model import contact as C
    from stackshot.projects import project_registry as PR
    from stackshot.router import router as RT
    from stackshot.service import item_read as IR
    p.cmd_registry(quiet=True)
    (main / "store/project-record.json").write_text(json.dumps({"projects": {"prj_%08x" % 0x2c000002: {"name": "home-mine", "page": "projects/mine", "agents": {
        "home-desk": {"role": "front", "front": True, "mandate_line": "talks"}, "home-hand": {"role": "builder", "front": False, "mandate_line": "builds"}}}}}))
    RJ = main / "state/roles.json"
    t = time.time()
    PR._roles_sync(now=t)

    def lookups(key):
        cx = RT.Context()
        return {"contact_main": A.contact_main(key), "has_front": A.has_front(key), "fallback_main": A.fallback_main(key), "router agents": list(cx.agents(key)[0]),
                "router has_front": cx.has_front(key), "contact fronts": list(C.fronts(key, A.registry())),
                **{r: IR._front_keepers(key, r) for r in ("question", "job_alert", "item_open", "terminal_prompt")}}
    def answers(front):
        return {"contact_main": front, "has_front": True, "fallback_main": front, "router agents": [front], "router has_front": True, "contact fronts": [front],
                **{r: [front] for r in ("question", "job_alert", "item_open", "terminal_prompt")}}
    got = lookups("projects/mine")
    check("1: every front lookup answers the front agent the roster lists", got == answers("home-desk"), got)

    def sessions():
        return {n: {k: v for k, v in e.items() if k != "id"} for n, e in json.loads(RJ.read_text())["sessions"].items()}
    WANT = {"home-desk": {"role": "front", "project": "projects/mine"}, "home-hand": {"role": "back", "project": "projects/mine"}, **DEV}
    check("2: the registry offers the second board's agents on the stub page", set(A.registry()["projects/moved"].get("agents") or {}) == {"dev-desk", "dev-hand"}, A.registry()["projects/moved"])
    check("2: roles.json holds both boards' agents", sessions() == WANT, sessions())

    _door.front({**(_cfg.CFG.get("front") or {}), "agent": "home-desk", "back": "home-hand"})
    got = (FD.door_front(), FD.door_for("home-desk"), FD.door_for("dev-desk"), FD.door_for("home-hand"))
    check("3: a line for the front agent goes to the back session, another agent's to itself", got == ("home-desk", "home-hand", "", ""), got)

    at = t
    (dev / "state/roles-own.json").unlink()      # so only the pages could give the second board's agents their entries
    for name, doc, age in (("missing", None, 0), ("over an hour old", {**ROSTER, "agents": {}}, 2 * 3600), ("not JSON", "{ no", 0), ("no agents map", {"board": "dev"}, 0)):
        (dev / "state/roster.json").unlink(missing_ok=True)
        if doc is not None: put("roster.json", doc, age)
        RJ.unlink(); at += 100; PR._roles_sync(now=at)
        check(f"4: the second board's roster {name}: its agents keep their entries", sessions() == WANT, sessions())

    print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.exit(1 if fails else 0)


_parts.main(__file__, "roles_rosters", [("roles_all_boards", part_roles_all_boards, []), ("roles_file_roster", part_roles_file_roster, []), ("roles_match_sala", part_roles_match_sala, []), ("roster_pin", part_roster_pin, [])])
