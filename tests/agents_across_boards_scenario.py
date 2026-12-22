"""Which agents the registry gives a board, its sub-pages and the other boards.

Each part below was a suite of its own; tests/_parts.py runs each in a child process of its own (a fresh interpreter, scratch folder and config), so no part sees another's state.

    tests/run-suite agents_across_boards  -> exit 0 / 1"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _parts


def part_router_other_board_agents():
    """Scenario test for the router's lookup of the agents of a project that another board holds (anchors.registry, router.Context) — fixture data, no live store, no network.

Two boards in one scratch folder: this one (`main-board`, the process's own config) and `side-board` (a folder of boards_dir with its own projects-own.json). A project of the side board has a stub page
here (a redirect: no agent lines), while the side board's own record lists its agents. A message from any session of this board to such a project went through the router with "the project has no background
agent": the router read the stub page alone. Covers: a stub page whose project the side board lists with a background agent gets that agent as its builder and live background agent (the case of a
message to a project that moved to the other board); a project the side board lists with a front agent and a background agent gets both, the front one as the contact; a project this board's own record
holds, a page that lists agents of its own, a retired entry of the other board, an archived entry of this board's own record (the project is live on the other board only: its agents are read) and a page the other board's entry names no row for are left as they were; with no other board configured nothing changes.

    tests/run-suite agents_across_boards        → exit 0 / 1"""
    from _create_env import T, check, finish, json
    from stackshot.core import config as _cfg, filecache as _fc
    from stackshot.anchors import anchors as _anc
    from stackshot.router import router

    SIDE = T / "boards" / "side-board"
    for d in ("store", "state"): (SIDE / d).mkdir(parents=True)
    (SIDE / "stackshot.toml").write_text(f'[paths]\nstore = "{SIDE}/store"\nstate = "{SIDE}/state"\n\n[behind_frontdoor]\nboard_name = "side-board"\n', encoding="utf-8")
    OWN = SIDE / "state" / "projects-own.json"
    def ag(front, mandate, **kw): return {"front": front, **({"role": "front"} if front else {}), "mandate_line": mandate, **kw}
    def side(*entries):
        """The other board's own file: (key, agents, retired) rows."""
        OWN.write_text(json.dumps({"projects": {f"prj_0000000{i}": {"id": f"prj_0000000{i}", "key": k, "agents": a, "retired": r} for i, (k, a, r) in enumerate(entries)}, "by_key": {}}), encoding="utf-8")
    def boards_dir(on):
        _cfg.CFG.setdefault("board_create", {})["boards_dir"] = str(T / "boards") if on else str(T / "no-boards-here")
        _fc.forget()
    def page(**kw): return {"title": "P", "name": "P", "org": "home", "tags": [], "type": "project", "status": "active", "board": [], "board_open": 0, **kw}

    # this board's pages: two stubs (no agent lines), alpha with agents of its own, and a page of a project this board's own record holds
    pj = json.loads((T / "store/projects.json").read_text())
    pj["pages"].update({"projects/widget": page(title="Widget"), "projects/moved": page(title="Moved"), "projects/dead": page(title="Dead"),
                        "projects/ownlist": page(title="Own list", agents={"home-front": "the front", "own-back": "the back"}, back_agents={"own-back": "the back"})})
    (T / "store/projects.json").write_text(json.dumps(pj))
    SIDE_AGENTS = {"side-builder": ag(False, "builds and merges the project", role="builder")}
    BOTH = {"side-front": ag(True, "the front of the project"), "side-engineer": ag(False, "builds the project", role="builder")}

    boards_dir(True)
    side(("projects/widget", SIDE_AGENTS, False), ("projects/moved", BOTH, False), ("projects/dead", SIDE_AGENTS, True),
         ("projects/ownlist", SIDE_AGENTS, False), ("projects/nopage", SIDE_AGENTS, False))

    cx = router.Context()
    # 1: the stub page of a project the side board holds, with a background agent only
    front, back = cx.agents("projects/widget")
    check("1 stub page, background agent on the other board: the router sees that agent as a background agent of the project", "side-builder" in back, (front, back))
    check("1 and as its live background agent, the one a message to the project goes to", cx.live_background("projects/widget") == "side-builder", cx.live_background("projects/widget"))
    check("1 and as its builder", cx.builder("projects/widget") == "side-builder", cx.builder("projects/widget"))
    check("1 a front agent is not made up for it", "side-builder" not in front, front)
    # 2: a project with a front agent and a background agent on the other board
    front, back = cx.agents("projects/moved")
    check("2 front agent and background agent on the other board: both are read, each on its own side", "side-front" in front and "side-engineer" in back and "side-engineer" not in front, (front, back))
    check("2 the front agent is the contact and the background agent the live one", cx.main_agent("projects/moved") == "side-front" and cx.live_background("projects/moved") == "side-engineer", (cx.main_agent("projects/moved"), cx.live_background("projects/moved")))
    # 2b: every front lookup answers the same for that project, without the other board's record here (the roster knows no board for it) and with it (the roster places it on the other board)
    from stackshot.model import contact as C
    from stackshot.projects import project_registry as PR
    from stackshot.service import item_read as IR
    def fronts():
        k, c = "projects/moved", router.Context()
        return {"contact_main": _anc.contact_main(k), "has_front": _anc.has_front(k), "fallback_main": _anc.fallback_main(k), "router_has_front": c.has_front(k), "router_contact": c.contact(k),
                "contact_fronts": sorted(C.fronts(k, _anc.registry())), **{r: IR._front_keepers(k, r) for r in ("question", "job_alert", "item_open", "terminal_prompt")}}
    def forget(): _fc.forget(); PR._CACHE["sig"] = None
    WANT = {"contact_main": "side-front", "has_front": True, "fallback_main": "side-front", "router_has_front": True, "router_contact": "side-front", "contact_fronts": ["side-front"],
            **{r: ["side-front"] for r in ("question", "job_alert", "item_open", "terminal_prompt")}}
    check("2b the front lookups name the other board's front agent", fronts() == WANT, fronts())
    RECORD = SIDE / "store" / "project-record.json"
    RECORD.write_text(json.dumps({"schema": 1, "projects": {"prj_moved": {"page": "projects/moved", "status": "active"}}})); forget()
    check("2b the roster here places the project on the other board", PR.roster_build().board_of_project("projects/moved") == "side-board", PR.roster_build().board_of_project("projects/moved"))
    check("2b and the front lookups name the same agent", fronts() == WANT, fronts())
    RECORD.unlink(); forget()
    # 3: what the other board's entry must not change
    check("3 a retired entry of the other board adds no agent", cx.live_background("projects/dead") == "", cx.live_background("projects/dead"))
    check("3 a page that lists agents of its own keeps them, whatever the other board holds", set(cx.agents("projects/ownlist")[1]) == {"own-back"}, cx.agents("projects/ownlist"))
    check("3 an entry whose page this board has no row for makes no row", "projects/nopage" not in _anc.registry(), list(_anc.registry()))
    check("3 the other pages of this board are as they were", "side-builder" not in _anc.registry()["projects/alpha"].get("agents", {}), _anc.registry()["projects/alpha"])
    # 4: this board's own record of the key wins
    PID = "prj_%08x" % 0x5ca1ab1e
    own = {PID: {"page": "projects/widget", "title": "Widget", "agents": {"home-front": {"role": "front", "mandate_line": "front"}, "own-engineer": {"role": "builder", "mandate_line": "builds"}}}}
    (T / "store/project-record.json").write_text(json.dumps({"schema": 1, "ids": {PID: "projects/widget"}, "projects": own}))
    _fc.forget(); PR._CACHE["sig"] = None
    back = _anc.registry()["projects/widget"].get("back_agents", {})
    check("4 a project this board's own record holds keeps its own agents, the other board's are not laid", "own-engineer" in back and "side-builder" not in back, back)
    (T / "store/project-record.json").unlink(); _fc.forget(); PR._CACHE["sig"] = None
    # 4b: the same key held here as an ARCHIVED entry (copies of the shape of real records: empty agents, a `retired` object, status archived) and live on the other board with two agents
    ARCH = {"agents": {}, "page": "projects/moved", "title": "Moved", "name": "moved", "type": "project", "scope": "", "hub": "", "status": "archived", "made": {"at": "2026-01-01T00:00:00Z", "by": "cli", "how": "made"},
            "retired": {"at": "2026-12-06T22:39:18Z", "by": "cli", "how": "made", "why": "held by the other board"}, "former_agents": [], "former_keys": [], "former_names": []}
    def own_record(entry):
        (T / "store/project-record.json").write_text(json.dumps({"schema": 1, "ids": {PID: "projects/moved"}, "projects": {PID: entry}})); _fc.forget(); PR._CACHE["sig"] = None
    own_record(ARCH)
    cx = router.Context()
    front, back = cx.agents("projects/moved")
    check("4b an archived entry here and a live one with two agents on the other board: both agents are read", "side-front" in front and "side-engineer" in back, (front, back))
    check("4b and the router finds the live background agent", cx.live_background("projects/moved") == "side-engineer", cx.live_background("projects/moved"))
    own_record({k: v for k, v in {**ARCH, "status": "active", "agents": {"own-engineer": {"role": "builder", "mandate_line": "builds"}}}.items() if k != "retired"})
    check("4c a LIVE entry of the key here: the other board's agents are not laid", "side-engineer" not in _anc.registry()["projects/moved"].get("back_agents", {}), _anc.registry()["projects/moved"])
    side(("projects/widget", SIDE_AGENTS, False), ("projects/moved", BOTH, True), ("projects/dead", SIDE_AGENTS, True), ("projects/ownlist", SIDE_AGENTS, False), ("projects/nopage", SIDE_AGENTS, False))
    own_record(ARCH)
    check("4d an archived entry here and the other board's entry retired too: no agent", router.Context().live_background("projects/moved") == "", router.Context().live_background("projects/moved"))
    side(("projects/widget", SIDE_AGENTS, False), ("projects/moved", BOTH, False), ("projects/dead", SIDE_AGENTS, True), ("projects/ownlist", SIDE_AGENTS, False), ("projects/nopage", SIDE_AGENTS, False))
    # 4f: a LIVE entry of the key here that lists no agent (status active, no `retired`): the guard alone keeps the other board's agents off the page
    own_record({k: v for k, v in {**ARCH, "status": "active"}.items() if k != "retired"})
    reg = _anc.registry()["projects/moved"]
    check("4f a live entry here with no agent, a live one with two agents on the other board: no agent is laid", not reg.get("agents") and not reg.get("back_agents"), reg)
    check("4f and the router finds no live background agent", router.Context().live_background("projects/moved") == "", router.Context().live_background("projects/moved"))
    (T / "store/project-record.json").unlink(); _fc.forget(); PR._CACHE["sig"] = None
    # 5: no other board
    boards_dir(False)
    check("5 with no other board the stub page lists no agent, as before", not _anc.registry()["projects/widget"].get("agents"), _anc.registry()["projects/widget"])
    finish("router_other_board_agents scenario")


def part_router_sub_page_agents():
    """Scenario test for the router's pick of a sub-page's background agent (router.Context.live_background, keeper_back; anchors.own_background) — fixture data, no live store, no network.

A sub-page of a hub that lists background agents of its own is a project of its own: a notice or a page debt addressed to it goes to its keeper or its own agents, never to the hub's builder. Two shapes of
registry: (1) this board holds the hub and the sub-page as active pages, the sub-page marks its keeper; (2) the hub's and the sub-page's pages here are archived stubs and another board's own file holds both with
their agents (anchors._lay_other_boards lays them over the stubs, which leaves the keeper mark empty). Also: a sub-page that lists no background agent still reads the hub's, the hub itself is unchanged, and a
keeper that is gone is passed over for the page's next agent.

    tests/run-suite agents_across_boards        → exit 0 / 1"""
    from _create_env import T, check, finish, json
    from stackshot.core import config as _cfg, filecache as _fc
    from stackshot.anchors import anchors as _anc
    from stackshot.router import router

    def page(**kw): return {"title": "P", "name": "P", "org": "home", "tags": [], "type": "project", "status": "active", "board": [], "board_open": 0, **kw}
    HUB, SUB, BARE = "projects/hubx", "projects/hubx/sub", "projects/hubx/bare"
    HUB_BACK = {"hubx-builder": "builds and merges the hub"}
    SUB_BACK = {"sub-aide": "helps with the sub-page", "sub-keeper": "keeps the sub-page"}

    def keeper(cx, key): return getattr(cx, "keeper_back", lambda _k: "(no keeper_back)")(key)      # one run of this file reports every check, whichever the code under test has

    def put(pages):
        pj = json.loads((T / "store/projects.json").read_text())
        pj["pages"].update(pages)
        (T / "store/projects.json").write_text(json.dumps(pj)); _fc.forget()

    # 1: active pages, the sub-page marks its keeper
    put({HUB: page(title="Hub", agents={"hubx-front": "front of the hub", **HUB_BACK}, back_agents=HUB_BACK),
         SUB: page(title="Sub", agents={"sub-front": "front of the sub-page", **SUB_BACK}, back_agents=SUB_BACK, role="mark", session="sub-keeper"),
         BARE: page(title="Bare", agents={})})
    cx = router.Context()
    check("1 a sub-page with agents of its own: its keeper is the live background agent, not the hub's builder", cx.live_background(SUB) == "sub-keeper", cx.live_background(SUB))
    check("1 the hub's builder is not offered for the sub-page", "hubx-builder" not in cx.agents(SUB)[1], cx.agents(SUB))
    check("1 the page's keeper is named for a page debt", keeper(cx, SUB) == "sub-keeper", keeper(cx, SUB))
    check("1 and the ruling call's message says so", "takes a page debt: sub-keeper" in router.prompt_for(SUB, [], cx), router.prompt_for(SUB, [], cx))
    check("1 the hub itself is as it was", cx.live_background(HUB) == "hubx-builder" and keeper(cx, HUB) == "", (cx.live_background(HUB), keeper(cx, HUB)))
    check("1 a sub-page that lists no agent reads its hub's", cx.live_background(BARE) in ("hubx-builder", "sub-aide", "sub-keeper"), cx.live_background(BARE))
    gone = router.Context(); gone.gone = lambda n: n == "sub-keeper"
    check("1 a keeper that is gone is passed over for the page's next agent, never the hub's", gone.live_background(SUB) == "sub-aide", gone.live_background(SUB))

    # 2: the other board holds both pages; here they are archived stubs and the overlay lays the agents (no keeper mark)
    SIDE = T / "boards" / "side-board"
    for d in ("store", "state"): (SIDE / d).mkdir(parents=True)
    (SIDE / "stackshot.toml").write_text(f'[paths]\nstore = "{SIDE}/store"\nstate = "{SIDE}/state"\n\n[behind_frontdoor]\nboard_name = "side-board"\n', encoding="utf-8")
    def ag(front, mandate): return {"front": front, **({"role": "front"} if front else {}), "mandate_line": mandate}
    rows = [(HUB, {"hubx-builder": ag(False, "builds and merges the hub")}), (SUB, {"sub-front": ag(True, "front of the sub-page"), "sub-aide": ag(False, "helps with the sub-page"), "sub-keeper": ag(False, "keeps the sub-page")})]
    (SIDE / "state" / "projects-own.json").write_text(json.dumps({"projects": {f"prj_0000000{i}": {"id": f"prj_0000000{i}", "key": k, "agents": a, "retired": False} for i, (k, a) in enumerate(rows)}, "by_key": {}}), encoding="utf-8")
    put({HUB: page(title="Hub", status="archived"), SUB: page(title="Sub", status="archived"), BARE: page(title="Bare", status="archived")})
    _cfg.CFG.setdefault("board_create", {})["boards_dir"] = str(T / "boards"); _fc.forget()
    cx = router.Context()
    check("2 archived stubs with the other board's agents laid: the sub-page's own agent, not the hub's builder", cx.live_background(SUB) in SUB_BACK and cx.live_background(SUB) != "hubx-builder", cx.live_background(SUB))
    check("2 the hub's builder is not offered for the sub-page", "hubx-builder" not in cx.agents(SUB)[1], cx.agents(SUB))
    check("2 the hub's own page still answers with its builder", cx.live_background(HUB) == "hubx-builder", cx.live_background(HUB))
    finish("router_sub_page_agents scenario")


def part_front_role():
    """Scenario test for the one reader of a record agent's side (project_registry.agent_is_front) — fixture data, no live store, no network, no server.

A record agent stores a role (`front`, `lead` or `builder`) or none, and no `front` flag. The readers ask `agent_is_front`: front exactly when the stored role is `front`. A leftover flag is never read:
a role-less agent with `front: true` is a background agent.

Covers: the helper (role front, role lead and builder, no role with the flag true or false reading background, a role the record does not know, a role that rules over any flag, anything that is no entry);
`parse` (a front-less entry with a valid role, a conflict either way refused, a role-less flag still accepted, neither accepted, a role that is not one still refused);
the readers that take a record's agents (the registry overlay's background map, the keeper's builder and successor, the roster's front flag and its front-differs drift, the registry report); and that
every writer of a front agent also stores `role: front` (the page seed, the pending fold, the board's front row).

    tests/run-suite agents_across_boards        → exit 0 / 1"""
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


_parts.main(__file__, "agents_across_boards", [("router_other_board_agents", part_router_other_board_agents, []), ("router_sub_page_agents", part_router_sub_page_agents, []), ("front_role", part_front_role, [])])
