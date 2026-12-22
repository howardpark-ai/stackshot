"""Scenario test for the router's lookup of the agents of a project that another board holds (anchors.registry, router.Context) — fixture data, no live store, no network.

Two boards in one scratch folder: this one (`main-board`, the process's own config) and `side-board` (a folder of boards_dir with its own projects-own.json). A project of the side board has a stub page
here (a redirect: no agent lines), while the side board's own record lists its agents. A message from any session of this board to such a project went through the router with "the project has no background
agent": the router read the stub page alone. Covers: a stub page whose project the side board lists with a background agent gets that agent as its builder and live background agent (the case of a
message to a project that moved to the other board); a project the side board lists with a front agent and a background agent gets both, the front one as the contact; a project this board's own record
holds, a page that lists agents of its own, a retired entry of the other board, an archived entry of this board's own record (the project is live on the other board only: its agents are read) and a page the other board's entry names no row for are left as they were; with no other board configured nothing changes.

    tests/run-suite router_other_board_agents        → exit 0 / 1"""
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
