"""Scenario test for the generated-file mend of tools/snapshot_regen.py (release.sh step 2a).

When main conflicts with a PR only on generated files (GENERATORS of tools/single_writer.py: the snapshot, the four split docs, stackshot.example.toml), the helper merges main into
the PR head, takes main's copy of each, runs its generator, checks it, commits and pushes (plain push). Any hand-written path in the conflict declines the mend. Every case builds
its own throwaway git world (a bare origin and a clone) under one mktemp folder that the test removes in a `finally`, pass or fail; the real tools/docs_parts.py and
tools/example_toml_parts.py are copied in, tools/tool_text.py is a stand-in that writes the snapshot from tools_src/*.txt. No GitHub, no network.

Covers: (a) two branches that each add a different part under docs/front-door/ conflict on the page, and the mend leaves a clean merge whose page is what the parts make (docs_parts.py
--check passes) and whose parts are both there; two fragments of the example config the same way; a page and the example config conflicted together; (b) a conflict on a generated
page AND a hand-written file is declined, nothing pushed; (c) the snapshot alone still mends; (d) the cap: release.sh's RELEASE_REGEN_MAX is read by the release scenario, here the
helper itself is run twice on a branch that main already got ahead of (the second run, on the pushed head, finds nothing to merge and declines).

    tests/run-suite generated_conflict        -> exit 0 / 1"""
import json, os, pathlib, shutil, subprocess, sys
import _scratch

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
HELPER = os.path.join(STACK, "tools", "snapshot_regen.py")
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))

STUB_TOOL_TEXT = '''import json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
SNAP = ROOT / "tests/tool_text.snapshot.json"
def live(): return json.dumps({p.stem: p.read_text().strip() for p in sorted((ROOT / "tools_src").glob("*.txt"))}, indent=1, sort_keys=True) + "\\n"
if sys.argv[1] == "update": SNAP.write_text(live())
elif sys.argv[1] == "check": sys.exit(0 if SNAP.read_text() == live() else 1)
'''

tmp = _scratch.mkdtemp(prefix="genconflict-")
ROOT = pathlib.Path(tmp)
ENV = {"PATH": os.environ["PATH"], "HOME": str(ROOT / "home"), "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C", "TMPDIR": tmp}
AUTHOR = ["-c", "user.name=Test Author", "-c", "user.email=author@example.invalid", "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null"]

def g(cwd, *args, ok=True):
    r = subprocess.run(["git", "-C", str(cwd), *AUTHOR, *args], capture_output=True, text=True, env=ENV, timeout=60)
    if ok and r.returncode != 0: raise RuntimeError(f"git {' '.join(args)} in {cwd}: {r.stderr.strip() or r.stdout.strip()}")
    return r.stdout.strip()

def run(wc, *cmd):
    subprocess.run([sys.executable, *cmd], cwd=wc, check=True, env=ENV, capture_output=True)

def put(wc, rel, text):
    p = wc / rel; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(text)

def regenerate(wc):   # what an author does before committing: the generators write the files
    run(wc, "tools/docs_parts.py", "front-door"); run(wc, "tools/example_toml_parts.py"); run(wc, "tools/tool_text.py", "update")

def world(name, pr, main):
    """origin (bare) and a clone. Base: a docs/front-door page of two parts, an example config of two fragments, a snapshot of tools_src/a.txt, and src/hand.py. Branch agent/topic applies
    `pr` (a function of the clone) and commits, main then applies `main` and commits; both regenerate first."""
    w = ROOT / name; w.mkdir()
    origin, wc = w / "origin.git", w / "work"; (w / "tmp").mkdir()
    g(w, "init", "--bare", "--quiet", "-b", "main", str(origin)); g(w, "clone", "--quiet", str(origin), str(wc)); g(wc, "checkout", "--quiet", "-b", "main")
    (wc / "tools").mkdir(); (wc / "tests").mkdir()
    for f in ("docs_parts.py", "example_toml_parts.py"): shutil.copy(os.path.join(STACK, "tools", f), wc / "tools" / f)
    put(wc, "tools/tool_text.py", STUB_TOOL_TEXT)
    put(wc, "docs/front-door/00-header.md", "# Front door\n\nintro\n\n"); put(wc, "docs/front-door/10-run.md", "## Run it\n\nrun\n")
    put(wc, "stackshot.example.toml.d/000-header.toml", "# example\n\n"); put(wc, "stackshot.example.toml.d/010-a.toml", "[a]\nx = 1\n")
    put(wc, "tools_src/a.txt", "a0\n"); put(wc, "src/hand.py", "one\ntwo\nthree\n")
    regenerate(wc); g(wc, "add", "-A"); g(wc, "commit", "--quiet", "-m", "base"); g(wc, "push", "--quiet", "origin", "main")
    g(wc, "checkout", "--quiet", "-b", "agent/topic"); pr(wc); regenerate(wc); g(wc, "add", "-A"); g(wc, "commit", "--quiet", "-m", "the PR"); g(wc, "push", "--quiet", "origin", "agent/topic")
    head = g(wc, "rev-parse", "HEAD"); g(wc, "checkout", "--quiet", "main"); main(wc); regenerate(wc); g(wc, "add", "-A"); g(wc, "commit", "--quiet", "-m", "main moves"); g(wc, "push", "--quiet", "origin", "main")
    return {"origin": origin, "work": wc, "tmp": w / "tmp", "head": head, "main": g(wc, "rev-parse", "HEAD")}

def helper(wd, head=None):
    return subprocess.run([sys.executable, HELPER, "--repo", str(wd["work"]), "--branch=agent/topic", "--head", head or wd["head"]], capture_output=True, text=True, env={**ENV, "TMPDIR": str(wd["tmp"])}, timeout=300)

def tip(wd): return g(wd["origin"], "rev-parse", "refs/heads/agent/topic")
def show(wd, rev, rel): return g(wd["origin"], "show", f"{rev}:{rel}")
def left_over(wd): return sorted(p.name for p in wd["tmp"].glob("stackshot-regen-*"))
def verdict_ok(r, wd): return r.returncode == 0 and r.stdout.strip() == f"pushed {tip(wd)}" and tip(wd) != wd["head"]

def checkout_of(wd, rev, name):   # a fresh clone of origin at rev, to run the real generators' --check on what was pushed
    c = ROOT / name; subprocess.run(["git", "clone", "--quiet", str(wd["origin"]), str(c)], env=ENV, check=True, capture_output=True); g(c, "checkout", "--quiet", rev); return c

def conflicts_plainly(wd, name):
    t = checkout_of(wd, wd["head"], name); g(t, "merge", "--no-commit", "--no-ff", "origin/main", ok=False)
    return g(t, "diff", "--name-only", "--diff-filter=U").splitlines()

try:
    (ROOT / "home").mkdir()
    # ---- (a) two PRs that each add a part of docs/front-door
    wd = world("docs", lambda wc: put(wc, "docs/front-door/20-pr.md", "## From the PR\n\npr\n"), lambda wc: put(wc, "docs/front-door/30-main.md", "## From main\n\nmain\n"))
    check("(a) the setup is a real conflict: a plain merge conflicts on the generated page and on nothing else", conflicts_plainly(wd, "docs-trial") == ["docs/front-door.md"], conflicts_plainly(wd, "docs-trial2"))
    r = helper(wd)
    check("(a) two parts added on two branches: mended, `pushed <tip>`, one stdout line", verdict_ok(r, wd) and len(r.stdout.strip().splitlines()) == 1, (r.returncode, r.stdout, r.stderr))
    new = tip(wd)
    parents = g(wd["origin"], "rev-list", "--parents", "-n", "1", new).split()[1:]
    check("(a) the pushed commit merges the PR head and main, the message says generated files", parents == [wd["head"], wd["main"]] and g(wd["origin"], "log", "-1", "--format=%s", new) == "Merge main into agent/topic; regenerate generated files", parents)
    page = show(wd, new, "docs/front-door.md")
    check("(a) the page is clean and holds both parts", "<<<<<<<" not in page and "## From the PR" in page and "## From main" in page and page.startswith("# Front door"), page)
    t = checkout_of(wd, new, "docs-result")
    check("(a) generated equals parts: `docs_parts.py --check front-door` passes on the pushed tree", subprocess.run([sys.executable, "tools/docs_parts.py", "--check", "front-door"], cwd=t, env=ENV, capture_output=True).returncode == 0)
    check("(a) origin's main untouched, no temp folder or worktree left", g(wd["origin"], "rev-parse", "refs/heads/main") == wd["main"] and not left_over(wd) and len(g(wd["work"], "worktree", "list").splitlines()) == 1, left_over(wd))

    # ---- (a2) the example config and the page conflict together
    wd = world("both", lambda wc: (put(wc, "docs/front-door/20-pr.md", "## From the PR\n\npr\n"), put(wc, "stackshot.example.toml.d/020-pr.toml", "[pr]\ny = 1\n")),
               lambda wc: (put(wc, "docs/front-door/30-main.md", "## From main\n\nmain\n"), put(wc, "stackshot.example.toml.d/030-main.toml", "[main]\nz = 1\n")))
    check("(a2) the setup conflicts on the page and the example config", conflicts_plainly(wd, "both-trial") == ["docs/front-door.md", "stackshot.example.toml"])
    r = helper(wd)
    check("(a2) both generated files conflicted: mended", verdict_ok(r, wd), (r.returncode, r.stdout, r.stderr))
    t = checkout_of(wd, tip(wd), "both-result")
    check("(a2) both results are what their parts make", subprocess.run([sys.executable, "tools/docs_parts.py", "--check", "front-door"], cwd=t, env=ENV, capture_output=True).returncode == 0
          and subprocess.run([sys.executable, "tools/example_toml_parts.py", "--check"], cwd=t, env=ENV, capture_output=True).returncode == 0
          and "[pr]" in (t / "stackshot.example.toml").read_text() and "[main]" in (t / "stackshot.example.toml").read_text() and "<<<<<<<" not in (t / "stackshot.example.toml").read_text())

    # ---- (b) a generated page AND a hand-written file in conflict: not mended
    wd = world("hand", lambda wc: (put(wc, "docs/front-door/20-pr.md", "## From the PR\n\npr\n"), put(wc, "src/hand.py", "PR\ntwo\nthree\n")),
              lambda wc: (put(wc, "docs/front-door/30-main.md", "## From main\n\nmain\n"), put(wc, "src/hand.py", "MAIN\ntwo\nthree\n")))
    check("(b) the setup conflicts on the page and on the hand-written file", conflicts_plainly(wd, "hand-trial") == ["docs/front-door.md", "src/hand.py"])
    r = helper(wd)
    check("(b) declined naming both paths, nothing pushed, nothing left", r.returncode == 1 and r.stdout.strip() == "declined: the conflict is not only generated files: docs/front-door.md, src/hand.py" and tip(wd) == wd["head"] and not left_over(wd), (r.returncode, r.stdout, r.stderr))

    # ---- (c) the snapshot alone still mends
    wd = world("snap", lambda wc: put(wc, "tools_src/b.txt", "b1\n"), lambda wc: put(wc, "tools_src/c.txt", "c1\n"))
    check("(c) the setup conflicts on the snapshot alone", conflicts_plainly(wd, "snap-trial") == ["tests/tool_text.snapshot.json"])
    r = helper(wd)
    check("(c) mended; the message keeps its old words for the snapshot", verdict_ok(r, wd) and g(wd["origin"], "log", "-1", "--format=%s", tip(wd)) == "Merge main into agent/topic; regenerate the tool-text snapshot", (r.stdout, r.stderr))
    check("(c) the snapshot holds both sides' text", json.loads(show(wd, tip(wd), "tests/tool_text.snapshot.json")) == {"a": "a0", "b": "b1", "c": "c1"})

    # ---- (d) the cap: the helper is run again on the pushed head, which holds main already: it declines and pushes nothing (release.sh's RELEASE_REGEN_MAX is tested in release_scenario)
    first = tip(wd); r = helper(wd, head=first)
    check("(d) a second run on the pushed head has nothing to merge: declined, the branch does not move", r.returncode == 1 and "already: there is nothing to merge" in r.stdout and tip(wd) == first, (r.stdout, r.stderr))
finally:
    shutil.rmtree(tmp, ignore_errors=True)

print(f"{len(ran) - len(fails)}/{len(ran)} passed" + (f" -- FAILED: {', '.join(fails)}" if fails else ""))
sys.exit(1 if fails else 0)
