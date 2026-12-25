"""Scenario test for an agent scoped to one item: its mandate line ends "(scoped to one item)", or its record entry says `scoped: true`. No picker of a builder or a fallback agent takes it for another item;
it stays a background agent of the project, so its own item keeps it as mover. Fixture pages and items in a temporary store, no live store, no network, no message really sent.

    tests/run-suite scoped_agent     -> exit 0 / 1"""
import json, os, re, sys, pathlib, time, logging
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance, _stored_roles
tmp = _scratch.mkdtemp(prefix="scoped-"); T = pathlib.Path(tmp)
toml = _instance.apply(pathlib.Path(STACK, "stackshot.example.toml").read_text(encoding="utf-8"))
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "home/.claude/sessions").mkdir(parents=True)
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", HOME=str(T / "home"), STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store/a", "fleet/a", "state", "brain/projects"): (T / d).mkdir(parents=True)
# the scoped names sort before the builders: every alphabetical or page-order tie would go to them
MAIN, BYLINE, BYFLAG, CORE, SOLOMAIN, SOLO = "home-delta-main", "home-delta-aaa", "home-delta-bbb", "home-delta-core", "home-echo-main", "home-echo-aaa"
NAMES = (MAIN, BYLINE, BYFLAG, CORE, SOLOMAIN, SOLO)
U = {n: f"00000000-0000-4000-8000-{i:012d}" for i, n in enumerate(NAMES, 1)}
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
(T / "fleet/a/sessions.json").write_text(json.dumps({u: {"name": n, "machine": "a", "url": "", "seen": "x"} for n, u in U.items()}))
page = lambda **kw: {"title": "T", "name": "T", "org": "home", "tags": [], "type": "project", "session": "", "status": "active", "board": [], "board_open": 0, **kw}
LINE = "builds the core (scoped to one item)"
BACK = {BYLINE: LINE, BYFLAG: "builds the core", CORE: "builds the core"}
(T / "store/projects.json").write_text(json.dumps({"pages": {
    "projects/delta": page(title="Delta", name="Delta", agents={MAIN: "front", **BACK}, back_agents=dict(BACK)),
    "projects/echo": page(title="Echo", name="Echo", agents={SOLOMAIN: "front", SOLO: LINE}, back_agents={SOLO: LINE})}}))
_stored_roles.write(T / "store", {"projects/delta": {CORE: "builder"}, "projects/echo": {SOLO: "builder"}})      # echo: a scoped agent that was stored as the builder
record = T / "store/project-record.json"
doc = json.loads(record.read_text())
for e in doc["projects"].values():
    if BYFLAG in e["agents"]: e["agents"][BYFLAG]["scoped"] = True
record.write_text(json.dumps(doc))
(T / "store/next-id").write_text("40"); (T / "store/anchors.json").write_text("{}")
sys.path.insert(0, STACK); logging.disable(logging.INFO)
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:600]}" if got is not None else ""))

from stackshot.web import server  # noqa: F401  (installs the hooks)
from stackshot.anchors import anchors as _anc
from stackshot.projects import keeper as _kp, project_verbs as _verbs
from stackshot.projects import project_registry as _pr
from stackshot.router import router_live as _live
from stackshot.service import admission as _adm, handoff as _handoff, handoff_cold as _cold
from stackshot.waits import successor as _succ
from stackshot.fleet import client, sessions_registry as _fsr
_fsr._sessions_index = _handoff._sessions_index = _cold._sessions_index = lambda: {}
_handoff.handoff_pane = lambda who, idx=None: ""

reg = _anc.registry()
got = [n for _c, _o, n in _anc.background_ranked("projects/delta")]
check("the ranking of background agents leaves out both marks", got == [CORE], got)
check("admission's builders", _adm.builders("projects/delta") == [CORE], _adm.builders("projects/delta"))
a = _adm.admit("projects/delta", items={}, now=time.time(), write=False)
check("admission picks the unscoped builder", a.name == CORE, a)
check("the stored builder stands", _anc.builder_of("projects/delta") == [CORE], _anc.builder_of("projects/delta"))
check("a scoped agent stored as the builder is passed over", _anc.builder_of("projects/echo") == [], _anc.builder_of("projects/echo"))
check("a project with only a scoped agent has no builder", _anc.background_agent("projects/echo") == "" and _live.builder("projects/echo") == "", (_anc.background_agent("projects/echo"), _live.builder("projects/echo")))
check("the router's builder by wording", _live.builder("projects/delta", reg) == CORE, _live.builder("projects/delta", reg))
mapped = {n: {"mandate_line": m, **({"scoped": True} if n == BYFLAG else {})} for n, m in BACK.items()}
check("the keeper mark's successor", _kp.builder_in(mapped) == CORE, _kp.builder_in(mapped))
names = [n for n, _k in _succ.agents_of(reg["projects/delta"])]
check("the successor of an item", names == [MAIN, CORE], names)
cold = [r["name"] for r in _cold.handoff_agents("projects/delta")]
check("the cold call's candidates", cold == [CORE], cold)
back = sorted((reg["projects/delta"].get("back_agents") or {}))
check("a scoped agent stays a background agent of the project: its own item names it", back == [BYLINE, BYFLAG, CORE], back)

# the registry build reads the scoped names once for all its rows (anchors.scoped_held), with the same answer
class Counting(dict):
    reads = 0
    def values(self): Counting.reads += 1; return super().values()
held = Counting(reg); plain = _anc.scoped_agents(dict(reg))
with _anc.scoped_held(held):
    got = [_anc.scoped_agents(held) for _ in range(5)]
    other = _anc.scoped_agents({"": reg["projects/echo"]})
check("held, the rows are read once and every ask answers as before", Counting.reads == 1 and all(g == plain for g in got), (Counting.reads, got, plain))
check("another registry is still read for itself", other == {SOLO}, other)
_anc.scoped_agents(held)
check("after the block the rows are read again", Counting.reads == 2, Counting.reads)

# listing: a scoped agent never takes the builder role by default, and the record keeps the mark
for name, line, extra in (("home-echo-bbb", LINE, {}), ("home-echo-ccc", "builds it", {"scoped": True})):
    res = _verbs.agent_add("projects/echo", name, False, line, by="t", default_builder=True, mirror_now=False, pages={}, **extra)
    pid = next(p for p, e in _pr.entries().items() if name in (e.get("agents") or {}))
    entry = _pr.entries()[pid]["agents"][name]
    check(f"listing {name}: no default builder role", entry.get("role") != "builder", entry)
    check(f"listing {name}: the mark is kept as given", entry.get("scoped") == extra.get("scoped"), entry)
check("the listed scoped agents are no builder", _adm.builders("projects/echo") == [], _adm.builders("projects/echo"))

sent = []
client.post = lambda what, body, timeout=0: (sent.append(body), (200, {"note": "ok"}))[1]
rc = client.project_agent(["delta", "home-delta-x", "--role", "x", "--back", "--scoped", "--mandate", "builds", "--sender", "cse_e1"])
check("client.py post project-agent --scoped sends the mark", rc == 0 and sent and sent[0].get("scoped") is True, (rc, sent))

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.stdout.flush()
os._exit(1 if fails else 0)
