"""The anchor lookups: the counts, the roster read, the refusal of an anchor wait and the work an anchor sends.

Each part below was a suite of its own; tests/_parts.py runs each in a child process of its own (a fresh interpreter, scratch folder and config), so no part sees another's state.

    tests/run-suite anchor_lookups  -> exit 0 / 1"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _parts


def part_anchor_counts():
    """Scenario test for which anchors count for an item (anchor_scope.py) — fixture data, no live store, no network, no server socket.

An anchor is held by one project's page and that page keeps it, but an item reads the anchors scoped to it from every project's page, not only its own project's.
Covers: an anchor on another project's page counts, and says which page holds it; the item's own project's page is read first; the same anchor on two pages (also through
a [github.moved] rename of its repository) counts once, with every page in `pages`, the later `added` and the union of the item lists; an item with no anchor anywhere
gets nothing; a project-wide anchor counts for no item (and `wide` lists the item's own project's); an anchor scoped to another item does not count; a hand-edited store
(a page that is no list, an entry that is no dict, an items that is a number, an `added` that is no time, a url that is no string) steps over the junk; scoped_map reads
the same rule for the whole board in one pass; and the readers built on it agree: the server's `_scoped_anchors`
and the guard pass (model_guards.report) read an anchor held by another page, the migration planner's `scoped`, the board's `scoped_urls` and the hold reasons.

    tests/run-suite anchor_lookups        → exit 0 / 1"""
    import json, os, pathlib, re, sys

    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _stored_roles
    tmp = _scratch.mkdtemp(prefix="anchcnt-"); T = pathlib.Path(tmp)
    toml = _instance.apply(_instance.base_toml())
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"), ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"),
                     ("project_touch", f"{tmp}/touch"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet")
    sys.path.insert(0, STACK)

    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:600]}" if got is not None else ""))

    from stackshot.anchors import anchor_scope as AS
    from stackshot.web import render
    from stackshot.model import model_guards as MG

    A, B, C = "projects/alpha", "projects/beta", "projects/gamma"
    DM = "https://acme.slack.com/archives/D0000000001"      # a Slack DM: its receivers sit in more than one project
    PR = "https://github.com/o/r/pull/9"
    SOLO = "https://example.invalid/solo"
    store = {
        A: [{"url": SOLO, "items": ["a1"], "added": 10, "by": "t"}, {"url": "https://example.invalid/wide", "items": None, "added": 11, "by": "t"}],
        B: [{"url": DM, "items": ["a1", "b2"], "added": 20, "by": "t"}, {"url": PR, "items": ["b2"], "added": 21, "by": "t"}, {"url": "https://example.invalid/bwide", "items": None, "added": 22, "by": "t"}],
        C: [{"url": DM, "items": ["b2", "c3"], "added": 30, "by": "t"}],
    }
    urls = lambda es: [e["url"] for e in es]

    # ---- the helper
    got = AS.anchor_scope(store, "a1", A)
    check("an anchor on another project's page counts for the item, with the page that holds it", urls(got) == [SOLO, DM] and [e["page"] for e in got] == [A, B], got)
    check("the item's own project's page is read first, whatever the keys sort like", urls(AS.anchor_scope(store, "a1", B))[0] == DM and AS.anchor_scope(store, "a1", B)[0]["page"] == B, AS.anchor_scope(store, "a1", B))
    check("an item with no project (or an unknown one) still reads every page", urls(AS.anchor_scope(store, "a1")) == urls(AS.anchor_scope(store, "a1", "projects/nowhere")) == [SOLO, DM], AS.anchor_scope(store, "a1"))
    two = [e for e in AS.anchor_scope(store, "b2", B) if e["url"] == DM]
    check("the same anchor on two pages counts once", len(two) == 1 and len(AS.anchor_scope(store, "b2", B)) == 2, AS.anchor_scope(store, "b2", B))
    check("...with the page it comes first from, every page that holds it, the later added and the union of the item lists",
          two[0]["page"] == B and two[0]["pages"] == [B, C] and two[0]["added"] == 30 and two[0]["items"] == ["a1", "b2", "c3"] and two[0]["scoped"] is True, two)
    check("...and the copy of the entry in the store is not changed by it", store[B][0]["items"] == ["a1", "b2"] and store[B][0]["added"] == 20 and "pages" not in store[B][0], store[B][0])
    check("an item with no anchor anywhere gets nothing, and a project-wide anchor is not one scoped to it", AS.anchor_scope(store, "z9", A) == [] and AS.anchor_scope(store, "z9", B) == [], AS.anchor_scope(store, "z9", A))
    check("an empty or missing id, and a store that is no dict, count nothing", AS.anchor_scope(store, "", A) == [] and AS.anchor_scope(None, "a1", A) == [] and AS.anchor_scope([], "a1", A) == [])
    wide = AS.anchor_scope(store, "z9", A, wide=True)
    check("wide lists the item's own project's project-wide anchors, flagged not scoped, and no other project's", urls(wide) == ["https://example.invalid/wide"] and wide[0]["scoped"] is False and wide[0]["items"] is None, wide)
    check("an anchor scoped to another item does not count", PR not in urls(AS.anchor_scope(store, "a1", A)) and urls(AS.anchor_scope(store, "c3", C)) == [DM], urls(AS.anchor_scope(store, "c3", C)))

    # a [github.moved] rename: one repository under two names is one anchor
    from stackshot.core import config as cfg
    moved = {"https://github.com/o/r/pull/9": "https://github.com/o/r2/pull/9"}
    old_canon = cfg.canon_name
    cfg.canon_name = lambda n: "o/r" if n in ("o/r", "o/r2") else old_canon(n)
    try:
        renamed = AS.anchor_scope({A: [{"url": "https://github.com/o/r/pull/9", "items": ["a1"], "added": 1}], B: [{"url": "https://github.com/o/r2/pull/9", "items": ["a1"], "added": 2}]}, "a1", A)
    finally:
        cfg.canon_name = old_canon
    check("one repository under its old and its new name is one anchor", len(renamed) == 1 and renamed[0]["pages"] == [A, B] and renamed[0]["url"] == "https://github.com/o/r/pull/9", renamed)

    junk = {A: ["junk", 7, None, {"url": "https://example.invalid/items-int", "items": 5, "added": "yesterday"}, {"url": ["x"], "items": ["a1"]}, {"url": "https://example.invalid/odd", "items": ["a1"], "added": "not a time"}],
            B: "junk", C: {"url": "x"}, "projects/delta": None}
    check("a hand-edited store: junk is stepped over, the real anchor counts, an added that is no time is none", urls(AS.anchor_scope(junk, "a1", A)) == ["https://example.invalid/odd"] and AS.anchor_scope(junk, "a1", A)[0]["added"] is None
          and AS.clean_entries("junk") == [] and AS.clean_entries(None) == [], AS.anchor_scope(junk, "a1", A))

    # ---- the whole board in one pass
    sm = AS.scoped_map(store)
    check("scoped_map: every item's anchors from every page, each once, in the order added", sm == {"a1": [SOLO, DM], "b2": [DM, PR], "c3": [DM]}, sm)
    check("scoped_map agrees with anchor_scope for every item", all(sm[g] == urls(sorted(AS.anchor_scope(store, g), key=lambda e: e["added"] or 0)) or set(sm[g]) == set(urls(AS.anchor_scope(store, g))) for g in sm), sm)
    check("scoped_map: junk is stepped over", AS.scoped_map(junk) == {"a1": ["https://example.invalid/odd"]} and AS.scoped_map(None) == {}, AS.scoped_map(junk))

    # ---- the readers built on it
    from stackshot.web import server
    from stackshot.service import wait_fixes as _wait_fixes_svc
    from stackshot.web.tools import get as _get_tool
    from stackshot.service import wait_gates as wait_gates_svc
    from stackshot.service import item_read as _item_read
    from stackshot.anchors import anchors as ANC
    from stackshot.web import publish as _web_publish
    from stackshot.service import wakes as wakes_svc, watching as watching_svc
    from stackshot.web.tools import anchors as _wt_anchors
    from stackshot.web.tools import route as _wt_route
    from stackshot.service import telling
    ANC.save({k: v for k, v in store.items()})
    check("the server reads an anchor held by another project's page (_scoped_anchors)", urls(_item_read._scoped_anchors(A, "a1")) == [SOLO, DM] and urls(_item_read._scoped_anchors(A, "b2")) == [DM, PR]
          and _item_read._scoped_anchors(A, "z9") == [], (urls(_item_read._scoped_anchors(A, "a1")), urls(_item_read._scoped_anchors(A, "b2"))))
    check("...and from the anchors a pass already loaded", urls(_item_read._scoped_anchors(A, "a1", store)) == [SOLO, DM] and _item_read._scoped_anchors(A, "a1", None) == _item_read._scoped_anchors(A, "a1"))
    check("the note a hold owes sees it: an outside item whose thread is anchored on another page is not told to anchor it", _item_read._scoped_anchor_exists("b2", {"project": A}) and not _item_read._scoped_anchor_exists("z9", {"project": A}))
    check("a hold that waits on a notice from an anchor on another page is held by it (_hold_held_by)", _wait_fixes_svc._hold_held_by("b2", {"project": A}) == ["anchor"] and _wait_fixes_svc._hold_held_by("z9", {"project": A}) == [])

    shown = _get_tool._fmt({"gid": "a1", "id": "a1", "subject": "[home] item a1", "description": "- A thing, finished when it works", "status": "open", "metadata": {"project": A, "owner": "Oliver"}})
    line = next((x for x in shown.splitlines() if x.startswith("anchors (any project):")), "")
    check("get lists the anchors that count for the item, naming the page of one held by another project, and its own project's project-wide anchors",
          f"{SOLO} [items: a1]" in line and f"{DM} [items: a1, b2; held by {B}]" in line and "https://example.invalid/wide [project-wide]" in line and "bwide" not in line, line)

    # the guard pass: an anchor wait that stores no wait_anchor is complete when an anchor is scoped to the item on any page, and incomplete when none is
    def anchor_wait(gid, project):
        return {"gid": gid, "id": gid, "subject": f"[home] item {gid}", "description": "- A thing, finished when it works", "status": "open",
                "metadata": {"project": project, "state": "outside", "needs": ["external"], "wait_kind": "anchor", "wait_event": "the review lands", "party": "Acme",
                             "wake": "2099-01-01", "mover": "home-agent", "next": "home-agent: read the thread when it moves"}}
    flagged = lambda anchors: any("b2" in ids for ids in MG.report({"b2": anchor_wait("b2", A)}, anchors=anchors).ids.values())
    check("model_guards.report: an anchor wait whose anchor is held by another page names its anchor; with no anchor anywhere it is flagged", flagged({}) and not flagged(store), (flagged({}), flagged(store)))
    from stackshot.model import migration as MIG
    env = MIG.Env.__new__(MIG.Env)
    env.anchors = store
    check("migration's planner reads it the same way (scoped, anchored)", env.scoped(A, "a1") == [SOLO, DM] and env.anchored("b2", A)({}) and not env.anchored("z9", A)({}), env.scoped(A, "a1"))

    # the board: one rule for the lists, the item page and the hold reasons
    os.makedirs(T / "store/a", exist_ok=True)
    (T / "store/anchors.json").write_text(json.dumps(store))
    def put(i, **meta):
        (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item a{i}", "description": "- A thing, finished when it works", "status": "open", "updated": 1.0,
                                                        "metadata": {"owner": "Oliver", "project": A, **meta}}))
    put(1, state="parked", hold=True, needs=["external"], wake="2099-01-01", next="home-agent: look again")
    (T / "store/next-id").write_text("10")
    b = render.Board(str(T / "store"))
    check("the board's scoped_urls reads every page (render.py)", b.scoped_urls("a1") == [SOLO, DM] and b.scoped_urls("b2") == [DM, PR] and b.scoped_urls() == sm, (b.scoped_urls("a1"), b.scoped_urls()))
    check("the hold reasons name an anchor held by another page, and none for an item with no anchor", render.hold_whys({"gid": "b2", "metadata": {}}, b.scoped_urls("b2")) == [render.HOLD_WHY["anchor"]]
          and render.hold_whys({"gid": "z9", "metadata": {}}, b.scoped_urls("z9")) == [], "")
    from stackshot.web.ui import render as ur
    ub = ur.Board(str(T / "store"))
    check("the board pages' scoped_urls reads every page too (ui/render.py), the same lists", ub.scoped_urls("a1") == b.scoped_urls("a1") and ub.scoped_urls() == sm, ub.scoped_urls())
    html = ub.item_html("a1")
    check("the item page names the anchor held by another project's page, and says whose it is", f'href="{DM}"' in html and f'href="{SOLO}"' in html and f"on {B}" in html, re.findall(r'<li><b>.{0,200}', html))
    check("the item page lists the anchors scoped to this item and no other", PR not in html and "https://example.invalid/bwide" not in html and 'Anchors <span class="count">2</span>' in html, re.findall(r"Anchors.{0,80}", html))

    # ---- the minute pass, the wait-set note, the receivers and the completion prompt read the anchor from the page that holds it
    # Pages: alpha and gamma have a keeper, beta has none (nobody rules its notices). Every item below is of alpha or gamma; the anchors sit on other pages.
    import time, threading
    from stackshot.anchors import anchors as ANC; from stackshot.router import routing
    (T / "store/a/1.json").unlink()
    PAGE = lambda sess: {"title": "p", "name": "p", "org": "home", "tags": [], "type": "project", "session": sess, **({"role": "mark", "agents": {sess: "keeps it"}} if sess else {}), "status": "active", "board": [], "board_row": False, "updated": 1, "mirror": "https://example.invalid/p"}
    REG = {"pages": {A: PAGE("keep-alpha"), B: PAGE(""), C: PAGE("keep-gamma")}}
    (T / "store/projects.json").write_text(json.dumps(REG))
    _stored_roles.backfill(T / "store")
    def item2(i, project, status="open", mover="mv-alpha", **meta):
        (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item a{i}", "description": "- A thing, finished when it works", "status": status, "updated": 1.0, "state_updated": 1.0,
                                                        "metadata": {"owner": "Oliver", "mover": mover, "project": project, **meta}}))
    held_meta = dict(state="parked", hold=True, needs=["external"], wake="2099-01-01", next="mv-alpha: look again")
    def is_held(g): return bool(json.loads((T / f"store/{g[0]}/{g[1:]}.json").read_text())["metadata"].get("hold"))
    _web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
    woke = []; wakes_svc.wake_notify = lambda g, it, what, *a, **k: woke.append((g, what))
    URL_B = "https://acme.slack.com/archives/D0000000009"       # held by beta only
    URL_C = "https://github.com/o/r/pull/4"                    # held by gamma only (a keeper there)
    item2(20, A, **held_meta); item2(21, A, **held_meta)
    (T / "store/anchors.json").write_text(json.dumps({A: [], B: [{"url": URL_B, "items": ["a20"], "added": 5, "by": "t"}], C: [{"url": URL_C, "items": ["a21"], "added": 5, "by": "t"}]}))

    # _anchor_pass: a held item of alpha whose anchor only beta holds is released by the notice in beta's log (beta has no keeper), not by one in alpha's
    check("the pass reads the page that holds the anchor: a notice in the item's own page's log, where the anchor is not held, releases nothing",
          (routing.record(A, kind="anchor", to="x", label="Slack", who="watcher", text="in the wrong log", target="for mv-alpha", anchor=URL_B), wakes_svc.anchor_pass())[1] == [] and is_held("a20"))
    routing.record(B, kind="anchor", to="x", label="Slack", who="watcher", text="Kim wrote", target="", anchor=URL_B)
    rel = wakes_svc.anchor_pass()
    check("...a notice in the log of the keeperless page that holds it releases the held item of another project", rel == ["a20"] and not is_held("a20") and [g for g, _w in woke] == ["a20"]
          and "arrived (nobody rules this project's notices)" in woke[0][1], (rel, woke))
    check("...once", wakes_svc.anchor_pass() == [] and len(woke) == 1)

    # a page with a keeper: the keeper's ruling releases (_route calls _anchor_release with the page that holds the anchor), the pass only a line the hub ruled itself
    n_k = routing.record(C, kind="anchor", to="keep-gamma", label="PR 4", who="watcher", text="merged", target="for mv-alpha", anchor=URL_C)
    with open(routing._file(C), "a", encoding="utf-8") as f:
        f.write(json.dumps({"id": n_k, "ruling": "passed", "to": "mv-alpha", "reason": "theirs", "by": "keep-gamma", "ts": time.time()}) + "\n")
    check("the pass leaves a held item whose anchor's page has a keeper to the keeper's ruling", wakes_svc.anchor_pass() == [] and is_held("a21"))
    rel = wakes_svc.anchor_release(C, next(n for n in routing.read(C) if n["id"] == n_k), by="keep-gamma")
    check("...and the keeper's passed ruling, given the page that holds the anchor, releases the item of another project", rel == ["a21"] and not is_held("a21"), rel)
    item2(21, A, **held_meta)
    time.sleep(0.05); routing.record_auto(C, "merged", "a routine event on the fleet's own pull request", kind="anchor", label="PR 4", who="CI", text="CI passed", target="for mv-alpha", anchor=URL_C)
    check("...and a line the watcher ruled itself (a routine event) releases it from the pass, whatever project the item is of", wakes_svc.anchor_pass() == ["a21"] and not is_held("a21"))
    item2(21, A, **held_meta)
    check("...and an anchor scoped to nobody held releases nothing (a project-wide anchor is for no item)", (
        (T / "store/anchors.json").write_text(json.dumps({A: [], B: [{"url": URL_B, "items": None, "added": 5, "by": "t"}], C: []})), routing.record(B, kind="anchor", to="x", label="Slack", who="watcher", text="again", target="", anchor=URL_B),
        wakes_svc.anchor_pass())[2] == [] and is_held("a21"))

    # _watch_anchor_seen: an anchor any page holds is watched (no "add it" warning), the log of the page that holds it is read; one no page holds is the warning
    (T / "store/anchors.json").write_text(json.dumps({A: [], B: [{"url": URL_B, "items": ["a20"], "added": 5, "by": "t"}], C: []}))
    seen = wait_gates_svc._watch_anchor_seen(A, URL_B, 0.0)
    check("wait-set note: an anchor held by another project's page is watched (no warning) and the notices in that page's log are reported", "does not watch" not in seen and "Kim wrote" in seen and "again" in seen, seen)       # the item's own page's log is read as before; beta's, which holds the anchor, is read too
    unheld = wait_gates_svc._watch_anchor_seen(A, "https://example.invalid/nobody", 0.0)
    check("...an anchor no page holds is still the warning, saying how to add it", "anchor-hub does not watch https://example.invalid/nobody for projects/alpha" in unheld and 'add=["https://example.invalid/nobody"]' in unheld, unheld)

    # _watch_anchor_notice: an item of another project whose stored wait is on an anchor a keeperless page holds is turned by that page's notice, even if the item's own page has a keeper
    told = []; watching_svc.watch_tell = lambda sid, rows: told.append((sid, [r[0] for r in rows]))
    item2(40, A, wait_kind="anchor", wait_anchor=URL_B, wait_event="a reply", ask_by="2099-01-01", mover="mv-alpha", needs=[], next="mv-alpha: read it", watch={"set_at": 1.0})
    item2(41, A, wait_kind="anchor", wait_anchor="https://example.invalid/not-held-anywhere", wait_event="a reply", ask_by="2099-01-01", mover="mv-alpha", needs=[], next="mv-alpha: read it", watch={"set_at": 1.0})
    n_w = {"id": "w1", "ts": time.time(), "kind": "anchor", "label": "Slack", "who": "hub", "text": "Kim answered", "to": "x", "target": "", "anchor": URL_B}
    rel = wakes_svc.anchor_release(B, n_w)
    m40 = json.loads((T / "store/a/40.json").read_text())["metadata"]
    check("watch: a stored anchor wait of an item of alpha (which has a keeper) on a URL keeperless beta also holds is turned by beta's notice", rel == ["a40"] and "wait_kind" not in m40 and m40.get("mover") == "mv-alpha", (rel, m40))
    check("...an item waiting on an anchor no page holds is not touched by it", json.loads((T / "store/a/41.json").read_text())["metadata"].get("wait_kind") == "anchor")

    # the receivers: the movers of every item an anchor is scoped to, from any project, are bound; a project-wide anchor binds only its own project's
    items = [{"gid": "a30", "id": "30", "status": "open", "metadata": {"project": A, "mover": "mv-alpha"}}, {"gid": "a31", "id": "31", "status": "open", "metadata": {"project": C, "mover": "mv-gamma"}},
             {"gid": "a32", "id": "32", "status": "completed", "metadata": {"project": C, "mover": "mv-done"}}, {"gid": "a33", "id": "33", "status": "open", "metadata": {"project": B, "mover": "mv-beta"}}]
    rstore = {B: [{"url": URL_B, "items": ["a30", "a31", "a32"], "added": 1}, {"url": "https://example.invalid/bwide", "items": None, "added": 2}], A: [], C: []}
    nm = {}
    got_b = ANC.sessions_for(B, rstore[B][0], items, REG["pages"], nm)
    check("receivers: sessions_for binds the movers of the open items an anchor is scoped to, of any project (a closed one is not bound)", got_b == {"mv-alpha", "mv-gamma"}, got_b)
    got_w = ANC.sessions_for(B, rstore[B][1], items, REG["pages"], nm)
    check("...a project-wide anchor binds its own project's open items' movers only", got_w == {"mv-beta"}, got_w)
    rt = ANC.routes(rstore, items, REG["pages"])
    rb = rt.get(ANC.anchor_id(URL_B)) or []
    check("routes: on a page with no keeper the notice goes to those movers, for the page that holds the anchor", sorted((r["session"], r["project"]) for r in rb if r["filter"] == "") == [("mv-alpha", B), ("mv-gamma", B)], rb)
    kstore = {C: [{"url": URL_C, "items": ["a30", "a31"], "added": 1}], A: [], B: []}
    rk = ANC.routes(kstore, items, REG["pages"]).get(ANC.anchor_id(URL_C)) or []
    check("...and on a page with a keeper the keeper gets it, the target naming only the movers of scoped items of the page's own project (the router reads the target against this page's roster)",
          len(rk) == 1 and rk[0]["session"] == "keep-gamma" and rk[0]["target"] == "for mv-gamma" and rk[0]["project"] == C, rk)
    fstore = {C: [{"url": URL_C, "items": ["a30"], "added": 1}], A: [], B: []}
    rf = ANC.routes(fstore, items, REG["pages"]).get(ANC.anchor_id(URL_C)) or []
    check("...and for an anchor scoped to an item of another project alone, it is a project-wide notice to the keeper (as before), not 'for' that project's mover",
          len(rf) == 1 and rf[0]["session"] == "keep-gamma" and rf[0]["target"] == "project-wide", rf)

    # a close ends the anchors with no open item left in their scope, on every page that holds one (anchor_sweep.on_close, called by the close in service/update.py); each page's own routing log says so
    from stackshot.anchors import anchor_sweep as SW
    from stackshot.router import routing as _routing
    for g, p in (("20", C), ("21", C)): item2(g, p, status="completed", mover="keep-gamma")
    (T / "store/anchors.json").write_text(json.dumps({A: [{"url": SOLO, "items": ["a20"], "added": 1}], B: [{"url": URL_B, "items": ["a20", "a21"], "added": 2}], C: [{"url": URL_C, "items": ["a20"], "added": 3}, {"url": "https://example.invalid/cwide", "items": None, "added": 4}]}))
    txt = SW.on_close("a20")
    left = json.loads((T / "store/anchors.json").read_text())
    check("completion: every page that holds an anchor scoped to the closed items loses it, and each removed url is told in the close's lines", all(u in txt for u in (SOLO, URL_B, URL_C)), txt)
    check("...a project-wide anchor of the same page stays", left == {C: [{"url": "https://example.invalid/cwide", "items": None, "added": 4}]}, left)
    check("...each page's routing log holds one line with the call that puts the anchor back", all(any(f'add=["{u}"]' in (x.get("text") or "") and x.get("ruling") == "archived" for x in _routing.read(p)) for p, u in ((A, SOLO), (B, URL_B), (C, URL_C))),
          [(p, _routing.read(p)) for p in (A, B, C)])

    print(("ok" if not fails else "FAILED") + f": anchor counts scenario, {len(ran)} checks" + (f", {len(fails)} failed" if fails else ""))
    sys.exit(1 if fails else 0)


def part_anchor_roster():
    """Scenario test: the contact and anchor lookups read the front, lead and builder of a project from the board roster, fixture data, no sala, no network, no server process.

  1  roster wins      the page lists and the roster disagree: main, contact, contact choices, builder, lead and background agent are the roster's, with no fallback line
  2  roster silent    the roster has no answer: a front lookup and the builder lookup answer nobody, whatever the page's mandate lines say; the background lookup takes the first background agent the roster lists, a keeper first
  3  two boards       a project both boards hold is answered by its own board's agents; one the roster places on another board has no front, builder or background agent here; a page held here reads another board's hub
  4  sub-page         a page that reads through a hub asks the roster for its own key, then its hub's; when both are empty the front and the builder lookups answer nobody
  5  sub-page's list  a builder named only on a sub-page is not the project's when the project's entry stores one
  6  kept as before   a keeper mark still comes first for the lead; a stored builder that is a front agent somewhere is no builder; a lookup that is handed a registry answers from that registry
  7  off the map      the contact an item falls to when an agent retires is the roster's without that agent
  8  audit chase      the roster stores a builder whose mandate has no build wording: the audit chase goes to it, not to the configured audit builder
  9  address, router  the session a notice is addressed to and the router's test of it read one source: routes(), holds(), the stand-in, the page keeper
  10 orphan notice    the hand-over of an item left with a gone agent, end to end: the History line says a notice is sent exactly when one is
  11 the line, once   a fallback line is printed at most once an hour for each reader, project and reason
  12 item keeper      the keeper an item's notices fall to is the roster's, the stuck notice's recipient and words agree, and the test of "the writer is the keeper" counts the builder the router reads
  13 router           the router's front, contact, builder, background agent, lead and reroute target are the roster's; a sub-page keeps the page's builder, and a front the roster does not list is nobody
  14 retired name     the prediction that the router can pass a retired name's message to someone else reads what the router reads
  15 one read         a router tick, its digest and the own-relay check each read the roster once
  16 retired holder   a stored or worded builder that is retired is passed over by the router's builder, the stand-in and the front gate, and a router tick delivers to the live agent
  17 one record       with the project record on disk, the registry and the roster name the same agents with the same front flags, so the router's registry tests agree with its roster targets
  18 retired project  a project whose page status is retired (closed) is not asked of the roster: its builder and front lookups give the page answer they gave and write no fallback line; a live one is asked as before

    tests/run-suite anchor_lookups            → exit 0 / 1
    tests/run-suite anchor_lookups --table    → also prints front, lead and builder of every fixture project"""
    import contextlib, datetime, io, json, logging, os, pathlib, re, sys, time
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _stored_roles
    tmp = _scratch.mkdtemp(prefix="anchorroster-"); T = pathlib.Path(tmp)            # removed, and locked while this runs, by _scratch
    toml = _instance.apply(_instance.base_toml())
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
    for d in ("store/a", "fleet/a", "state/anchor-hub", "brain/projects", "brain/infra", "secrets"): (T / d).mkdir(parents=True)
    (T / "store/next-id").write_text("10"); (T / "store/anchors.json").write_text("{}")

    def page(key, front=(), back=(), keeper="", name="", status="active"):
        """One fixture page: `front` agent names, `back` (name, mandate) pairs."""
        q = T / "brain" / (key + ".md"); q.parent.mkdir(parents=True, exist_ok=True)
        lines = ["type: project", f"title: {key}", f"status: {status}"] + ([f"display-name: {name}"] if name else [])
        if front or back:
            lines.append("agents:")
            lines += [f"  {n}: talks to the member" for n in front]
            if back:
                lines.append("  background:")
                lines += [f"    {n}: {m}" for n, m in back]
        if keeper:
            lines.append(f"keeper: {keeper}")
        q.write_text("---\n" + "\n".join(lines) + "\n---\n\n# x\n", encoding="utf-8")

    page("projects/alpha", front=["lab-alpha-docs"], back=[("lab-alpha-old", "builds it"), ("lab-alpha-new", "reads the logs")])
    page("projects/bravo", front=["lab-bravo-desk", "lab-bravo-main"], back=[("lab-bravo-engineer", "builds it")])
    page("projects/charlie", front=["lab-charlie-main"], back=[("lab-charlie-engineer", "builds it")])
    page("projects/delta", front=["lab-delta-main"], back=[("lab-delta-engineer", "builds it")])
    page("projects/echo", front=["lab-echo-main"], back=[("lab-echo-engineer", "builds it")])
    page("projects/echo/tools", back=[("lab-echo-tools", "builds the tools")])
    page("projects/foxtrot", back=[("lab-foxtrot-engineer", "maintains it")])
    page("projects/foxtrot/part", back=[("lab-aaa-visitor", "builds the part")])
    page("projects/golf", back=[("lab-golf-engineer", "builds it"), ("lab-golf-runner", "runs it")])
    page("projects/hotel", back=[("lab-hotel-engineer", "builds it"), ("lab-hotel-keeper", "keeps the notes")], keeper="lab-hotel-keeper")
    page("projects/india", front=["lab-india-main"], back=[("lab-india-hand", "reads the logs")])
    page("projects/juliet", front=["lab-juliet-main"])
    page("projects/kilo", front=["lab-kilo-main"])
    page("projects/lima", name="lab-lima")
    page("projects/mike", front=["lab-mike-main", "lab-mike-desk"])
    page("projects/november", front=["lab-november-main"], back=[("lab-november-engineer", "builds it")], status="closed")
    page("projects/november/part", back=[("lab-november-part", "builds the part")])

    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))

    from stackshot.projects import pages as p
    p.cmd_registry(quiet=True)
    _stored_roles.backfill(T / "store")          # the registry rows take their agents from the project record: this one lists what the pages above name
    p.cmd_registry(quiet=True)                   # published again: a page's keeper mark is read against the agents the record lists
    from stackshot.web import server  # noqa: F401  — installs the item readers' hooks
    from stackshot.anchors import anchors as A
    from stackshot.core import roster as R
    from stackshot.model import contact as C
    from stackshot.projects import roster_read as RD
    from stackshot.service import autospawn, contacts

    KEYS = ("projects/alpha", "projects/bravo", "projects/charlie", "projects/delta", "projects/echo", "projects/echo/tools", "projects/foxtrot", "projects/foxtrot/part", "projects/golf", "projects/hotel", "projects/india", "projects/juliet", "projects/kilo", "projects/lima", "projects/mike")
    def front(role="front"): return {"front": True, "mandate_line": "talks to the member", "role": role}
    def back(role="", mandate="x"): return {"front": False, "mandate_line": mandate, **({"role": role} if role else {})}
    def entry(n, key, agents): return ("prj_%08x" % (0x2c000000 + n), {"name": key.split("/")[-1], "page": key, "agents": agents})
    RECORD = dict([
        entry(1, "projects/alpha", {"lab-alpha-main": front(), "lab-alpha-old": back(mandate="builds it"), "lab-alpha-new": back("builder")}),
        entry(3, "projects/charlie", {"lab-charlie-desk": front(), "lab-charlie-new": back("builder")}),
        entry(5, "projects/echo", {"lab-echo-main": front(), "lab-echo-engineer": back("builder")}),
        entry(6, "projects/foxtrot", {"lab-foxtrot-engineer": back("builder")}),
        entry(7, "projects/golf", {"lab-golf-engineer": back(), "lab-golf-runner": back("lead")}),
        entry(8, "projects/hotel", {"lab-hotel-engineer": back("builder"), "lab-hotel-keeper": back()}),
        entry(9, "projects/india", {"lab-india-main": front(), "lab-india-hand": back("builder", "reads the logs")}),
        entry(10, "projects/juliet", {"lab-juliet-main": front()}),
        entry(11, "projects/kilo", {"lab-kilo-main": front(), "lab-kilo-new": back("builder")}),
        entry(12, "projects/lima", {"lab-lima-new": back("builder")}),
        entry(13, "projects/mike", {"lab-mike-main": front()}),
    ])
    OTHERS = {"lab-other": {"lab-other-front": {"role": "front", "project": "projects/charlie"},
                            "lab-far-front": {"role": "front", "project": "projects/delta"}}}
    def build(record=RECORD, others=OTHERS, other_records=None):
        return R.build_roster("lab-home", record, {k: {"agents": {}, "back_agents": {}} for k in KEYS if k != "projects/delta"}, others, other_records=other_records)
    lines = []
    print_line = RD.emit              # the writer a running process has, for section 11
    RD.emit = lines.append
    def with_roster(ros): RD.load_roster = lambda: ros
    def take(): got = list(lines); del lines[:]; return got
    def ask(fn, *a, **k):
        """(the answer, the fallback lines it wrote)."""
        take(); got = fn(*a, **k); return got, take()
    def fell(got_lines, reader, key, why=""):
        return f"roster fallback: {reader} {key}{why}" in got_lines

    REAL_LOAD = RD.load_roster         # the loader a running process has, for section 17
    with_roster(build())

    # ---- 1. the roster and the page lists disagree: the roster wins, with no line
    K = "projects/alpha"
    got, ln = ask(A.fallback_main, K)
    check("1: the front a project's notices fall to is the roster's, not the page's", got == "lab-alpha-main" and not ln, (got, ln))
    got, ln = ask(A.contact_main, K)
    check("1: the contact an item falls to is the roster's", got == "lab-alpha-main" and not ln, (got, ln))
    got, ln = ask(C.fronts, K)
    check("1: the front agents a contact may name are the roster's", list(got) == ["lab-alpha-main"] and not ln, (got, ln))
    got, ln = ask(A.builder_of, K)
    check("1: the builder is the one the roster stores, not the one whose mandate says build", got == ["lab-alpha-new"] and not ln, (got, ln))
    got, ln = ask(autospawn.lead_of, K)
    check("1: the lead autospawn reads is the roster's", got == "lab-alpha-new" and not ln, (got, ln))
    got, ln = ask(A.background_agent, K)
    check("1: the background agent a message goes to is the roster's builder", got == "lab-alpha-new" and not ln, (got, ln))
    got, ln = ask(A.background_lead, "projects/golf")
    check("1: the lead of a project with no front agent is the roster's stored lead", got == "lab-golf-runner" and not ln, (got, ln))

    # ---- 2. the roster has no answer: nobody, whatever the page says
    K = "projects/bravo"
    for fn, reader, want in ((A.builder_of, "builder_of", []), (A.background_agent, "background_agent", ""), (A.fallback_main, "fallback_main", ""), (A.has_front, "has_front", False), (lambda k: list(C.fronts(k)), "contact_fronts", [])):
        got, ln = ask(fn, K)
        check(f"2: {reader}: a project the roster lists no agent of has none, whatever its page lists, and no line", got == want and not ln, (got, ln))
    G = "projects/golf"
    got, ln = ask(lambda: (A.builder_of(G), A.background_agent(G)))
    check("2: a project with background agents and no stored builder has no builder, and its background agent is the first the roster lists", got == ([], "lab-golf-engineer") and not ln, (got, ln))
    with_roster(build(record=dict([entry(7, G, {"lab-golf-aaa": back(), "lab-golf-runner": {**back(), "keeper": True}})])))
    got, ln = ask(A.background_agent, G)
    check("2: …a keeper first", got == "lab-golf-runner" and not ln, (got, ln))
    def boom(): raise RuntimeError("no roster")
    RD.load_roster = boom
    got, ln = ask(A.builder_of, K)
    check("2: a roster that cannot be read costs the caller nothing, and one line ends with the exception class", got == [] and ln == [f"roster unread: builder_of {K}: RuntimeError"], (got, ln))
    got, ln = ask(A.fallback_main, K)
    check("2: …and a front lookup answers nobody, with a line that names the fault", got == "" and ln[:1] == [f"roster unread: fallback_main {K}: RuntimeError"], (got, ln))
    with_roster(build())

    # ---- 3. a project both boards hold is answered by its own board
    K = "projects/charlie"
    ros = build()
    check("3: the fixture's premise: the other board lists an agent on projects/charlie, the roster places the project on its own board", ros.board_of_project(K) == "lab-home" and ros.board_of("lab-other-front") == "lab-other", ros.board_of_project(K))
    got, ln = ask(A.fallback_main, K)
    check("3: the front is its own board's", got == "lab-charlie-desk" and not ln, (got, ln))
    got, ln = ask(C.fronts, K)
    check("3: the contact choices are its own board's", list(got) == ["lab-charlie-desk"] and not ln, (got, ln))
    got, ln = ask(A.builder_of, K)
    check("3: the builder is its own board's", got == ["lab-charlie-new"] and not ln, (got, ln))
    K = "projects/delta"
    check("3: the fixture's premise: the roster places projects/delta on the other board", build().board_of_project(K) == "lab-other", build().board_of_project(K))
    got, ln = ask(A.fallback_main, K)
    check("3: a project of another board is not answered from the roster at hand, nor from its page", got == "" and not ln, (got, ln))
    OTHER = "prj_%08x" % (0x2c000000 + 90)      # another board's record entry, numbered as entry() numbers this board's
    theirs = {"lab-other": {OTHER: {"page": K, "status": "active", "roles": {"lab-delta-builder": "builder"}}}}
    with_roster(build(others={"lab-other": {**OTHERS["lab-other"], "lab-delta-builder": {"role": "back", "project": K}}}, other_records=theirs))
    got, ln = ask(A.builder_of, K)
    check("3: …and no builder or background agent is named for it here, whatever that board's record stores", got == [] and not ln and ask(A.background_agent, K)[0] == "", (got, ln))
    with_roster(build(record=dict([entry(16, "projects/kilo", {})]), others={"lab-other": {"lab-echo-far": {"role": "back", "project": "projects/echo"}}},
                      other_records={"lab-other": {OTHER: {"page": "projects/echo", "status": "active", "roles": {"lab-echo-far": "builder"}}}}))
    got, ln = ask(A.builder_of, "projects/echo/tools")
    check("3: a sub-page of a project another board holds has no builder here", got == [] and not ln, (got, ln))
    with_roster(build(record=dict([entry(14, "projects/echo/tools", {"lab-echo-tools": back()})]), others={"lab-other": {"lab-echo-far": {"role": "back", "project": "projects/echo"}}},
                      other_records={"lab-other": {OTHER: {"page": "projects/echo", "status": "active", "roles": {"lab-echo-far": "builder"}}}}))
    got, ln = ask(A.builder_of, "projects/echo/tools")
    check("3: a page held here reads the stored builder of a hub another board holds", got == ["lab-echo-far"] and not ln, (got, ln))
    with_roster(build())

    # ---- 4. a page that reads through a hub asks the roster for its own key, then the hub's
    K = "projects/echo/tools"
    got, ln = ask(A.fallback_main, K)
    check("4: a sub-page with no entry of its own answers its hub's front from the roster, with no line", got == "lab-echo-main" and not ln, (got, ln))
    got, ln = ask(A.builder_of, K)
    check("4: …and its hub's builder, with no `: hub` line", got == ["lab-echo-engineer"] and not ln, (got, ln))
    with_roster(build(record=dict([entry(5, "projects/echo", {"lab-echo-main": front(), "lab-echo-engineer": back("builder")}), entry(14, K, {"lab-echo-tools": back("builder")})])))
    got, ln = ask(A.builder_of, K)
    check("4: a sub-page whose own entry stores a builder answers its own, not the hub's", got == ["lab-echo-tools"] and not ln, (got, ln))
    with_roster(build(record=dict([entry(1, "projects/alpha", {"lab-alpha-main": front()})])))
    got, ln = ask(A.builder_of, K)
    check("4: the hub has no roster answer either: no builder, with no line", got == [] and not ln, (got, ln))
    got, ln = ask(A.fallback_main, K)
    check("4: …and no front, with no line", got == "" and not ln, (got, ln))
    with_roster(build(record=dict([entry(5, "projects/echo", {"lab-echo-main": front(), "lab-echo-aaa": {**front(), "surface": "slack"}, "lab-echo-engineer": back("builder")})])))
    got, ln = ask(C.fronts, K)
    check("4: a Slack surface agent of the hub is not a front the sub-page offers", list(got) == ["lab-echo-main"] and not ln, (got, ln))
    with_roster(build(record=dict([entry(5, "projects/echo", {"lab-echo-aaa": {**front(), "surface": "slack"}, "lab-echo-engineer": back("builder")})])))
    got, ln = ask(C.fronts, K)
    check("4: …and a hub whose only roster front is a surface agent offers no front", list(got) == [] and not ln, (got, ln))
    with_roster(build(record=dict([entry(15, "projects/november", {"lab-november-aaa": front(), "lab-november-zed": back("builder")})])))
    got, ln = ask(A.builder_of, "projects/november/part")
    check("4: a sub-page of a retired project is still skipped: the wording answers, with no line", got == ["lab-november-engineer"] and not ln, (got, ln))
    got, ln = ask(C.fronts, "projects/november/part")
    check("4: …and so are its fronts", list(got) == ["lab-november-main"] and not ln, (got, ln))
    with_roster(build())

    # ---- 5. a builder named only on a sub-page is not the project's
    K = "projects/foxtrot"
    old = A.builder_of(K, A.registry())
    check("5: the fixture's premise: by mandate wording the sub-page's agent is the builder", old == ["lab-aaa-visitor"], old)
    got, ln = ask(A.builder_of, K)
    check("5: the project's entry stores another: the roster's answer", got == ["lab-foxtrot-engineer"] and not ln, (got, ln))

    # ---- 6. what stays as it was
    got, ln = ask(A.background_lead, "projects/hotel")
    check("6: a keeper mark still comes before the stored builder for the lead", got == "lab-hotel-keeper", (got, ln))
    with_roster(build(record=dict([entry(1, "projects/alpha", {"lab-echo-main": back("builder")})])))
    got, ln = ask(A.builder_of, "projects/alpha")
    check("6: a stored builder that is a front agent of some project is no builder", got == [] and not ln, (got, ln))
    with_roster(build())
    reg = dict(A.registry())          # a copy is not the live registry: the live one (registry() itself) asks the roster for the front (front_agents, live_registry); only a copy keeps its pages' answer
    got, ln = ask(lambda: (A.fallback_main("projects/alpha", reg), A.builder_of("projects/alpha", reg), A.background_agent("projects/alpha", reg)))
    check("6: a caller that hands in a copy of the registry (a pending change, a fixture) gets the copy's answer and no line", got == ("lab-alpha-docs", ["lab-alpha-old"], "lab-alpha-old") and not ln, (got, ln))

    # ---- 7. the contact an item falls to when an agent leaves
    with_roster(build(record=dict([entry(1, "projects/alpha", {"lab-alpha-main": front(), "lab-alpha-two": front()})])))
    got, ln = ask(contacts._main_agent_without, "projects/alpha", "lab-alpha-main")
    check("7: the roster's other front agent takes the contact, not the page's", got == "lab-alpha-two" and not ln, (got, ln))
    with_roster(build())

    # ---- 7a. no front agent to name: the contact is read as the project's lead, and a write stores nobody
    shown = lambda project: contacts._contact_label({"status": "open", "metadata": {"project": project}})
    got = shown("projects/golf")
    check("7a: a project with no front agent anywhere: its contact reads as the lead the roster stores", got == "lab-golf-runner" and got == A.background_lead("projects/golf"), got)
    got = shown("projects/hotel")
    check("7a: …a keeper mark comes first, as the lead lookup has it", got == "lab-hotel-keeper", got)
    got = shown("projects/alpha")
    check("7a: …a project with a front agent keeps that front agent", got == "lab-alpha-main", got)
    got = (A.contact_main("projects/golf"), contacts._main_agent_without("projects/golf", "lab-golf-runner"), contacts._main_agent_without("projects/india", "lab-india-main"))
    check("7a: the contact a write stores is never a lead: with no front agent left it is nobody", got == ("", "", ""), got)

    # ---- 8. the audit chase: the test of "has it a builder" and the name of that builder are one answer
    from stackshot.audit import audit_run
    from stackshot.core import config as CFG
    K = "projects/india"
    check("8: the fixture's premise: the roster stores a builder, the mandate wording finds none", A.builder_of(K) == ["lab-india-hand"] and A.builder_of(K, A.registry()) == [], (A.builder_of(K), A.builder_of(K, A.registry())))
    got = audit_run.Env().chase_of(K)
    check("8: the audit chases the project's stored builder, not the configured audit builder", got == ("lab-india-hand", False) and got[0] != CFG.audit_builder(), got)
    got = audit_run.Env().chase_of("projects/juliet")
    check("8: a project with no builder anywhere is still chased at its front agent, marked", got == ("lab-juliet-main", True), got)

    # ---- 9. the address a notice is given and the router's test of that address read one source
    from stackshot.router import router_live as RL
    from stackshot.service import telling
    K = "projects/alpha"
    rows = [r for rs in A.routes({K: [{"url": "https://github.com/example-org/example-repo/pull/1"}]}, []).values() for r in rs]
    check("9: the session routes() addresses an anchor notice to is one the router holds", len(rows) == 1 and RL.holds(K, rows[0]["session"]), (rows, A.notice_name(K)))
    got = (RL.builder(K), RL.stand_in(K), telling.page_keeper(K))
    check("9: the router's builder, the stand-in and the page keeper are the roster's builder", got == ("lab-alpha-new",) * 3, got)
    check("9: the router holds a notice for that stand-in", RL.holds(K, "lab-alpha-new", stand_in_too=True), got)
    reg = A.registry()
    got = (RL.builder(K, reg), RL.stand_in(K, reg), telling.page_keeper(K, reg))
    check("9: a caller that hands in its own registry gets that registry's answer", got == ("lab-alpha-old",) * 3, got)

    # ---- 10. an item left with a gone agent: what the History line says about the notice is what happens
    from stackshot.service import handoff as handoff_svc
    from stackshot.web import publish, page_debts
    from stackshot.waits import stall as ST
    publish._publish = lambda: None
    page_debts._owing_note = lambda debtor: ""
    TOLD = []
    telling.tell_woken = lambda gid, owner, note, tag="wake": TOLD.append((gid, owner, note)) and None      # no push leaves this suite: what would be told is recorded
    NOW = time.time()
    GONE_ISO = datetime.datetime.fromtimestamp(NOW - 3 * 3600, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    LIVE, GONE = ["lab-india-main", "lab-juliet-main"], ["lab-india-hand", "lab-juliet-old"]
    ID = {n: f"00000000-0000-4000-8000-0000000000{i:02d}" for i, n in enumerate(LIVE + GONE, 10)}
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0", "online": {"ok": True, "since": GONE_ISO}}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({ID[n]: {"name": n, "machine": "a", **({"gone": GONE_ISO} if n in GONE else {})} for n in ID}))
    def item(i, project, mover):
        (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item {i}", "description": "- A thing\n- It lives here\n- Done when done", "status": "open",
            "updated": NOW - 3600, "state_updated": NOW - 3600, "confirmed": NOW - 3600, "metadata": {"owner": ID["lab-india-main"], "project": project, "next": "do the thing", "mover": mover}}))
    item(101, "projects/india", "lab-india-hand")
    item(102, "projects/juliet", "lab-juliet-old")
    for i in range(200, 212):
        item(i, "projects/india", "lab-india-main")          # live movers around the two orphans, so they are not read as a partial view of the fleet
    CFG.CFG.setdefault("audit", {})["orphan_handover"] = "apply"
    got = handoff_svc.orphan_handover(apply=True, now=NOW)
    check("10: the fixture's premise: both items move to their project's front agent", got["applied"] and sorted(r["to"] for r in got["moved"]) == ["lab-india-main", "lab-juliet-main"], got)
    def history(i): return ST.log_of(json.loads((T / f"store/a/{i}.json").read_text())["metadata"])[0]["text"]
    def sent(i, who): return [t for t in TOLD if str(i) in t[0] and t[1] in (who, ID[who])]
    said, did = "it is sent the one hand-off notice" in history(101), bool(sent(101, "lab-india-main"))
    check("10: a project whose stored builder is gone: the History line says a notice is sent only when one is", said == did, (history(101), TOLD))
    check("10: …and, as the project has a builder, the line says none is sent to its front agent", not said and "no notice is sent" in history(101), history(101))
    check("10: a project with no builder: its front agent is sent the notice, once, and the History line says so", len(sent(102, "lab-juliet-main")) == 1 and "it is sent the one hand-off notice" in history(102), (history(102), TOLD))

    # ---- 11. the fallback line is printed at most once an hour for each reader, project and reason
    RD.emit = print_line
    clock = [1000.0]
    RD.clock = lambda: clock[0]
    def printed(fn):
        buf = io.StringIO()
        with contextlib.redirect_stderr(buf):
            fn()
        return [ln for ln in buf.getvalue().splitlines() if ln.startswith("roster fallback: ")]
    def thrice():
        for _ in range(3):
            RD.fell_back("reader_one", "projects/kilo")
    got = printed(thrice)
    check("11: three uses within the hour print one line", got == ["roster fallback: reader_one projects/kilo"], got)
    got = printed(lambda: (RD.fell_back("reader_two", "projects/kilo"), RD.fell_back("reader_one", "projects/lima"), RD.fell_back("reader_one", "projects/kilo", "hub")))
    check("11: another reader, another project and another reason each print their own", len(got) == 3, got)
    clock[0] += 3599
    got = printed(thrice)
    check("11: …nothing more just before the hour is up", got == [], got)
    clock[0] += 1
    got = printed(thrice)
    check("11: …and one more after it", got == ["roster fallback: reader_one projects/kilo"], got)
    RD.emit = lines.append

    # ---- 11b. every call of the fallback's path is counted, the ones the roster answers too
    reads = T / "state/roster-reads.jsonl"
    reads.unlink(missing_ok=True)
    silent = lambda line: None
    for load in (lambda: build(), lambda: build(), lambda: 1 / 0):
        RD.front_with_fallback("projects/juliet", lambda: [], "reader_counted", load=load, emit=silent)
    with RD.dry_run():
        RD.front_with_fallback("projects/juliet", lambda: [], "reader_counted", load=lambda: build(), emit=silent)
    rows = [json.loads(ln) for ln in reads.read_text(encoding="utf-8").splitlines()] if reads.exists() else []
    got = [(r["reader"], r["project"], r["fell"], r.get("why", "")) for r in rows]
    check("11b: each call is one counted line, a fallback marked as one, and a dry run is none",
          got == [("reader_counted", "projects/juliet", False, "")] * 2 + [("reader_counted", "projects/juliet", True, "ZeroDivisionError")], got)

    # ---- 12. the keeper an item's notices fall to
    got, ln = ask(telling.project_keeper, "projects/alpha")
    check("12: an item's keeper is the builder the roster stores, with no line", got == "lab-alpha-new" and not ln, (got, ln))
    got = telling.project_keeper("projects/india")
    check("12: …also when no mandate says build, where the page lists gave the front agent", got == "lab-india-hand", got)
    got = telling.project_keeper("projects/hotel")
    check("12: a keeper mark still comes first", got == "lab-hotel-keeper", got)
    got, ln = ask(telling.project_keeper, "projects/bravo")
    check("12: a project the roster stores no builder for has none as keeper, whatever its page lists, and no line", got == "" and not ln, (got, ln))
    del TOLD[:]
    who = telling.tell_wait_failed("a101", {"subject": "[home] item", "metadata": {"project": "projects/alpha"}}, "check pr_merged x", "closed unmerged")
    check("12: the notice of a wait that cannot end goes to the stored builder", who == "lab-alpha-new" and [t[1] for t in TOLD] == ["lab-alpha-new"], (who, TOLD))
    check("12: …and its own words call that session the project's keeper", len(TOLD) == 1 and "As the keeper of projects/alpha:" in TOLD[0][2], TOLD)
    RECORDED = []
    real_record, real_stash = telling._routing.record, telling._router_live.stash
    telling._routing.record = lambda key, **k: RECORDED.append((key, k)) or "n1"
    telling._router_live.stash = lambda nid, text: None
    def changed_by(gid, writer):
        """Another session sets next on an item a front agent moves. → how many notices went to the project's page key."""
        del RECORDED[:]
        it = {"subject": "[home] item", "status": "open", "metadata": {"project": "projects/alpha", "owner": "lab-alpha-docs", "mover": "lab-alpha-docs", "next": "the new step"}}
        telling.tell_owner_change(gid, it, {"next": "the old step"}, writer, closing=False, handled=False)
        return len(RECORDED)
    try:
        got = changed_by("a102", "lab-juliet-main")
        check("12: the fixture's premise: another session's change goes to the project's page key", got == 1, got)
        got = changed_by("a103", "lab-alpha-new")
        check("12: the stored builder's own change sends nothing", got == 0, got)
        got = changed_by("a104", "lab-alpha-old")
        check("12: a change by the agent only the page's wording calls the builder goes to the page key, as the router passes it to the stored one", got == 1, got)
    finally:
        telling._routing.record, telling._router_live.stash = real_record, real_stash

    # ---- 13. the router
    from stackshot.router import router as RT
    from stackshot.service import messaging
    with_roster(build())
    cx = RT.Context()
    K = "projects/alpha"
    front_, back_ = cx.agents(K)
    check("13: the front agents the router lists are the roster's", list(front_) == ["lab-alpha-main"], front_)
    check("13: …and its background agents are still the page's", {"lab-alpha-old", "lab-alpha-new"} <= set(back_), back_)
    check("13: the router's fallback agent is the roster's front", cx.main_agent(K) == "lab-alpha-main", cx.main_agent(K))
    check("13: the router's contact is the roster's front", cx.contact(K) == "lab-alpha-main", cx.contact(K))
    check("13: the builder a router pass goes to is the stored one", cx.builder(K) == "lab-alpha-new", cx.builder(K))
    check("13: the background agent a held message goes to is the stored builder", cx.live_background(K) == "lab-alpha-new", cx.live_background(K))
    check("13: the first place a held line may go is that agent", cx.live_places(K)[:1] == ["lab-alpha-new"] and "lab-alpha-main" in cx.live_places(K), cx.live_places(K))
    ln_ = RT.person_hold_line({"id": "n13", "kind": "message", "text": "hello"}, K, K, cx, "nothing placed it")
    check("13: a person's message nothing placed is held for it", ln_["target"] == "lab-alpha-new", ln_)
    check("13: the reroute switch sends to it", cx.reroute_background(K) == "lab-alpha-new", cx.reroute_background(K))
    check("13: …and so does the message tool's", messaging._live_background(K) == "lab-alpha-new", messaging._live_background(K))
    check("13: the prompt of the router's call offers it as the background agent", "for a person's message nobody else fits: lab-alpha-new" in RT.prompt_for(K, [], cx), RT.prompt_for(K, [], cx))
    G = "projects/golf"
    check("13: the lead of a project with no front agent is the stored lead", cx.lead(G) == "lab-golf-runner", cx.lead(G))
    got = cx.unplaced_to(G, {"text": "the build is green"}, G, None)
    check("13: …and a notice nothing placed goes to it, unmarked", got == ("lab-golf-runner", False), got)
    check("13: a keeper mark still comes before the stored builder", cx.lead("projects/hotel") == "lab-hotel-keeper", cx.lead("projects/hotel"))
    got = (list(cx.agents("projects/kilo")[1]), cx.builder("projects/kilo"))
    check("13: a stored builder the page does not list is one of the project's background agents, so a pass to it is a pass to an agent of the project", got == (["lab-kilo-new"], "lab-kilo-new"), got)
    check("13: a sub-page with no entry of its own gets its hub's stored builder (the page's own builder only where the roster has none)", cx.builder("projects/echo/tools") == "lab-echo-engineer", cx.builder("projects/echo/tools"))
    check("13: a project the roster places on another board has no front here", cx.main_agent("projects/delta") == "", cx.main_agent("projects/delta"))
    got = (cx.builder("projects/bravo"), cx.main_agent("projects/bravo"), cx.contact("projects/bravo"))
    check("13: a project the roster lists no agent of has no builder, front or contact, whatever its page lists", got == ("", "", ""), got)
    left = RT.Context()
    left.gone = lambda n: n in ("lab-alpha-new", "lab-golf-runner")
    got = (left.live_background(K), left.lead(G))
    check("13: a stored builder or lead that is gone is passed over for the next agent by mandate", got == ("lab-alpha-old", "lab-golf-engineer"), got)
    from stackshot.waits import held as H
    fetch, H.can_fetch = H.can_fetch, lambda d: True
    H.add(H.key_of("lab-alpha-docs"), "person", "a line for the former front", sender="a member")
    leaving = RT.Context()
    leaving.gone = lambda n: n == "lab-alpha-docs"
    got = (RL.rehome_person(leaving, {}), [r["text"] for r in H._read(H._file(H.key_of("lab-alpha-new")))])
    check("13: a line held by a gone agent the page still names, and the roster no longer does, is moved to the stored builder", got == (1, ["a line for the former front"]), got)
    H.can_fetch = fetch

    # ---- 14. a retired name
    page_front = A.fallback_main("projects/bravo", dict(A.registry()))
    got, ln = ask(RL.agents_serving, "projects/bravo")
    check("14: the router's reach for a retired name still takes the page's front where the roster lists none, with its line", bool(page_front) and page_front in got and "roster fallback: agents_serving projects/bravo" in ln, (page_front, got, ln))
    from stackshot.fleet import retired_recipient as RR
    got = RR.takes_other("projects/kilo", "lab-kilo-main")
    check("14: the router can pass it on when the roster stores a builder the page does not list", got is True, got)
    got = RR.takes_other("projects/mike", "lab-mike-main")
    check("14: …and cannot when the only other agent is one the roster no longer lists as front", got is False, got)
    got = (RR.project_of_name("lab-lima-worker", {}), messaging._project_of_name("lab-lima-worker", {}, {}))
    check("14: a page that lists nobody still takes the message when the roster stores its builder", got == ("projects/lima",) * 2, got)

    # ---- 15. one read of the roster for each pass
    reads = []
    def counted(ros=build()):
        reads.append(1)
        return ros
    RD.load_roster = counted
    RL.tick()
    check("15: a router tick with nothing to move and no notice reads no roster", not reads, len(reads))
    H.add(H.key_of("lab-india-hand"), "person", "a line of a retired agent", sender="a member")      # a gone agent's line: the tick walks every project's agents
    gone, RT.agent_gone = RT.agent_gone, lambda n, surface: n == "lab-india-hand"
    RL.tick()
    RT.agent_gone = gone
    check("15: a router tick that has a gone agent's line to place reads the roster once", len(reads) == 1, len(reads))
    del reads[:]
    RT.own_relay("lab-alpha-new", "a101 is ready for review", "projects/alpha")
    check("15: the own-relay check reads it at most once", len(reads) <= 1, len(reads))
    del reads[:]
    RR.project_of_name("lab-lima-worker", {})
    check("15: the search for a retired name's project reads it once", len(reads) == 1, len(reads))
    with_roster(build())

    # ---- 18. a retired project is not asked of the roster: the page answer, no line
    K = "projects/november"
    check("18: the fixture's premise: the page is closed and the roster lists the project on no board", A.registry()[K].get("status") == "closed" and build().board_of_project(K) is None, build().board_of_project(K))
    got, ln = ask(A.builder_of, K)
    check("18: builder_of answers by the page's mandate wording, with no line", got == ["lab-november-engineer"] and not ln, (got, ln))
    got, ln = ask(A.fallback_main, K)
    check("18: the front a notice falls to is the page's, with no line", got == "lab-november-main" and not ln, (got, ln))
    got, ln = ask(C.fronts, K)
    check("18: the contact choices are the page's, with no line", list(got) == ["lab-november-main"] and not ln, (got, ln))
    from stackshot.service import item_read as IR
    got, ln = ask(IR._front_keepers, K, "question")
    check("18: the front an item is filed under is the page's, with no line", got == ["lab-november-main"] and not ln, (got, ln))
    got, ln = ask(lambda: (RL.builder(K), RT.Context().builder(K)))
    check("18: the router's builder lookups answer by wording, with no line", got == ("lab-november-engineer",) * 2 and not ln, (got, ln))
    got, ln = ask(A.builder_of, "projects/bravo")
    check("18: a live project is asked of the roster still", got == [] and not ln, (got, ln))

    # ---- 16. a retired builder
    from stackshot.router import routing
    @contextlib.contextmanager
    def retired(*names):
        """The fleet's registry reads these sessions as retired."""
        real, RT.agent_gone = RT.agent_gone, lambda n, surface: n in names
        try:
            yield
        finally:
            RT.agent_gone = real
    K, B = "projects/alpha", "projects/bravo"
    with retired("lab-alpha-new"):
        got = RT.Context().builder(K)
        check("16: a retired stored builder is passed over, and no mandate line puts another in its place", got == "", got)
        got = (RL.builder(K), RL.stand_in(K))
        check("16: …and so for the builder asked with no Context, whose stand-in is then the roster's front", got == ("", "lab-alpha-main"), got)
    with retired("lab-bravo-engineer"):
        got = RT.Context().builder(B)
        check("16: the page-wording answer skips a retired agent too", got == "", got)
        got = (RL.builder(B), RL.stand_in(B))
        check("16: …and the stand-in of a project with no live builder and no front the roster lists is nobody", got == ("", ""), got)
    hooks = dict(RL._HOOKS)
    SENT = []
    try:
        RL.configure(is_front=None, front_answer=None, deliver=lambda target, text, kind="": SENT.append(target) or "delivered")
        word = {"id": "n16", "kind": "message", "who": "lab-visitor", "text": "the notes moved to another folder"}
        with retired("lab-alpha-new"):
            got = RL._front_route(word, {}, "lab-alpha-main", K, RT.Context())
            check("16: a word the front gate sends to the background agent goes to the live one", got == ("background", "lab-alpha-old"), got)
            nid = routing.record(K, kind="anchor", to="", who="CI", text="CI failed on a pull request", url="https://github.com/example-org/example-repo/pull/1",
                                 anchor="github:example-org/example-repo#1", target="project-wide", etype="ci_failed", pilot=True, live=True)
            RL.stash(nid, "CI failed on a pull request")
            def no_call(*a, **k): raise AssertionError("a CI result is ruled in code")
            res = RL.tick(runner=no_call)
        check("16: a router tick delivers a CI result to nobody retired", "lab-alpha-new" not in SENT and res["errors"] == 0, (SENT, res))
    finally:
        RL.configure(**hooks)

    from stackshot.audit import audit_run as AR
    real_retired, real_load = A._sr.retired, RD.load_roster
    A._sr.retired = lambda n: n == "lab-alpha-new"
    try:
        got = (A.builder_of(K), autospawn.lead_of(K), autospawn.report_to(K))
        check("16: a retired stored builder gives the next live background agent the roster lists", got == (["lab-alpha-old"], "lab-alpha-old", "lab-alpha-old"), got)
        got = A.background_agent(K)
        check("16: …and so for a message for the background agent", got == "lab-alpha-old", got)
        got = (A.front_only(K), AR.Env().chase_of(K))
        check("16: …so the project is not front-only, and the audit chases that agent", got == (False, ("lab-alpha-old", False)), got)
        with_roster(build(record=dict([entry(1, "projects/alpha", {"lab-alpha-main": front(), "lab-alpha-new": back("lead"), "lab-alpha-old": back("builder")})])))
        got = autospawn.report_to(K)
        check("16: a retired stored lead falls to the live builder stored under the same key", got == "lab-alpha-old", got)
    finally:
        A._sr.retired, RD.load_roster = real_retired, real_load

    # ---- 17. one record on disk: the registry the router tests against and the roster it takes targets from
    from stackshot.projects import project_registry as PR
    with open(PR.record_path(), "w", encoding="utf-8") as f:
        json.dump({PR.VERSION: PR.SCHEMA, PR.SECTION: RECORD}, f)
    try:
        RD.load_roster = REAL_LOAD
        ros, cx = REAL_LOAD(), RT.Context()
        check("17: the fixture's premise: the roster stores builders the pages do not list", ros.builder_of("projects/kilo") == "lab-kilo-new" and ros.builder_of("projects/lima") == "lab-lima-new"
              and "lab-kilo-new" not in (T / "brain/projects/kilo.md").read_text(), (ros.builder_of("projects/kilo"), ros.builder_of("projects/lima")))
        got = [(n, cx.background(n)) for n in ("lab-kilo-new", "lab-lima-new")]
        check("17: a stored builder only the record lists is a background agent to the router", all(n == b for n, b in got), got)
        fronts = [(k, n) for k in KEYS for n in ros.front_of_project(k)]
        got = [(k, n) for k, n in fronts if not (telling.front_keeper(n, k, strict=True)[0] and n in cx.agents(k)[0])]
        check("17: every front agent the roster names passes the router's front test", ("projects/alpha", "lab-alpha-main") in fronts and not got, (fronts, got))
        H.add(H.key_of("lab-kilo-new"), "person", "a line for the builder only the record lists", sender="a member")
        fetch, H.can_fetch = H.can_fetch, lambda d: True
        try:
            with retired("lab-kilo-new"):
                RL.rehome_person(RT.Context(), {})
        finally:
            H.can_fetch = fetch
        got = [r["text"] for r in H._read(H._file(H.key_of("lab-kilo-main")))]
        check("17: a line held by that builder is moved when it retires", got == ["a line for the builder only the record lists"], got)
    finally:
        os.unlink(PR.record_path())
        with_roster(build())

    if "--table" in sys.argv:
        cx = RT.Context()
        print("| project | router front | router contact | router builder | router background | router lead | reroute |")
        print("|---|---|---|---|---|---|---|")
        for k in KEYS:
            row = (cx.main_agent(k), cx.contact(k), cx.builder(k), cx.live_background(k), cx.lead(k), cx.reroute_background(k))
            print(f"| {k} | " + " | ".join(x or "-" for x in row) + " |")
        print("| project | front | lead | builder |")
        print("|---|---|---|---|")
        for k in KEYS:
            row = (A.fallback_main(k), A.background_lead(k) or "-", (A.builder_of(k) or ["-"])[0])
            print(f"| {k} | " + " | ".join(row) + " |")

    print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.exit(1 if fails else 0)


def part_anchor_wait_refusal():
    """Scenario test for the anchor-wait refusal (wait_gates_svc._anchor_wait_gate) — fixture data, no live store, no network, no server socket.

A create or an update that sets wait_kind=anchor with a wait_anchor that is not on the project's anchors list is refused, and the refusal names the `anchors` call that adds it. Covered:

  * an update with an unlisted anchor is refused: the message names the anchor, the project and anchors(project, add=[url], items=[this item]); nothing is stored.
  * listed anchors are accepted: scoped to the item (on its own project's page, or on another project's page), and project-wide on the item's own project page; the same anchor with a
    #fragment or in another spelling counts as the same. A project-wide anchor of another project's page does not count for the item.
  * the order the refusal asks for works: add the anchor scoped to the item, then the same update is accepted.
  * an anchor wait already stored is not judged again when the write leaves wait_kind and wait_anchor as they are (a new backstop day, an unchanged re-send); a changed wait_anchor is judged.
  * a create with an unlisted anchor is refused (the message offers a project-wide add, or creating without the wait); a create naming a project-wide anchor is accepted.
  * an anchors file that is present but unreadable (corrupt JSON, not an object) lets the write through with a stderr line; a missing file is an empty list and still refuses.
  * a wait_anchor that is no anchor shape (free text, an unparseable URL) is refused with the message that the anchors tool accepts only certain links, not with an add that would be refused too.
  * other wait kinds (time, item, relay) and an anchor wait that names no wait_anchor (its anchor scoped to the item) are not judged by it.

    tests/run-suite anchor_lookups        → exit 0 / 1"""
    import contextlib, io, json, logging, os, pathlib, re, sys, time
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _stored_roles
    tmp = _scratch.mkdtemp(prefix="anchrefusal-"); T = pathlib.Path(tmp)
    toml = _instance.apply(_instance.base_toml(), keywords=True)
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
    toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/no-such-root", "{tmp}/transcripts"]', toml); assert n == 1   # never the host's transcripts
    toml, n = re.subn(r"(?m)^require_marks = true", "require_marks = false", toml); assert n == 1
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/a", "store/g", "fleet/a", "brain/projects", "transcripts/-scratch-t"): (T / d).mkdir(parents=True)
    NAMES = ("home-owner", "home-stew", "team-back", "home-front", "home-other", "home-gone")
    U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate(NAMES, 1)}
    now0 = time.time()
    DAY = 86400.0
    ZONE_HOURS = 4      # the instance timezone pinned above (Asia/Dubai, UTC+4, no DST)
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a"} for n, u in U.items()}))
    (T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project",
                                                                                    "session": "home-stew", "status": "active", "board": [], "board_open": 0,
                                                                                    "agents": {"home-front": "the front", "team-back": "the back", "home-other": "the other", "home-gone": "the third"},
                                                                                    "back_agents": {"team-back": "the back", "home-other": "the other", "home-gone": "the third"}},
                                                              "projects/beta": {"title": "Beta", "name": "Beta", "org": "home", "tags": [], "type": "project",
                                                                                "session": "", "status": "active", "board": [], "board_open": 0}}}))
    _stored_roles.backfill(T / "store")
    (T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\ndisplay-name: home-stew\nagents:\n  home-front: the front\n  background:\n    team-back: the back\n    home-other: the other\n    home-gone: the third\n---\n\n# Alpha\n")
    (T / "brain/projects/beta.md").write_text("---\ntitle: Beta\n---\n\n# Beta\n")
    (T / "store/next-id").write_text("900"); (T / "store/anchors.json").write_text("{}")
    DESC = "- A thing\n- It lives here\n- Done when done"
    def item(i, owner=None, status="open", su=None, letter="a", subject=None, project="projects/alpha", **meta):
        su = now0 - 10 * DAY if su is None else su
        (T / f"store/{letter}/{i}.json").write_text(json.dumps({"id": str(i), "subject": subject or f"[home] item {i}", "description": DESC, "status": status,
                                                                  "updated": su, "state_updated": su, "confirmed": su,
                                                                  "metadata": {"owner": owner or U["home-front"], "project": project, "next": "team-back: do the thing", **meta}}))
    def rd(i, letter="a"): return json.loads((T / f"store/{letter}/{i}.json").read_text())
    def mt(i, letter="a"): return rd(i, letter)["metadata"]
    def raw(i, letter="a"): return (T / f"store/{letter}/{i}.json").read_text()
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))
    def refused(name, f, *want):
        try:
            out = f(); check(name, False, out)
        except Exception as e:
            check(name, all(w in str(e) for w in want), str(e))
    def accepted(name, f):
        try:
            f(); check(name, True)
        except Exception as e:
            check(name, False, str(e))
    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    from stackshot.web import server
    from stackshot.service import wait_gates as wait_gates_svc
    from stackshot.service import update as _update_svc
    from stackshot.core import config as _cfg
    from stackshot.anchors import anchors as _anc
    from stackshot.github import ghsync as _gh
    from stackshot.web import publish as _web_publish
    from stackshot.web import page_debts as _web_page_debts
    from stackshot.web.tools import route as _wt_route
    from stackshot.web.tools import anchors as _wt_anchors
    from stackshot.web.tools import create as _wt_create
    from stackshot.service import telling
    _web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
    _web_page_debts._owing_note = lambda debtor: ""
    telling.tell_woken = lambda gid, owner, note, tag="wake": None
    CFG = _cfg.CFG.setdefault("model", {})
    CFG.update(guards=False, watchers=True, pause=False)       # the write guards have their own suite
    day = lambda n: time.strftime("%Y-%m-%d", time.gmtime(now0 + n * DAY + ZONE_HOURS * 3600))
    BACK, FRONT = "team-back", "home-front"
    A1, A2, A3, A4, A5 = (f"https://github.com/o/r/pull/{n}" for n in (101, 102, 103, 104, 105))
    def anchors(**pages): _anc.save({k.replace("_", "/", 1): v for k, v in pages.items()})
    def entry(url, items=None): return {"url": url, "items": items, "added": now0, "by": "x"}
    def wait(gid, url, **kw):
        return _update_svc._update(gid, sender=FRONT, wait_kind="anchor", wait_anchor=url, wait_event="PR merged", ask_by=day(6), mover=BACK, **kw)

    # ================================================================ an update
    item(60, subject="[home] waits on an unlisted anchor", needs=[BACK])
    before = raw(60)
    try:
        wait("a60", A1); check("update: an anchor that is not on the project's list is refused", False)
    except Exception as e:
        msg = str(e)
        check("update: an anchor that is not on the project's list is refused", "Refused" in msg, msg)
        check("update: …the message names the anchor and the project", A1 in msg and "projects/alpha" in msg and "anchors list" in msg, msg)
        check("update: …and the anchors call that adds it scoped to this item, then the wait again", f'anchors(project="projects/alpha", add=["{A1}"], items=["{_gh.shown("a60")}"])' in msg and "set the wait again" in msg, msg)
    check("update: …nothing was stored", raw(60) == before, mt(60))

    anchors(projects_alpha=[entry(A2, ["a60"])])
    accepted("update: an anchor scoped to the item is accepted", lambda: wait("a60", A2))
    check("update: …and stored as the item's wait", mt(60).get("wait_kind") == "anchor" and mt(60).get("wait_anchor") == A2, mt(60))

    item(61, subject="[home] project-wide anchor", needs=[BACK])
    anchors(projects_alpha=[entry(A3)])
    accepted("update: a project-wide anchor of the item's own project is accepted", lambda: wait("a61", A3))

    item(62, subject="[home] another project's project-wide anchor", needs=[BACK])
    anchors(projects_beta=[entry(A3)])
    refused("update: a project-wide anchor of another project's page does not count", lambda: wait("a62", A3), "anchors list", A3)
    anchors(projects_beta=[entry(A3, ["a62"])])
    accepted("update: …but an anchor scoped to the item on another project's page does", lambda: wait("a62", A3))

    item(63, subject="[home] same anchor, spelled with a fragment", needs=[BACK])
    anchors(projects_alpha=[entry(A4)])
    accepted("update: the listed anchor with a #fragment is the same anchor", lambda: wait("a63", A4 + "#issuecomment-9"))

    item(64, subject="[home] add first, then wait", needs=[BACK])
    anchors(projects_alpha=[])
    refused("order: the wait is refused before the anchor is added", lambda: wait("a64", A5), "anchors(project=")
    _wt_anchors._anchors("projects/alpha", add=[A5], items=["a64"])
    accepted("order: …and accepted once the anchors tool has added it scoped to the item", lambda: wait("a64", A5))

    # ================================================================ an unchanged re-save, a changed anchor
    item(65, subject="[home] stored anchor wait, anchor not listed", wait_kind="anchor", wait_anchor=A1, wait_event="PR merged", ask_by=day(5), mover=BACK, needs=[])
    anchors(projects_alpha=[])
    accepted("re-save: a new backstop day on a stored anchor wait whose anchor is not listed is not refused", lambda: _update_svc._update("a65", sender=FRONT, ask_by=day(8)))
    check("re-save: …the new day stands", mt(65).get("until") == day(8) and mt(65).get("wait_anchor") == A1, mt(65))
    accepted("re-save: the same wait_kind and wait_anchor sent again are not refused", lambda: _update_svc._update("a65", sender=FRONT, wait_kind="anchor", wait_anchor=A1, wait_event="PR merged"))
    accepted("re-save: the wait_event changed alone is not refused", lambda: _update_svc._update("a65", sender=FRONT, wait_event="PR merged and live"))
    refused("re-save: a changed wait_anchor is judged", lambda: _update_svc._update("a65", sender=FRONT, wait_anchor=A2), "anchors list", A2)
    check("re-save: …and the stored anchor stays", mt(65).get("wait_anchor") == A1, mt(65))
    item(66, subject="[home] stored time wait, turned into an anchor wait", wait_kind="time", hold=True, wake=day(3), mover=BACK, needs=[])
    refused("change: a stored wait of another kind turned into an anchor wait on an unlisted anchor is judged", lambda: _update_svc._update("a66", sender=FRONT, wait_kind="anchor", wait_anchor=A1, wait_event="PR merged", ask_by=day(6)), "anchors list", A1)

    # ================================================================ a create
    refused("create: an unlisted anchor is refused, the message offers the project-wide add",
            lambda: _wt_create._create(subject="[home] new anchor wait", description=DESC, project="projects/alpha", owner=FRONT, next="team-back: do it", needs=[BACK],
                                   wait_kind="anchor", wait_anchor=A1, wait_event="PR merged", ask_by=day(6), mover=BACK),
            "Refused", A1, 'anchors(project="projects/alpha", add=["' + A1 + '"])', "without the wait")
    anchors(projects_alpha=[entry(A1)])
    accepted("create: a project-wide anchor of the project is accepted",
             lambda: _wt_create._create(subject="[home] new anchor wait, listed", description=DESC, project="projects/alpha", owner=FRONT, next="team-back: do it", needs=[BACK],
                                    wait_kind="anchor", wait_anchor=A1, wait_event="PR merged", ask_by=day(6), mover=BACK))

    # ================================================================ an unreadable anchors file, a value that is no anchor shape
    AF = T / "store/anchors.json"
    for label, content in (("corrupt JSON", "{not json"), ("a JSON list", "[1, 2]"), ("an empty file", "")):
        item(80, subject="[home] anchors file unreadable", needs=[BACK]); AF.write_text(content, encoding="utf-8")
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            accepted(f"unreadable file ({label}): the anchor wait is written", lambda: wait("a80", A1))
        check(f"unreadable file ({label}): …the wait is stored", mt(80).get("wait_kind") == "anchor" and mt(80).get("wait_anchor") == A1, mt(80))
        check(f"unreadable file ({label}): …and a stderr line says it was not judged", "anchor wait: a80 not judged" in err.getvalue(), err.getvalue())
    item(81, subject="[home] anchors file unreadable, create", needs=[BACK]); AF.write_text("{not json", encoding="utf-8")
    with contextlib.redirect_stderr(io.StringIO()) as err2:
        accepted("unreadable file: a create with an anchor wait is written too",
                 lambda: _wt_create._create(subject="[home] new anchor wait, file unreadable", description=DESC, project="projects/alpha", owner=FRONT, next="team-back: do it", needs=[BACK],
                                        wait_kind="anchor", wait_anchor=A1, wait_event="PR merged", ask_by=day(6), mover=BACK))
    check("unreadable file: …with its stderr line", "not judged" in err2.getvalue(), err2.getvalue())
    item(82, subject="[home] anchors file missing", needs=[BACK]); AF.unlink()
    refused("missing file: is an empty list, the anchor wait is refused", lambda: wait("a82", A1), "Refused", "anchors list", A1)
    check("missing file: …nothing was stored", mt(82).get("wait_kind") is None, mt(82))
    AF.write_text("{}", encoding="utf-8")
    item(83, subject="[home] wait_anchor is free text", needs=[BACK]); before83 = raw(83)
    for label, val in (("free text", "the merge of the release PR"), ("an unparseable URL", "https://example.invalid/not/an/anchor"), ("a bare word", "slackish")):
        try:
            wait("a83", val); check(f"no shape: {label} is refused", False)
        except Exception as e:
            msg = str(e)
            check(f"no shape: {label} is refused", "Refused" in msg, msg)
            check(f"no shape: …the message says the anchor must be a link the anchors tool accepts", "not an anchor shape the anchors tool accepts" in msg and "GitHub issue/PR" in msg, msg)
            check(f"no shape: …and advises no anchors(add=...) call", "add=[" not in msg and "anchors(project=" not in msg, msg)
    check("no shape: …nothing was stored", raw(83) == before83, mt(83))
    refused("no shape: a create with free text is refused the same way",
            lambda: _wt_create._create(subject="[home] new anchor wait, free text", description=DESC, project="projects/alpha", owner=FRONT, next="team-back: do it", needs=[BACK],
                                   wait_kind="anchor", wait_anchor="the release PR", wait_event="PR merged", ask_by=day(6), mover=BACK),
            "not an anchor shape the anchors tool accepts")
    anchors(projects_alpha=[])

    # ================================================================ other kinds are not judged
    anchors(projects_alpha=[])
    item(70, subject="[home] time wait", needs=[BACK])
    accepted("other kinds: a time wait is not judged", lambda: _update_svc._update("a70", sender=FRONT, wait_kind="time", hold=True, wake=day(3), mover=BACK))
    item(71, subject="[home] relay wait", needs=[BACK])
    accepted("other kinds: a relay wait is not judged", lambda: _update_svc._update("a71", sender=FRONT, wait_kind="relay", wait_event="the countersigned NDA", ask_by=day(6), mover=BACK))
    item(72, subject="[home] item wait", needs=[BACK]); item(73, subject="[home] the blocker")
    accepted("other kinds: an item wait is not judged", lambda: _update_svc._update("a72", sender=FRONT, wait_kind="item", after=["a73"], ask_by=day(6), mover=BACK))
    item(74, subject="[home] anchor wait standing on a scoped anchor, no wait_anchor", needs=[BACK])
    anchors(projects_alpha=[entry(A2, ["a74"])])
    accepted("other kinds: an anchor wait that names no wait_anchor (its anchor scoped to the item) is not judged", lambda: _update_svc._update("a74", sender=FRONT, wait_kind="anchor", wait_event="PR merged", ask_by=day(6), mover=BACK))

    print(f"\n{len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.exit(1 if fails else 0)


def part_anchor_work():
    """Scenario test for the router's `anchor-work` rule — fixture pages and notices, no live
store, no network, no server, no thin call.

A notice of kind anchor from an anchor that carries a `#mention=<text>` filter goes to the agent the page's lead names for the work, without
the thin call's judgment. On the same filtered anchor (`https://x.slack.com/archives/C0000000001#mention=release`, project
`projects/example-docs/website`) two notices (a1b2c4, a1b2c5) are replayed here in their logged shape.

Covers: pages.lead_text / lead_agents / cmd_registry (the registry's `lead_agents` of a sub-page: the agents of its page, top-level page or hub
that its lead names, whole names only, the `## ` sections below the lead left out); both notices pass to example-docs-builder by rule anchor-work
(code, not for Oliver), also a notice that names Oliver (no clamp); an identical repeat within an hour is dropped, another text or the same one an hour later is not; an unfiltered anchor, an anchor listed with and without a filter, a page whose lead names no agent, only the -main agent
or two agents other than -main, an anchor scoped to an item (goes to anchor-item), an anchor of another project, a work agent that is the sender, and a message notice fall through (no
anchor-work); an image-only notice on the filtered anchor is still held by `image`; the live act delivers the pass to the work agent (a front
agent with the mark, a background agent without) and rules the notice.

    tests/run-suite anchor_lookups        → exit 0 / 1"""
    import json, logging, os, pathlib, re, sys, time
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance, _stored_roles
    tmp = _scratch.mkdtemp(prefix="anchorwork-"); T = pathlib.Path(tmp)
    toml = _instance.apply(_instance.base_toml())
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml   # never the host's sala store
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/a", "fleet/a", "state/anchor-hub", "secrets", "touch", "repo", "brain/projects/example-docs", "brain/projects/other"): (T / d).mkdir(parents=True)
    NAMES = ("example-docs-main", "example-docs-builder", "example-docs-notes", "example-docs", "home-other")
    U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate(NAMES, 1)}
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a", "url": "", "seen": "x"} for n, u in U.items()}))
    (T / "store/next-id").write_text("10")
    (T / "store/a/1.json").write_text(json.dumps({"id": "1", "subject": "[home] release notes", "description": "- A thing\n- Lives here\n- Done when done", "status": "open", "updated": 1.0,
                                                  "metadata": {"owner": "example-docs-notes", "mover": "example-docs-notes", "project": "projects/example-docs/scoped"}}))
    SLACK = "https://x.slack.com/archives/C0000000001"
    OTHER = "https://x.slack.com/archives/C0000000002"
    (T / "store/anchors.json").write_text(json.dumps({
        "projects/example-docs/website": [{"url": SLACK + "#mention=release", "items": None, "added": 1, "by": "t"}],
        "projects/example-docs/plain": [{"url": OTHER, "items": None, "added": 1, "by": "t"}],                        # the lead names the work agent, the anchor has no filter
        "projects/example-docs/mixed": [{"url": SLACK + "#mention=release", "items": None, "added": 1, "by": "t"}, {"url": SLACK, "items": None, "added": 1, "by": "t"}],
        "projects/example-docs/nolead": [{"url": SLACK + "#mention=release", "items": None, "added": 1, "by": "t"}],
        "projects/example-docs/onlymain": [{"url": SLACK + "#mention=release", "items": None, "added": 1, "by": "t"}],
        "projects/example-docs/two": [{"url": SLACK + "#mention=release", "items": None, "added": 1, "by": "t"}],
        "projects/example-docs/scoped": [{"url": SLACK + "#mention=release", "items": ["a1"], "added": 1, "by": "t"}],      # a filtered anchor scoped to one item
        "projects/example-docs/news": [{"url": SLACK + "#mention=release", "items": None, "added": 1, "by": "t"}]}))

    def page(rel, front, body):
        q = T / "brain" / rel; q.parent.mkdir(parents=True, exist_ok=True); q.write_text("---\n" + front + "\n---\n\n" + body, encoding="utf-8")
    HUB = ("type: project\ntitle: Example Docs\ndisplay-name: example-docs\nagents:\n  example-docs-main: the owner's contact for the docs\n  example-docs-builder: builds the docs site on example.com\n"
           "  background:\n    example-docs-notes: drafts release notes\nstatus: active")
    page("projects/example-docs.md", HUB, "# Example Docs\n\nThe docs project.\n\n## Current state\n\nstate\n")
    SUB = "type: project\ntitle: {t}\nstatus: active"
    page("projects/example-docs/website.md", SUB.format(t="Website"),
         "# Website\n\nSub-page of [[projects/example-docs]]. A sub-page with no keeper of its own: `example-docs-main` keeps it; the work is done by the agent `example-docs-builder` (box-a).\n\n"
         "## Summary\n\nThe release-notes agent example-docs-notes is not part of this page's lead.\n")
    page("projects/example-docs/plain.md", SUB.format(t="Plain"), "# Plain\n\n`example-docs-main` keeps it; the work is done by `example-docs-builder`.\n")
    page("projects/example-docs/scoped.md", SUB.format(t="Scoped"), "# Scoped\n\n`example-docs-main` keeps it; the work is done by `example-docs-builder`.\n")
    page("projects/example-docs/mixed.md", SUB.format(t="Mixed"), "# Mixed\n\n`example-docs-main` keeps it; the work is done by `example-docs-builder`.\n")
    page("projects/example-docs/nolead.md", SUB.format(t="No lead"), "# No lead\n\nSub-page of the docs project, with nobody named.\n\n## Summary\n\nThe work is done by example-docs-builder (not in the lead).\n")
    page("projects/example-docs/onlymain.md", SUB.format(t="Only main"), "# Only main\n\n`example-docs-main` keeps it and does the work; example-docs-main-extra is no agent.\n")
    page("projects/example-docs/two.md", SUB.format(t="Two"), "# Two\n\n`example-docs-main` keeps it; the work is done by `example-docs-builder` and `example-docs-notes`.\n")
    page("projects/example-docs/news.md", SUB.format(t="News"), "# News\n\n`example-docs-main` keeps it; the work is done by the background agent `example-docs-notes`.\n")
    page("projects/other.md", "type: project\ntitle: Other\ndisplay-name: home-other\nstatus: active", "# Other\n\nNothing.\n")

    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:2500]}" if got is not None else ""))

    from stackshot.projects import pages as p
    p.cmd_registry(quiet=True)
    import _stored_roles
    _stored_roles.backfill(T / "store")          # the registry rows take their agents from the project record: this one lists what the pages above name
    p.cmd_registry(quiet=True)                   # published again: a lead's named agents are read against the agents the record lists
    from stackshot.anchors import anchors as a; from stackshot.router import router; from stackshot.router import router_live; from stackshot.router import routing

    # ---- 1. the registry's lead_agents
    reg = a.registry()
    la = lambda k: (reg.get(k) or {}).get("lead_agents")
    check("registry: the website's lead names example-docs-main and example-docs-builder, in the order it names them, and nothing from its Summary section",
          la("projects/example-docs/website") == ["example-docs-main", "example-docs-builder"], la("projects/example-docs/website"))
    check("registry: a lead that names nobody has no lead_agents; a longer name is not a match", la("projects/example-docs/nolead") is None and la("projects/example-docs/onlymain") == ["example-docs-main"],
          (la("projects/example-docs/nolead"), la("projects/example-docs/onlymain")))
    check("registry: the hub's own page (a lead that names no agent) has none", la("projects/example-docs") is None, la("projects/example-docs"))
    check("lead_agents: whole names only, case-insensitive, in order of appearance",
          p.lead_agents("Work by EXAMPLE-DOCS-BUILDER, then `a-b`; a-b-c is not it", ["a-b", "example-docs-builder", "zzz"]) == ["example-docs-builder", "a-b"], p.lead_agents("Work by EXAMPLE-DOCS-BUILDER, then `a-b`; a-b-c is not it", ["a-b", "example-docs-builder", "zzz"]))
    check("lead_text: no frontmatter and no `## ` section; an unreadable file is ''", p.lead_text(str(T / "brain/projects/example-docs/website.md")).startswith("\n# Website") and "Summary" not in p.lead_text(str(T / "brain/projects/example-docs/website.md"))
          and p.lead_text(str(T / "nope.md")) == "")

    # ---- 2. the rule on the notices as the routing log has them (a1b2c4, a1b2c5)
    cx = router.Context()
    ROOT = "projects/example-docs"
    def notice(i, key="projects/example-docs/website", text="x", who="Alex Example", ts=1792000001.49, anchor="slack:C0000000001", kind="anchor", **kw):
        return {"id": i, "ts": ts, "kind": kind, "to": U["example-docs"], "label": "Slack #announcement", "who": who, "text": text,
                "url": "https://x.slack.com/archives/C0000000001/p1792000000123456", "target": "project-wide", "pilot": True, "anchor": anchor, **kw}
    T_a = "Example library 2.0.0 has been released. 2.0.0 is the first major release in a year."
    T_b = "Example library 2.0.1 has been released. 2.0.1 is a bug-fix release."
    rule = lambda n, key="projects/example-docs/website", peers=(), c=None: router.code_rule(key, n, ROOT, c or cx, list(peers))
    for nid, txt in (("a1b2c4", T_a), ("a1b2c5", T_b)):
        ln = rule(notice(nid, text=txt))
        check(f"{nid}: passed to example-docs-builder by the code rule anchor-work",
              ln and (ln["source"], ln["rule"], ln["ruling"], ln["target"], ln["for_owner"], ln["id"], ln["key"], ln["project"]) == ("code", "anchor-work", "passed", "example-docs-builder", False, nid, "projects/example-docs/website", ROOT), ln)
        check(f"{nid}: the reason names the filter and the work agent", ln and "(release)" in ln["reason"] and "example-docs-builder" in ln["reason"], ln and ln["reason"])
    ln = rule(notice("f1", text="[for Oliver] 2.0.1 is out, needs: decision on the notes"))
    check("a notice that names Oliver passes to the work agent too (no clamp), the agent judges it", ln and (ln["rule"], ln["ruling"], ln["target"]) == ("anchor-work", "passed", "example-docs-builder"), ln)
    ln = rule(notice("f2", text=T_a, anchor="slack:C0000000001", target="for example-docs-main"))
    check("a target of `for <agent>` on the notice makes no difference to a filtered anchor", ln and ln["rule"] == "anchor-work" and ln["target"] == "example-docs-builder", ln)

    # repeat within an hour (as anchor-builder), a different text or an hour later is not a repeat
    first = notice("r1", text=T_a, ts=1000.0, ruling="passed")      # the earlier one reached the work agent: only then is a repeat of it dropped
    ln = rule(notice("r2", text=T_a, ts=1100.0), peers=[first])
    check("an identical repeat within an hour is dropped", ln and (ln["rule"], ln["ruling"], ln["target"]) == ("repeat", "dropped", "") and "r1" in ln["reason"], ln)
    ln = rule(notice("r3", text=T_b, ts=1100.0), peers=[first])
    check("another text on the same anchor is not a repeat", ln and ln["rule"] == "anchor-work", ln)
    ln = rule(notice("r4", text=T_a, ts=1000.0 + router.REPEAT_WINDOW + 5), peers=[first])
    check("the same text more than an hour later is not a repeat", ln and ln["rule"] == "anchor-work", ln)

    # ---- 3. falls through
    fell = lambda name, ln: check(name, ln is None or ln["rule"] != "anchor-work", ln)
    fell("an unfiltered anchor (its page's lead names the work agent) is not anchor-work", rule(notice("u1", key="projects/example-docs/plain", text=T_a, anchor="slack:C0000000002"), key="projects/example-docs/plain"))
    fell("an anchor listed once with a filter and once without is not a filtered one", rule(notice("u2", text=T_a), key="projects/example-docs/mixed"))
    ln = rule(notice("u13", text=T_a, target="for example-docs-notes"), key="projects/example-docs/scoped")
    check("a filtered anchor scoped to an item is not anchor-work: it goes to anchor-item and the item's owner", ln and (ln["rule"], ln["ruling"], ln["target"], ln["item"]) == ("anchor-item", "passed", "example-docs-notes", "a1"), ln)
    fell("a page whose lead names no agent falls through", rule(notice("u3", text=T_a), key="projects/example-docs/nolead"))
    fell("a page whose lead names only the -main agent falls through", rule(notice("u4", text=T_a), key="projects/example-docs/onlymain"))
    fell("a page whose lead names two agents other than -main falls through", rule(notice("u5", text=T_a), key="projects/example-docs/two"))
    fell("a notice whose anchor is not one the project lists (another project's channel) falls through", rule(notice("u6", text=T_a, anchor="slack:C0000000009")))
    fell("a notice from the page of another project (no anchors of its own) falls through", router.code_rule("projects/other", notice("u7", text=T_a), "projects/other", cx, []))
    fell("a work agent that sent the notice itself falls through", rule(notice("u8", text=T_a, who="example-docs-builder")))
    fell("a message notice is not anchor-work", rule(notice("u9", kind="message", text=T_a, anchor="")))
    fell("an anchor notice with no anchor id is not anchor-work", rule(notice("u10", text=T_a, anchor="")))
    ln = rule(notice("u11", text=T_a), key="projects/example-docs/news")
    check("a lead that names one background agent other than -main passes to it (front or background)", ln and (ln["rule"], ln["target"]) == ("anchor-work", "example-docs-notes"), ln)

    # an old registry with no lead_agents yet falls through
    old = router.Context(); old.reg = {k: {x: y for x, y in e.items() if x != "lead_agents"} for k, e in old.reg.items()}
    fell("a registry that has no lead_agents (not rebuilt yet) falls through to today's rules", rule(notice("u12", text=T_a), c=old))

    # ---- 4. an image-only notice on the filtered anchor stays with `image`: a person's is held for the page's background agent (a person's message is never archived), a bot's is archived
    ln = rule(notice("i1", text="[files: image.png]"))
    check("an image-only notice of a person on a filtered anchor is held for the page's background agent by image, never archived, never passed to the work agent", ln and (ln["rule"], ln["ruling"], ln["target"], ln.get("hold")) == ("image", "passed", "example-docs-notes", "person"), ln)
    ln = rule(notice("i2", text="[files: image.png]", bot=True))
    check("an image-only notice of a bot on a filtered anchor is archived by image, not passed", ln and (ln["rule"], ln["ruling"], ln["target"]) == ("image", "archived", ""), ln)

    # ---- 5. the live act delivers the pass to the work agent and rules the notice
    sent = []
    router_live._HOOKS["deliver"] = lambda target, text: (sent.append((target, text)), "delivered → " + target)[1]
    router_live._HOOKS["is_front"] = None
    def live(key, nid, txt, anchor="slack:C0000000001"):
        rec = routing.record(key, kind="anchor", to=U["example-docs"], label="Slack #announcement", who="Alex Example", text=txt, pilot=True, anchor=anchor,
                             url="https://x.slack.com/archives/C0000000001/p1792000000123456", target="project-wide")
        n = next(x for x in routing.read(key) if x["id"] == rec["id"] ) if isinstance(rec, dict) and rec.get("id") else routing.read(key)[-1]
        c = router.Context(); ln = router.code_rule(key, n, ROOT, c, [])
        return n, ln, router_live._act(n, key, ROOT, ln, c, {})
    n, ln, res = live("projects/example-docs/website", "l1", T_b)
    check("live: the filtered anchor's notice is delivered to example-docs-builder (a front agent: marked, as every delivery to one) and ruled passed by anchor-work",
          ln["rule"] == "anchor-work" and res.get("status") == "ruled" and sent and sent[-1][0] == "example-docs-builder" and res.get("marked") is True
          and [x for x in routing.read("projects/example-docs/website") if x["id"] == n["id"]][-1].get("ruling") == "passed", (ln, res, sent[-1:]))
    n, ln, res = live("projects/example-docs/news", "l2", T_b)
    check("live: a background work agent gets it unmarked", ln["rule"] == "anchor-work" and res.get("status") == "ruled" and sent[-1][0] == "example-docs-notes"
          and res.get("marked") is False, (ln, res, sent[-1:]))

    print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
    sys.exit(1 if fails else 0)


_parts.main(__file__, "anchor_lookups", [("anchor_counts", part_anchor_counts, []), ("anchor_roster", part_anchor_roster, []), ("anchor_wait_refusal", part_anchor_wait_refusal, []), ("anchor_work", part_anchor_work, [])])
