"""Scenario test for admission routing (waits/admission.py the rule, service/admission.py the reads and the stamp): every hand-over of an item to a project's builder goes to the builder with the FEWEST open
items from the first item on, the lead being one builder among equals. Fixture items in a temporary store, the pane registry and the agent-state snapshot replaced by dicts, no live store, no network, no message
really sent.

Every rule is a probe that returns whether the rule held on a fixture, run twice: as the code is (it must hold) and with that one rule reverted by a patch (it must fail), so a check that cannot fail is caught.

  1  the acceptance case: the lead holds one open item on an agent, a second builder holds none: a new item goes to the second builder at once (the pick, then a real create)
  2  the tie key (load, is_lead, last_assigned, index): equal load goes to the non-lead, then to the one handed an item longest ago, then to the project's own order
  3  load balance from the first item: three creates in a row go to three builders, never one filled
  4  a builder with no pane, an unreadable one (while a readable one exists), a front agent, the item's own mover and a tried builder are never picked; a skipped one comes back with its reason
  5  no builder readable: the pick is by load alone, and the hand-over's History says so (one line)
  6  capacity never limits spreading; when every builder is full request_spawn(gid, project, lead) is asked, and with it unavailable the least-loaded builder takes the item and the History says so
  7  [handoff.builder_by_page] stays a hard override, and a mover stored at a create does not follow a later change of the map
  8  the chosen mover is stored: the derived default reads the same before and after the load changes
  9  one builder: nothing stored; an item placed with nothing to say gets no admission History line; the skip line is cut at 240 characters
 10  the balancer's `tried` is admission's `tried`: an item moved off a builder never comes back to it
 11  the idle and orphan pickers, a job-gap or job-alert item and a step's builder take the admitted order
 12  the example config documents builder_capacity (default 3), the docs name the rule
 13  a sub-page with agents of its own keeps its builder: an item of the page above goes to that page's own builder, an item of the sub-page to the sub-page's; a page that lists no builder still takes a
     sub-page's; an explicit mover wins and a decision item stays with the person

    tests/run-suite admission     -> exit 0 / 1"""
import contextlib, json, os, re, sys, pathlib, time, logging
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _stored_roles
import _stored_roles
tmp = _scratch.mkdtemp(prefix="admission-"); T = pathlib.Path(tmp)
toml = _instance.apply(pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8"))
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
toml, n = re.subn(r'(?m)^transcripts = .*$', f'transcripts = ["{tmp}/transcripts"]', toml); assert n == 1
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
(T / "home/.claude/sessions").mkdir(parents=True)
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", HOME=str(T / "home"), STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state", "brain/projects"): (T / d).mkdir(parents=True)
MAIN, LEAD, AUX, NEW, SOLO, SOLOMAIN = "home-delta-main", "home-delta-core", "home-delta-screens", "home-delta-tools", "home-echo-core", "home-echo-main"
FOXMAIN, FOX, SIDEMAIN, SIDE, GOLFMAIN, CREW = "home-fox-main", "home-fox-core", "home-fox-side-main", "home-fox-aside", "home-golf-main", "home-golf-crew"      # SIDE sorts before FOX: it ranks first of the two
NAMES = (MAIN, LEAD, AUX, NEW, SOLO, SOLOMAIN, FOXMAIN, FOX, SIDEMAIN, SIDE, GOLFMAIN, CREW)
U = {n: f"00000000-0000-4000-8000-{i:012d}" for i, n in enumerate(NAMES, 1)}
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a", "url": "", "seen": "x"} for n, u in U.items()}))
page = lambda **kw: {"title": "T", "name": "T", "org": "home", "tags": [], "type": "project", "session": "", "status": "active", "board": [], "board_open": 0, **kw}
BACK = {LEAD: "builds the core", AUX: "builds the screens", NEW: "builds the tools"}
(T / "store/projects.json").write_text(json.dumps({"pages": {
    "projects/delta": page(title="Delta", name="Delta", agents={MAIN: "front", **BACK}, back_agents=dict(BACK)),
    "projects/delta/ui": page(title="Ui", name="Ui"),
    "projects/echo": page(title="Echo", name="Echo", agents={SOLOMAIN: "front", SOLO: "builds it"}, back_agents={SOLO: "builds it"}),
    "projects/fox": page(title="Fox", name="Fox", agents={FOXMAIN: "front", FOX: "builds it"}, back_agents={FOX: "builds it"}),
    "projects/fox/side": page(title="Side", name="Side", agents={SIDEMAIN: "front", SIDE: "builds the side"}, back_agents={SIDE: "builds the side"}),
    "projects/golf": page(title="Golf", name="Golf", agents={GOLFMAIN: "front"}),
    "projects/golf/crew": page(title="Crew", name="Crew", agents={CREW: "builds it"}, back_agents={CREW: "builds it"})}}))
_stored_roles.backfill((T / "store/projects.json").parent)
(T / "store/next-id").write_text("40"); (T / "store/anchors.json").write_text("{}")
sys.path.insert(0, STACK); logging.disable(logging.INFO)
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:600]}" if got is not None else ""))
now0 = float(int(time.time()))
def rd(g):
    g = str(g); g = g if not g[:1].isdigit() else "a" + g
    return json.loads((T / f"store/{g[0]}/{g[1:]}.json").read_text())

from stackshot.web import server
from stackshot.service import agents as _agents, admission as _adm, handoff as handoff_svc, telling, job_alert as _job_alert
from stackshot.service import audit_ticks as _ticks
from stackshot.service import item_read as _item_read
from stackshot.anchors import anchors as _anc
from stackshot.core import members as _members
from stackshot.core import config as _cfg
from stackshot.web import publish as _web_publish
from stackshot.web import page_debts as _web_page_debts
from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route, create as _wt_create
from stackshot.fleet import sessions_registry as _fsr
from stackshot.audit import agent_state as _AS
from stackshot.waits import admission as RULE, stall as ST
_web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
_web_page_debts._owing_note = lambda debtor: ""
telling.tell_woken = lambda *a, **k: None
_fsr._sessions_index = handoff_svc._sessions_index = lambda: {}
DESC = "- Goal: A thing\n- It lives here\n- Done when done"

panes = {}; dead = {}; states = {}                      # a name -> why it has no pane; a name -> "busy" | "idle" | absent (unknown)
handoff_svc.handoff_pane = lambda who, idx=None: dead.get(who, "")
def fake_state(who, now=None, snap=None, aliases=()):
    st = states.get(who, "idle")
    if st == "unknown": return _AS.AgentState("unknown", "the agent is not in the agent-state snapshot", "", 0.0, ())
    return _AS.AgentState(st, "", "turn" if st == "busy" else "idle", now0 - 60, ())
_AS.state_of = fake_state; _AS.snapshot = lambda: {}

def put(i, mover, project="projects/delta", **meta):
    """An open item on `mover` (it counts in his load)."""
    base = {"owner": U[MAIN], "project": project, "next": f"{mover}: do the thing", "state": "doing", "needs": [mover], "mover": mover}; base.update(meta)
    at = now0 - 90 * 60
    (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item {i}", "description": DESC, "status": "open", "updated": now0 - 120, "state_updated": at, "confirmed": now0 - 120,
                                                       "activity": at, "written_at": at, "written_by": mover, "metadata": base}))
_n = [100]
def clear():
    for f in (T / "store").glob("*/*.json"): f.unlink()
    p = _adm.path()
    if p.exists(): p.unlink()
    panes.clear(); dead.clear(); states.clear(); telling.FALLBACK_CACHE.clear(); _cfg.CFG.pop("handoff", None)
def load(**counts):
    """Reset the fixture and give each builder (by the name given as keyword: lead, aux, new) that many open items."""
    clear(); who = {"lead": LEAD, "aux": AUX, "new": NEW}
    for k, c in counts.items():
        for _ in range(c): _n[0] += 1; put(_n[0], who[k])
def pick(**kw):
    a = _adm.admit("projects/delta", now=now0 + 10, write=kw.pop("write", False), **kw); return a
def filed(project="projects/delta", sender=None, n=[0]):
    n[0] += 1
    snd = sender or (LEAD if project.endswith("delta") or "ui" in project else SOLO)
    r = _wt_create.stackshot_create(subject=f"[home] filed {n[0]} {time.time_ns()}", description=DESC, project=project, sender=snd, next=f"{snd}: look at it")
    assert r.startswith("created"), r
    d = rd(r.split()[1]); d["_gid"] = r.split()[1]; return d
def holder(it): return telling.holder(it)
def history(it): return " | ".join(str(x.get("text")) for x in ST.log_of(it["metadata"]))

@contextlib.contextmanager
def mutated(patches):
    saved = [(o, a, getattr(o, a)) for (o, a), _v in patches.items()]
    for (o, a), v in patches.items(): setattr(o, a, v)
    try: yield
    finally:
        for o, a, v in saved: setattr(o, a, v)
GOT = [None]
def rule(name, probe, patches):
    """`probe` holds as the code is, and fails with the rule reverted by `patches`."""
    try: ok = bool(probe())
    except Exception as e: ok = False; print(f"  {name}: probe raised {e!r}")
    check(name, ok, GOT[0] if not ok else None)
    try:
        with mutated(patches): reverted = bool(probe())
    except Exception: reverted = False
    check(name + " [the check can fail: it fails with the rule reverted]", not reverted)

RULE_PB = RULE.pick_builder
def _always_blind(*a, **k):
    p = RULE_PB(*a, **k); p.blind = True; return p

# ---- 1  the acceptance case
def acceptance():
    load(lead=1)
    a = pick()
    return a.name == AUX and holder(filed()) == AUX
rule("1 the lead holds one open item and the second builder none: a new item goes to the second builder", acceptance,
     {(RULE, "key"): lambda c: (c.index,)})
def acceptance_create():
    load(lead=1); it = filed(); return it["metadata"].get("mover") == AUX
rule("1 the create stores the second builder as the mover", acceptance_create, {(_adm, "place_new"): lambda meta, now=None: ""})

# ---- 2  the tie key
def tie_lead():
    load(); return pick().name == AUX
rule("2 equal load: the lead is picked last of equals", tie_lead, {(RULE, "key"): lambda c: (c.load, c.assigned_at, c.index)})
def tie_assigned():
    load(); _adm.stamp(AUX, now0 - 100); _adm.stamp(NEW, now0 - 500); GOT[0] = (pick(), _adm._stamps()); return pick().name == NEW
rule("2 equal load, neither the lead: the builder handed an item longest ago", tie_assigned, {(RULE, "key"): lambda c: (c.load, 1 if c.lead else 0, c.index)})
def tie_never():
    load(); _adm.stamp(AUX, now0 - 100); GOT[0] = (pick(), _adm._stamps()); return pick().name == NEW
rule("2 a builder never handed an item comes before one that was", tie_never, {(RULE, "key"): lambda c: (c.load, 1 if c.lead else 0, -c.assigned_at, c.index)})
def tie_index():
    load(); return pick().name == AUX
rule("2 then the project's own order", tie_index, {(RULE, "key"): lambda c: (c.load, 1 if c.lead else 0, c.assigned_at, -c.index)})
def load_first():
    load(aux=2, new=1, lead=3); return pick().name == NEW
rule("2 fewer open items beats everything else", load_first, {(RULE, "key"): lambda c: (1 if c.lead else 0, c.assigned_at, c.index)})

# ---- 3  spreading from the first item
def spread():
    load(); got = [holder(filed()) for _ in range(3)]
    return len(set(got)) == 3 and got[0] == AUX
rule("3 three creates in a row go to three builders", spread, {(_adm, "place_new"): lambda meta, now=None: ""})
def spread_unfilled():
    load(); got = [holder(filed()) for _ in range(6)]; GOT[0] = got
    return sorted(got.count(b) for b in (LEAD, AUX, NEW)) == [2, 2, 2]
rule("3 six creates leave two items on each builder", spread_unfilled, {(_adm, "stamp"): lambda *a, **k: None, (RULE, "key"): lambda c: (0, c.index)})

# ---- 4  who is never picked, and why
def nopane():
    load(); dead[AUX] = "no pane"; a = pick()
    return a.name == NEW and (AUX, "no pane") in a.skipped
rule("4 a builder with no pane is skipped, with its reason", nopane, {(handoff_svc, "handoff_pane"): lambda who, idx=None: ""})
def unreadable():
    load(); states[AUX] = "unknown"; a = pick()
    return a.name == NEW and any(n == AUX and RULE.UNREADABLE in why for n, why in a.skipped)
rule("4 a builder whose state is unreadable is skipped while another is readable", unreadable, {(RULE, "UNREADABLE"): "agent state unreadable", (_AS, "state_of"): lambda *a, **k: _AS.AgentState("idle", "", "idle", now0, ())})
def front():
    load()
    with mutated({(_adm, "_front"): lambda who, project: who == AUX}): a = pick()
    return a.name == NEW and not any(n == AUX for n, _w in a.skipped)
rule("4 a front agent is never picked", front, {(RULE, "pick_builder"): lambda cands, tried=(), cap=None, same=None: RULE.Pick(sorted(cands, key=RULE.key)[0].name)})
def frm_tried():
    load(); a = pick(frm=AUX, tried=(NEW,)); return a.name == LEAD
rule("4 the item's own mover and a tried builder are never picked", frm_tried, {(RULE, "pick_builder"): lambda cands, tried=(), cap=None, same=None: RULE.Pick(sorted(cands, key=RULE.key)[0].name)})
def nobody():
    load(); dead.update({LEAD: "x", AUX: "x", NEW: "x"}); a = pick(); return a.name == "" and len(a.skipped) == 3
rule("4 nobody usable: no name, every skip told", nobody, {(handoff_svc, "handoff_pane"): lambda who, idx=None: ""})
def skip_line():
    load(); dead[AUX] = "no pane"; it = filed(); return holder(it) == NEW and "skipped (no pane" in history(it) and AUX.split("-")[-1] in history(it)
rule("4 a skipped builder's reason is in the item's History line", skip_line, {(_adm.Admission, "line"): lambda self: ""})

# ---- 5  blind
def blind():
    load(lead=1); states.update({LEAD: "unknown", AUX: "unknown", NEW: "unknown"}); a = pick()
    return a.name in (AUX, NEW) and a.blind and not a.skipped
rule("5 no builder readable: the pick is by load alone (nobody skipped)", blind, {(RULE, "pick_builder"): lambda cands, tried=(), cap=None, same=None: RULE.Pick()})
def blind_line():
    load(lead=1); states.update({LEAD: "unknown", AUX: "unknown", NEW: "unknown"}); it = filed()
    return holder(it) == AUX and history(it).count("no builder's agent state readable: picked by load alone") == 1
rule("5 ... and the hand-over's History says so, once", blind_line, {(RULE, "BLIND_NOTE"): ""})
def not_blind():
    load(); states[AUX] = "unknown"; it = filed(); return "picked by load alone" not in history(it)
rule("5 a readable builder exists: no blind line", not_blind, {(RULE, "pick_builder"): _always_blind})

# ---- 6  capacity
def cap_spreads():
    load(lead=1); a = pick(); return a.name == AUX and not a.full
rule("6 capacity never limits spreading: a builder under capacity does not fill while another holds fewer", cap_spreads, {(RULE, "key"): lambda c: (c.load >= RULE.capacity(), c.index)})
def over_cap():
    load(lead=5, aux=4, new=4); a = pick(); return a.name == AUX and a.full
rule("6 every builder over capacity: the least-loaded still takes the item", over_cap, {(RULE, "pick_builder"): lambda cands, tried=(), cap=None, same=None: RULE.Pick()})
asked = []
def full():
    load(lead=3, aux=3, new=3); asked.clear()
    with mutated({(_adm, "request_spawn"): lambda gid, project, lead: (asked.append((gid, project, lead)), _adm.Spawn())[1]}):
        it = filed()
    return len(asked) == 1 and asked[0][1:] == ("projects/delta", LEAD) and "holds 3 open items or more" in history(it) and holder(it) == AUX
rule("6 every builder full: request_spawn(gid, project, lead) is asked; unavailable, the least-loaded takes the item and History says so", full, {(RULE, "capacity"): lambda: 10 ** 6})
def not_full():
    load(lead=3, aux=2, new=3); asked.clear()
    with mutated({(_adm, "request_spawn"): lambda gid, project, lead: (asked.append(1), _adm.Spawn())[1]}): it = filed()
    GOT[0] = (asked, history(it), holder(it)); return not asked and "open items or more" not in history(it)
rule("6 one builder under capacity: no spawn is asked", not_full, {(RULE, "capacity"): lambda: 1})
def cap_default():
    _cfg.CFG.pop("handoff", None); a = RULE.capacity(); _cfg.CFG["handoff"] = {"builder_capacity": "x"}; b = RULE.capacity(); _cfg.CFG["handoff"] = {"builder_capacity": 5}; c = RULE.capacity(); _cfg.CFG.pop("handoff", None)
    return (a, b, c) == (3, 3, 5)
rule("6 builder_capacity defaults to 3 and reads at use", cap_default, {(RULE, "DEFAULT_CAPACITY"): 9})

# ---- 7  the map
def mapped():
    load(lead=5); _cfg.CFG["handoff"] = {"builder_by_page": {"projects/delta/ui": LEAD}}; telling.FALLBACK_CACHE.clear()
    it = filed("projects/delta/ui"); return holder(it) == LEAD and it["metadata"].get("mover") == LEAD and "handed to" not in history(it)
rule("7 a page the map names goes to its builder whatever the load", mapped, {(_agents, "_page_builder"): lambda project: ""})
def stored_stays():
    load(lead=1); _cfg.CFG["handoff"] = {"builder_by_page": {"projects/delta/ui": NEW}}; telling.FALLBACK_CACHE.clear()
    it = filed(); g = it["_gid"]; GOT[0] = it["metadata"]; _cfg.CFG["handoff"] = {"builder_by_page": {"projects/delta": NEW}}; telling.FALLBACK_CACHE.clear()
    return holder(rd(g)) == AUX
rule("7 a mover stored at a create does not follow a later change of the map", stored_stays, {(_adm, "place_new"): lambda meta, now=None: ""})

# ---- 8  stored, not derived
def stored():
    load(lead=1); it = filed(); g = it["_gid"]
    for who in (AUX, AUX, AUX, NEW, NEW, NEW): _n[0] += 1; put(_n[0], who)
    telling.FALLBACK_CACHE.clear()
    return holder(rd(g)) == AUX
rule("8 the chosen mover is stored: the derived default cannot flip between reads", stored, {(_adm, "place_new"): lambda meta, now=None: ""})

# ---- 9  nothing to say
def single():
    clear(); it = filed("projects/echo"); return "mover" not in it["metadata"] or it["metadata"]["mover"] == SOLO and "handed to" not in history(it)
rule("9 a project with one builder: nothing to choose, nothing said", single, {(_adm, "builders"): lambda project: [SOLO, "home-echo-extra"]})
def quiet():
    load(lead=1); it = filed(); GOT[0] = (holder(it), history(it)); return holder(it) == AUX and "as the builder with the fewest" not in history(it)
rule("9 an item placed correctly gets no re-route History line", quiet, {(_adm.Admission, "line"): lambda self: "handed to x as the builder with the fewest open items: y"})
def cut():
    load(); dead.update({AUX: "z" * 400}); it = filed(); h = [x["text"] for x in ST.log_of(it["metadata"])]
    return h and all(len(x) <= 240 for x in h) and holder(it) == NEW
rule("9 the skip line is cut at 240 characters", cut, {(ST, "note"): lambda meta, now, text, keep=8, width=240: (meta.setdefault("stall", {"log": []})["log"].append({"at": now, "text": text}))})

# ---- 10  no ping-pong with the balancer
def tried():
    load(lead=1, aux=1); a = pick(frm=NEW, tried=(AUX,)); return a.name == LEAD
rule("10 a builder in the item's tried list is never picked back", tried, {(RULE, "pick_builder"): lambda cands, tried=(), cap=None, same=None: RULE.Pick(sorted(cands, key=RULE.key)[0].name)})

# ---- 11  the other sites
def order_site():
    load(lead=2, aux=1); GOT[0] = handoff_svc.handoff_background("projects/delta"); return handoff_svc.handoff_background("projects/delta")[:3] == [NEW, AUX, LEAD]
rule("11 the idle and orphan pickers read the admitted order", order_site, {(_adm, "order"): lambda project, names, items=None, now=None: list(names)})
def pick_for():
    load(lead=2); return _adm.pick_for("projects/delta", write=False) in (AUX, NEW) and _adm.pick_for("projects/echo", write=False) == SOLO
rule("11 a step or a job item names the admitted builder", pick_for, {(_adm, "admit"): lambda *a, **k: _adm.Admission()})
def stamp_file():
    load(); _adm.stamp(AUX, now0); d = json.loads(_adm.path().read_text()); return d["assigned"].get(AUX) == now0
rule("11 admission writes the assigned_at stamp", stamp_file, {(_adm, "_stamps"): lambda: {}, (_adm, "stamp"): lambda *a, **k: None})

# ---- 12  the shipped texts
ex = pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8")
check("12 the example config documents builder_capacity, commented, default 3", re.search(r"(?m)^# builder_capacity = 3\b", ex) is not None)
import _docs
cfgdoc = _docs.page("configuration-integrations")
check("12 the docs name the rule", "`handoff.builder_capacity`" in cfgdoc and "fewest open items" in cfgdoc and "fewest open items" in _docs.page("item-model"))

# ---- 13  a sub-page with agents of its own keeps its builder
def made(project, step, sender=FOXMAIN, n=[0], **kw):
    """A create on `project` by `sender`, no mover passed unless given, whose first step opens with `step` -> the stored item."""
    n[0] += 1
    r = _wt_create.stackshot_create(subject=f"[home] sub {n[0]} {time.time_ns()}", description=DESC, project=project, sender=sender, next=f"{step}: look at it", **kw)
    assert r.startswith("created"), r
    return rd(r.split()[1])
def busy(who, project):
    """`who` holds one open item, so by load alone another builder would be picked."""
    clear(); _n[0] += 1; put(_n[0], who, project=project)
HUB_WIDE = {(_anc, "own_listed"): lambda project, names: (names, "")}
def parent_own():
    busy(FOX, "projects/fox"); it = made("projects/fox", FOX); GOT[0] = (holder(it), it["metadata"].get("mover")); return holder(it) == FOX
rule("13 a front agent creates on its own project with no mover: the item goes to the project's builder, not a sub-page's", parent_own, HUB_WIDE)
def stranger_step():
    got = []
    for who in (SIDE, SOLO):
        busy(FOX, "projects/fox"); got.append(holder(made("projects/fox", who)))
    GOT[0] = got; return got == [FOX, FOX]
rule("13 a first step naming a session that is not on the project: still the project's builder", stranger_step, HUB_WIDE)
def sub_own():
    busy(SIDE, "projects/fox/side"); it = made("projects/fox/side", SIDE, sender=SIDEMAIN); GOT[0] = (holder(it), it["metadata"].get("mover")); return holder(it) == SIDE
rule("13 an item of the sub-page goes to the sub-page's builder, not the one of the page above", sub_own, HUB_WIDE)
def two_own():
    clear(); fox = {FOX: "builds it", AUX: "builds the screens"}; was = (T / "store/projects.json").read_text(); reg = json.loads(was)
    reg["pages"]["projects/fox"].update(agents={FOXMAIN: "front", **fox}, back_agents=fox); (T / "store/projects.json").write_text(json.dumps(reg))
    _stored_roles.backfill((T / "store/projects.json").parent)
    try:
        got = _adm.builders("projects/fox"); GOT[0] = got; return sorted(got) == sorted(fox)
    finally:
        (T / "store/projects.json").write_text(was)
        _stored_roles.backfill((T / "store/projects.json").parent)
rule("13 the load is spread over the project's own builders alone", two_own, HUB_WIDE)
clear()
check("13 a page that lists no builder still takes its sub-page's", _adm.builders("projects/golf") == [CREW], _adm.builders("projects/golf"))
busy(FOX, "projects/fox"); it = made("projects/fox", FOX, mover=SIDE)
check("13 an explicit mover wins", it["metadata"].get("mover") == SIDE and holder(it) == SIDE, it["metadata"])
clear(); it = made("projects/fox", FOX, needs=["decision"], ask="Decide: a or b · Recommend: yes · Stakes: none · By: no date", then=FOX)
check("13 a decision item goes to the person and stores no builder as its mover", it["metadata"].get("mover") != FOX and _item_read._model_of(it).mover == _members.first().name,
      (it["metadata"], _item_read._model_of(it).mover))

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.stdout.flush()
os._exit(1 if fails else 0)
