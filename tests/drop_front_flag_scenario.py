"""Scenario test for tools/drop_front_flag.py, the tool that drops the `front` flag from the agents of a board's project record — fixture data, a temporary config and store, no live record, no network, no server.

Covers: a dry run (the default) lists per project and agent whether `front` would go, totals, and writes nothing (the file's bytes are the same); --apply drops only `front`, changes no other field of any agent or
project, writes an undo copy beside the record first, and prints what it read back; a second apply is a no-op that says so; a record with no `front` anywhere is a no-op; the refusals (an agent with flag true and no role, a role
the record does not know, a role/flag conflict, an unparseable record) exit nonzero, list the agents, and write nothing, backup included; the equivalence check (agent_is_front answers the same
before and after) trips on a forced mutant, in a dry run and in an apply (nothing written); the read-back catches a changed field and names the undo copy; the tool's own file and test names carry no word the release feeder holds.

    tests/run-suite drop_front_flag        → exit 0 / 1"""
import contextlib, copy, io, json, os, pathlib, re, sys
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch, _instance
tmp = _scratch.mkdtemp(prefix="dropfront-"); T = pathlib.Path(tmp)
toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
for d in ("store", "state", "brain", "secrets", "fleet"): (T / d).mkdir(parents=True, exist_ok=True)
sys.path.insert(0, STACK)
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))

from stackshot.projects import project_registry as pr
from stackshot.tools import drop_front_flag as D

REC = T / "store/project-record.json"
A, B, C = ("prj" + "_" + h for h in ("0000000a", "0000000b", "0000000c"))
def agents_mixed():
    return {"home-a-main": {"front": True, "role": "front", "mandate_line": "talks"},          # front role with its flag
            "home-a-voice": {"role": "front", "mandate_line": "talks too"},                   # front role, no flag (already dropped)
            "home-a-build": {"front": False, "role": "builder", "mandate_line": "builds"},
            "home-a-lead": {"front": False, "role": "lead", "mandate_line": "leads", "by": "x"}}
def doc(agents_a=None, extra_projects=True):
    ents = {A: {"name": "home-a", "title": "Alpha", "agents": agents_a if agents_a is not None else agents_mixed(), "former_names": ["old-a"]}}
    if extra_projects:
        ents[B] = {"name": "home-b", "status": "archived", "agents": {"home-b-main": {"front": True, "role": "front", "mandate_line": "b"}, "home-b-eng": {"front": False, "role": "builder", "mandate_line": "e"}}}
        ents[C] = {"name": "home-c", "title": "no agents"}
    return {"schema": 1, "ids": {A: "projects/a", B: "projects/b", C: "projects/c"}, "pending_agents": {}, "projects_schema": 1, "projects": ents}
def put(d):
    REC.write_text(d if isinstance(d, str) else json.dumps(d, indent=1, sort_keys=True) + "\n", encoding="utf-8")
def undo_files(): return sorted(p.name for p in REC.parent.iterdir() if p.name != REC.name)
def clean():
    for p in REC.parent.iterdir(): p.unlink()
def run(*argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        try: rc = D.main(list(argv))
        except SystemExit as e: rc = e.code if isinstance(e.code, int) else 1
    return rc, out.getvalue()
def sides(ents): return {(i, n): pr.agent_is_front(a) for i, e in ents.items() for n, a in (e.get("agents") or {}).items()}
def load(): return json.loads(REC.read_text(encoding="utf-8"))
def fronts(d): return [(i, n) for i, e in d["projects"].items() for n, a in (e.get("agents") or {}).items() if "front" in a]

# ---- 1. names the release feeder holds
for p in ("stackshot/tools/drop_front_flag.py", "tests/drop_front_flag_scenario.py"):
    check("1: no held word in the new path " + p, not re.search(r"migrat|backfill|schema|_pass|_repair|restore_", p), p)

# ---- 2. a dry run writes nothing and says what would go
put(doc()); before = REC.read_bytes()
rc, out = run()
check("2: dry run exits 0", rc == 0, (rc, out))
check("2: dry run leaves the file's bytes as they were", REC.read_bytes() == before)
check("2: dry run writes no other file", undo_files() == [], undo_files())
check("2: dry run lists the agents that hold the flag and the totals", "home-a-main" in out and "drop" in out and "hold front (dropped): 5" in out and "already without: 1" in out, out)
check("2: dry run says nothing was written", "dry run" in out.lower() and "--apply" in out, out)

# ---- 3. apply drops only `front`
pre = load(); rc, out = run("--apply")
post = load()
check("3: apply exits 0", rc == 0, (rc, out))
check("3: no agent holds front after", fronts(post) == [], fronts(post))
want = copy.deepcopy(pre)
for e in want["projects"].values():
    for a in (e.get("agents") or {}).values(): a.pop("front", None)
check("3: every other field of every project and agent is unchanged", post["projects"] == want["projects"] and post["ids"] == pre["ids"], post)
check("3: the record parses", bool(pr.parse(post)))
check("3: an undo copy sits beside the record, and holds the pre-image bytes", len(undo_files()) == 1 and (REC.parent / undo_files()[0]).read_bytes() == before, undo_files())
check("3: agent order inside the map is kept", list(post["projects"][A]["agents"]) == list(pre["projects"][A]["agents"]))
check("3: apply prints what it verified", "read back" in out.lower() and "equivalen" in out.lower(), out)
check("3: no agent changed its side", sides(pr.parse(pre)) == sides(pr.parse(post)))

# ---- 4. a second apply is a no-op
snap = REC.read_bytes(); n_undo = len(undo_files())
rc, out = run("--apply")
check("4: second apply exits 0 and says nothing to do", rc == 0 and "nothing to do" in out.lower(), (rc, out))
check("4: second apply writes nothing and makes no new undo copy", REC.read_bytes() == snap and len(undo_files()) == n_undo)
rc, out = run()
check("4: a dry run of a record with no front is a no-op too", rc == 0 and "nothing to do" in out.lower(), (rc, out))

# ---- 5. refusals write nothing
def refusal(name, content, needle, *flags):
    clean(); put(content); b = REC.read_bytes()
    rc, out = run(*flags)
    check(f"5: {name}: exits nonzero", rc not in (0, None), (rc, out))
    check(f"5: {name}: names the problem", needle in out, out)
    check(f"5: {name}: the record is as it was and no undo copy exists", REC.read_bytes() == b and undo_files() == [], undo_files())
d = doc(); d["projects"][A]["agents"]["home-a-flagonly"] = {"front": True, "mandate_line": "flag true, no role"}
refusal("an agent with flag true and no role (apply)", d, "home-a-flagonly", "--apply")
refusal("an agent with flag true and no role (dry run)", d, "home-a-flagonly")
d = doc(); d["projects"][A]["agents"]["home-a-flagonly"] = {"front": True, "mandate_line": "flag, no role"}; d["projects"][B]["agents"]["home-b-flagonly"] = {"front": True, "mandate_line": "flag, no role"}
clean(); put(d); rc, out = run("--apply")
check("5: every agent with flag true and no role is listed, not only the first", "home-a-flagonly" in out and "home-b-flagonly" in out, out)
_pe = pr.parse(d); _eq = D.equivalence(_pe, D.drop_front(_pe))
check("5: the equivalence check compares the old rule with the new: a flag true with no role read front before the drop and reads background after, so it is reported", len(_eq) == 2 and all("read as front True" in x for x in _eq) and D.flag_read({"front": True}) and not pr.agent_is_front({"front": True}), _eq)
check("5: ... and the equivalence of an agent with a role, or with no role and no flag true, holds", D.equivalence(pr.parse(doc()), D.drop_front(pr.parse(doc()))) == [] and D.flag_read({"front": False}) is False and D.flag_read({"role": "front", "front": True}) is True and D.flag_read({"role": "builder", "front": True}) is False)
check("5: the refusal of a flag true with no role holds on its own: role_problems names it whatever the equivalence says", len(D.role_problems(d)) == 2 and all("no role stored" in x for x in D.role_problems(d)), D.role_problems(d))
# an agent with no role: flag false is just dropped, no flag at all is left as it is
d = doc(); d["projects"][A]["agents"]["home-a-norole"] = {"front": False, "mandate_line": "no role"}; d["projects"][B]["agents"]["home-b-none"] = {"mandate_line": "neither"}
clean(); put(d); rc, out = run("--apply"); post = load()
check("5: an agent with no role and flag false: apply exits 0 and drops the flag, no role invented", rc == 0 and post["projects"][A]["agents"]["home-a-norole"] == {"mandate_line": "no role"} and post["projects"][B]["agents"]["home-b-none"] == {"mandate_line": "neither"}, (rc, out, post["projects"][A]["agents"]))
check("5: ... and it is a background agent before and after", sides(pr.parse(d)) == sides(pr.parse(post)) and not pr.agent_is_front(post["projects"][A]["agents"]["home-a-norole"]))
d = doc(); d["projects"][A]["agents"]["home-a-build"]["front"] = True
refusal("a role/flag conflict", d, "home-a-build", "--apply")
d = doc(); d["projects"][A]["agents"]["home-a-main"]["role"] = "main"
refusal("a role the record does not know", d, "home-a-main", "--apply")
refusal("an unparseable record", "{not json", "parse", "--apply")
refusal("a record that is not an object", "[1, 2]", "parse", "--apply")
d = doc(); d["projects"]["not-an-id"] = {"name": "x"}
refusal("a record the registry refuses", d, "not-an-id", "--apply")

# ---- 5b. --undo-dir: a missing directory is made, the default copy's place is said
import shutil
UD = pathlib.Path(_scratch.mkdtemp(prefix="dffundo-")) / "deep" / "undo"
try:
    clean(); put(doc()); b = REC.read_bytes()
    rc, out = run("--apply", "--undo-dir", str(UD))
    check("5b: a missing --undo-dir is made and holds the undo copy", rc == 0 and UD.is_dir() and len(list(UD.iterdir())) == 1 and next(UD.iterdir()).read_bytes() == b and undo_files() == [], (rc, out))
    clean(); put(doc())
    rc, out = run("--apply")
    check("5b: the default undo copy's place is named in the output (the store's git checkout, `add -A`)", rc == 0 and "add -A" in out and "--undo-dir" in out, out)
    hp = io.StringIO()
    with contextlib.redirect_stdout(hp):
        try: D.main(["--help"])
        except SystemExit: pass
    check("5b: --help says the default copy lands beside the record, in the store's git checkout, and advises --undo-dir outside it", "beside the record" in " ".join(hp.getvalue().split()) and "add -A" in hp.getvalue() and "outside the store" in " ".join(hp.getvalue().split()), hp.getvalue())
finally:
    shutil.rmtree(UD.parent.parent, ignore_errors=True)

# ---- 6. a missing record is a no-op
clean(); rc, out = run("--apply")
check("6: no record file: exit 0, nothing written", rc == 0 and not REC.exists() and "no record" in out.lower(), (rc, out))

# ---- 7. the equivalence check trips on a forced mutant
real = D.drop_front
def mutant(ents):
    out = real(ents)
    out[A]["agents"]["home-a-build"]["role"] = "front"      # the drop changes a side
    return out
D.drop_front = mutant
try:
    clean(); put(doc()); b = REC.read_bytes()
    rc, out = run("--apply")
    check("7: apply refuses when the drop changes a side", rc not in (0, None) and "home-a-build" in out, (rc, out))
    check("7: ... and writes nothing", REC.read_bytes() == b and undo_files() == [], undo_files())
    rc, out = run()
    check("7: a dry run reports it as a failure", rc not in (0, None) and "home-a-build" in out and REC.read_bytes() == b, (rc, out))
finally:
    D.drop_front = real

# ---- 8. the read-back catches a changed field and names the undo copy
import stackshot.projects.projects as prj
real_write = prj._write
def bad_write(d):
    d = copy.deepcopy(d)
    d["extra"]["projects"][A]["title"] = "Changed"
    real_write(d)
prj._write = bad_write
try:
    clean(); put(doc()); b = REC.read_bytes()
    rc, out = run("--apply")
    check("8: a changed field fails the read-back: exit nonzero", rc not in (0, None) and "read-back failed" in out.lower(), (rc, out))
    ups = undo_files()
    check("8: the undo copy holds the original and the output names it", len(ups) == 1 and (REC.parent / ups[0]).read_bytes() == b and ups[0] in out, (ups, out))
    check("8: the output says how to put it back", re.search(r"\bcp\b", out) is not None, out)
finally:
    prj._write = real_write

# ---- 9. a front flag that is still there after the write fails the read-back
def keep_front_write(d):
    d = copy.deepcopy(d)
    d["extra"]["projects"][A]["agents"]["home-a-main"]["front"] = True
    real_write(d)
prj._write = keep_front_write
try:
    clean(); put(doc())
    rc, out = run("--apply")
    check("9: a flag left behind fails the read-back", rc not in (0, None) and "read-back failed" in out.lower(), (rc, out))
finally:
    prj._write = real_write

# ---- 10. other top-level fields and pending agents survive
d = doc(); d["marks"] = {A: {"scope": "team"}}; d["pending_agents"] = {A: {"home-a-new": {"front": True, "role": "front", "mandate_line": "p"}}}; d["board"] = {"front": "home-a-main"}
clean(); put(d); rc, out = run("--apply"); post = load()
check("10: apply exits 0", rc == 0, (rc, out))
check("10: marks, board and pending agents are as they were", post.get("marks") == d["marks"] and post.get("board") == d["board"] and post.get("pending_agents") == d["pending_agents"], post)
check("10: the output says the pending agents were left alone", "pending" in out.lower(), out)

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.stdout.flush()
os._exit(1 if fails else 0)
