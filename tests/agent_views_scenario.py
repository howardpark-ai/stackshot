"""What an agent's row and surface show: the live view, a board of one and the surface.

Each part below was a suite of its own; tests/_parts.py runs each in a child process of its own (a fresh interpreter, scratch folder and config), so no part sees another's state.

    tests/run-suite agent_views  -> exit 0 / 1"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _parts


def part_agent_live_view():
    """Scenario test for the board's session lists on roles.json's live flag — fixture data, no live store, no network, no server process (the render
module is imported and called in-process, on a temporary config).

Covers: an agent whose live flag is false is not drawn in a project page's Sessions section (a hub's agents and background agents, and a project's
single session) nor on the index; one whose flag is true is; a name roles.json does not know, and a roles.json written while sala could not be read
(no flag anywhere), hide nothing; an agent that owns an open item stays on the index whatever its flag; the agents of an archived project (its page
status is one of retired_statuses) are drawn inside a `<details>` group titled "Archived" that starts closed, on the project page, and on the index as the foldable Archived group (home's heading, count and fold);
and the project listing the picker reads is unchanged by the flag.

    tests/run-suite agent_views        → exit 0 / 1"""
    import json, os, re, sys, pathlib, logging, time
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _stored_roles
    tmp = _scratch.mkdtemp(prefix="livetest-"); T = pathlib.Path(tmp)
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
    for d in ("store/a", "fleet/a", "state/anchor-hub", "brain/projects", "brain/infra", "secrets"): (T / d).mkdir(parents=True)
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    NAMES = ("work-live-main", "work-live-docs", "work-live-idle", "work-live-bot", "work-live-gone", "work-solo", "work-done-main", "work-done-docs")
    U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate(NAMES, 1)}
    (T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a", "url": "", "seen": "x"} for n, u in U.items()}))
    (T / "store/next-id").write_text("10"); (T / "store/anchors.json").write_text("{}")
    def page(rel, front):
        q = T / "brain" / rel; q.parent.mkdir(parents=True, exist_ok=True); q.write_text("---\n" + front + "\n---\n\n# x\n", encoding="utf-8")
    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:600]}" if got is not None else ""))

    page("projects/live.md", "type: project\ntitle: Live proj\ndisplay-name: work-live\nagents:\n  work-live-main: talks to the owner\n  work-live-docs: keeps the docs\n  work-live-idle: has no session\n"
                             "  background:\n    work-live-bot: sweeps\n    work-live-gone: has no session either\nstatus: active")
    page("projects/solo.md", "type: project\ntitle: Solo proj\ndisplay-name: work-solo\nagents:\n  work-solo: the only session\nstatus: active")
    page("projects/done.md", "type: project\ntitle: Done proj\ndisplay-name: work-done\nagents:\n  work-done-main: was the contact\n  work-done-docs: kept the docs\nstatus: archived")
    from stackshot.projects import pages as p; from stackshot.anchors import anchors as _A; from stackshot.projects import projects as prj
    _stored_roles.follow(p, T / "store", T / "brain")
    from stackshot.web.ui import render as ui_render
    p.cmd_registry(quiet=True)
    now = time.time()
    def item(n, proj, owner):
        (T / f"store/a/{n}.json").write_text(json.dumps({"id": n, "subject": f"[home] item {n}", "status": "open", "description": "x", "created": now, "updated": now,
                                                         "metadata": {"project": proj, "owner": U[owner], "mover": U[owner]}}))
    item(901, "projects/live", "work-live-main"); item(902, "projects/live", "work-live-gone")      # work-live-gone owns an open item although it has no session
    item(903, "projects/solo", "work-solo"); item(904, "projects/done", "work-done-main")
    ROLES = T / "state/roles.json"
    def roles(flags):
        """roles.json as the server writes it, `live` as given ({name: bool or None for no flag}); None = no file."""
        if flags is None:
            ROLES.unlink(missing_ok=True); return
        ROLES.write_text(json.dumps({"generated": "2026-11-01T00:00:00Z", "sessions": {n: {"role": "front", "project": "x"} | ({} if v is None else {"live": v}) for n, v in flags.items()}}))
    def board(): return ui_render.Board(f"{tmp}/store")
    def text(h): return re.sub(r"\s+", " ", re.sub(r"<[^>]*>", " ", h))
    def index_of(bd):
        return bd.projects_table()

    # ---- the flag's reader
    roles({"a": True, "b": False, "c": None}); check("roles_live: a boolean per name, a name with no flag left out", _A.roles_live() == {"a": True, "b": False}, _A.roles_live())
    roles(None); check("roles_live: no file gives {}", _A.roles_live() == {})
    ROLES.write_text("not json"); check("roles_live: a damaged file gives {}", _A.roles_live() == {})

    # ---- a hub project page
    LIVE = {"work-live-main": True, "work-live-docs": True, "work-live-idle": False, "work-live-bot": True, "work-live-gone": False}
    roles(LIVE); bd = board(); n, h = bd.sessions_html("projects/live")
    check("project page: an agent whose live flag is false is not drawn (a front and a background one)", "work-live-idle" not in h and "work-live-gone" not in h, text(h))
    check("project page: an agent whose live flag is true is drawn", all(x in h for x in ("work-live-main", "work-live-docs", "work-live-bot")), text(h))
    check("project page: the Sessions count is the drawn ones", n == 3, n)
    check("project page: an active project has no Archived group", "Archived" not in h and "<details" not in h, h)
    check("picker listing: still carries every agent of the project (the flag hides nothing there)", set(prj.ref("projects/live")["agents"]) == set(LIVE), prj.ref("projects/live")["agents"])
    roles({**LIVE, "work-live-idle": True}); h2 = board().sessions_html("projects/live")[1]
    check("project page: the same agent is drawn once its flag turns true", "work-live-idle" in h2, text(h2))
    roles(None); n3, h3 = board().sessions_html("projects/live")
    check("no roles.json: nothing is hidden", n3 == 5 and all(x in h3 for x in LIVE), (n3, text(h3)))
    roles({k: None for k in LIVE}); n4, h4 = board().sessions_html("projects/live")
    check("a roles.json written while sala could not be read (no flag anywhere): nothing is hidden", n4 == 5 and all(x in h4 for x in LIVE), (n4, text(h4)))
    roles({"work-live-main": True}); n5, h5 = board().sessions_html("projects/live")
    check("a name roles.json does not know is shown", n5 == 5, (n5, text(h5)))

    # ---- a project without an agents map
    roles({"work-solo": False}); n6, h6 = board().sessions_html("projects/solo")
    check("single-session project: a session whose live flag is false is not drawn", n6 == 0 and "work-solo" not in h6, (n6, text(h6)))
    roles({"work-solo": True}); n7, h7 = board().sessions_html("projects/solo")
    check("single-session project: a session whose live flag is true is drawn", n7 == 1 and "work-solo" in h7, (n7, text(h7)))

    # ---- an archived project: its agents sit in a closed "Archived" group
    roles({"work-done-main": True, "work-done-docs": False}); n8, h8 = board().sessions_html("projects/done")
    check("archived project page: the live agents sit inside a details group titled Archived, closed by default", n8 == 1 and h8.startswith('<details class="archived"><summary>Archived') and h8.endswith("</details>")
          and "open" not in re.match(r"<details[^>]*>", h8).group(0) and "work-done-main" in h8, text(h8))
    check("archived project page: its agent with no live session is not drawn either", "work-done-docs" not in h8, text(h8))
    roles(None); n9, h9 = board().sessions_html("projects/done")
    check("archived project page: with no flags both agents are in the one group", n9 == 2 and h9.count("<details") == 1 and "work-done-docs" in h9 and h9.index("<summary>Archived") < h9.index("work-done-main"), text(h9))
    roles({"work-done-main": False, "work-done-docs": False}); n10, h10 = board().sessions_html("projects/done")
    check("archived project page: with no live agent there is no empty group", n10 == 0 and "<details" not in h10, h10)

    # ---- the Projects page table
    roles({**LIVE, "work-done-main": True, "work-done-docs": False}); bd = board(); sec = index_of(bd)
    names = {x[0].split("/", 1)[-1] for x in bd.index_lines("projects/live", bd.by_proj.get("projects/live", []))}
    check("index_lines: live agents and the owner of an open item are kept, a not-live agent that owns nothing is dropped", "work-live-main" in names and "work-live-gone" in names and "work-live-idle" not in names, names)
    check("index: a not-live agent that owns nothing is absent", "work-live-idle" not in sec, text(sec)[:500])
    AH = '<details class="fold sfold" data-fold="projects.archived"><summary><h3 class="iscope">Archived <span class="count">1</span></h3></summary>'
    def at(nm):     # where an agent's name is drawn; a "?" may follow it after a space
        return re.search(">" + re.escape(nm) + "[ <]", sec).start()
    check("index: the archived project sits in one closed Archived fold (home's heading and count), after the active projects", sec.count(AH) == 1
          and sec.index(AH) < at("work-done-main") and at("work-live-main") < sec.index(AH) and at("work-solo") < sec.index(AH), text(sec)[:600])
    check("index: the group is not open", not re.search(r'<details class="fold sfold" data-fold="projects.archived"[^>]*\bopen', sec))
    check("index: the markup stays balanced (details and tables)", sec.count("<details") == sec.count("</details>") and sec.count("<table") == sec.count("</table>"), (sec.count("<details"), sec.count("</details>"), sec.count("<table"), sec.count("</table>")))
    roles(None); sec2 = index_of(board())
    check("index: with no flags the unlisted-live agents show as before, and the Archived group is still there", "work-live-idle" in sec2 and sec2.count(AH) == 1, text(sec2)[:400])
    (T / "store/a/904.json").unlink(); (T / "brain/projects/done.md").unlink(); p.cmd_registry(quiet=True)      # the archived project goes: its item and its page
    sec3 = index_of(board())
    check("index: with no archived project on it there is no Archived group", "Archived" not in sec3, text(sec3)[:300])

    print(("ok" if not fails else "FAILED") + f": agent live view scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else "")); sys.stdout.flush(); os._exit(1 if fails else 0)


def part_agent_one_board():
    """Scenario test: an agent belongs to exactly one board, refused at write time by agent_add.

Same two real boards as roles_all_boards (this board and a second one in its boards_dir); the second board's project record stands for the agents it lists.

  1  same board   adding an agent to a project of this board, and the same agent again, works
  2  other board  adding an agent that is listed on a project of another board is refused (409) with a message that names the agent, that board, and the fix (agent-retire there, or another name);
                  the name is matched without case, and nothing is written to this board's record
  3  not a clash  an agent retired on the other board (gone from its map), one on an archived project there, and one whose roles entry there carries renamed_to, are each added
  4  padded name   a name with spaces round it is the same agent: refused when the other board lists it, and the same entry (not a second one) when this board does
  5  roles file    the other board's roles-own.json missing, not JSON, or with `sessions` not an object says nothing of a rename, so the project record's listing stands: refused (409)
  6  record file   the other board's project record missing or not JSON lists nobody (a board that cannot be read lists nobody): the agent is added
 6b  home board   on another board's process, the home instance beside the boards folder counts: its agent is refused (409); a move off it and its own user agent pass
 6c  pending there a pending row of another board's project is a listing (409), one of an archived project is not
 6d  pending here  another board cannot add a name pending here, so folding the row in leaves the agent on one board
 10  agent names   the audit's `agent name off its board's convention` line: an agent of an active project of this board whose name is not `<board name>-<suffix>` is one line for the builder; the names `[board] name_exempt` lists, an archived project's agent, the personal board's user agent and a board with no name of its own are not flagged

    tests/run-suite agent_views        -> exit 0 / 1"""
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
    (main / "stackshot.toml").write_text(toml_of(main, f'\n[board_create]\nboards_dir = "{T / "boards"}"\nmembers_file = "{T / "members/members.json"}"\n'), encoding="utf-8")
    (dev / "stackshot.toml").write_text(toml_of(dev), encoding="utf-8")
    (main / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    (T / "fleet/a").mkdir(parents=True); (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"})); (T / "fleet/a/sessions.json").write_text("{}")
    os.environ.update(STACKSHOT_CONFIG=str(main / "stackshot.toml"), STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=str(T / "fleet"), STACKSHOT_SALA=str(T / "no-such-sala")); os.environ.pop("STACKSHOT_URL", None)


    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))

    from stackshot.core import boards
    from stackshot.projects import pages as p
    _stored_roles.follow(p, T / "store", T / "brain")
    from stackshot.projects import project_verbs as pv
    p.cmd_registry(quiet=True)
    RECORD = main / "store/project-record.json"; DREC = dev / "store/project-record.json"
    def err(fn):
        try: fn(); return None, ""
        except pv.VerbError as e: return e.status, str(e)
    def put_dev(agents, status="active"): DREC.write_text(json.dumps({"projects": {"x": {"page": "projects/dev", "name": "dev", "status": status, "agents": agents}}}))

    pv.create("home-mine", "home", io=None)
    pv.agent_add("home-mine", "home-mine-main", True, "talks")
    put_dev({"infra-eng": {"role": "front", "mandate_line": "builds"}})

    # ---- 1. same board
    check("1: an agent of no other board is added", pv.agent_add("home-mine", "home-mine-doc", False, "writes")["changed"] is True)
    check("1: the same agent again changes nothing", pv.agent_add("home-mine", "home-mine-doc", False, "writes")["changed"] is False)

    # ---- 2. other board
    before = RECORD.read_bytes()
    for nm in ("infra-eng", "INFRA-ENG"):
        st, msg = err(lambda: pv.agent_add("home-mine", nm, True, "builds too"))
        check(f"2: {nm} (listed on the other board) is refused with 409", st == 409, (st, msg))
        check(f"2: …the message names the agent, the board, the project and the fix", nm.lower() in msg.lower() and "dev" in msg and "projects/dev" in msg and "agent-retire" in msg and "another name" in msg, msg)
    check("2: …and nothing was written", RECORD.read_bytes() == before)

    # ---- 3. not a clash
    put_dev({})
    check("3: an agent retired on the other board is added", pv.agent_add("home-mine", "infra-eng", True, "builds")["changed"] is True)
    pv.agent_retire("home-mine", "infra-eng")
    put_dev({"old-eng": {"role": "front", "mandate_line": "x"}}, status="archived")
    check("3: an agent on an archived project of the other board is added", pv.agent_add("home-mine", "old-eng", True, "x")["changed"] is True)
    pv.agent_retire("home-mine", "old-eng")
    put_dev({"was-eng": {"role": "front", "mandate_line": "x"}})
    (dev / "state" / boards.ROLES_FILE).write_text(json.dumps({"sessions": {"was-eng": {"role": "front", "renamed_to": "now-eng"}}}))
    check("3: an agent the other board renamed (renamed_to) is added", pv.agent_add("home-mine", "was-eng", True, "x")["changed"] is True)

    # ---- 4. a padded name
    put_dev({"pad-eng": {"role": "front", "mandate_line": "builds"}})
    before = RECORD.read_bytes()
    st, msg = err(lambda: pv.agent_add("home-mine", " pad-eng ", True, "builds too"))
    check("4: a padded name listed on the other board is refused with 409", st == 409, (st, msg))
    check("4: …and nothing was written", RECORD.read_bytes() == before)
    r1 = pv.agent_add("home-mine", " home-mine-pad ", False, "pads")
    check("4: a padded name is listed stripped", r1["name"] == "home-mine-pad" and r1["changed"] is True, r1)
    check("4: the same name unpadded is the same entry", pv.agent_add("home-mine", "home-mine-pad", False, "pads")["changed"] is False)
    check("4: …and so is another padding", pv.agent_add("home-mine", "  home-mine-pad", False, "pads")["changed"] is False)
    pv.agent_retire("home-mine", "home-mine-pad")
    # the other verbs that take an agent name, given it padded
    pv.agent_add("home-mine", "home-mine-pad", False, "pads")
    check("4: agent_mandate finds a padded name", err(lambda: pv.agent_mandate("home-mine", " home-mine-pad ", "pads more"))[0] is None)
    check("4: agent_rename finds a padded old name", err(lambda: pv.agent_rename("home-mine", " home-mine-pad ", "home-mine-pad2"))[0] is None)
    check("4: agent_retire finds a padded name", pv.agent_retire("home-mine", " home-mine-pad2 ")["result"] == "line removed")


    def err_any(fn):
        try: fn(); return None, ""
        except pv.VerbError as e: return e.status, str(e)
        except Exception as e: return type(e).__name__, str(e)       # a swallow that no longer swallows shows as a failing check, not a crash of the suite


    # ---- 5. the other board's roles-own.json cannot be read: its record still lists the agent, so the agent is refused
    put_dev({"keep-eng": {"role": "front", "mandate_line": "builds"}})
    RO = dev / "state" / boards.ROLES_FILE
    for label, setup in (("missing", lambda: RO.unlink(missing_ok=True)),
                         ("not JSON", lambda: RO.write_text("{not json")),
                         ("empty", lambda: RO.write_text("")),
                         ("no sessions key", lambda: RO.write_text("{}")),
                         ("sessions a list", lambda: RO.write_text('{"sessions": ["keep-eng"]}')),
                         ("sessions null", lambda: RO.write_text('{"sessions": null}')),
                         ("document a list", lambda: RO.write_text("[]")),
                         ("entry not an object", lambda: RO.write_text('{"sessions": {"keep-eng": "renamed"}}'))):
        setup(); before = RECORD.read_bytes()
        st, msg = err_any(lambda: pv.agent_add("home-mine", "keep-eng", True, "builds too"))
        check(f"5: roles file {label}: the agent is refused with 409", st == 409 and "dev" in msg, (st, msg))
        check(f"5: roles file {label}: …and nothing was written", RECORD.read_bytes() == before)

    # ---- 6. the other board's project record cannot be read: it lists nobody
    for label, setup in (("missing", lambda: DREC.unlink(missing_ok=True)), ("not JSON", lambda: DREC.write_text("{not json")), ("not an object", lambda: DREC.write_text("[]"))):
        setup()
        st, msg = err_any(lambda: pv.agent_add("home-mine", "rec-eng", True, "builds"))
        check(f"6: record {label}: the agent is added", st is None, (st, msg))
        pv.agent_retire("home-mine", "rec-eng")

    # ---- 6b. the other board's own process: the home instance beside the boards folder is a board like the others
    DREC.write_text("{}")                                  # the child makes a project there, so the record must be one a write verb reads
    home_toml, dev_toml = T / "stackshot.toml", dev / "stackshot.toml"
    dev_was = dev_toml.read_text(encoding="utf-8")
    home_toml.write_text((main / "stackshot.toml").read_text(encoding="utf-8") + "\n[frontdoor]\n", encoding="utf-8")
    dev_toml.write_text(dev_was + f'\n[board_create]\nboards_dir = "{T / "boards"}"\n', encoding="utf-8")
    kept = RECORD.read_text(encoding="utf-8")
    RECORD.write_text(json.dumps({"projects": {"x": {"page": "projects/home-x", "name": "home-x", "status": "active", "agents": {"home-only-eng": {"mandate_line": "builds"}, "home-front": {"role": "front", "mandate_line": "talks"}}}},
                                  "board": {"front": "home-front"}}), encoding="utf-8")
    child = '''
import json, pathlib, sys, logging
sys.path.insert(0, sys.argv[1]); logging.disable(logging.INFO)
from stackshot.core import boards
from stackshot.projects import project_verbs as pv
pv.create("dev-mine", "home", io=None)
rec = pathlib.Path(sys.argv[2]); out = {}
for name in ("HOME-ONLY-ENG", "home-front"):
    before = rec.read_bytes()
    try: pv.agent_add("dev-mine", name, False, "builds"); out[name] = [None, "", rec.read_bytes() == before]
    except pv.VerbError as e: out[name] = [e.status, str(e), rec.read_bytes() == before]
out["moving"] = boards.one_board_refusal("home-only-eng", (pathlib.Path(sys.argv[3]),))
print(json.dumps(out))
'''
    def on_dev():
        r = __import__("subprocess").run([sys.executable, "-c", child, STACK, str(DREC), str(main / "store")], capture_output=True, text=True, timeout=120, env={**os.environ, "STACKSHOT_CONFIG": str(dev_toml)})
        assert r.returncode == 0, r.stderr[-2000:]
        return json.loads(r.stdout.strip().splitlines()[-1])
    got = on_dev()
    st, msg, same = got["HOME-ONLY-ENG"]
    check("6b: on the other board's process, an agent of the home board is refused with 409, nothing written", st == 409 and "board main" in msg and "projects/home-x" in msg and "agent-retire" in msg and same, got)
    check("6b: …a move off the home board (its store skipped) is no clash", got["moving"] == "", got)
    check("6b: …while the home board is a shared board, its front agent is refused too", got["home-front"][0] == 409, got)
    was = home_toml.read_text(encoding="utf-8")
    assert 'kind = "shared"' in was
    home_toml.write_text(was.replace('kind = "shared"', 'kind = "personal"', 1), encoding="utf-8")
    DREC.write_text("{}")
    got = on_dev()
    check("6b: the home board's user agent (a personal board) is exempt: added on the other board", got["home-front"][0] is None and got["HOME-ONLY-ENG"][0] == 409, got)
    home_toml.unlink(); dev_toml.write_text(dev_was, encoding="utf-8"); RECORD.write_text(kept, encoding="utf-8"); put_dev({})

    # ---- 6c. a pending row of another board is a listing there: it is folded into that project's agents at its first verb
    P = "prj_0000pend"
    def waits(name, status=""):
        ent = {P: {"page": "projects/dev", "name": "dev", "status": status, "agents": {}}} if status else {}
        DREC.write_text(json.dumps({"ids": {P: "projects/dev"}, "projects": ent, "pending_agents": {P: {name: {"front": False, "role": "", "mandate_line": "builds"}}}}))
    for label, status in (("a project with no entry yet", ""), ("an active project", "active")):
        waits("wait-eng", status); before = RECORD.read_bytes()
        st, msg = err(lambda: pv.agent_add("home-mine", "WAIT-ENG", False, "builds"))
        check(f"6c: a name pending on {label} of the other board is refused with 409, nothing written", st == 409 and "board dev" in msg and "projects/dev" in msg and RECORD.read_bytes() == before, (st, msg))
    waits("wait-eng", "archived")
    check("6c: a pending row of an archived project is folded nowhere: the agent is added", pv.agent_add("home-mine", "wait-eng", False, "builds")["changed"] is True)
    pv.agent_retire("home-mine", "wait-eng"); put_dev({})

    # ---- 6d. a name pending here: the other board cannot add it, so the fold at this project's first verb leaves it on one board
    from stackshot.projects import projects as prj
    (main / "brain/projects/waitfold.md").write_text("---\ntype: project\ntitle: Wait fold\ndisplay-name: home-waitfold\nstatus: active\n---\n\n# x\n", encoding="utf-8")
    p.cmd_registry(quiet=True)
    wait_pid = prj.ensure_ids(["projects/waitfold"])["projects/waitfold"]
    prj.add_pending(wait_pid, "home-fold-eng", {"front": False, "role": "", "mandate_line": "builds"})
    home_toml.write_text((main / "stackshot.toml").read_text(encoding="utf-8") + "\n[frontdoor]\n", encoding="utf-8")
    dev_toml.write_text(dev_was + f'\n[board_create]\nboards_dir = "{T / "boards"}"\n', encoding="utf-8")
    DREC.write_text("{}")
    code = child.split("for name in")[0] + '''
try: pv.agent_add("dev-mine", "home-fold-eng", False, "builds"); print(json.dumps(None))
except pv.VerbError as e: print(json.dumps(e.status))
'''
    r = __import__("subprocess").run([sys.executable, "-c", code, STACK, str(DREC)], capture_output=True, text=True, timeout=120, env={**os.environ, "STACKSHOT_CONFIG": str(dev_toml)})
    assert r.returncode == 0, r.stderr[-2000:]
    check("6d: the other board's process is refused a name pending on the home board", json.loads(r.stdout.strip().splitlines()[-1]) == 409, r.stdout)
    home_toml.unlink(); dev_toml.write_text(dev_was, encoding="utf-8")
    pv.agent_mandate("projects/waitfold", "home-fold-eng", "builds more")          # the first verb: the pending row is folded into the entry
    on = boards.agent_boards([boards.main_board(), *[b for b in boards.listing()[0] if not b.main]]).get("home-fold-eng", [])
    check("6d: …and after the fold the agent is listed on one board", [x[0] for x in on] == ["main"], on)
    put_dev({})

    # ---- 7. a rename or an adopt is a registration too: the new name is held to the same rule; a personal board's user agent is exempt
    RK = main / "store/project-record.json"
    put_dev({"shared-a-eng": {"role": "front", "mandate_line": "builds"}})
    pv.agent_add("home-mine", "home-mine-ren", False, "renames")
    before = RK.read_bytes()
    for nm in ("shared-a-eng", "SHARED-A-ENG"):
        st, msg = err(lambda: pv.agent_rename("home-mine", "home-mine-ren", nm))
        check(f"7: renaming to {nm}, listed on the other board, is refused with 409", st == 409, (st, msg))
        check(f"7: …the text names the other board and the way out", "dev" in msg and "agent-retire" in msg and "another name" in msg, msg)
    check("7: …and nothing was written", RK.read_bytes() == before)
    check("7: renaming to a name no board lists passes", err(lambda: pv.agent_rename("home-mine", "home-mine-ren", "home-mine-ren2"))[0] is None)
    check("7: …and a rename back, on this board alone, passes", err(lambda: pv.agent_rename("home-mine", "home-mine-ren2", "home-mine-ren"))[0] is None)
    put_dev({"shared-a-eng": {"role": "front", "mandate_line": "builds"}, "proj-lead": {"role": "front", "mandate_line": "talks to the owner"}})
    st, msg = err(lambda: pv.agent_rename("home-mine", "home-mine-ren", "proj-lead"))
    check("7: a name only a shared board lists is refused, even when it is another shared board's front agent", st == 409, (st, msg))
    DREC.write_text(json.dumps({"projects": {"x": {"page": "projects/dev", "name": "dev", "status": "active", "agents": {"proj-lead": {"role": "front", "mandate_line": "talks to the owner"}, "shared-a-eng": {"role": "front", "mandate_line": "builds"}}}},
                                "board": {"front": "proj-lead"}}))
    dtoml = (dev / "stackshot.toml").read_text(encoding="utf-8")
    (dev / "stackshot.toml").write_text(dtoml.replace('kind = "shared"', 'kind = "personal"', 1), encoding="utf-8")
    check("7: setup: the second board reads as personal and names its user agent", [b.kind for b in boards.listing()[0] if b.name == "dev"] == ["personal"] and boards.user_agents() == {"proj-lead"}, boards.user_agents())
    check("7: the personal board's user agent is exempt: a rename to its name passes", err(lambda: pv.agent_rename("home-mine", "home-mine-ren", "proj-lead"))[0] is None)
    check("7: …whatever its case, and no refusal text is made for it", boards.one_board_refusal("Proj-Lead") == "" and boards.one_board_refusal("shared-a-eng") != "")
    st, msg = err(lambda: pv.agent_rename("home-mine", "home-mine-doc", "shared-a-eng"))
    check("7: …but another agent of the personal board is still refused", st == 409 and "dev" in msg, (st, msg))
    # adopt: a page whose agents map lists an agent of another board
    from stackshot.router import page_debt
    (main / "brain/projects/adoptme.md").write_text("---\ntype: project\ntitle: Adopt me\ndisplay-name: home-adopt\nagents:\n  home-adopt-main: does it\n  shared-a-eng: builds\nstatus: active\n---\n\n# Adopt me\n", encoding="utf-8")
    p.cmd_registry(quiet=True)
    before = RK.read_bytes()
    st, msg = err(lambda: pv.adopt("projects/adoptme", io=page_debt.PlainIO()))
    def listed_on(page): from stackshot.projects import project_registry as pr; return [n for e in pr.entries().values() if e.get("page") == page for n in (e.get("agents") or {})]
    check("7: adopting a page whose list names an agent of another board passes: the page's list is not read, so the entry lists no agent", st is None and listed_on("projects/adoptme") == [], (st, msg, listed_on("projects/adoptme")))
    put_dev({})

    # ---- 8. the audit: an agent of this board that another board lists too is one finding, for the builder
    import types
    from stackshot.tools import page_agent_report as PAR
    from stackshot.audit import audit_run as AR
    def dup_findings(): return [f for f in PAR.two_boards()]
    dev_text = (dev / "stackshot.toml").read_text(encoding="utf-8")
    (dev / "stackshot.toml").write_text(dev_text.replace('kind = "personal"', 'kind = "shared"', 1), encoding="utf-8")
    pv.agent_add("home-mine", "home-mine-dup", False, "builds")
    put_dev({})
    check("8: a clean state (no other board lists a name of this board) gives no finding", dup_findings() == [], dup_findings())
    put_dev({"HOME-MINE-DUP": {"role": "front", "mandate_line": "builds"}})
    got = dup_findings()
    check("8: an agent of this board that a shared board lists too, whatever its case, is one finding naming it and both boards", len(got) == 1 and got[0]["name"] == "home-mine-dup" and got[0]["line"] == "agent on two boards" and "dev" in got[0]["fix"] and "main" in got[0]["fix"] and "agent-retire" in got[0]["fix"], got)
    routed = PAR.route({"checked": True, "findings": [dict(f) for f in got]}, {}, ({"home-mine-main"}, set()))["findings"]
    check("8: …and it is addressed to nobody's page: the audit's builder gets it", routed[0]["to"] == "" and AR.par_target(routed[0], types.SimpleNamespace(role_map=lambda: {}), False) == (AR._cfg.audit_builder(), False), routed)
    put_dev({"home-mine-dup": {"role": "front", "mandate_line": "builds"}}, status="archived")
    check("8: a listing on an archived project of the other board is no finding", dup_findings() == [], dup_findings())
    (dev / "stackshot.toml").write_text(dev_text, encoding="utf-8")
    DREC.write_text(json.dumps({"projects": {"x": {"page": "projects/dev", "name": "dev", "status": "active", "agents": {"home-mine-dup": {"role": "front", "mandate_line": "builds"}}}}, "board": {"front": "home-mine-dup"}}))
    check("8: two boards, the other personal, that list the one agent: its user agent is exempt, so no finding", dup_findings() == [], dup_findings())
    DREC.write_text(json.dumps({"projects": {"x": {"page": "projects/dev", "name": "dev", "status": "active", "agents": {"home-mine-dup": {"role": "front", "mandate_line": "builds"}}}}, "board": {"front": "someone-else"}}))
    check("8: …and an agent of the personal board that is not its user agent is a finding", [f["name"] for f in dup_findings()] == ["home-mine-dup"], dup_findings())

    # ---- 9. a reopen and a create are registrations too: the agents the project lists, or the page lists, are held to the same rule
    (dev / "stackshot.toml").write_text(dev_text.replace('kind = "personal"', 'kind = "shared"', 1), encoding="utf-8")
    pv.create("home-old", "home", io=None)
    pv.agent_add("home-old", "home-old-main", True, "talks")
    pv.agent_add("home-old", "home-old-bot", False, "sweeps")
    pv.archive("home-old")
    put_dev({"HOME-OLD-BOT": {"role": "front", "mandate_line": "builds"}})
    before = RK.read_bytes()
    st, msg = err(lambda: pv.reopen("home-old"))
    check("9: reopening an archived project that lists an agent of another board is refused with 409", st == 409 and "home-old-bot" in msg and "dev" in msg and "agent-retire" in msg, (st, msg))
    check("9: …and nothing was written", RK.read_bytes() == before)
    put_dev({})
    check("9: …and it reopens once that board no longer lists the agent", err(lambda: pv.reopen("home-old"))[0] is None)
    check("9: reopening an active project changes nothing and is never refused", err(lambda: pv.reopen("home-old"))[0] is None)
    pv.archive("home-old")
    DREC.write_text(json.dumps({"projects": {"x": {"page": "projects/dev", "name": "dev", "status": "active", "agents": {"home-old-main": {"role": "front", "mandate_line": "builds"}}}}, "board": {"front": "home-old-main"}}))
    (dev / "stackshot.toml").write_text(dev_text, encoding="utf-8")
    check("9: a personal board's user agent is exempt: the reopen passes", err(lambda: pv.reopen("home-old"))[0] is None)
    (dev / "stackshot.toml").write_text(dev_text.replace('kind = "personal"', 'kind = "shared"', 1), encoding="utf-8")
    # create over an existing page whose agents map lists an agent of another board
    (main / "brain/projects/made.md").write_text("---\ntype: note\ntitle: Made\nagents:\n  home-made-main: does it\n  HOME-MADE-DUP: builds\n---\n\n# Made\n", encoding="utf-8")
    p.cmd_registry(quiet=True)
    put_dev({"home-made-dup": {"role": "front", "mandate_line": "builds"}})
    before = RK.read_bytes()
    st, msg = err(lambda: pv.create("home-made", "home", "projects/made", io=page_debt.PlainIO()))
    check("9: creating a project on an existing page whose list names an agent of another board passes: the page's list is not read, so the entry lists no agent", st is None and listed_on("projects/made") == [], (st, msg, listed_on("projects/made")))
    put_dev({})

    # ---- 10. the audit: an agent of this board named off the board's convention is one finding, for the builder
    (dev / "stackshot.toml").write_text(dev_text, encoding="utf-8")      # the second board personal again (section 9 left it shared)
    (T / "members").mkdir(exist_ok=True)
    def name_board(name): (T / "members/board-addresses.json").write_text(json.dumps({"main": name} if name else {}))
    def put_main(agents, status="active", front=""):
        RECORD.write_text(json.dumps({"projects": {"y": {"page": "projects/y", "name": "y", "status": status, "agents": {a: {"role": "front", "mandate_line": "builds"} for a in agents}}}, "board": {"front": front}}))
    def off(): return {f["name"]: f for f in PAR.off_names()}
    name_board("stackshot-dev")
    put_main(["ops-foo-engineer", "stackshot-dev-foo-engineer"])
    got = off()
    check("10: an agent not named for the board is one finding; one named `<board>-<suffix>` is none", sorted(got) == ["ops-foo-engineer"], got)
    f = got.get("ops-foo-engineer", {})
    check("10: …the line names the agent, the project, the board and the expected prefix", f.get("line") == "agent name off its board's convention" and "projects/y" in f.get("fix", "") and "stackshot-dev-" in f.get("fix", ""), f)
    routed = PAR.route({"checked": True, "findings": [dict(f)] if f else []}, {}, ({"home-mine-main"}, set()))["findings"]
    check("10: …and it is addressed to nobody's page: the audit's builder gets it", len(routed) == 1 and routed[0]["to"] == "" and AR.par_target(routed[0], types.SimpleNamespace(role_map=lambda: {}), False) == (AR._cfg.audit_builder(), False), routed)
    check("10: …and the audit counts it with the lines that need the builder", [g["gaps"] for g in AR.page_agent_groups({"findings": routed}, types.SimpleNamespace(role_map=lambda: {}), False).values()] == [1], routed)
    put_main(["ops-front-main", "ops-keep-name", "Stackshot-Dev-Mixed-Case"])
    check("10: with no `name_exempt` key the two off-name agents are findings (and a name that differs only in case is none)", sorted(off()) == ["ops-front-main", "ops-keep-name"], off())
    from stackshot.core import config as _c9
    _c9.CFG.setdefault("board", {})["name_exempt"] = ["ops-front-main", " OPS-KEEP-NAME "]
    check("10: the names `[board] name_exempt` lists, whatever their case, are no finding", off() == {}, off())
    put_main(["ops-front-main", "ops-other-name"])
    check("10: …and an off-name agent that is not listed still is", sorted(off()) == ["ops-other-name"], off())
    _c9.CFG["board"]["name_exempt"] = "ops-other-name"
    check("10: a value that is no list exempts nobody", sorted(off()) == ["ops-front-main", "ops-other-name"], off())
    _c9.CFG["board"]["name_exempt"] = ["ops-front-main"]
    put_main(["stackshot-dev-"])
    check("10: the bare prefix with no suffix is a finding", sorted(off()) == ["stackshot-dev-"], off())
    put_main(["ops-foo-engineer"], status="archived")
    check("10: an off-name agent of an archived project is no finding", off() == {}, off())
    put_main(["ops-foo-engineer"])
    DREC.write_text(json.dumps({"projects": {}, "board": {"front": "Ops-Foo-Engineer"}}))
    check("10: setup: the second board is personal and names the agent as its user agent", "ops-foo-engineer" in boards.user_agents(), boards.user_agents())
    check("10: a personal board's user agent is exempt", off() == {}, off())
    DREC.write_text(json.dumps({"projects": {}, "board": {"front": "someone-else"}}))
    check("10: …and is flagged again once it is no user agent", sorted(off()) == ["ops-foo-engineer"], off())
    ROLES9 = dev / "state/roles-own.json"
    ROLES9.write_text(json.dumps({"generated": time.time(), "sessions": {"dev-union-eng": {"role": "front"}}}))
    put_main(["dev-union-eng", "ops-foo-engineer"])
    check("10: an agent of the second board that this board's record lists too (named for that board) is no finding, an agent of this board is", sorted(off()) == ["ops-foo-engineer"], off())
    ROLES9.unlink()
    check("10: …and without that board's own roles the same agent is not told apart, so it is a finding", sorted(off()) == ["dev-union-eng", "ops-foo-engineer"], off())
    name_board("sample")
    put_main(["sample-x"])
    check("10: a board named sample's agent named `sample-x` is no finding", off() == {}, off())
    put_main(["sample-x", "stackshot-dev-x"])
    check("10: …and an agent named for another board is one", sorted(off()) == ["stackshot-dev-x"], off())
    name_board("")
    put_main(["ops-foo-engineer"])
    check("10: a board with no name of its own is not checked", off() == {}, off())

    # ---- 10b. the audit: a board that cannot be read is no board with no agents: each name check records it as a failure
    def not_read():
        two, off_ = [], []
        PAR.two_boards(two); PAR.off_names(failed=off_)
        return two, off_
    def names_board(said, board): return any(f"board {board} not read" in x for x in said)
    name_board("sample")
    ROLES9.write_text(json.dumps({"generated": time.time(), "sessions": {}}))
    check("10b: boards that can be read give no failure (a board that publishes no agent is one)", not_read() == ([], []), not_read())
    ROLES9.unlink()
    two, off_ = not_read()
    check("10b: a board whose own roles cannot be read is a failure of the name convention check, which reads them", two == [] and names_board(off_, "dev"), (two, off_))
    ROLES9.write_text(json.dumps({"generated": time.time(), "sessions": {}}))
    kept = DREC.read_text()
    DREC.write_text("not json")
    two, off_ = not_read()
    check("10b: a board whose record cannot be read is a failure of the two-boards check, which reads it", names_board(two, "dev") and off_ == [], (two, off_))
    DREC.write_text(kept)
    broken_board = T / "boards/broken"; broken_board.mkdir()
    (broken_board / "stackshot.toml").write_text("not = = toml")
    two, off_ = not_read()
    check("10b: a board whose config cannot be read is a failure of both checks", names_board(two, "broken") and names_board(off_, "broken"), (two, off_))
    (broken_board / "stackshot.toml").unlink(); broken_board.rmdir()
    kept = RK.read_text()
    RK.write_text("not json")
    two, off_ = not_read()
    check("10b: this board's own record that cannot be read is a failure of both checks", names_board(two, "main") and names_board(off_, "main"), (two, off_))
    RK.write_text(kept)
    ROLES9.unlink()
    name_board("")

    # a members file shared by every board's process gives the id `main` the first board's address: a board's own `[behind_frontdoor] board_name` is then its name
    had_bf = "behind_frontdoor" in _c9.CFG
    old_bf = dict(_c9.CFG.get("behind_frontdoor", {}))
    def bf_name(v):
        sec = _c9.CFG.setdefault("behind_frontdoor", {})
        if v is None: sec.pop("board_name", None)
        else: sec["board_name"] = v
    try:
        name_board("alpha")
        put_main(["stackshot-dev-x", "alpha-x"])
        bf_name("stackshot-dev")
        check("10: a board whose own board_name is set takes it for its name, whatever address the shared members file gives `main`: `stackshot-dev-x` is none, `alpha-x` is one",
              boards.main_name() == "stackshot-dev" and sorted(off()) == ["alpha-x"], (boards.main_name(), off()))
        bf_name("main")
        check("10: the first board (board_name `main`) takes the address of `main`: `alpha-x` is none, `stackshot-dev-x` is one",
              boards.main_name() == "alpha" and sorted(off()) == ["stackshot-dev-x"], (boards.main_name(), off()))
        bf_name(None)
        check("10: with no board_name the address of `main` is the name, as before",
              boards.main_name() == "alpha" and sorted(off()) == ["stackshot-dev-x"], (boards.main_name(), off()))
    finally:
        if had_bf: _c9.CFG["behind_frontdoor"] = old_bf
        else: _c9.CFG.pop("behind_frontdoor", None)
        name_board("")

    print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.exit(1 if fails else 0)


def part_agent_surface():
    """Scenario test for the surface of a project's agent (project_registry.py `surface`, project_verbs.agent_add, the `post project-agent` verb and client, anchors.front_agents / session_roles, the router's
and the audit's recipient pickers, keeper.successor, waits/successor.py): fixture data (fake names such as demo-slack), no live store, no network, no server process (the page store is the plain markdown
folder of a temporary config).

Covers: the record's agent entry with and without a surface (absent, "sala", "slack", a value that is none of them refused in words by the reader and by the writer); a stored "sala" written as absent, so a
sala agent's entry is what it always was; a slack agent refused as the keeper (the first agent of a project, the `keeper` verb), as a mover (a background agent), as -main (listing it, renaming one to it);
roles.json and projects.json (and the registry's rows) carrying the surface for a slack agent only; front_agents, main_of, the keeper's and the successor's pickers, the router's agents and the audit's
-main skipping a slack agent while another front agent of the same project is still found, and a slack agent still a front agent for the gates (roles.json says `front`); a record that names no
surface reading exactly as before; the `post project-agent` call end to end (the service on a temporary store, and the client's argument handling), with the role word `slack`; the sessions tool
saying `slack agent`.

    tests/run-suite agent_views        → exit 0 / 1"""
    import asyncio, json, logging, os, pathlib, re, sys
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _stored_roles, _form_pass
    tmp = _scratch.mkdtemp(prefix="agentsurf-"); T = pathlib.Path(tmp)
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
    for d in ("store/a", "fleet/a", "state/demo-one", "brain/projects", "brain/infra", "secrets"): (T / d).mkdir(parents=True)
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text("{}")
    (T / "store/next-id").write_text("10"); (T / "store/anchors.json").write_text("{}")
    BRAIN = T / "brain"
    def page(rel, front, body="# x\n"):
        q = BRAIN / rel; q.parent.mkdir(parents=True, exist_ok=True); q.write_text("---\n" + front + "\n---\n\n" + body, encoding="utf-8")
    def text(rel): return (BRAIN / (rel + ".md")).read_text(encoding="utf-8")
    page("projects/demo.md", "type: project\ntitle: Demo\ndisplay-name: demo\nagents:\n  demo-main: talks to the user\n  demo-docs: keeps the docs\n  background:\n    demo-builder: builds and merges\nstatus: active")
    page("projects/empty.md", "type: project\ntitle: Empty\ndisplay-name: demo-empty\nstatus: active")
    page("projects/mixed.md", "type: project\ntitle: Mixed\ndisplay-name: demo-mixed\nagents:\n  demo-mixed-docs: keeps the docs\n  background:\n    demo-mixed-builder: builds and merges\nstatus: active")
    page("projects/wm.md", "type: project\ntitle: Wm\ndisplay-name: wm\nagents:\n  wm-main: talks to the user\n  wm-docs: keeps the docs\n  background:\n    wm-builder: builds and merges\nstatus: active")
    page("projects/wm/notes.md", "type: note\ntitle: Notes\nagent: wm-chat")
    page("projects/wm/log.md", "type: note\ntitle: Log")
    page("projects/rb.md", "type: project\ntitle: Rb\ndisplay-name: rb\nstatus: active")
    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))

    from stackshot.core import config as _cfg
    from stackshot.projects import pages as p; from stackshot.projects import projects as prj; from stackshot.projects import project_registry as pr; from stackshot.projects import project_verbs as pv
    _stored_roles.follow(p, T / "store", T / "brain")
    from stackshot.projects import keeper as _kp; from stackshot.router import page_debt
    from stackshot.anchors import anchors; from stackshot.router import router, router_live; from stackshot.waits import successor as wsucc
    from stackshot.audit import audit_run
    from stackshot.web import server
    from stackshot.web.tools import sessions as sessions_tool
    from stackshot.service import projects as _psvc; from stackshot.web.routes import client_api as _rt_client
    from stackshot.fleet import client
    p.cmd_registry(quiet=True)
    IO = page_debt.PlainIO(); _psvc.PAGE_IO = IO
    def reg(): return json.loads((T / "store/projects.json").read_text())["pages"]
    ids = {k: e["id"] for k, e in reg().items()}
    D, E, M = ids["projects/demo"], ids["projects/empty"], ids["projects/mixed"]
    WM, RB = ids["projects/wm"], ids["projects/rb"]
    REC = T / "store/project-record.json"
    def recfile(): return json.loads(REC.read_text())
    def entry(pid): return pr.entries()[pid]
    def row(key="projects/demo"): return anchors.registry()[key]
    def pv_err(fn):
        try: fn(); return 0
        except pv.VerbError as e: return e.status
    def pv_msg(fn):
        try: fn(); return ""
        except pv.VerbError as e: return e.message
    def prec(key="projects/demo"): return prj.build()["projects"][ids[key]]

    # ---- 1. the record: an agent entry with and without a surface
    GOOD = {"name": "demo", "agents": {"demo-main": {"role": "front", "mandate_line": "m", "keeper": True}, "demo-docs": {"role": "front", "mandate_line": "d"}}}
    X = "".join(["pr", "j", chr(95), format(0xfade, "08x")])  # built from parts: the id shape is fixed, the value is made up
    def parse_err(agents):
        try: pr.parse({"projects": {X: {**GOOD, "agents": agents}}}); return ""
        except ValueError as e: return str(e)
    base = {"demo-main": {"role": "front", "mandate_line": "m", "keeper": True}}
    check("record: an entry with no surface, with the surface sala and with the surface slack is valid", all(parse_err({**base, "demo-chat": {"role": "front", "mandate_line": "c", **s}}) == "" for s in ({}, {"surface": "sala"}, {"surface": "slack"})))
    msg = parse_err({**base, "demo-chat": {"role": "front", "mandate_line": "c", "surface": "carrier-pigeon"}})
    check("record: a surface that is none of sala and slack is refused, in words, naming the agent and the two surfaces", "demo-chat" in msg and "carrier-pigeon" in msg and "a surface is sala or slack" in msg, msg)
    check("record: a slack agent that is a background agent is refused (a mover is never a slack agent)", "background agent" in parse_err({**base, "demo-chat": {"front": False, "mandate_line": "c", "surface": "slack"}}))
    check("record: a slack agent that is the keeper is refused", "keeper" in parse_err({"demo-chat": {"role": "front", "mandate_line": "c", "surface": "slack", "keeper": True}}))
    check("record: a slack agent named -main is refused", "-main" in parse_err({**base, "demo-x-main": {"role": "front", "mandate_line": "c", "surface": "slack"}}))
    check("record: a surface that is no text is refused too", parse_err({**base, "demo-chat": {"role": "front", "mandate_line": "c", "surface": ["slack"]}}) != "")
    check("record: surface_of reads absent as sala, and off_sala is true for slack only", pr.surface_of({"role": "front"}) == "sala" and pr.surface_of({"surface": "slack"}) == "slack" and pr.off_sala({"surface": "slack"}) and not pr.off_sala({"surface": "sala"}) and not pr.off_sala({}) and not pr.off_sala(None))

    # ---- 2. the verb: a slack agent is listed, a sala one is what it always was
    check("verb: the first listing creates the project's entry from its page, with no surface on any agent", pv.agent_add(D, "demo-plain", True, "a sala agent", io=IO)["changed"] and all("surface" not in a for a in entry(D)["agents"].values()), entry(D)["agents"])
    r_sala = pv.agent_add(D, "demo-explicit", True, "says sala", surface="sala", io=IO, by="demo-main")
    r_none = pv.agent_add(D, "demo-implicit", True, "says nothing", io=IO, by="demo-main")
    check("verb: surface sala is written as absent: the entry has the keys an agent listed with no surface has", set(entry(D)["agents"]["demo-explicit"]) == set(entry(D)["agents"]["demo-implicit"]) == {"mandate_line", "by", "at", "role"}, entry(D)["agents"])
    check("verb: …and the answer does not say a surface", "surface" not in r_sala and "surface" not in r_none)
    before = REC.read_bytes()
    r = pv.agent_add(D, "demo-slack", True, "answers his Slack messages", surface="slack", io=IO, by="demo-main")
    check("verb: a slack agent is listed with its surface on its entry, front, and not the keeper", entry(D)["agents"]["demo-slack"]["surface"] == "slack" and entry(D)["agents"]["demo-slack"]["role"] == "front"
          and "keeper" not in entry(D)["agents"]["demo-slack"] and r["surface"] == "slack" and r["changed"], entry(D)["agents"]["demo-slack"])
    check("verb: …the page's `agents:` block is not written (the record alone lists the agent)", "demo-slack" not in text("projects/demo"), text("projects/demo"))
    check("verb: said again as it is, it changes nothing", not pv.agent_add(D, "demo-slack", True, "answers his Slack messages", surface="slack", io=IO)["changed"])
    check("verb: the same name listed with another surface (sala) is a 409 that names the surface", pv_err(lambda: pv.agent_add(D, "demo-slack", True, "answers his Slack messages", io=IO)) == 409
          and "slack" in pv_msg(lambda: pv.agent_add(D, "demo-slack", True, "answers his Slack messages", io=IO)))
    rec0 = REC.read_bytes()
    check("verb: a surface that is none of them is a 400 in words, nothing written", pv_err(lambda: pv.agent_add(D, "demo-pigeon", True, "x", surface="carrier-pigeon", io=IO)) == 400
          and pv_msg(lambda: pv.agent_add(D, "demo-pigeon", True, "x", surface="carrier-pigeon", io=IO)).startswith("surface 'carrier-pigeon' is not known; a surface is sala or slack") and REC.read_bytes() == rec0)
    check("verb: a slack agent as a background agent (a mover) is refused", pv_err(lambda: pv.agent_add(D, "demo-slack-bg", False, "x", surface="slack", io=IO)) == 400 and "front agent" in pv_msg(lambda: pv.agent_add(D, "demo-slack-bg", False, "x", surface="slack", io=IO)) and REC.read_bytes() == rec0)
    check("verb: a slack agent named -main is refused", pv_err(lambda: pv.agent_add(D, "demo-x-main", True, "x", surface="slack", io=IO)) == 400 and "-main" in pv_msg(lambda: pv.agent_add(D, "demo-x-main", True, "x", surface="slack", io=IO)) and REC.read_bytes() == rec0)
    check("verb: a slack agent as the first agent of a project (it would be the keeper) is refused, and the project stays without agents", pv_err(lambda: pv.agent_add(E, "demo-empty-slack", True, "x", surface="slack", io=IO)) == 400
          and "keeper" in pv_msg(lambda: pv.agent_add(E, "demo-empty-slack", True, "x", surface="slack", io=IO)) and not (entry(E).get("agents") if E in pr.entries() else {}) and REC.read_bytes() == rec0)
    check("verb: a sala agent first, then a slack one: the keeper is the sala agent", pv.agent_add(E, "demo-empty-main", True, "the project's agent", io=IO)["keeper_marked"] == "demo-empty-main"
          and pv.agent_add(E, "demo-empty-slack", True, "answers", surface="slack", io=IO)["changed"] and entry(E)["agents"]["demo-empty-main"].get("keeper") is True and "keeper" not in entry(E)["agents"]["demo-empty-slack"])
    rec0 = REC.read_bytes()
    check("verb: the keeper mark is never moved to a slack agent (the keeper verb, a dry run or not)", pv_err(lambda: pv.keeper(D, "demo-slack", apply=True, io=IO)) == 400 and "keeper is a sala session" in pv_msg(lambda: pv.keeper(D, "demo-slack", apply=True, io=IO)) and REC.read_bytes() == rec0)
    check("verb: a slack agent is not renamed -main (400), and another name keeps the surface", pv_err(lambda: pv.agent_rename(D, "demo-slack", "demo-z-main", io=IO)) == 400
          and pv.agent_rename(D, "demo-slack", "demo-chat", io=IO)["result"] == "renamed" and entry(D)["agents"]["demo-chat"]["surface"] == "slack" and "demo-slack" not in entry(D)["agents"])
    check("verb: the mandate of a slack agent changes and its surface stays", pv.agent_mandate(D, "demo-chat", "answers his Slack app messages", io=IO)["changed"] and entry(D)["agents"]["demo-chat"]["surface"] == "slack")

    # ---- 3. the derived files and the registry's rows
    check("rows: the registry row names its non-sala agents, and only them", row()["surface_agents"] == {"demo-chat": "slack"} and "surface_agents" not in row("projects/mixed"), row().get("surface_agents"))
    PR = prec()
    check("projects.json: a slack agent's record carries the surface, a sala agent's has none", PR["agents"]["demo-chat"]["surface"] == "slack" and PR["agents"]["demo-chat"]["front"] is True
          and all("surface" not in a for n, a in PR["agents"].items() if n != "demo-chat"), PR["agents"])
    check("projects.json: the keeper and the main of the project are the sala agents", PR["keeper"] != "demo-chat" and prj.main_of(PR["agents"]) == "demo-main", (PR["keeper"], prj.main_of(PR["agents"])))
    FR = anchors.file_roles(anchors.registry(), set())
    check("roles.json: a slack agent is a front agent with the surface slack", {k: v for k, v in FR["demo-chat"].items() if k != "live"} == {"role": "front", "project": "projects/demo", "surface": "slack"}, FR["demo-chat"])
    check("roles.json: a sala agent has no surface field, as before", "surface" not in FR["demo-main"] and "surface" not in FR["demo-docs"] and "surface" not in FR["demo-builder"] and FR["demo-main"]["role"] == "front", FR["demo-main"])
    check("roles.json: the same through session_roles (the server's own gates)", anchors.session_roles(anchors.registry(), set())["demo-chat"]["surface"] == "slack" and anchors.session_roles(anchors.registry(), set())["demo-chat"]["role"] == "front")
    check("roles.json: written to the file with the surface for the slack agent only", (pr._roles_sync(now=1.0e9) or True) and json.loads((T / "state/roles.json").read_text())["sessions"]["demo-chat"].get("surface") == "slack"
          and "surface" not in json.loads((T / "state/roles.json").read_text())["sessions"]["demo-main"])
    prj.sync(force=True); PJ = json.loads(pr.PROJECTS.read_text())["projects"][D]
    check("projects.json: the published file has it too", PJ["agents"]["demo-chat"]["surface"] == "slack" and "surface" not in PJ["agents"]["demo-main"], PJ["agents"])

    # ---- 4. the pickers skip a slack agent, and another front agent of the project is still found
    R = row()
    check("front_agents: leaves a slack agent out, the other front agents stay in the page's order", anchors.front_agents(R) == ["demo-main", "demo-docs", "demo-plain", "demo-explicit", "demo-implicit"], anchors.front_agents(R))
    check("main_of: the -main agent, not a slack agent", anchors.main_of(R) == "demo-main" and anchors.main_of({"agents": {"demo-chat": "c", "demo-docs": "d"}, "surface_agents": {"demo-chat": "slack"}}) == "demo-docs")
    check("main_of: a project whose only front agent is a slack agent has none (the page's hub or the scope's general one answers)", anchors.main_of({"agents": {"demo-chat": "c"}, "surface_agents": {"demo-chat": "slack"}}) == ""
          and anchors.front_agents({"agents": {"demo-chat": "c"}, "surface_agents": {"demo-chat": "slack"}}) == [])
    check("keeper.successor: a slack agent never takes the mark; the -main agent, else the first sala front agent, does", _kp.successor({"demo-chat": {"role": "front", "mandate_line": "c", "surface": "slack"}, "demo-docs": {"role": "front", "mandate_line": "d"}}) == "demo-docs"
          and _kp.successor({"demo-chat": {"role": "front", "mandate_line": "c", "surface": "slack"}}) == "" and _kp.successor({"demo-chat": {"role": "front", "mandate_line": "c", "surface": "slack"}, "demo-x-main": {"role": "front", "mandate_line": "m"}}) == "demo-x-main")
    check("successor: the hand-over list of the page names the slack agent nowhere, the sala front agents stay, in order", [n for n, _k in wsucc.agents_of(R)] == ["demo-main", "demo-docs", "demo-plain", "demo-explicit", "demo-implicit", "demo-builder"], wsucc.agents_of(R))
    check("successor: a page whose only listed front agent is a slack agent lists no front agent", wsucc.agents_of({"agents": {"demo-chat": "c", "demo-b": "builds"}, "back_agents": {"demo-b": "builds"}, "surface_agents": {"demo-chat": "slack"}}) == [("demo-b", "back")])
    cx = router.Context(); fr, bk = cx.agents("projects/demo")
    check("router: the recipients of a notice are the sala front agents and the background agents, never the slack agent", "demo-chat" not in fr and set(fr) >= {"demo-main", "demo-docs"} and set(bk) == {"demo-builder"} and cx.main_agent("projects/demo") == "demo-main", (fr, bk))
    fl, bl = router_live._agents_of("projects/demo", anchors.registry())
    check("router_live: the same for the live router's agents of a project", "demo-chat" not in fl and "demo-main" in fl and set(bl) == {"demo-builder"}, (fl, bl))
    genv = audit_run.Env(); genv.fallback = None
    check("audit: the project's -main agent (the recipient of a finding) is a sala agent, and so is the fallback of a project", genv.main_of("projects/demo") == "demo-main" and anchors.fallback_main("projects/demo") == "demo-main", genv.main_of("projects/demo"))
    check("audit: an item's contact and its front agents never offer the slack agent", "demo-chat" not in __import__("stackshot.model.contact", fromlist=["fronts"]).fronts("projects/demo") and "demo-main" in __import__("stackshot.model.contact", fromlist=["fronts"]).fronts("projects/demo"))
    check("gates: a slack agent is still a front agent for the gates that guard one (roles.json says front, retired is not set)", FR["demo-chat"]["role"] == "front" and not FR["demo-chat"].get("retired"))
    # a project whose only front agent besides its slack agent is gone: the project falls to its hub's or the scope's -main agent, as one with no front agent does
    check("a project with a slack agent and a builder only: the front agents of its page are empty and nobody is the slack agent's -main", (lambda e: anchors.front_agents(e) == [] and anchors.main_of(e) == "")(
          {"agents": {"demo-mixed-chat": "c", "demo-mixed-builder": "builds"}, "back_agents": {"demo-mixed-builder": "builds"}, "surface_agents": {"demo-mixed-chat": "slack"}}))

    # ---- 4b. a page line never makes a slack agent the keeper (the page's `keeper:` line, a sub-page's `agent:` line, a sub-page mark in the record)
    from stackshot.tools import registry_report as rreport
    check("page keeper: setup: the slack agent is listed through the verb", pv.agent_add(WM, "wm-chat", True, "answers", surface="slack", io=IO)["changed"] and entry(WM)["agents"]["wm-chat"]["surface"] == "slack")
    pt = text("projects/wm"); page("projects/wm.md", pt.split("---\n")[1].rstrip("\n") + "\nkeeper: wm-chat", pt.split("---\n", 2)[2].lstrip("\n"))
    pr.update(lambda e: [a.pop("keeper", None) for a in e[WM]["agents"].values()])       # the page's line alone names the keeper: no flag in the record
    p.cmd_registry(quiet=True)
    WR = anchors.registry()["projects/wm"]; WRAW = prj.registry_raw()["projects/wm"]
    check("page keeper: setup: the page's own line names the agent the record lists as a slack agent, and no record flag is left", WRAW.get("role") == "mark" and WRAW.get("session") == "wm-chat" and not _kp.record_mark(entry(WM)["agents"])[0], (WRAW.get("role"), WRAW.get("session")))
    check("page keeper: effective_mark skips the slack agent as it skips a name the record does not list", _kp.effective_mark(entry(WM)["agents"], WRAW) == "", _kp.effective_mark(entry(WM)["agents"], WRAW))
    check("page keeper: the registry row is not marked, and its keeper_problems say a slack agent cannot be the keeper", WR.get("role") != "mark" and WR.get("session") != "wm-chat" and any("slack agent" in x and "wm-chat" in x for x in WR.get("keeper_problems") or []), (WR.get("role"), WR.get("session"), WR.get("keeper_problems")))
    check("page keeper: keeper.fields, the notice name and the router's stand-in are not the slack agent", _kp.fields("projects/wm", anchors.registry())["keeper_agent"] != "wm-chat" and anchors.notice_name("projects/wm") != "wm-chat"
          and router_live.stand_in_of("projects/wm", anchors.registry()) != "wm-chat", (_kp.fields("projects/wm", anchors.registry()), anchors.notice_name("projects/wm"), router_live.stand_in_of("projects/wm", anchors.registry())))
    WFR = anchors.file_roles(anchors.registry(), set())["wm-chat"]
    check("page keeper: roles.json never gives the slack agent keeper true, and it stays a front agent", "keeper" not in WFR and WFR["role"] == "front" and "keeper" not in anchors.session_roles(anchors.registry(), set())["wm-chat"], WFR)
    check("page keeper: the published record does not name it as the keeper either", prec("projects/wm")["keeper"] != "wm-chat" and not prec("projects/wm")["agents"]["wm-chat"].get("keeper"), prec("projects/wm")["keeper"])
    check("page keeper: the registry check's debts say so in the line the existing skip uses (keeper-not-listed)", any(k == "keeper-not-listed" and "wm-chat" in t for k, t in _kp.problems_of(entry(WM)["agents"], WRAW)), _kp.problems_of(entry(WM)["agents"], WRAW))
    SUBK = "projects/wm/notes"
    check("sub-page agent line: a page's `agent:` line is no longer read, so it never makes the slack agent a keeper", anchors.registry()[SUBK].get("session") != "wm-chat" and anchors.registry()[SUBK].get("role") != "agent", {k: v for k, v in anchors.registry()[SUBK].items() if k in ("session", "role", "keeper_agent", "keeper_source")})
    pr.update(lambda e: e[WM].setdefault(_kp.PAGES, {}).update({"projects/wm/log": "wm-chat"}))
    LG = anchors.registry()["projects/wm/log"]
    check("sub-page mark: a page_keepers mark naming the slack agent is ignored and said on the project's row; the sub-page's keeper is not the slack agent", LG.get("session") != "wm-chat" and not LG.get(_kp.PAGE_MARK)
          and any("projects/wm/log" in x and "Slack agent" in x for x in anchors.registry()["projects/wm"].get("keeper_problems") or []), (LG.get("session"), anchors.registry()["projects/wm"].get("keeper_problems")))
    pr.update(lambda e: e[WM].pop(_kp.PAGES, None))

    # ---- 4c. the registry check's recipient, the hub sessions, project.main_of and the roles file's "real" test; a project with no page
    pv.agent_add(RB, "rb-builder", False, "builds and merges", io=IO); pv.agent_add(RB, "rb-chat", True, "answers", surface="slack", io=IO); pv.agent_add(RB, "rb-ui", True, "the ui", io=IO)
    LIVE = {"rb-builder", "rb-chat", "rb-ui"}; FND = {"project": RB, "page": "projects/rb"}
    check("registry check: the recipient of a finding is the project's sala front agent, not the slack agent listed before it", rreport.recipient(FND, pr.entries(), anchors.registry(), LIVE) == "rb-ui", rreport.recipient(FND, pr.entries(), anchors.registry(), LIVE))
    pv.agent_retire(RB, "rb-ui", io=IO)
    check("registry check: with the sala front agent retired the slack agent is still nobody's recipient (the page's recipient answers)", rreport.recipient(FND, pr.entries(), anchors.registry(), LIVE) != "rb-chat", rreport.recipient(FND, pr.entries(), anchors.registry(), LIVE))
    from stackshot.service import item_read as _item_read
    _hub = _item_read._hub_sessions("projects/demo")
    check("hub sessions: an item's front agents leave out the slack agent and keep the sala ones", "demo-chat" not in _hub[3] and "demo-main" in _hub[3] and "demo-builder" in _hub[2], _hub)
    check("projects.main_of: a slack agent is skipped, the project's -main agent is the answer", prj.main_of({"demo-a-main": {"front": True, "surface": "slack"}, "demo-main": {"front": True}}) == "demo-main"
          and prj.main_of({"demo-a-main": {"front": True, "surface": "slack"}}) == "", prj.main_of({"demo-a-main": {"front": True, "surface": "slack"}, "demo-main": {"front": True}}))
    ONLY = {"projects/solo": {"session": "", "role": "inherited", "status": "active", "agents": {"solo-chat": "answers"}, "back_agents": {}, "surface_agents": {"solo-chat": "slack"}}}
    check("roles file: a page whose only listed front agent is a slack agent has no user-facing agent, and its name line makes no session of the roles file", "solo" not in anchors.file_roles(ONLY, set()), anchors.file_roles(ONLY, set()))
    PL = pv.create("demo-pl", "home", by="demo-form", io=IO)["project"]
    pv.agent_add(PL, "demo-pl-main", True, "the project's agent", io=IO)
    check("page-less project: pageless_rec keeps the surface of a slack agent and no other agent has one", pv.agent_add(PL, "demo-pl-chat", True, "answers", surface="slack", io=IO)["changed"] and pv.pageless_rec(PL)["agents"]["demo-pl-chat"].get("surface") == "slack"
          and "surface" not in pv.pageless_rec(PL)["agents"]["demo-pl-main"], pv.pageless_rec(PL)["agents"])
    pv.agent_add(PL, "demo-pl-desk", False, "builds, under a name that does not end in -builder", io=IO); pv.agent_role(PL, "demo-pl-desk", "builder", io=IO); pv.agent_add(PL, "demo-pl-notes", False, "no stored role", io=IO)
    check("page-less project: a stored `builder` is that agent's role in pageless_rec and in the lookup (projects.fields; what the name alone would cut is `desk`); one with no stored role keeps the name's",
          pv.pageless_rec(PL)["agents"]["demo-pl-desk"]["role"] == "builder" and prj.fields(PL)["agents"]["demo-pl-desk"]["role"] == "builder"
          and pv.pageless_rec(PL)["agents"]["demo-pl-notes"]["role"] == "notes" and pv.pageless_rec(PL)["agents"]["demo-pl-main"]["role"] == "main", pv.pageless_rec(PL)["agents"])

    # ---- 5. a record that names no surface reads exactly as before
    check("before: a project that lists no slack agent has no surface field anywhere (row, roles.json, projects.json)", "surface_agents" not in row("projects/mixed") and all("surface" not in v for k, v in FR.items() if v["project"] == "projects/mixed")
          and all("surface" not in a for a in prec("projects/mixed")["agents"].values()))
    pv.agent_add(M, "demo-mixed-extra", True, "one more", io=IO)
    check("before: a record with sala agents only has entries of the old shape and the old rows", all(set(a) <= {"front", "mandate_line", "by", "at", "keeper", "role"} for a in entry(M)["agents"].values()) and "surface_agents" not in row("projects/mixed")
          and anchors.front_agents(row("projects/mixed")) == ["demo-mixed-docs", "demo-mixed-extra"] and anchors.main_of(row("projects/mixed")) == "demo-mixed-docs")
    # a hand-written old record: no surface anywhere, written by an earlier version
    old = {"agents": {"demo-main": {"role": "front", "mandate_line": "m", "keeper": True}, "demo-docs": {"front": False, "mandate_line": "d"}}}
    check("before: an old record parses, and its keeper and main are what they were", pr.parse({"projects": {X: {**GOOD, **old}}})[X]["agents"]["demo-main"] == old["agents"]["demo-main"] and _kp.successor(old["agents"]) == "demo-main")
    check("before: a stored sala is read as no surface", row("projects/demo") is not None and _kp.off_sala({"role": "front", "surface": "sala"}) is False)

    # ---- 6. the call: `post project-agent` on a temporary store
    FORM_PASS = _form_pass.issue("demo-form")[1]      # the form route wants the pass of an approved key
    def call(project, name, role, front, mandate="answers", **extra): return _rt_client._client_post(FORM_PASS, "project-agent", {"project": project, "name": name, "role": role, "front": front, "mandate": mandate, "sender": "demo-form", **extra})
    st, out = call("projects/mixed", "demo-mixed-slack", "slack", True)
    check("call: the role slack lists a front agent with the surface slack (no surface needed)", st == 200 and out["agent"]["demo-mixed-slack"]["surface"] == "slack" and entry(M)["agents"]["demo-mixed-slack"]["surface"] == "slack", (st, out))
    st, out = call("projects/mixed", "demo-mixed-chat2", "dm", True, surface="slack")
    check("call: any role with the surface slack lists one", st == 200 and entry(M)["agents"]["demo-mixed-chat2"]["surface"] == "slack" and "surface slack" in out["note"], (st, out))
    st, out = call("projects/mixed", "demo-mixed-same", "docs", True, surface="sala")
    check("call: the surface sala is the default, never stored", st == 200 and "surface" not in entry(M)["agents"]["demo-mixed-same"] and "surface" not in out["agent"]["demo-mixed-same"], (st, out))
    rec1 = REC.read_bytes()
    for label, args, want in (("a surface that is none of them", ("demo-mixed-p", "p", True, "x"), "carrier-pigeon"), ):
        st, out = call("projects/mixed", args[0], args[1], args[2], surface=want)
        check(f"call: {label} is a 400 in words", st == 400 and out["error"].startswith("surface 'carrier-pigeon' is not known; a surface is sala or slack") and REC.read_bytes() == rec1, (st, out))
    st, out = call("projects/mixed", "demo-mixed-slack2", "slack", False)
    check("call: the role slack as a background agent is a 400", st == 400 and "front agent" in out["error"] and REC.read_bytes() == rec1, (st, out))
    st, out = call("projects/mixed", "demo-mixed-slack3", "slack", True, surface="sala")
    check("call: the role slack with the surface sala is a 400 (they say two things)", st == 400 and REC.read_bytes() == rec1, (st, out))
    st, out = call("projects/mixed", "demo-mixed-main", "main", True, surface="slack")
    check("call: a slack agent named -main is a 400", st == 400 and "-main" in out["error"] and REC.read_bytes() == rec1, (st, out))
    st, out = call("projects/mixed", "demo-mixed-slack", "slack", True)
    check("call: said again as it stands it changes nothing (200)", st == 200 and "nothing changed" in out["note"], (st, out))
    st, out = call("projects/mixed", "demo-mixed-slack", "docs", True, mandate="answers", surface="sala")
    check("call: the same name with another surface is a 409", st == 409 and "slack" in out["error"], (st, out))
    st, out = call("projects/mixed", "demo-mixed-up", "Slack", True)
    check("call: the role `Slack` is the role word too (never a sala agent that is merely called Slack)", st == 200 and entry(M)["agents"]["demo-mixed-up"].get("surface") == "slack", (st, out))
    st, out = call("projects/mixed", "demo-mixed-up2", "slack", False)
    check("call: …and with the side back it is refused as the role slack is", st == 400 and "demo-mixed-up2" not in entry(M)["agents"], (st, out))
    st, out = call(PL, "demo-pl-chat2", "slack", True)
    st2, out2 = call(PL, "demo-pl-chat2", "slack", True)
    check("call: on a project with no page the same slack agent listed twice is a 200 the second time, nothing changed (a lost answer retried does not fail)", st == 200 and st2 == 200 and "nothing changed" in out2["note"] and entry(PL)["agents"]["demo-pl-chat2"]["surface"] == "slack", (st, out, st2, out2))
    st, out = call("projects/mixed", "demo-mixed-surf", "surf", True, surface=3)
    check("call: a surface that is no text is a 400", st == 400, (st, out))
    # the client: its arguments become the body
    sent = []
    client.post = lambda what, body, timeout=20.0: (sent.append((what, body)) or _rt_client._client_post(FORM_PASS, what, body))
    os.environ["CLAUDE_CODE_SESSION_ID"] = "demo-form"
    rc = client.project_agent(["projects/mixed", "demo-mixed-cli", "--role", "slack", "--front", "--surface", "slack", "--mandate", "answers from the client"])
    check("client: --surface slack goes in the body, and the agent is listed", rc == 0 and sent[-1][1]["surface"] == "slack" and sent[-1][1]["front"] is True and entry(M)["agents"]["demo-mixed-cli"]["surface"] == "slack", (rc, sent[-1:]))
    rc = client.project_agent(["projects/mixed", "demo-mixed-cli2", "--role", "slack", "--mandate", "answers, side left out"])
    check("client: the role slack alone is a front agent on the surface slack", rc == 0 and sent[-1][1]["front"] is True and "surface" not in sent[-1][1] and entry(M)["agents"]["demo-mixed-cli2"]["surface"] == "slack", (rc, sent[-1:]))
    rc = client.project_agent(["projects/mixed", "demo-mixed-cli3", "--role", "docs", "--front", "--mandate", "no surface asked"])
    check("client: no --surface sends none, as before", rc == 0 and "surface" not in sent[-1][1] and "surface" not in entry(M)["agents"]["demo-mixed-cli3"], (rc, sent[-1:]))
    rc = client.project_agent(["projects/mixed", "demo-mixed-cli4", "--role", "slack", "--back", "--surface", "slack", "--mandate", "wrong"])
    check("client: a slack agent with --back is refused by the server (exit 1)", rc == 1 and "demo-mixed-cli4" not in entry(M)["agents"], rc)
    rc = client.project_agent(["projects/mixed", "demo-mixed-cli5", "--role", "slack", "--front", "--surface", "carrier-pigeon", "--mandate", "wrong"])
    check("client: a surface that is unknown is refused by the server (exit 1)", rc == 1 and "demo-mixed-cli5" not in entry(M)["agents"], rc)
    rc = client.project_agent(["projects/mixed", "demo-mixed-cli6", "--role", "docs", "--mandate", "no side"])
    check("client: another role with no --front or --back is still the usage (exit 1)", rc == 1)
    rc = client.project_agent(["projects/mixed", "demo-mixed-cli7", "--role", "slack", "--front", "--surface"])
    check("client: --surface with no value is refused (exit 1)", rc == 1)
    os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
    check("client: the usage text names --surface", "--surface" in client.PROJECT_AGENT_USAGE)

    # ---- 7. what he sees: the sessions tool says slack
    FR = anchors.file_roles(anchors.registry(), set())
    _idx = {"s1": {"name": "demo-chat", "machine": "a", "url": "https://link.test/n/a12", "seen": "x"}, "s2": {"name": "demo-docs", "machine": "a", "url": "", "seen": "x"}}
    sessions_tool._sessions_index = lambda: _idx
    sessions_tool._lv.running = lambda v: True
    sessions_tool._machine_states = lambda: {"a": "live"}
    sessions_tool._fleet_names = lambda: {"a": "box-a"}
    listing = sessions_tool._sessions_listing()
    check("sessions tool: a slack agent's role reads `slack agent`, a sala front agent's `front agent`", "demo-chat — https://link.test/n/a12 · box-a · slack agent of projects/demo" in listing and "demo-docs —" in listing and "· front agent of projects/demo" in listing, listing)

    check("tool text: the sessions tool's text lists the role `slack agent` it returns", "slack agent" in next(t.description for t in asyncio.run(server.mcp.list_tools()) if t.name == "sessions"))

    # ---- 8. the CLI shows the surface
    import subprocess
    r = subprocess.run([sys.executable, f"{STACK}/stackshot/tools/project.py", "show", "projects/demo"], capture_output=True, text=True, env=os.environ, cwd=str(T))
    check("project.py show: a slack agent's line starts with slack, the others with front and back", re.search(r"(?m)^  slack  demo-chat:", r.stdout) and re.search(r"(?m)^  front  demo-main:", r.stdout) and re.search(r"(?m)^  back   demo-builder:", r.stdout), (r.stdout, r.stderr))
    r = subprocess.run([sys.executable, f"{STACK}/stackshot/tools/project.py", "agent-add", "projects/mixed", "demo-mixed-tool", "--front", "--surface", "slack", "--mandate", "from the tool"], capture_output=True, text=True, env=os.environ, cwd=str(T))
    check("project.py agent-add: --surface slack lists a slack agent", r.returncode == 0 and entry(M)["agents"]["demo-mixed-tool"]["surface"] == "slack", (r.stdout, r.stderr))

    print(f"{len(ran) - len(fails)}/{len(ran)} passed")
    sys.exit(1 if fails else 0)


def part_leftover_report():
    """Scenario test for tools/board_leftover_report.py: the stage 1 and 2 measures of the board-boundaries plan, read only, on invented boards.

Three boards (this one named `alpha`, `beta` and `gamma` in the boards folder). Covers: each board's agents, the ones off its name prefix, the ones another board lists too, and the changed cells of the
dry run (a pending agent its project does not list, a session of the board's own roles its record does not list; 0 once the record holds them; a session of an archived project's page, and a name another board's record lists, are no cell); the gamma board's open items under projects/app-one and
projects/app-two (and below them, not a completed item or another page), the agents of those projects, and the `side-brain` brain route (its secret file path never printed); exit 0 and nothing written.

    tests/run-suite agent_views        -> exit 0 / 1"""
    import contextlib, io, json, os, re, sys, pathlib, logging
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _stored_roles
    tmp = _scratch.mkdtemp(prefix="leftover-"); T = pathlib.Path(tmp)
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

    main = T / "main"; beta = T / "boards/beta"; how = T / "boards/gamma"
    for root in (main, beta, how):
        for d in ("store/a", "state", "brain/projects", "secrets", "touch"): (root / d).mkdir(parents=True)
        (root / "store/next-id").write_text("10"); (root / "store/anchors.json").write_text("{}")
    (main / "stackshot.toml").write_text(toml_of(main, f'\n[board_create]\nboards_dir = "{T / "boards"}"\n'), encoding="utf-8")
    (beta / "stackshot.toml").write_text(toml_of(beta), encoding="utf-8")
    SECRET = "/nonexistent/leftover-secret-path"
    (how / "stackshot.toml").write_text(toml_of(how, f'\n[[brains]]\nname = "side-brain"\npath = "{T}/brain-sd"\nslugs = ["projects/app-one"]\nsecret_file = "{SECRET}"\n'
                                                      f'\n[[brains]]\nname = "other"\npath = "{T}/brain-o"\n'), encoding="utf-8")
    (main / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=str(main / "stackshot.toml"), STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=str(T / "fleet"), STACKSHOT_SALA=str(T / "no-such-sala")); os.environ.pop("STACKSHOT_URL", None)

    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))

    def rec(root, projects, pending=None):
        (root / "store/project-record.json").write_text(json.dumps({"projects": projects, "pending_agents": pending or {}}))
    def proj(page, *agents, status="active"):
        return {"page": page, "name": page, "status": status, "agents": {a: {"role": "front", "mandate_line": "x"} for a in agents}}
    rec(main, {"p1": proj("projects/alpha-app", "alpha-front", "ops-extra"), "p2": proj("projects/beta-old", status="archived")}, {"p1": {"alpha-pend": {"front": False}, "alpha-front": {"front": True}}})
    (main / "state/roles-own.json").write_text(json.dumps({"sessions": {"alpha-front": {"role": "front"}, "alpha-orphan": {"role": "front"}, "alpha-gone": {"role": "front", "renamed_to": "alpha-new"},
                                                                        "beta-two": {"role": "back", "project": "projects/beta-old"}, "beta-one": {"role": "back", "project": "projects/beta-app"}}}))   # the page of a retired project, a name beta's record lists
    rec(beta, {"b1": proj("projects/beta-app", "beta-one", "alpha-front")})
    rec(how, {"h1": proj("projects/app-one", "gamma-sb", "delta-x"), "h2": proj("projects/app-two/sub", "gamma-sal"),
              "h3": proj("projects/other", "gamma-other"), "h4": proj("projects/app-one/old", "gamma-old", status="archived")})
    def item(n, status, project, subject):
        (how / f"store/a/{n}.json").write_text(json.dumps({"id": n, "status": status, "subject": subject, "metadata": {"project": project}}))
    item(1, "pending", "projects/app-one/sub", "Fix one"); item(2, "completed", "projects/app-one", "Done one"); item(3, "pending", "projects/other", "Other work")
    item(4, "in_progress", "projects/app-two", "Sala work"); item(5, "pending", "h1", "By id"); item(6, "pending", "projects/app-onety", "Near miss")

    from stackshot.core import config as _c
    _c.CFG.setdefault("behind_frontdoor", {})["board_name"] = "alpha"
    from stackshot.tools import board_leftover_report as R
    ARGS = ("gamma", ["projects/app-one", "projects/app-two"], "side-brain")
    def snap():
        return sorted((str(p), p.read_bytes()) for p in T.rglob("*") if p.is_file())
    before = snap()
    res = R.read(*ARGS); s1 = {r["board"]: r for r in res["stage1"]["boards"]}; s2 = res["stage2"]
    check("1: the three boards are listed", sorted(s1) == ["beta", "gamma", "main"], sorted(s1))
    m = s1.get("main", {})
    check("1: main lists its two agents; one is off the `alpha-` name; one is also on beta", (m.get("agents"), m.get("off_names"), m.get("on_two_boards")) == (2, ["ops-extra"], ["alpha-front"]), m)
    check("1: main's changed cells are the pending agent the project lacks and the session its record lacks (not the listed, the renamed away, the archived project's session `beta-two`, the other board's `beta-one`)",
          sorted(m.get("changed_cells", [])) == ["pending of p1: alpha-pend", "roles: alpha-orphan"], m)
    b = s1.get("beta", {})
    check("1: beta lists two agents, one named for another board, one on two boards; no cells", (b.get("agents"), b.get("off_names"), b.get("on_two_boards"), b.get("changed_cells")) == (2, ["alpha-front"], ["alpha-front"], []), b)
    h = s1.get("gamma", {})
    check("1: gamma lists four agents, one off its name; none on two boards", (h.get("agents"), h.get("off_names"), h.get("on_two_boards")) == (4, ["delta-x"], []), h)
    check("1: the total of changed cells is 2", res["stage1"]["changed_cells"] == 2, res["stage1"])
    rec(main, {"p1": proj("projects/alpha-app", "alpha-front", "ops-extra", "alpha-pend", "alpha-orphan"), "p2": proj("projects/beta-old", status="archived")}, {"p1": {"alpha-front": {"front": True}}})
    again = {r["board"]: r for r in R.read(*ARGS)["stage1"]["boards"]}
    check("1: once the record holds them the changed cells are 0", again["main"]["changed_cells"] == [] and R.read(*ARGS)["stage1"]["changed_cells"] == 0, again["main"])
    check("2: the open items are the three under the two pages (a sub-page and a project id included), not the completed, other or near-miss ones",
          [i["id"] for i in s2["items"]] == ["a1", "a4", "a5"], s2["items"])
    check("2: the agents of those projects (not the archived one's) are named, two of them still named gamma-", s2["agents"] == ["delta-x", "gamma-sal", "gamma-sb"] and s2["named_for_board"] == ["gamma-sal", "gamma-sb"], s2)
    check("2: one brain route to side-brain, with its slug count", s2["brain_routes"] == [{"name": "side-brain", "slugs": 1, "prefixes": 0}], s2["brain_routes"])
    out = io.StringIO()
    with contextlib.redirect_stdout(out): code = R.main(["--board", "gamma", "--page", "projects/app-one", "--page", "projects/app-two", "--brain", "side-brain"])
    text = out.getvalue()
    check("3: the plain text exits 0, has one line for the total and the measures of stage 2, and prints no secret path",
          code == 0 and "changed cells: 0" in text and "stage 2 open items on gamma: 3" in text and "brain routes to side-brain: 1" in text and SECRET not in text and "brain-sd" not in text, text)
    out = io.StringIO()
    with contextlib.redirect_stdout(out): code = R.main(["--json", "--board", "gamma", "--page", "projects/app-one", "--page", "projects/app-two", "--brain", "side-brain"])
    check("3: --json is the whole report and exits 0", code == 0 and json.loads(out.getvalue())["stage2"]["board"] == "gamma" and SECRET not in out.getvalue())
    out = io.StringIO()
    with contextlib.redirect_stdout(out): code = R.main(["--board", "nobody"])
    check("3: a gamma board that is not listed is one line and still exit 0", code == 0 and "no board named nobody" in out.getvalue(), out.getvalue())
    rec_after = snap()
    check("3: nothing was written (apart from the record this test changed itself)", [f for f in rec_after if f not in before and not f[0].endswith("main/store/project-record.json")] == [], None)

    print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.exit(1 if fails else 0)


def part_agent_move():
    """Scenario test: `agent_move` moves an agent's entry from a project of this board to a project of another board (or of this one), and nothing about the agent but its board changes.

Two real boards (this board and a second in its boards_dir). The second board's step runs as that board's own tools/project.py child, as it does in production.

  1  dry run      writes nothing on either record; the plan says where the agent goes
  2  apply        a front agent moves: name, front flag, mandate, role and surface are the same on the target as they were on the source; the source lists none; one board lists the name (the one-board check
                  does not refuse the move's own add, and still refuses a second add of the name elsewhere); the roster answers the new board
  3  same board   a move to another project of this board; and a back agent keeps its role and mandate
  4  refusals     an unknown agent (404), a project that does not exist (404, source or target), a target that already lists the name (409), a name a third board lists (409), an agent a board field names (409),
                  a non-form web call (403): each writes nothing
  5  second write the source step fails after the target was written: the target's add is taken back and the error says nothing changed; when the undo fails too the error says the name is on BOTH boards, with the commands
  6  by hand      every command a move prints runs as printed and writes only what it says; a move to another board on a copy of the store (--store) writes nothing live and prints no command that would

    tests/run-suite agent_views        -> exit 0 / 1"""
    import json, os, re, shutil, sys, pathlib, logging
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _stored_roles
    tmp = _scratch.mkdtemp(prefix="agentmove-"); T = pathlib.Path(tmp)       # removed, and locked while this runs, by _scratch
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

    main = T / "main"; dev = T / "boards/dev"; third = T / "boards/third"
    for root in (main, dev, third):
        for d in ("store/a", "state", "brain/projects", "secrets", "touch"): (root / d).mkdir(parents=True)
        (root / "store/next-id").write_text("10"); (root / "store/anchors.json").write_text("{}")
    (main / "stackshot.toml").write_text(toml_of(main, f'\n[board_create]\nboards_dir = "{T / "boards"}"\nmembers_file = "{T / "members/members.json"}"\n'), encoding="utf-8")
    (dev / "stackshot.toml").write_text(toml_of(dev), encoding="utf-8"); (third / "stackshot.toml").write_text(toml_of(third), encoding="utf-8")
    (main / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    (T / "fleet/a").mkdir(parents=True); (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"})); (T / "fleet/a/sessions.json").write_text("{}")
    os.environ.update(STACKSHOT_CONFIG=str(main / "stackshot.toml"), STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=str(T / "fleet"), STACKSHOT_SALA=str(T / "no-such-sala")); os.environ.pop("STACKSHOT_URL", None)

    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))

    from stackshot.core import boards
    from stackshot.projects import pages as p
    _stored_roles.follow(p, T / "store", T / "brain")
    from stackshot.projects import project_registry as pr
    from stackshot.projects import project_verbs as pv
    from stackshot.service import projects as svc
    p.cmd_registry(quiet=True)
    DEVCFG = str(dev / "stackshot.toml"); THIRDCFG = str(third / "stackshot.toml")
    RECORD = main / "store/project-record.json"; DREC = dev / "store/project-record.json"; TREC = third / "store/project-record.json"
    def err(fn):
        try: fn(); return None, ""
        except pv.VerbError as e: return e.status, str(e)
    PID = {}                       # label -> (store, project id)
    def agents_of(rec, key):
        store, pid = PID[key]
        return pv._record_agents(store, pid) or {}
    def cli(cfg, *argv):
        rc, out, e = pv.project_cli(cfg, ["--by", "t", *argv]); return rc, out, e
    def snap(): return (RECORD.read_bytes() if RECORD.exists() else b"", DREC.read_bytes() if DREC.exists() else b"", TREC.read_bytes() if TREC.exists() else b"")

    FRONT, BACK, MAND = "home-mine-main", "home-mine-back", "talks with him"
    MAINSTORE, DEVSTORE, THIRDSTORE = main / "store", dev / "store", third / "store"
    for nm in ("home-mine", "home-twin"): PID[nm] = (MAINSTORE, pv.create(nm, "home", io=None)["project"])
    for cfg, nm, st_ in ((DEVCFG, "home-dev", DEVSTORE), (THIRDCFG, "home-third", THIRDSTORE)):
        rc, out, e = cli(cfg, "--json", "create", nm, "--scope", "home", "--page", f"projects/{nm}"); check(f"setup: {nm} created by its own tool", rc == 0, (rc, out[-200:], e[-300:]))
        PID[nm] = (st_, json.loads(out)["project"])
    pv.agent_add("home-mine", FRONT, True, MAND); pv.agent_add("home-mine", BACK, False, "builds", role="builder")
    before_ent = agents_of(RECORD, "home-mine")[FRONT]
    ros0 = pr.roster_build()
    check("setup: the roster answers this board for the front agent", ros0.board_of(FRONT) is not None, ros0.board_of(FRONT))

    # ---- 1. dry run
    snap0 = snap()
    r = pv.agent_move("home-mine", FRONT, "home-dev", to_config=DEVCFG, by="t", dry=True)
    check("1: the dry run answers a plan and moved is false", r["dry"] is True and r["moved"] is False and r["name"] == FRONT and r["front"] is True and r["to"]["project"] == PID["home-dev"][1], r)
    check("1: …and writes nothing on any record", snap() == snap0)

    # ---- 4. refusals (before the real move: each writes nothing)
    cases = [("unknown agent", lambda: pv.agent_move("home-mine", "home-mine-nobody", "home-dev", to_config=DEVCFG, by="t"), 404),
             ("unknown source project", lambda: pv.agent_move("no-such-project", FRONT, "home-dev", to_config=DEVCFG, by="t"), 404),
             ("unknown target project", lambda: pv.agent_move("home-mine", FRONT, "no-such-project", to_config=DEVCFG, by="t"), 404),
             ("empty target", lambda: pv.agent_move("home-mine", FRONT, "", to_config=DEVCFG, by="t"), 400)]
    for label, fn, want in cases:
        st, msg = err(fn); check(f"4: {label} is refused with {want}", st == want, (st, msg)); check(f"4: …{label}: nothing was written", snap() == snap0)
    rc, out, e = cli(THIRDCFG, "agent-add", "home-third", "home-third-other", "--back", "--mandate=holds it")
    check("4: setup: the third board lists a name", rc == 0, (rc, e[-300:]))
    pv.agent_add("home-mine", "home-mine-moved", False, "x")
    snap1 = snap()
    pv.agent_retire("home-mine", "home-mine-moved"); snap1 = snap()
    rc, out, e = cli(DEVCFG, "agent-add", "home-dev", BACK, "--back", "--mandate=holds it too")
    check("4: setup: the target lists the name already", rc == 0, (rc, e[-300:]))
    snap1 = snap()
    st, msg = err(lambda: pv.agent_move("home-mine", BACK, "home-dev", to_config=DEVCFG, by="t"))
    check("4: a target that lists the name is refused (409), and nothing is written", st == 409 and "already listed" in msg and snap() == snap1, (st, msg))
    rc, out, e = cli(THIRDCFG, "agent-add", "home-third", BACK, "--back", "--mandate=a third listing", "--moving-from", str(main / "stackshot.toml"))
    check("4: setup: a third board lists the name too (an inconsistent state, written past the check)", rc == 0, (rc, e[-300:]))
    snap1 = snap()
    st, msg = err(lambda: pv.agent_move("home-mine", BACK, "home-dev", to_config=DEVCFG, by="t"))
    check("4: a name a third board lists is refused (409): a move leaves no second board", st == 409 and snap() == snap1, (st, msg))
    cli(THIRDCFG, "agent-retire", "home-third", BACK, "--no-archive"); snap1 = snap()
    cli(DEVCFG, "agent-retire", "home-dev", BACK, "--no-archive"); snap1 = snap()
    rc, out, e = cli(str(main / "stackshot.toml"), "board-set", "front", FRONT)
    st, msg = err(lambda: pv.agent_move("home-mine", FRONT, "home-dev", to_config=DEVCFG, by="t"))
    check("4: an agent a board field names is refused (409) with the fix", rc == 0 and st == 409 and "board-set" in msg, (rc, st, msg))
    cli(str(main / "stackshot.toml"), "board-set", "front", ""); snap1 = snap()
    check("4: …nothing was written by the refused moves", agents_of(DREC, "home-dev") == {} and FRONT in agents_of(RECORD, "home-mine"))

    # ---- 2. apply
    r = pv.agent_move("home-mine", FRONT, "home-dev", to_config=DEVCFG, by="t")
    now_ent = agents_of(DREC, "home-dev").get(FRONT)
    check("2: the move is done and read back", r["moved"] is True and r["changed"] is True and r["readback"] == {"target": "ok", "source": "ok"}, r)
    check("2: the entry is on the target with the same front flag and mandate line", bool(now_ent) and now_ent.get("mandate_line") == before_ent.get("mandate_line") == MAND and now_ent.get("role") == before_ent.get("role"), (now_ent, before_ent))
    check("2: …and none is left on the source (its other agent stays)", FRONT not in agents_of(RECORD, "home-mine") and BACK in agents_of(RECORD, "home-mine"), agents_of(RECORD, "home-mine"))
    check("2: the name is on exactly one board", boards.one_board_refusal(FRONT) != "" and r["name"] == FRONT, boards.one_board_refusal(FRONT))
    (dev / "state" / boards.ROLES_FILE).write_text(json.dumps({"sessions": {FRONT: {"role": "front", "project": "projects/home-dev"}}}))     # what the target board's own server publishes at its next sync (the roster reads other boards' agents from it)
    ros1 = pr.roster_build()
    check("2: the roster answers the target board for the name, not this one", ros1.board_of(FRONT) is not None and ros1.board_of(FRONT) != ros0.board_of(FRONT), (ros0.board_of(FRONT), ros1.board_of(FRONT)))
    st, msg = err(lambda: pv.agent_add("home-mine", FRONT, True, MAND))
    check("2: a plain add of the name on this board is refused again (one board)", st == 409, (st, msg))
    st, msg = err(lambda: pv.agent_move("home-mine", FRONT, "home-dev", to_config=DEVCFG, by="t"))
    check("2: a repeat of the move says the agent is not listed there any more (404)", st == 404, (st, msg))

    # ---- 3. same board, a back agent
    r = pv.agent_move("home-mine", BACK, "home-twin", by="t")
    ent = agents_of(RECORD, "home-twin").get(BACK)
    check("3: a back agent moves to another project of this board, role and mandate kept", r["moved"] is True and bool(ent) and ent.get("mandate_line") == "builds" and ent.get("role") == "builder" and BACK not in agents_of(RECORD, "home-mine"), (r, ent))

    # ---- 5. a failed second write
    pv.agent_add("home-twin", "home-mine-late", False, "late"); snap2 = snap()
    real = pv.agent_retire
    def failing_retire(*a, **k):
        if k.get("dry"): return real(*a, **k)
        raise pv.VerbError(500, "the source record could not be written")
    pv.agent_retire = failing_retire
    try:
        st, msg = err(lambda: pv.agent_move("home-twin", "home-mine-late", "home-dev", to_config=DEVCFG, by="t"))
    finally:
        pv.agent_retire = real
    check("5: a failed source step is told, the target's add taken back, and nothing changed", st == 500 and "source record could not be written" in msg and "nothing changed" in msg and "home-mine-late" not in agents_of(DREC, "home-dev") and "home-mine-late" in agents_of(RECORD, "home-twin"), (st, msg))
    def runner_no_undo(cfg, argv):
        if "agent-retire" in argv: return 1, "", "project agent-retire: [500] disk full"
        return pv.project_cli(cfg, argv)
    pv.agent_retire = failing_retire
    try:
        st, msg = err(lambda: pv.agent_move("home-twin", "home-mine-late", "home-dev", to_config=DEVCFG, by="t", runner=runner_no_undo))
    finally:
        pv.agent_retire = real
    check("5: when the undo fails too the error says BOTH boards and the commands that finish it", st == 502 and "BOTH boards" in msg and "agent-retire" in msg and "disk full" in msg, (st, msg))
    check("5: …and that is what stands: listed on both", "home-mine-late" in agents_of(DREC, "home-dev") and "home-mine-late" in agents_of(RECORD, "home-twin"))
    # the two hand commands, run as printed by a reader whose default board is neither side, the target's config named by a path with a space
    import shlex, subprocess
    spaced = T / "dev config"; spaced.mkdir(); (spaced / "stackshot.toml").symlink_to(DEVCFG)
    cli(DEVCFG, "agent-retire", "home-dev", "home-mine-late", "--no-archive")          # off the target, so the move writes it and fails again
    pv.agent_retire = failing_retire
    try:
        st, msg = err(lambda: pv.agent_move("home-twin", "home-mine-late", "home-dev", to_config=str(spaced / "stackshot.toml"), by="t", runner=runner_no_undo))
    finally:
        pv.agent_retire = real
    both = (RECORD.read_bytes(), DREC.read_bytes())
    hand = re.findall(r"`(project\.py [^`]*)`", msg)
    check("5: the BOTH boards error prints two commands", st == 502 and len(hand) == 2, (st, msg))
    for i, (label, on_source, on_target) in enumerate((("undo", True, False), ("complete the move", False, True))):
        r = subprocess.run([sys.executable, "-m", "stackshot.tools.project", *shlex.split(hand[i])[1:]], capture_output=True, text=True, cwd=STACK, timeout=300, env=dict(os.environ, STACKSHOT_CONFIG=THIRDCFG))
        seen = ("home-mine-late" in agents_of(RECORD, "home-twin"), "home-mine-late" in agents_of(DREC, "home-dev"))
        check(f"5: the printed command to {label} runs as written and acts on its own board", r.returncode == 0 and seen == (on_source, on_target), (r.returncode, seen, hand[i], r.stderr[-300:]))
        RECORD.write_bytes(both[0]); DREC.write_bytes(both[1])
    cli(DEVCFG, "agent-retire", "home-dev", "home-mine-late", "--no-archive")
    check("5: the hand command (agent-retire --no-archive on the target) leaves one board", "home-mine-late" not in agents_of(DREC, "home-dev"))
    r = pv.agent_move("home-twin", "home-mine-late", "home-dev", to_config=DEVCFG, by="t")
    check("5: after that the move goes through", r["moved"] is True and "home-mine-late" in agents_of(DREC, "home-dev") and "home-mine-late" not in agents_of(RECORD, "home-twin"), r)

    # ---- 4b. the web gate
    snap3 = snap()
    st, out = svc._project_agent_move("box-a", {"project": "home-dev", "name": "home-mine-late", "to_project": "home-twin", "sender": "someone"})
    check("4: a non-form web call is refused (403) with the form text, nothing written", st == 403 and out["error"] == pv.MOVE_NOT_FORM and snap() == snap3, (st, out))
    st, out = svc._project_agent_move("box-a", {"project": "home-dev"})
    check("4: a web call with no name is a 400", st == 400, (st, out))
    fields, bad = pv.move_fields("k", {"project": "a", "name": "b-c", "to_project": "d", "to_board": "dev", "sender": "k-x"}, lambda m, s: True)
    check("4: the gate's names for a form call", bad is None and fields == ("a", "b-c", "d", "dev", "k-x"), (fields, bad))

    # ---- one real command line
    rc, out, e = cli(str(main / "stackshot.toml"), "agent-add", "home-mine", "home-mine-cli", "--front", "--mandate=cli front")
    check("setup: cli add", rc == 0, (rc, e[-300:]))
    cmd = [sys.executable, "-m", "stackshot.tools.project", "--json", "agent-move", "home-mine-cli", "--from", "home-mine", "--to", "home-dev", "--from-board", str(main / "stackshot.toml"), "--to-board", DEVCFG]
    import subprocess
    r = subprocess.run(cmd, capture_output=True, text=True, cwd=STACK, timeout=300, env=dict(os.environ))
    got = json.loads(r.stdout) if r.returncode == 0 and r.stdout.strip() else {}
    check("cli: agent-move --from --to --to-board moves it, exit 0, read back ok", r.returncode == 0 and got.get("moved") is True and "home-mine-cli" in agents_of(DREC, "home-dev") and "home-mine-cli" not in agents_of(RECORD, "home-mine"), (r.returncode, r.stdout[-300:], r.stderr[-400:]))
    r = subprocess.run(cmd[:4] + ["agent-move", "home-mine-cli", "--from", "home-dev", "--to", "home-mine", "--from-board", DEVCFG, "--to-board", str(main / "stackshot.toml")], capture_output=True, text=True, cwd=STACK, timeout=300, env=dict(os.environ))
    check("cli: and back again (the other direction), exit 0", r.returncode == 0 and "home-mine-cli" in agents_of(RECORD, "home-mine") and "home-mine-cli" not in agents_of(DREC, "home-dev"), (r.returncode, r.stdout[-300:], r.stderr[-400:]))

    # ---- 6. every command a move prints for finishing by hand runs as printed and writes only what it says
    def status_of(rec, key):
        return json.loads(rec.read_text(encoding="utf-8"))["projects"][PID[key][1]].get("status")
    def printed(text):
        return re.findall(r"`(project\.py [^`]*)`", text)
    def by_hand(cmd):          # as a reader runs it: from another folder, on a box whose default board is neither side
        return subprocess.run([sys.executable, "-m", "stackshot.tools.project", *shlex.split(cmd)[1:]], capture_output=True, text=True, cwd=str(T), timeout=300, env=dict(os.environ, STACKSHOT_CONFIG=THIRDCFG, PYTHONPATH=STACK))
    def moved_alone(key, agent):          # a project of this board, with a page, with this one agent on it
        PID[key] = (MAINSTORE, pv.create(key, "home", f"projects/{key}", make_page=True)["project"]); pv.agent_add(key, agent, False, "late")
    SOLO = "home-solo-late"; moved_alone("home-solo", SOLO)
    kept = (RECORD.read_bytes(), DREC.read_bytes(), TREC.read_bytes())
    def restore():
        for f, b in zip((RECORD, DREC, TREC), kept): f.write_bytes(b)

    r = pv.agent_move("home-solo", SOLO, "home-dev", to_config=DEVCFG, by="t")
    cmds = printed("\n".join(r["lines"])); after = (DREC.read_bytes(), TREC.read_bytes())
    check("6: a source left with no agent prints one archive command", len(cmds) == 1, r["lines"])
    x = by_hand(cmds[0])
    check("6: the printed archive command runs as written and archives the source project on its own board", x.returncode == 0 and status_of(RECORD, "home-solo") == "archived" and (DREC.read_bytes(), TREC.read_bytes()) == after, (x.returncode, cmds, x.stderr[-300:]))
    restore()

    cli(DEVCFG, "agent-add", "home-dev", SOLO, "--back", "--mandate=late")          # half way: listed on both
    st, msg = err(lambda: pv.agent_move("home-solo", SOLO, "home-dev", to_config=DEVCFG, by="t")); cmds = printed(msg)
    dev_before = DREC.read_bytes()
    check("6: the half-way refusal prints one command", st == 409 and len(cmds) == 1, (st, msg))
    x = by_hand(cmds[0])
    check("6: the printed command takes it off the source and leaves the source project as it was", x.returncode == 0 and SOLO not in agents_of(RECORD, "home-solo") and status_of(RECORD, "home-solo") != "archived" and DREC.read_bytes() == dev_before, (x.returncode, cmds, status_of(RECORD, "home-solo"), x.stderr[-300:]))
    restore()

    pv.agent_retire = failing_retire
    try:
        st, msg = err(lambda: pv.agent_move("home-solo", SOLO, "home-dev", to_config=DEVCFG, by="t", runner=runner_no_undo))
    finally:
        pv.agent_retire = real
    x = by_hand(printed(msg)[-1])
    check("6: the printed command to complete the move does not archive the source project", x.returncode == 0 and SOLO not in agents_of(RECORD, "home-solo") and status_of(RECORD, "home-solo") != "archived", (x.returncode, printed(msg), status_of(RECORD, "home-solo"), x.stderr[-300:]))
    restore()

    st, msg = err(lambda: pv.agent_move("home-solo", SOLO, "home-solo", by="t"))
    check("6: a move to the project it is on is refused with no command that would take it off", st == 409 and not printed(msg) and snap() == kept, (st, msg))

    def silent(cfg, argv): raise OSError("no answer")
    st, msg = err(lambda: pv.agent_move("home-solo", SOLO, "home-dev", to_config=str(spaced / "stackshot.toml"), by="t", runner=silent)); cmds = printed(msg)
    x = by_hand(cmds[0]) if cmds else None
    check("6: a target that does not answer: the printed show command runs as written", st == 502 and x is not None and x.returncode == 0 and "home-dev" in x.stdout, (st, msg, x and x.stderr[-300:]))

    for field in ("front", "front_agent"):
        cli(str(main / "stackshot.toml"), "board-set", field, SOLO, *(["--mandate-line=f"] if field == "front_agent" else []))
    st, msg = err(lambda: pv.agent_move("home-solo", SOLO, "home-dev", to_config=DEVCFG, by="t")); cmds = printed(msg)
    done = [by_hand(c) for c in cmds]
    fields = json.loads(RECORD.read_text(encoding="utf-8")).get("board") or {}
    check("6: a board field names the agent: the printed commands run as written and take both fields off", st == 409 and len(cmds) == 2 and all(d.returncode == 0 for d in done) and not {"front", "front_agent"} & set(fields), (st, msg, fields, [d.stderr[-200:] for d in done]))
    restore()

    # a move rehearsed on a copy of the store writes nothing live: not the move, and no command it prints
    PAGE, ROSTER = main / "brain/projects/home-solo.md", main / "state/roster.json"
    check("6: setup: the source project has a page that lists the agent", PAGE.exists() and SOLO in PAGE.read_text(encoding="utf-8"), PAGE)
    pr._roster_sync_safe()
    def live():
        return (*snap(), PAGE.read_bytes(), ROSTER.read_bytes())
    mv = [sys.executable, "-m", "stackshot.tools.project", "--store", "copy of store", "agent-move", SOLO, "--from", "home-solo", "--to", "home-dev", "--to-board", DEVCFG]
    def rehearse(label, dry, setup=lambda: None):          # on a fresh copy; every command it prints is run as a reader would
        setup()
        copy = T / "copy of store"; shutil.rmtree(copy, ignore_errors=True); shutil.copytree(MAINSTORE, copy)
        before = live()
        x = subprocess.run(mv[:5] + (["--dry-run"] if dry else []) + mv[5:], capture_output=True, text=True, cwd=str(T), timeout=300, env=dict(os.environ, PYTHONPATH=STACK))
        cmds = printed(x.stdout + x.stderr)
        ran_ = [by_hand(c) for c in cmds]
        check(f"6: {label}: the rehearsal and every command it prints write nothing live", live() == before, (cmds, [y.stderr[-200:] for y in ran_], [a != b for a, b in zip(live(), before)]))
        return x, cmds, ran_
    held = (PAGE.read_bytes(), ROSTER.read_bytes())
    def put_back():
        restore(); PAGE.write_bytes(held[0]); ROSTER.write_bytes(held[1])

    x, cmds, _ = rehearse("a source left with no agent", True)
    check("6: with --dry-run the move to another board is planned, and archiving is named with no command", x.returncode == 0 and not cmds and "`archive projects/home-solo`" in x.stdout, (x.returncode, cmds, x.stdout[-500:], x.stderr[-300:]))
    put_back()
    x, cmds, _ = rehearse("half way", True, lambda: cli(DEVCFG, "agent-add", "home-dev", SOLO, "--back", "--mandate=late"))
    check("6: the half-way refusal on a copy names the step with no command", x.returncode == 1 and not cmds and "`agent-retire projects/home-solo " in x.stderr and "--no-archive`" in x.stderr, (x.returncode, cmds, x.stderr[-500:]))
    put_back()
    def name_front():
        cli(str(main / "stackshot.toml"), "board-set", "front", SOLO); pr._roster_sync_safe()
    x, cmds, _ = rehearse("a board field names the agent", True, name_front)
    check("6: the board-field refusal on a copy names the step with no command", x.returncode == 1 and not cmds and "`board-set front" in x.stderr, (x.returncode, cmds, x.stderr[-500:]))
    put_back()

    x, cmds, ran_ = rehearse("without --dry-run", False)
    copied = (T / "copy of store" / RECORD.name).read_text(encoding="utf-8")
    check("6: --store COPY agent-move to another board without --dry-run is refused and the copy is unwritten too", x.returncode == 1 and SOLO in copied, (x.returncode, x.stderr[-300:]))
    check("6: the command that refusal prints runs as written and plans the move", len(cmds) == 1 and ran_[0].returncode == 0 and "dry run: nothing was written" in ran_[0].stdout, (cmds, x.stderr[-500:], [(y.returncode, y.stderr[-300:]) for y in ran_]))
    put_back()

    print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.stdout.flush(); os._exit(1 if fails else 0)


_parts.main(__file__, "agent_views", [("agent_live_view", part_agent_live_view, []), ("agent_one_board", part_agent_one_board, []), ("agent_move", part_agent_move, []), ("agent_surface", part_agent_surface, []), ("leftover_report", part_leftover_report, [])])
