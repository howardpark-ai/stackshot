"""Scenario test for `project.py set-page` (project_verbs.set_page, tools/project.py): point an EXISTING project's entry at a page key. Fixture data in a scratch folder that holds a throwaway git
repository (the store is a folder inside it, as the board's data repository has it); the page store is the plain markdown folder of the scratch config: no live record, no network, no server process,
HOME and git's own config pointed into the scratch folder.

Covers: a project with no page gets the pointer (by name, by id) and the id row, and nothing else in the record changes; a dry run shows the change and writes nothing (record bytes, undo folder);
the page is neither made nor touched (the brain folder is the same before and after); the same key again changes nothing; `mirror` finds the page afterwards (state none before, written after);
another page already there is a 409 until --replace, which keeps the old key as a former key; every refusal (empty key, link, a key outside the page dirs, a key below a page, a sub-page named as the
project, no such project, a page another project has, a former page of another project, an id row another id holds) with the record unchanged; the undo file takes the change back
(`restore --undo`), and `restore` from the git revision before it puts the entry back without a page; the CLI in a subprocess on a COPY of the store (--store, --state): a dry run, the apply, --help; and
that nothing outside the scratch folder was read or written.

    tests/run-suite project_set_page        -> exit 0 / 1"""
import json, logging, os, pathlib, re, shutil, subprocess, sys
SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
import _scratch
tmp = _scratch.mkdtemp(prefix="prjsetpage-"); T = pathlib.Path(tmp)
import _instance
toml = _instance.apply(_instance.base_toml())
toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml
for key, val in (("repo", f"{tmp}/repo"), ("store", f"{tmp}/repo/board-data"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                 ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
    toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
(T / "stackshot.toml").write_text(toml, encoding="utf-8")
HOME = T / "home"; HOME.mkdir()
os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", HOME=str(HOME), GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1",
                  GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.invalid", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.invalid")
for k in ("XDG_DATA_HOME", "XDG_STATE_HOME", "XDG_CONFIG_HOME", "STACKSHOT_URL", "CLAUDE_CODE_SESSION_ID"):
    os.environ.pop(k, None)
for d in ("repo/board-data", "state", "brain/projects", "brain/ops", "secrets", "runs"):
    (T / d).mkdir(parents=True)
(T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
sys.path.insert(0, STACK); logging.disable(logging.INFO)
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))

from stackshot.core import config as cfg
from stackshot.projects import projects as prj, project_registry as pr, project_verbs as pv
from stackshot.router import page_debt
REPO = T / "repo"; REC = REPO / "board-data" / "project-record.json"; BRAIN = T / "brain"
check("setup: the record and the lock are inside the scratch folder (never the live board)", str(prj.record_path()) == str(REC) and str(cfg.state("project-record.lock")).startswith(tmp), (prj.record_path(), cfg.state("project-record.lock")))

def git(*args):
    r = subprocess.run(["git", "-C", str(REPO), *args], capture_output=True, text=True, env=dict(os.environ))
    assert r.returncode == 0, (args, r.stderr)
    return r.stdout.strip()
git("init", "-q", "-b", "main")
def pid(n): return "prj_" + format(n, "08x")   # built at run time: no id-shaped literal sits in this file
A, B, C, S, Q = (pid(0xb00 + n) for n in range(1, 6))
def ent(name, page=None, **more):
    e = {"name": name, "title": name.title(), "type": "project", "scope": "home", "status": "active", "hub": "", "former_keys": [], "former_names": [], "made": {"at": "2026-11-07T17:13:52Z", "by": "migration", "how": "migrated"}}
    if page: e["page"] = page
    e.update(more); return e
def put(ents, ids, commit=None):
    d = {"schema": 1, "ids": ids, "pending_agents": {}, "marks": {}, "extra": {pr.SECTION: ents, pr.VERSION: pr.SCHEMA}}
    prj._write(d)
    if commit:
        git("add", "-A"); git("commit", "-q", "-m", commit)
        return git("rev-parse", "HEAD")
def rec(): return json.loads(REC.read_text(encoding="utf-8"))
def ents_now(): return rec().get("projects", {})
def e_of(p): return ents_now()[p]
def page(rel, name):
    q = BRAIN / (rel + ".md"); q.parent.mkdir(parents=True, exist_ok=True)
    q.write_text(f"---\ntype: project\ntitle: {name.title()}\nstatus: active\n---\n\n# {name}\n", encoding="utf-8")
def tree():
    return {str(p.relative_to(BRAIN)): p.read_bytes() for p in sorted(BRAIN.rglob("*")) if p.is_file()}

# the fixture: alpha has a page, beta has none, gamma has a page and a former one; a sub-page row of alpha; the page projects/spare exists and nobody points at it
page("projects/alpha", "home-alpha"); page("projects/spare", "home-beta"); page("projects/gamma", "home-gamma"); page("ops/beta-notes", "home-beta"); page("projects/alpha/sub", "sub")
R1 = put({A: ent("home-alpha", "projects/alpha"), B: ent("home-beta"), C: ent("home-gamma", "projects/gamma", former_keys=["projects/gamma-old"]), Q: ent("home-quill")},
         {A: "projects/alpha", C: "projects/gamma", S: "projects/alpha/sub", Q: "projects/reserved"}, commit="r1")
IO = page_debt.PlainIO()
UNDO_ROOT = HOME / ".local/share/stackshot-runs/project-restore"
RUNS = T / "runs"
before = REC.read_bytes(); pages0 = tree()

# ---- 1. a dry run writes nothing
res = pv.set_page("home-beta", "projects/spare", dry=True, by="tester", run_dir=RUNS)
check("dry run: says what changes (old none, new the key), changed and dry, the entry shows the pointer", res["dry"] and res["changed"] and res["old"] == "" and res["new"] == "projects/spare" and res["entry"]["page"] == "projects/spare" and "dry run" in res["lines"][0], res)
check("dry run: the record file is byte for byte as it was, no undo file, no page change", REC.read_bytes() == before and not any(RUNS.iterdir()) and not UNDO_ROOT.exists() and tree() == pages0, None)
check("mirror before: a project with no pointer answers state none", pv.mirror(B, IO)["state"] == "none", None)

# ---- 2. the apply
res = pv.set_page("home-beta", "projects/spare", by="tester", run_dir=RUNS, io=IO)
now = e_of(B)
check("apply: the entry's page is the key, the id table has the row, status and name stay", res["changed"] and not res["dry"] and now["page"] == "projects/spare" and rec()["ids"][B] == "projects/spare" and now["name"] == "home-beta" and now["status"] == "active", now)
check("apply: nothing else changed (the other entries and rows are as they were)", {k: v for k, v in ents_now().items() if k != B} == {k: v for k, v in json.loads(before)["projects"].items() if k != B}
      and {k: v for k, v in rec()["ids"].items() if k != B} == json.loads(before)["ids"], None)
check("apply: no page was made, copied, moved or written", tree() == pages0, None)
check("apply: an undo file was kept in the folder asked for, named in the answer", res["undo"] and res["undo"].startswith(str(RUNS)) and pathlib.Path(res["undo"]).is_file() and not UNDO_ROOT.exists(), res["undo"])
check("apply: a project with a pointer is found by its page key and its name", pv.pid_of("projects/spare") == B and pv.pid_of("home-beta") == B, None)
git("add", "-A"); git("commit", "-q", "-m", "r2")
m = pv.mirror(B, IO)
check("mirror after: finds the page and writes the display-name line the record says", m["state"] in ("written", "unchanged") and m["key"] == "projects/spare" and "display-name: home-beta" in (BRAIN / "projects/spare.md").read_text(), m)

# ---- 3. the same key again
b2 = REC.read_bytes()
res = pv.set_page(B, "projects/spare", run_dir=RUNS)
check("the same key again: changed false, nothing written, no second undo file", not res["changed"] and "already" in res["lines"][0] and REC.read_bytes() == b2 and len(list(RUNS.iterdir())) == 1, res)

# ---- 4. refusals leave the record as it is
def refused(name, status, *args, **kw):
    b = REC.read_bytes(); n = len(list(RUNS.iterdir()))
    try:
        pv.set_page(*args, run_dir=RUNS, **kw); got = None
    except pv.VerbError as e:
        got = e
    check(f"refused: {name}", got is not None and got.status == status and REC.read_bytes() == b and len(list(RUNS.iterdir())) == n, (got and (got.status, got.message)))
refused("an empty key (400)", 400, "home-gamma", "")
refused("a blank key (400)", 400, "home-gamma", "  / ")
refused("a link (400)", 400, "home-gamma", "https://example.com/page")
refused("a key outside the board's page dirs (400)", 400, "home-gamma", "elsewhere/page")
refused("a bare slug with no dir (400)", 400, "home-gamma", "spare")
refused("a key below another page (400)", 400, "home-gamma", "projects/alpha/deeper")
refused("a sub-page's key as the project (400)", 400, "projects/alpha/sub", "projects/new-page")
refused("no such project (404)", 404, "nobody", "projects/new-page")
refused("another page already there, no --replace (409)", 409, "home-gamma", "projects/new-page")
refused("a page another project has (409)", 409, "home-gamma", "projects/alpha", replace=True)
refused("a former page of another project (409)", 409, "home-alpha", "projects/gamma-old", replace=True)
refused("a page the id table holds for another id (409)", 409, "home-alpha", "projects/reserved", replace=True)
refused("a `.` segment (400)", 400, "home-gamma", "projects/.")
refused("a `..` segment (400)", 400, "home-gamma", "projects/..")
refused("a backslash (400)", 400, "home-gamma", "projects/new\\page")
refused("a NUL character (400)", 400, "home-gamma", "projects/new\x00page")
refused("a control character (400)", 400, "home-gamma", "projects/new\x07page")
refused("a case variant of another project's page (409)", 409, "home-gamma", "projects/Alpha", replace=True)
refused("a case variant of a former page of another project (409)", 409, "home-alpha", "projects/Gamma-Old", replace=True)
refused("a case variant of an id table key of another id (409)", 409, "home-alpha", "projects/RESERVED", replace=True)
try: pv.set_page("home-gamma", "projects/new-page")
except pv.VerbError as e: msg = e.message
check("refused: the 409 names the page the project has and the flag that replaces it", "projects/gamma" in msg and "--replace" in msg, msg)

# ---- 5. --replace keeps the old key as a former key
page("projects/gamma2", "home-gamma")
res = pv.set_page("home-gamma", "projects/gamma2", replace=True, by="tester", run_dir=RUNS)
g = e_of(C)
check("--replace: the pointer is the new key, the old key a former key (the earlier one kept), the id row follows", g["page"] == "projects/gamma2" and g["former_keys"] == ["projects/gamma-old", "projects/gamma"] and rec()["ids"][C] == "projects/gamma2" and res["old"] == "projects/gamma", g)
check("--replace: the old page was not touched or moved", tree()["projects/gamma.md"] == pages0["projects/gamma.md"] and pv.pid_of("projects/gamma") == C, None)
res = pv.set_page("projects/gamma2", "projects/gamma", replace=True, run_dir=RUNS)
check("--replace back to a former key of its own: allowed, and the key leaves former_keys", e_of(C)["page"] == "projects/gamma" and "projects/gamma" not in e_of(C)["former_keys"] and "projects/gamma2" in e_of(C)["former_keys"], e_of(C))

# ---- 6. undo and restore
git("add", "-A"); git("commit", "-q", "-m", "r3"); R3 = git("rev-parse", "HEAD")
res = pv.set_page("home-beta", "ops/beta-notes", replace=True, run_dir=RUNS)
und = res["undo"]
check("replace by id/name: beta now points at the other page", e_of(B)["page"] == "ops/beta-notes" and "projects/spare" in e_of(B)["former_keys"], e_of(B))
dry = pv.restore_undo(und, apply=False)
check("restore --undo, a dry run: changes nothing", e_of(B)["page"] == "ops/beta-notes", dry)
pv.restore_undo(und, apply=True)
check("restore --undo --apply: beta points at projects/spare again", e_of(B)["page"] == "projects/spare" and "projects/spare" not in e_of(B)["former_keys"], e_of(B))
b3 = REC.read_bytes()
r = pv.restore(B, rev=R1, apply=False)
check("restore from the git revision before set-page, a dry run: writes nothing", REC.read_bytes() == b3, r)
r = pv.restore(B, rev=R1, apply=True, run_dir=str(RUNS))
check("restore from the revision before set-page --apply: the entry is back without a page", "page" not in e_of(B), e_of(B))
check("restore: the other projects keep what they have (gamma's pointer, alpha's)", e_of(C)["page"] == "projects/gamma" and e_of(A)["page"] == "projects/alpha", None)
res = pv.set_page("home-beta", "projects/spare", run_dir=RUNS)
check("set-page again after the restore: the pointer is back", e_of(B)["page"] == "projects/spare", None)

# ---- 7. the CLI in a subprocess, on a copy of the store
COPY = T / "copy-store"; shutil.copytree(REPO / "board-data", COPY); STATE2 = T / "state2"; STATE2.mkdir()
copy_rec = COPY / "project-record.json"
def cli(*args):
    r = subprocess.run([sys.executable, f"{STACK}/stackshot/tools/project.py", *args], capture_output=True, text=True, env=dict(os.environ), cwd=str(T))
    return r.returncode, r.stdout, r.stderr
orig = REC.read_bytes()
# put the copy back to the state with no page for beta, so the CLI has something to set
d = json.loads(copy_rec.read_text()); d["projects"][B].pop("page"); d["ids"].pop(B, None); copy_rec.write_text(json.dumps(d, indent=1))
cb = copy_rec.read_bytes()
cargs = ["--store", str(COPY), "--state", str(STATE2), "--by", "cli-test"]
rc, out, err = cli(*cargs, "--dry-run", "set-page", "home-beta", "--page", "projects/spare", "--run-dir", str(T / "cli-runs"))
check("cli: a dry run exits 0, says dry run and the change, and writes nothing", rc == 0 and out.startswith("dry run: page of") and "projects/spare" in out and copy_rec.read_bytes() == cb and REC.read_bytes() == orig and not (T / "cli-runs").exists(), (rc, out, err))
rc, out, err = cli(*cargs, "--json", "--dry-run", "set-page", "home-beta", "--page", "projects/spare")
j = json.loads(out) if rc == 0 else {}
check("cli: --json carries the answer", rc == 0 and j.get("dry") is True and j.get("new") == "projects/spare" and j["entry"]["page"] == "projects/spare", (rc, out, err))
rc, out, err = cli(*cargs, "set-page", "home-beta", "--page", "projects/spare", "--run-dir", str(T / "cli-runs"))
cd = json.loads(copy_rec.read_text())
check("cli: the apply exits 0 and writes the copy (page and id row), keeps an undo file, and the scratch store's own record is untouched", rc == 0 and cd["projects"][B]["page"] == "projects/spare" and cd["ids"][B] == "projects/spare"
      and "undo file" in out and (T / "cli-runs").is_dir() and REC.read_bytes() == orig, (rc, out, err))
rc, out, err = cli(*cargs, "set-page", "home-gamma", "--page", "projects/alpha")
check("cli: a refusal exits 1 with the status and reason on stderr, nothing written", rc == 1 and "[409]" in err and json.loads(copy_rec.read_text()) == cd, (rc, out, err))
rc, out, err = cli(*cargs, "set-page", "home-gamma", "--page", "")
check("cli: an empty key exits 1 with a 400", rc == 1 and "[400]" in err, (rc, out, err))
rc, out, err = cli(*cargs, "set-page", "home-gamma")
check("cli: no --page is a usage error (exit 2)", rc == 2, (rc, out, err))
rc, out, err = cli("set-page", "-h")
check("cli: -h names the flags", rc == 0 and "--page" in out and "--replace" in out, out)
rc, out, err = cli("-h")
check("cli: the top-level help lists the verb", "set-page" in out, out[:300])

# ---- 8. nothing outside the scratch folder
stray = [p for p in pathlib.Path("/home").glob("*/.local/share/stackshot-runs/project-restore/*") if p.stat().st_mtime > os.stat(tmp).st_ctime]
check("no undo folder was made in any real home's stackshot-runs during this run", not stray and not UNDO_ROOT.exists(), stray)

# ---- 9. an id row with no project entry (an orphan) does not hold the page; a row with an entry still does
O, K = pid(0xc01), pid(0xc02)
put({A: ent("home-alpha", "projects/alpha"), B: ent("home-beta"), K: ent("home-keep", "projects/keeper")},
    {A: "projects/alpha", O: "projects/orphaned", K: "projects/keeper"})
d9 = rec(); d9["marks"] = {O: {"keeper": "x"}}; d9["pending_agents"] = {O: {"home-echo-engineer": {"mandate_line": "m", "front": False, "role": "engineer"}}}; REC.write_text(json.dumps(d9, indent=1), encoding="utf-8")
b9 = REC.read_bytes()
res = pv.set_page("home-beta", "projects/orphaned", dry=True, run_dir=RUNS)
check("orphan row, dry run: takes the page, names the dropped row in the answer, warning and lines, writes nothing",
      res["dry"] and res["changed"] and res.get("dropped_id_row") == O and O in res.get("warning", "") and any(O in l for l in res["lines"]) and res["entry"]["page"] == "projects/orphaned" and REC.read_bytes() == b9, res)
res = pv.set_page("home-beta", "projects/orphaned", run_dir=RUNS)
r9 = rec()
check("orphan row, apply: the row (and its marks and pending agents) is gone, the project has the page and its own row",
      res["dropped_id_row"] == O and O not in r9["ids"] and O not in r9.get("marks", {}) and O not in r9.get("pending_agents", {}) and r9["ids"][B] == "projects/orphaned" and e_of(B)["page"] == "projects/orphaned", (res, r9))
check("orphan row, apply: the other rows and entries are as they were", r9["ids"][A] == "projects/alpha" and r9["ids"][K] == "projects/keeper" and e_of(K)["page"] == "projects/keeper", r9)
res = pv.set_page("home-beta", "projects/orphaned", run_dir=RUNS)
check("orphan row, again: nothing more to change, no dropped row", not res["changed"] and "dropped_id_row" not in res, res)
refused("a row whose id HAS an entry still holds the page (409)", 409, "home-beta", "projects/keeper", replace=True)

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
