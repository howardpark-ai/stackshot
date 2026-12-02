"""Scenario test for the minute sync's own keeper marks (stackshot/projects/keeper_subpages.py `sync_marks`, called from project_registry._roles_sync): a sub-page only an `agent:` line keeps, whose
agent its project lists, is marked in the record by the sync; nothing else is. Fixture data in a throwaway state folder (locked, removed when the suite ends, pass or fail): no live store, no
network, no server process. The undo files go to a folder of the scratch too (XDG_DATA_HOME).

    tests/run-suite keeper_minute_marks        → exit 0 / 1"""
import hashlib, json, logging, os, pathlib, re, sys
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="keeperminute-"); T = pathlib.Path(tmp)
toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml   # never the host's sala store
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet", XDG_DATA_HOME=f"{tmp}/data"); os.environ.pop("STACKSHOT_URL", None)
os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
for d in ("store/a", "fleet/a", "state/cache", "brain/projects", "secrets", "data"): (T / d).mkdir(parents=True)
(T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"})); (T / "fleet/a/sessions.json").write_text("{}")
(T / "store/next-id").write_text("10"); (T / "store/anchors.json").write_text("{}")
BRAIN = T / "brain"
def page(rel, front):
    q = BRAIN / rel; q.parent.mkdir(parents=True, exist_ok=True); q.write_text("---\n" + front + "\n---\n\n# x\n", encoding="utf-8")

# forge lists forge-main and forge-builder, loft lists loft-main and loft-docs, old-one is retired.
# forge/plan and forge/runner name an agent of forge's own map (the sync marks them); forge/notes names loft-main (another project's agent), forge/old names a session no project lists,
# forge/held names forge-main but the record already marks it loft-docs (left alone), forge/plan/detail names forge-builder and sits under a sub-page (marked, held by the forge's entry),
# solo is a top-level page, old-one/sub sits under a retired project (left).
page("projects/forge.md", "type: project\ntitle: Forge\nagents:\n  forge-main: talks\n  background:\n    forge-builder: builds and merges\nstatus: active")
page("projects/forge/plan.md", "type: note\ntitle: Forge plan\nagent: forge-main")
page("projects/forge/plan/detail.md", "type: note\ntitle: Forge plan detail\nagent: forge-builder")
page("projects/forge/runner.md", "type: note\ntitle: Forge runner\nagent: forge-builder")
page("projects/forge/notes.md", "type: note\ntitle: Forge notes\nagent: loft-main")
page("projects/forge/old.md", "type: note\ntitle: Forge old\nagent: gone-session")
page("projects/forge/held.md", "type: note\ntitle: Forge held\nagent: forge-main")
page("projects/loft.md", "type: project\ntitle: Loft\nagents:\n  loft-main: talks\n  loft-docs: keeps the docs\nstatus: active")
page("projects/solo.md", "type: note\ntitle: Solo\nagent: loft-main")
page("projects/old-one.md", "type: project\ntitle: Old one\nagents:\n  old-one-main: talks\nstatus: archived")
page("projects/old-one/sub.md", "type: note\ntitle: Old sub\nagent: old-one-main")

sys.path.insert(0, STACK); logging.disable(logging.INFO)
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))
REC = T / "store/project-record.json"
from stackshot.projects import pages as p; from stackshot.projects import projects as prj; from stackshot.projects import project_registry as pr
from stackshot.projects import keeper_subpages as ks

p.cmd_registry(quiet=True)
ids = {k: e["id"] for k, e in json.loads((T / "store/projects.json").read_text())["pages"].items()}
def agent(front, mandate, **kw): return {"front": front, "mandate_line": mandate, **kw}
def write_record(entries):
    d = json.loads(REC.read_text()) if REC.exists() else {}
    d.update({"projects": entries, "projects_schema": 1}); REC.write_text(json.dumps(d, indent=1) + "\n", encoding="utf-8"); pr._CACHE["sig"] = None
def entry(key, **kw): return {"page": key, "status": "active", **kw}
def R(): return prj.registry()
def src(rg, k): return (rg[k].get("keeper_agent"), rg[k].get("keeper_source"))
def undo_files():
    base = T / "data"
    return sorted(str(q.relative_to(base)) for q in base.rglob("*") if q.is_file())

F, LO, OLD = (ids[f"projects/{k}"] for k in ("forge", "loft", "old-one"))
write_record({
    F: entry("projects/forge", agents={"forge-main": agent(True, "talks"), "forge-builder": agent(False, "builds and merges")}, page_keepers={"projects/forge/held": "loft-docs"}),
    LO: entry("projects/loft", agents={"loft-main": agent(True, "talks"), "loft-docs": agent(True, "keeps the docs")}),
    OLD: entry("projects/old-one", status="archived", agents={"old-one-main": agent(True, "talks")}),
})
MARKED = {"projects/forge/plan": "forge-main", "projects/forge/plan/detail": "forge-builder", "projects/forge/runner": "forge-builder"}
LEFT = {"projects/forge/notes": "loft-main", "projects/forge/old": "gone-session", "projects/solo": "loft-main", "projects/old-one/sub": None}

rg0 = R()
check("start: the three own-map pages read legacy (an `agent:` line keeps them)", all(src(rg0, k) == (a, "legacy") for k, a in MARKED.items()), {k: src(rg0, k) for k in MARKED})
check("start: the held page is marked loft-docs already, the others the sync must not take read legacy or nothing",
      src(rg0, "projects/forge/held") == ("loft-docs", "mark") and all(src(rg0, k)[1] in ("legacy", "") for k in LEFT), {k: src(rg0, k) for k in (*LEFT, "projects/forge/held")})
LEG0 = sorted(k for k, v in rg0.items() if v.get("keeper_source") == "legacy")

# ---- 1. what the sync marks
rec0 = REC.read_bytes()
got = ks.sync_marks()
rg1 = R()
check("the sync reports the three own-map sub-pages it marked", sorted(got) == sorted(MARKED), got)
check("each is marked by its project's entry (page_keepers) with the agent its `agent:` line names, keeper_source mark, the same session and role as before",
      all(src(rg1, k) == (a, "mark") and (rg1[k]["session"], rg1[k]["role"]) == (rg0[k]["session"], rg0[k]["role"]) for k, a in MARKED.items()), {k: (src(rg1, k), rg1[k]["session"], rg1[k]["role"]) for k in MARKED})
marks = json.loads(REC.read_text())["projects"][F]["page_keepers"]
check("the record holds exactly the three new marks beside the one that was there", marks == {**MARKED, "projects/forge/held": "loft-docs"}, marks)
check("the legacy gauge falls by exactly the three pages", sorted(k for k, v in rg1.items() if v.get("keeper_source") == "legacy") == [k for k in LEG0 if k not in MARKED])
check("one undo file was kept for the write", len(undo_files()) >= 1, undo_files())
check("no page file was touched (the record only)", all("agent:" in (BRAIN / f"{k}.md").read_text() for k in MARKED))

# ---- 2. the second run changes nothing
rec1 = REC.read_bytes(); u1 = undo_files()
again = ks.sync_marks()
check("a second run marks nothing", again == [], again)
check("a second run writes not a byte of the record and keeps no second undo file", REC.read_bytes() == rec1 and undo_files() == u1)
check("the record changed on the first run", rec1 != rec0)

# ---- 3. what the sync leaves alone
rg2 = R()
check("a page that already has a mark keeps its own (forge/held stays loft-docs, though its `agent:` line says forge-main)", src(rg2, "projects/forge/held") == ("loft-docs", "mark"), src(rg2, "projects/forge/held"))
check("an agent another project lists, an agent no project lists, a top-level page and a page under a retired project are left as they were",
      all(rg2[k] == rg0[k] for k in LEFT), {k: (src(rg2, k), src(rg0, k)) for k in LEFT})
check("the left pages carry no mark in the record", not set(LEFT) & set(json.loads(REC.read_text())["projects"][F].get("page_keepers", {})) and "page_keepers" not in json.loads(REC.read_text())["projects"][OLD])

# ---- 4. the sync's own call (the roles build runs it), and a page added later
write_record({**json.loads(REC.read_text())["projects"]})
page("projects/loft/later.md", "type: note\ntitle: Loft later\nagent: loft-docs")
page("projects/loft/unknown.md", "type: note\ntitle: Loft unknown\nagent: nobody-lists-me")
p.cmd_registry(quiet=True); pr._CACHE["sig"] = None
rg3 = R()
check("a page added later reads legacy until the roles build runs", src(rg3, "projects/loft/later") == ("loft-docs", "legacy"), src(rg3, "projects/loft/later"))
pr._roles_sync(rows_of=lambda: None)
rg4 = R()
check("the roles build (project_registry._roles_sync) marks it", src(rg4, "projects/loft/later") == ("loft-docs", "mark"), src(rg4, "projects/loft/later"))
check("and leaves the one whose agent no project lists", src(rg4, "projects/loft/unknown") == ("nobody-lists-me", "legacy") and "projects/loft/unknown" not in json.loads(REC.read_text())["projects"][LO].get("page_keepers", {}), src(rg4, "projects/loft/unknown"))
rec4 = REC.read_bytes()
pr._roles_sync(rows_of=lambda: None)
check("a second roles build writes nothing to the record", REC.read_bytes() == rec4)

# ---- 5. a failing step never stops the roles build
real = ks.sync_marks
ks.sync_marks = lambda **kw: (_ for _ in ()).throw(RuntimeError("boom"))
try:
    pr._roles_sync(rows_of=lambda: None); built = True
except Exception as e:  # noqa: BLE001
    built = False
finally:
    ks.sync_marks = real
check("a sync_marks that raises is caught: the roles build goes on", built)

if fails: print(f"FAILED: keeper minute marks scenario, {len(ran)} checks, {len(fails)} failed"); sys.exit(1)
print(f"ok: keeper minute marks scenario, {len(ran)} checks")
