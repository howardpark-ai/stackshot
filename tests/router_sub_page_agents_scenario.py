"""Scenario test for the router's pick of a sub-page's background agent (router.Context.live_background, keeper_back; anchors.own_background) — fixture data, no live store, no network.

A sub-page of a hub that lists background agents of its own is a project of its own: a notice or a page debt addressed to it goes to its keeper or its own agents, never to the hub's builder. Two shapes of
registry: (1) this board holds the hub and the sub-page as active pages, the sub-page marks its keeper; (2) the hub's and the sub-page's pages here are archived stubs and another board's own file holds both with
their agents (anchors._lay_other_boards lays them over the stubs, which leaves the keeper mark empty). Also: a sub-page that lists no background agent still reads the hub's, the hub itself is unchanged, and a
keeper that is gone is passed over for the page's next agent.

    tests/run-suite router_sub_page_agents        → exit 0 / 1"""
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
