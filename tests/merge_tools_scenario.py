"""The helpers release.sh calls when a pull request meets main: the generated-file mend, the snapshot regeneration and the time a release notice gives a merge.

Each part below was a suite of its own; tests/_parts.py runs each in a child process of its own (a fresh interpreter, scratch folder and config), so no part sees another's state.

    tests/run-suite merge_tools  -> exit 0 / 1"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _parts


def part_generated_conflict():
    """Scenario test for the generated-file mend of tools/snapshot_regen.py (release.sh step 2a).

When main conflicts with a PR only on generated files (GENERATORS of tools/single_writer.py: the snapshot, the four split docs, stackshot.example.toml), the helper merges main into
the PR head, takes main's copy of each, runs its generator, checks it, commits and pushes (plain push). Any hand-written path in the conflict declines the mend. Every case builds
its own throwaway git world (a bare origin and a clone) under one mktemp folder that the test removes in a `finally`, pass or fail; the real tools/docs_parts.py and
tools/example_toml_parts.py are copied in, tools/tool_text.py is a stand-in that writes the snapshot from tools_src/*.txt. No GitHub, no network.

Covers: (a) two branches that each add a different part under docs/front-door/ conflict on the page, and the mend leaves a clean merge whose page is what the parts make (docs_parts.py
--check passes) and whose parts are both there; two fragments of the example config the same way; a page and the example config conflicted together; (b) a conflict on a generated
page AND a hand-written file is declined, nothing pushed; (c) the snapshot alone still mends; (d) the cap: release.sh's RELEASE_REGEN_MAX is read by the release scenario, here the
helper itself is run twice on a branch that main already got ahead of (the second run, on the pushed head, finds nothing to merge and declines).

    tests/run-suite merge_tools        -> exit 0 / 1"""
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



def part_snapshot_regen():
    """Scenario test for tools/snapshot_regen.py, the helper release.sh calls when a PR conflicts with main.

Two PRs that both change tool text conflict on tests/tool_text.snapshot.json, a generated file, and on nothing else. The helper merges main into the PR head in a temporary
worktree and decides: the conflicted paths are exactly the snapshot -> take main's copy, `tools/tool_text.py update`, `check`, commit the merge, push it to the PR branch (plain
push); anything else -> decline, push nothing, and release.sh fails as it always did. No GitHub, no network, no real tool_text.py: every case builds a throwaway git world (a bare
"origin", the PR author's clone, a stub tools/tool_text.py that writes the snapshot from tools_src/*.txt) in a scratch folder, and runs the helper as release.sh does.

Covers: a conflict in the snapshot alone is mended and pushed (the origin branch is the merge commit, two parents: the head and main; the snapshot is the union of both sides'
text and passes `check`; the commit message says so; a plain push, origin's main and other branches untouched; the checkout's own files, HEAD and branch untouched; no worktree
and no temp folder left; a commit made with no git identity of its own gets the release identity); the snapshot plus another path in conflict, another path alone, a clean merge and
a head that already contains main are declined with the reason on stdout and nothing pushed; a branch that moved on origin since --head is refused by the plain push (declined, the
newer commit still there); `update` that fails, `check` that fails after it, `update` that changes more than the snapshot: declined, nothing pushed; the same two failures for a split docs page and for the example config; a bad branch name or head, a
head not in the checkout: declined before anything is made; a SIGTERM while `update` runs ends the helper (exit 143) and takes the worktree and the temp folder with it.

    tests/run-suite merge_tools        → exit 0 / 1"""
    import glob, json, os, pathlib, signal, subprocess, sys, time
    import _scratch
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    HELPER = os.path.join(STACK, "tools", "snapshot_regen.py")
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))

    ROOT = pathlib.Path(_scratch.mkdtemp(prefix="snapregen-"))
    HOME = ROOT / "home"; HOME.mkdir()
    ENV = {"PATH": os.environ["PATH"], "HOME": str(HOME), "XDG_CONFIG_HOME": str(HOME / ".config"), "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C"}
    AUTHOR = ["-c", "user.name=Test Author", "-c", "user.email=author@example.invalid", "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null"]

    def g(cwd, *args, ok=True):
        r = subprocess.run(["git", "-C", str(cwd), *AUTHOR, *args], capture_output=True, text=True, env=ENV, timeout=60)
        if ok and r.returncode != 0: raise RuntimeError(f"git {' '.join(args)} in {cwd}: {r.stderr.strip() or r.stdout.strip()}")
        return r.stdout.strip()

    STUB_TOOL_TEXT = r'''#!/usr/bin/env python3
"""a stand-in for tools/tool_text.py: the snapshot is the text of tools_src/*.txt. Knobs (environment): REGEN_TEST_UPDATE_FAIL, REGEN_TEST_CHECK_FAIL, REGEN_TEST_STRAY (update also changes a
tracked file it must not), REGEN_TEST_HANG=<marker file> (update writes the marker and waits)."""
import json, os, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
SNAP = ROOT / "tests/tool_text.snapshot.json"
def live(): return json.dumps({p.stem: p.read_text().strip() for p in sorted((ROOT / "tools_src").glob("*.txt"))}, indent=1, sort_keys=True) + "\n"
cmd = sys.argv[1] if len(sys.argv) > 1 else ""
if cmd == "update":
    if os.environ.get("REGEN_TEST_HANG"):
        Path(os.environ["REGEN_TEST_HANG"]).write_text("started"); time.sleep(25)
    if os.environ.get("REGEN_TEST_UPDATE_FAIL"): print("update: cannot import the server", file=sys.stderr); sys.exit(1)
    SNAP.write_text(live())
    if os.environ.get("REGEN_TEST_STRAY"): (ROOT / "src/other.py").write_text("stray\n")
elif cmd == "check":
    if os.environ.get("REGEN_TEST_CHECK_FAIL") or SNAP.read_text() != live(): print("check: the snapshot differs from the live text", file=sys.stderr); sys.exit(1)
else:
    sys.exit(2)
'''

    def update(wc):   # the author's own refresh of the snapshot, as `python3 tools/tool_text.py update` would
        subprocess.run([sys.executable, "tools/tool_text.py", "update"], cwd=wc, check=True, env=ENV, capture_output=True)

    def world(name, pr_other=False, main_other=False, main_tool=True, main_only_docs=False):
        """origin (bare) and the PR author's clone `work`. The PR branch agent/topic changes tools_src/a.txt (and the snapshot, and src/other.py when pr_other); main then changes tools_src/b.txt
    (and the snapshot; src/other.py when main_other). main_tool False: main changes only README (no conflict at all); main_only_docs is the same with the snapshot untouched."""
        w = ROOT / name; w.mkdir()
        origin, wc, tmp = w / "origin.git", w / "work", w / "tmp"; tmp.mkdir()
        g(w, "init", "--bare", "--quiet", "-b", "main", str(origin))
        g(w, "clone", "--quiet", str(origin), str(wc))
        g(wc, "checkout", "--quiet", "-b", "main")
        (wc / "tools").mkdir(); (wc / "tools/tool_text.py").write_text(STUB_TOOL_TEXT); (wc / "tools_src").mkdir(); (wc / "tests").mkdir(); (wc / "src").mkdir()
        (wc / "tools_src/a.txt").write_text("a0\n"); (wc / "tools_src/b.txt").write_text("b0\n"); (wc / "src/other.py").write_text("one\ntwo\nthree\n"); (wc / "README.md").write_text("readme\n")
        update(wc); g(wc, "add", "-A"); g(wc, "commit", "--quiet", "-m", "base"); g(wc, "push", "--quiet", "origin", "main")
        base0 = g(wc, "rev-parse", "HEAD")
        g(wc, "checkout", "--quiet", "-b", "agent/topic")
        (wc / "tools_src/a.txt").write_text("a1\n")
        if pr_other: (wc / "src/other.py").write_text("PR\ntwo\nthree\n")
        update(wc); g(wc, "add", "-A"); g(wc, "commit", "--quiet", "-m", "the PR's change"); g(wc, "push", "--quiet", "origin", "agent/topic")
        head = g(wc, "rev-parse", "HEAD")
        g(wc, "checkout", "--quiet", "main")
        if main_tool:
            (wc / "tools_src/b.txt").write_text("b1\n")
            if main_other: (wc / "src/other.py").write_text("MAIN\ntwo\nthree\n")
            update(wc)
        else:
            (wc / "README.md").write_text("readme, changed on main\n")
        g(wc, "add", "-A"); g(wc, "commit", "--quiet", "-m", "main moves"); g(wc, "push", "--quiet", "origin", "main")
        return {"name": name, "dir": w, "origin": origin, "work": wc, "tmp": tmp, "head": head, "base0": base0, "main": g(wc, "rev-parse", "HEAD")}

    def regen(wd, head=None, branch="agent/topic", extra=None, extra_args=()):
        env = {**ENV, "TMPDIR": str(wd["tmp"]), **(extra or {})}
        return subprocess.run([sys.executable, HELPER, "--repo", str(wd["work"]), f"--branch={branch}", "--head", head or wd["head"], *extra_args], capture_output=True, text=True, env=env, timeout=180)

    def origin_ref(wd, ref): return g(wd["origin"], "rev-parse", "--verify", "--quiet", ref, ok=False)
    def left_over(wd): return sorted(glob.glob(str(wd["tmp"] / "stackshot-regen-*")))
    def worktrees(wd): return [l for l in g(wd["work"], "worktree", "list", "--porcelain").splitlines() if l.startswith("worktree ")]
    def one_line(r): return len(r.stdout.strip().splitlines()) == 1

    check("the helper's file is there and parses", os.path.exists(HELPER) and subprocess.run([sys.executable, "-m", "py_compile", HELPER], capture_output=True).returncode == 0)

    # ---- 1. a conflict in the snapshot alone is mended and pushed
    wd = world("snap-only")
    work_head = g(wd["work"], "rev-parse", "HEAD"); work_branch = g(wd["work"], "branch", "--show-current"); work_status = g(wd["work"], "status", "--porcelain")
    trial = ROOT / "snap-only-trial"; subprocess.run(["git", "clone", "--quiet", str(wd["origin"]), str(trial)], env=ENV, check=True, capture_output=True)
    g(trial, "checkout", "--quiet", "agent/topic")
    g(trial, "merge", "--no-commit", "--no-ff", "origin/main", ok=False)
    check("the setup is a real conflict (a plain merge of main into the PR conflicts, on the snapshot only)",
          g(trial, "diff", "--name-only", "--diff-filter=U") == "tests/tool_text.snapshot.json", g(trial, "status", "--short"))
    r = regen(wd)
    new = origin_ref(wd, "refs/heads/agent/topic")
    check("a conflict in the snapshot alone: exit 0 and one stdout line, `pushed <sha>`, the sha being the new tip of the PR's branch on origin", r.returncode == 0 and one_line(r) and r.stdout.strip() == f"pushed {new}" and new != wd["head"], (r.returncode, r.stdout, r.stderr))
    parents = g(wd["origin"], "rev-list", "--parents", "-n", "1", new).split()[1:]
    check("the pushed commit is a merge of the PR head and main (that parent order), a plain push on top of the head", parents == [wd["head"], wd["main"]], parents)
    check("the commit message says what it is", g(wd["origin"], "log", "-1", "--format=%s", new) == "Merge main into agent/topic; regenerate the tool-text snapshot", g(wd["origin"], "log", "-1", "--format=%B", new))
    snap = json.loads(g(wd["origin"], "show", f"{new}:tests/tool_text.snapshot.json"))
    check("the snapshot in the merge is regenerated from the merged text: both sides' changes (a1 from the PR, b1 from main), no conflict marker",
          snap == {"a": "a1", "b": "b1"} and "<<<<<<<" not in g(wd["origin"], "show", f"{new}:tests/tool_text.snapshot.json"), snap)
    check("the merged tree holds both sides' source text", g(wd["origin"], "show", f"{new}:tools_src/a.txt") == "a1" and g(wd["origin"], "show", f"{new}:tools_src/b.txt") == "b1")
    check("the commit was made with the release identity (the checkout and the box have none of their own here)", g(wd["origin"], "log", "-1", "--format=%an <%ae>", new) == "stackshot release <release@stackshot.invalid>", g(wd["origin"], "log", "-1", "--format=%an <%ae>", new))
    check("origin's main and every other branch are untouched", origin_ref(wd, "refs/heads/main") == wd["main"] and g(wd["origin"], "for-each-ref", "--format=%(refname)").splitlines() == ["refs/heads/agent/topic", "refs/heads/main"])
    check("the checkout it was given is untouched (same HEAD, same branch, clean), and no worktree or temp folder is left",
          g(wd["work"], "rev-parse", "HEAD") == work_head and g(wd["work"], "branch", "--show-current") == work_branch and g(wd["work"], "status", "--porcelain") == work_status
          and len(worktrees(wd)) == 1 and not left_over(wd), (worktrees(wd), left_over(wd)))
    check("the helper's details go to stderr, not stdout", "snapshot_regen:" in r.stderr and "snapshot_regen:" not in r.stdout, r.stderr)
    # the push really was a plain one: the old head is the new commit's first parent, so the branch moved forward (a force would also have moved it; the moved-branch case below shows the refusal)
    check("the new tip descends from the old head (fast-forward)", subprocess.run(["git", "-C", str(wd["origin"]), "merge-base", "--is-ancestor", wd["head"], new], env=ENV).returncode == 0)

    # ---- 2. other paths in the conflict: declined, nothing pushed
    for nm, kw, expect in (("snap-and-other", dict(pr_other=True, main_other=True), "the conflict is not only generated files: src/other.py, tests/tool_text.snapshot.json"),
                           ("other-only", dict(pr_other=True, main_other=True, main_tool=False), None)):
        wd = world(nm, **kw)
        if nm == "other-only":   # main changes src/other.py but not the tool text: the snapshot does not conflict, src/other.py does
            g(wd["work"], "checkout", "--quiet", "main"); (wd["work"] / "src/other.py").write_text("MAIN\ntwo\nthree\n"); g(wd["work"], "add", "-A"); g(wd["work"], "commit", "--quiet", "-m", "main edits other"); g(wd["work"], "push", "--quiet", "origin", "main")
            expect = "the conflict is not only generated files: src/other.py"
        r = regen(wd)
        check(f"{nm}: declined (exit 1, one stdout line) with the paths named, so release.sh fails as before", r.returncode == 1 and one_line(r) and r.stdout.strip() == f"declined: {expect}", (r.returncode, r.stdout, r.stderr))
        check(f"{nm}: nothing pushed (the PR's branch is where it was), no worktree or temp folder left", origin_ref(wd, "refs/heads/agent/topic") == wd["head"] and len(worktrees(wd)) == 1 and not left_over(wd), (worktrees(wd), left_over(wd)))

    # ---- 3. a clean merge, and a head that already contains main: not this tool's job
    wd = world("clean", main_tool=False)
    r = regen(wd)
    check("a merge with no conflict at all is declined (GitHub's update-branch would have worked: something else is wrong), nothing pushed",
          r.returncode == 1 and one_line(r) and "has no conflict" in r.stdout and origin_ref(wd, "refs/heads/agent/topic") == wd["head"] and not left_over(wd), (r.returncode, r.stdout, r.stderr))
    wd = world("uptodate")
    r = regen(wd, head=wd["main"])
    check("a head that already contains main's tip is declined: there is nothing to merge", r.returncode == 1 and one_line(r) and "already: there is nothing to merge" in r.stdout and not left_over(wd), (r.stdout, r.stderr))

    # ---- 4. the branch moved on origin since --head: the plain push is refused, the author's newer commit stays
    wd = world("moved")
    other = wd["dir"] / "other"; g(wd["dir"], "clone", "--quiet", str(wd["origin"]), str(other)); g(other, "checkout", "--quiet", "agent/topic")
    (other / "README.md").write_text("the author pushed again\n"); g(other, "add", "-A"); g(other, "commit", "--quiet", "-m", "author pushes"); g(other, "push", "--quiet", "origin", "agent/topic")
    moved = origin_ref(wd, "refs/heads/agent/topic")
    r = regen(wd)
    check("the PR's branch moved since --head: the push is refused (declined), the author's commit is still the tip, no worktree or temp folder left",
          r.returncode == 1 and one_line(r) and "was refused or failed" in r.stdout and origin_ref(wd, "refs/heads/agent/topic") == moved and moved != wd["head"] and len(worktrees(wd)) == 1 and not left_over(wd), (r.stdout, r.stderr, moved))

    # ---- 5. the regeneration itself goes wrong
    for nm, knob, expect in (("update-fails", "REGEN_TEST_UPDATE_FAIL", "`python3 tools/tool_text.py update` failed: update: cannot import the server"),
                             ("check-fails", "REGEN_TEST_CHECK_FAIL", "`python3 tools/tool_text.py check` fails on the regenerated tests/tool_text.snapshot.json: check: the snapshot differs from the live text"),
                             ("update-strays", "REGEN_TEST_STRAY", "the generators changed more than the conflicted files: src/other.py")):
        wd = world(nm)
        r = regen(wd, extra={knob: "1"})
        check(f"{nm}: declined with the reason, nothing pushed, no worktree or temp folder left",
              r.returncode == 1 and one_line(r) and r.stdout.strip() == f"declined: {expect}" and origin_ref(wd, "refs/heads/agent/topic") == wd["head"] and len(worktrees(wd)) == 1 and not left_over(wd), (r.returncode, r.stdout, r.stderr))

    # ---- 5b. the same for the other generated files: a split docs page and the example config (their generators are stubs here, as tool_text.py is above). The mend is declined with the
    # generator's or the check's own words and nothing is pushed; the same world with no knob set is mended, so a decline below is the knob's doing and not the setup's.
    STUB_PARTS = r'''#!/usr/bin/env python3
"""a stand-in for a generator of parts: PAGE is the text of PARTS/GLOB joined. `--check` (first argument) says whether PAGE is that. Knobs: REGEN_TEST_UPDATE_FAIL, REGEN_TEST_CHECK_FAIL."""
import os, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
PAGE, PARTS, GLOB = ROOT / "@PAGE@", ROOT / "@PARTS@", "@GLOB@"
def live(): return "".join(p.read_text() for p in sorted(PARTS.glob(GLOB), key=lambda p: p.name))
if sys.argv[1:2] == ["--check"]:
    if os.environ.get("REGEN_TEST_CHECK_FAIL") or PAGE.read_text() != live(): print("parts: the page is not what its parts make", file=sys.stderr); sys.exit(1)
else:
    if os.environ.get("REGEN_TEST_UPDATE_FAIL"): print("parts: no header part", file=sys.stderr); sys.exit(1)
    PAGE.write_text(live())
'''
    PARTS_KINDS = {   # kind -> (generated page, folder of its parts, glob of a part, the generator script, its argument for the one page, first part)
        "docs": ("docs/item-model.md", "docs/item-model", "*.md", "tools/docs_parts.py", " item-model", "00-header.md"),
        "toml": ("stackshot.example.toml", "stackshot.example.toml.d", "*.toml", "tools/example_toml_parts.py", "", "000-header.toml"),
    }

    def parts_world(name, kind):
        """origin (bare) and the author's clone: the PR changes part a, main changes part b and each regenerates the page, so the two conflict on the page alone (the parts merge cleanly)."""
        page, folder, glob_, script, _, first = PARTS_KINDS[kind]
        w = ROOT / name; w.mkdir()
        origin, wc, tmp = w / "origin.git", w / "work", w / "tmp"; tmp.mkdir()
        g(w, "init", "--bare", "--quiet", "-b", "main", str(origin))
        g(w, "clone", "--quiet", str(origin), str(wc))
        g(wc, "checkout", "--quiet", "-b", "main")
        ext = glob_[1:]
        (wc / "tools").mkdir(); (wc / script).write_text(STUB_PARTS.replace("@PAGE@", page).replace("@PARTS@", folder).replace("@GLOB@", glob_)); (wc / "tests").mkdir(); (wc / folder).mkdir(parents=True)
        (wc / folder / first).write_text("head\n"); (wc / folder / f"010-a{ext}").write_text("a0\n"); (wc / folder / f"020-b{ext}").write_text("b0\n")
        def regenerate(): subprocess.run([sys.executable, script], cwd=wc, check=True, env=ENV, capture_output=True)
        regenerate(); g(wc, "add", "-A"); g(wc, "commit", "--quiet", "-m", "base"); g(wc, "push", "--quiet", "origin", "main")
        g(wc, "checkout", "--quiet", "-b", "agent/topic")
        (wc / folder / f"010-a{ext}").write_text("a1\n"); regenerate(); g(wc, "add", "-A"); g(wc, "commit", "--quiet", "-m", "the PR's change"); g(wc, "push", "--quiet", "origin", "agent/topic")
        head = g(wc, "rev-parse", "HEAD")
        g(wc, "checkout", "--quiet", "main")
        (wc / folder / f"020-b{ext}").write_text("b1\n"); regenerate(); g(wc, "add", "-A"); g(wc, "commit", "--quiet", "-m", "main moves"); g(wc, "push", "--quiet", "origin", "main")
        return {"name": name, "dir": w, "origin": origin, "work": wc, "tmp": tmp, "head": head, "main": g(wc, "rev-parse", "HEAD")}

    for kind, (page, _, _, script, arg, _) in PARTS_KINDS.items():
        wd = parts_world(f"{kind}-ok", kind)
        r = regen(wd)
        new = origin_ref(wd, "refs/heads/agent/topic")
        check(f"{kind}: a conflict on the generated page alone is mended and pushed (the same world with no knob set)",
              r.returncode == 0 and r.stdout.strip() == f"pushed {new}" and new != wd["head"] and g(wd["origin"], "show", f"{new}:{page}") == "head\na1\nb1" and not left_over(wd), (r.returncode, r.stdout, r.stderr))
        for nm, knob, expect in (("generator-fails", "REGEN_TEST_UPDATE_FAIL", f"`python3 {script}{arg}` failed: parts: no header part"),
                                 ("check-fails", "REGEN_TEST_CHECK_FAIL", f"`python3 {script} --check{arg}` fails on the regenerated {page}: parts: the page is not what its parts make")):
            wd = parts_world(f"{kind}-{nm}", kind)
            r = regen(wd, extra={knob: "1"})
            check(f"{kind}: {nm} inside the mend: declined with the generator's own words (exit 1, one stdout line), nothing pushed, no worktree or temp folder left",
                  r.returncode == 1 and one_line(r) and r.stdout.strip() == f"declined: {expect}" and origin_ref(wd, "refs/heads/agent/topic") == wd["head"] and len(worktrees(wd)) == 1 and not left_over(wd), (r.returncode, r.stdout, r.stderr))

    # ---- 6. inputs it will not act on
    wd = world("inputs")
    for nm, kw, expect in (("a branch with `..`", dict(branch="agent/../main"), "is not one this tool pushes to"), ("a branch that starts with a dash", dict(branch="-f"), "is not one this tool pushes to"),
                           ("a head that is not a sha", dict(head="HEAD"), "is not a commit sha"), ("a sha the checkout does not have", dict(head="0123456789abcdef0123456789abcdef01234567"), "is not among the commits this checkout has")):
        r = regen(wd, **kw)
        check(f"{nm}: declined before anything is made", r.returncode == 1 and one_line(r) and expect in r.stdout and not left_over(wd) and origin_ref(wd, "refs/heads/agent/topic") == wd["head"], (r.returncode, r.stdout, r.stderr))
    r = regen(wd, extra_args=("--base", "origin/nothing"))
    check("a base the checkout cannot read: declined", r.returncode == 1 and one_line(r) and "cannot read origin/nothing" in r.stdout, (r.stdout, r.stderr))

    # ---- 7. a SIGTERM while `update` runs: the helper ends (143) and takes its worktree and folder with it (a signal to our own child, by its pid)
    wd = world("sigterm")
    marker = wd["dir"] / "hang-marker"
    p = subprocess.Popen([sys.executable, HELPER, "--repo", str(wd["work"]), "--branch", "agent/topic", "--head", wd["head"]], env={**ENV, "TMPDIR": str(wd["tmp"]), "REGEN_TEST_HANG": str(marker)},
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        for _ in range(600):
            if marker.exists() or p.poll() is not None: break
            time.sleep(0.1)
        mid = (len(left_over(wd)), len(worktrees(wd)))
        if p.poll() is None: p.send_signal(signal.SIGTERM)
        try: out, err = p.communicate(timeout=60)
        except subprocess.TimeoutExpired:
            p.kill(); out, err = p.communicate()
    finally:
        if p.poll() is None: p.kill(); p.wait()
    check("while `update` runs the temporary worktree and its folder exist (the case is real)", marker.exists() and mid == (1, 2), (marker.exists(), mid))
    check("a SIGTERM there: exit 143, nothing pushed, and the worktree, its registration and the temp folder are gone",
          p.returncode == 143 and origin_ref(wd, "refs/heads/agent/topic") == wd["head"] and len(worktrees(wd)) == 1 and not left_over(wd), (p.returncode, worktrees(wd), left_over(wd), err[-300:]))

    # ---- --list: another repository's generated files, named by main's copy of its list; main's copies are taken, nothing is run
    LIST = ".github/single-writer-files"
    def list_world(name, pr=None, main=None):
        """main has the list (a file, and a folder with its trailing slash left off); the PR branch and main then write `pr` and `main`: path -> text, None = delete."""
        w = ROOT / name; w.mkdir()
        origin, wc, tmp = w / "origin.git", w / "work", w / "tmp"; tmp.mkdir()
        g(w, "init", "--bare", "--quiet", "-b", "main", str(origin)); g(w, "clone", "--quiet", str(origin), str(wc)); g(wc, "checkout", "--quiet", "-b", "main")
        def write(files):
            for p, text in files.items():
                f = wc / p; f.parent.mkdir(parents=True, exist_ok=True)
                if text is None: f.unlink()
                else: f.write_text(text)
        def commit(msg): g(wc, "add", "-A"); g(wc, "commit", "--quiet", "-m", msg); return g(wc, "rev-parse", "HEAD")
        write({LIST: "# generated\ndocs/gen.md\n\nsnaps\n", "docs/gen.md": "0\n", "snaps/a.txt": "0\n", "src/code.py": "0\n", "pr.txt": "0\n"}); commit("base"); g(wc, "push", "--quiet", "origin", "main")
        g(wc, "checkout", "--quiet", "-b", "agent/topic"); write({"pr.txt": "PR\n", **(pr or {})}); head = commit("pr"); g(wc, "push", "--quiet", "origin", "agent/topic")
        g(wc, "checkout", "--quiet", "main"); write(main or {}); tip = commit("main moves"); g(wc, "push", "--quiet", "origin", "main")
        return {"name": name, "dir": w, "origin": origin, "work": wc, "tmp": tmp, "head": head, "main": tip}

    both = {"docs/gen.md": "PR\n", "snaps/a.txt": "PR\n"}; theirs = {"docs/gen.md": "MAIN\n", "snaps/a.txt": "MAIN\n"}
    wd = list_world("list-only", both, theirs)
    r = regen(wd, extra_args=(f"--list={LIST}",))
    new = origin_ref(wd, "refs/heads/agent/topic")
    check("--list: a conflict in listed files alone (a file, and one under a listed folder) is mended and pushed", r.returncode == 0 and r.stdout.strip() == f"pushed {new}" and new != wd["head"], (r.returncode, r.stdout, r.stderr))
    check("--list: the merge has the head and main as parents, main's copy of each listed file, and the PR's own file", g(wd["origin"], "rev-list", "--parents", "-n", "1", new).split()[1:] == [wd["head"], wd["main"]]
          and [g(wd["origin"], "show", f"{new}:{p}") for p in ("docs/gen.md", "snaps/a.txt", "pr.txt")] == ["MAIN", "MAIN", "PR"], g(wd["origin"], "show", "--stat", new))
    check("--list: against main the merge changes the PR's own file and nothing else", g(wd["origin"], "diff", "--name-only", wd["main"], new).splitlines() == ["pr.txt"], g(wd["origin"], "diff", "--name-only", wd["main"], new))
    check("--list: main is untouched, no worktree or temp folder is left", origin_ref(wd, "refs/heads/main") == wd["main"] and len(worktrees(wd)) == 1 and not left_over(wd), (worktrees(wd), left_over(wd)))

    for name, pr, main, said in (("a hand-written file too", {**both, "src/code.py": "PR\n"}, {**theirs, "src/code.py": "MAIN\n"}, "src/code.py"),
                                 ("the PR adds the file to its own list", {**both, "src/code.py": "PR\n", LIST: "docs/gen.md\nsnaps\nsrc/code.py\n"}, {**theirs, "src/code.py": "MAIN\n"}, "src/code.py"),
                                 ("main deleted the listed file", {"docs/gen.md": "PR\n"}, {"docs/gen.md": None}, "git checkout failed")):
        wd = list_world("list-" + str(len(name)), pr, main)
        r = regen(wd, extra_args=(f"--list={LIST}",))
        check(f"--list, {name}: declined, saying why, and nothing is pushed", r.returncode == 1 and r.stdout.startswith("declined: ") and said in r.stdout
              and origin_ref(wd, "refs/heads/agent/topic") == wd["head"] and not left_over(wd), (r.returncode, r.stdout, r.stderr))
    wd = list_world("list-missing", both, theirs)
    r = regen(wd, extra_args=("--list=nowhere",))
    check("--list naming a file main does not have: declined, nothing pushed", r.returncode == 1 and "cannot read the list" in r.stdout and origin_ref(wd, "refs/heads/agent/topic") == wd["head"], (r.returncode, r.stdout))

    print(f"{len(ran) - len(fails)}/{len(ran)} passed" + (f" — FAILED: {', '.join(fails)}" if fails else ""))
    sys.exit(1 if fails else 0)



def part_merge_time():
    """Scenario test for the time a release notice gives a merge — fixture data, a real scratch git repository, a stand-in GitHub client, no network.

Covers: the time in "merged at <sha> on <time>" is the pull request's merge time on GitHub (its mergedAt), not the time of the merge commit on main. The merge queue makes that commit when it
starts building a group, up to an hour before the pull request merges, so the commit's time is wrong. Every reader that prints the time gives GitHub's: the release call (client.py released, an
own and another repository's pull request), the sweep of releases (sweep-released), the step proof of a release step, of a merge step and of a release step of another repository, and the event wait
on a release (this repository's and another's). The time is read once for each pull request (kept: a merge never moves), through the one reader of a pull request's state (pr_state.merged). GitHub
that does not answer, or an answer with no time, never fails the notice: it gives the merge commit's time as before, and says so in one log line.

    tests/run-suite merge_tools      → exit 0 / 1"""
    import contextlib, io, json, os, re, sys, pathlib, subprocess, time, logging
    SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
    import _scratch, _instance
    tmp = _scratch.mkdtemp(prefix="mergetimetest-"); T = pathlib.Path(tmp)
    toml = _instance.apply(_instance.base_toml())
    toml = toml.replace('session_links = "~/.local/state/salamander/fleet"', 'session_links = ""', 1); assert 'session_links = ""' in toml   # never the host's sala store
    for key, val in (("repo", tmp), ("store", f"{tmp}/store"), ("markdown", f"{tmp}/board.md"), ("brain", f"{tmp}/brain"),
                     ("state", f"{tmp}/state"), ("secrets", f"{tmp}/secrets"), ("project_touch", f"{tmp}/touch"), ("rules", f"{tmp}/RULES.md"), ("timezone", "Asia/Dubai")):
        toml, n = re.subn(rf'(?m)^{key} = "[^"]*"', f'{key} = "{val}"', toml); assert n == 1, key
    toml, n = re.subn(r'(?m)^prefixes = .*$', 'prefixes = ["[work] ", "[home] "]', toml); assert n == 1
    (T / "stackshot.toml").write_text(toml, encoding="utf-8")
    (T / "RULES.md").write_text("# rules\n\n" + "- a rule the connector serves, long enough to count as a rulebook.\n" * 20, encoding="utf-8")
    os.environ.update(STACKSHOT_CONFIG=f"{tmp}/stackshot.toml", STACKSHOT_AUTH="off", STACKSHOT_FLEET_DIR=f"{tmp}/fleet"); os.environ.pop("STACKSHOT_URL", None)
    for d in ("store/a", "fleet/a", "state/anchor-hub", "state/releases", "brain/projects"): (T / d).mkdir(parents=True)
    U = {n: f"00000000-0000-4000-8000-00000000000{i}" for i, n in enumerate(("home-builder", "home-back"), 1)}
    now = time.time()
    (T / "fleet/a/machine.json").write_text(json.dumps({"letter": "a", "fleet": "testbox", "claude": "1.0.0"}))
    (T / "fleet/a/sessions.json").write_text(json.dumps({U[n]: {"name": n, "machine": "a", "seen": now} for n in U}))
    (T / "store/projects.json").write_text(json.dumps({"pages": {"projects/alpha": {"title": "Alpha", "name": "Alpha", "org": "home", "tags": [], "type": "project", "session": "home-builder",
                                                                                     "status": "active", "board": [], "board_open": 0,
                                                                                     "agents": {"home-builder": "the front", "home-back": "the back"}, "back_agents": {"home-back": "the back"}}}}))
    (T / "brain/projects/alpha.md").write_text("---\ntitle: Alpha\nagents:\n  home-builder: the front\n  background:\n    home-back: the back\n---\n\n# Alpha\n")
    REPO = "example-owner/stackshot"; SIB = "example-owner/sibling"
    def url(n, repo=REPO): return f"https://github.com/{repo}/pull/{n}"
    def key(n, repo=REPO): return f"{repo}#{n}"

    # ---- the checkouts: merge commits made at COMMIT, the time of the queue's group; GitHub's merge time of each pull request is later (REAL)
    COMMIT = 1_796_000_000
    def real(n): return COMMIT + 2580 + 60 * n      # 43 minutes and more after the commit: the minute differs in the notice
    def iso(ts): return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(ts))
    genv = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "HOME": tmp, "GIT_COMMITTER_DATE": f"{COMMIT} +0000", "GIT_AUTHOR_DATE": f"{COMMIT} +0000"}
    def mk(cwd):
        def g(*a): return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *a], cwd=cwd, env=genv, capture_output=True, text=True, check=True).stdout.strip()
        return g
    def merges(path, nums):
        path.mkdir(); g = mk(path); g("init", "-q", "-b", "main"); (path / "f").write_text("0"); g("add", "f"); g("commit", "-qm", "base")
        out = {}
        for n in nums:
            g("checkout", "-qb", f"topic{n}"); (path / "f").write_text(str(n)); g("commit", "-qam", f"change {n}")
            g("checkout", "-q", "main"); g("merge", "-q", "--no-ff", "-m", f"Merge pull request #{n} from example-owner/topic{n}", f"topic{n}"); out[n] = g("rev-parse", "HEAD")
        return out
    OWN = merges(T / "repo", (41, 43, 45, 49, 51))       # in last-good, then #47: merged after it (main's run still going)
    G = mk(T / "repo"); G("checkout", "-qb", "topic47"); (T / "repo/f").write_text("47"); G("commit", "-qam", "change 47"); G("checkout", "-q", "main")
    G("merge", "-q", "--no-ff", "-m", "Merge pull request #47 from example-owner/topic47", "topic47"); OWN[47] = G("rev-parse", "HEAD")
    SC = T / "sib"; SIBM = merges(SC, (7,))
    (T / "state/releases/last-good").write_text(OWN[51] + "\n")

    # ---- a stand-in for GitHub's pull request read: what pr_state.merged asks the client for; a pull request in DOWN does not answer, one in NOTIME answers with no merge time
    DOWN, NOTIME, ASKED = set(), set(), []
    class FakeGH:
        repo_id = 0
        def request(self, method, path, **kw):
            m = re.fullmatch(r"/repos/(.+)/pulls/(\d+)", path); assert method == "GET" and m, (method, path)
            k = key(int(m.group(2)), m.group(1)); ASKED.append(k)
            if k in DOWN: raise _gh.GitHubDown(503, "stand-in outage")
            return {"number": int(m.group(2)), "state": "closed", "merged": True, "merged_at": None if k in NOTIME else iso(real(int(m.group(2))))}

    sys.path.insert(0, STACK); logging.disable(logging.INFO)
    fails = []; ran = []
    def check(name, cond, got=None):
        ran.append(name)
        if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))
    def rd(i): return json.loads((T / f"store/a/{i}.json").read_text())
    from stackshot.web import server
    from stackshot.core import config as _cfg
    from stackshot.github import ghsync as _gh
    from stackshot.github import pr_state as _prs
    from stackshot.service import checks as checks_svc, proofs as proofs_svc, released as released_svc, released_live as rlive_svc, event_waits as evwaits_svc, stall as stall_svc, telling
    from stackshot.web import publish as _web_publish
    from stackshot.web.tools import anchors as _wt_anchors, route as _wt_route
    _web_publish._publish = _wt_anchors._publish = _wt_route._publish = lambda: None
    released_svc._OWN_REPO[:] = [REPO]
    rlive_svc.HERE = T / "repo"
    telling.tell_woken = lambda *a, **k: None
    FAKE = FakeGH()
    checks_svc.check_gh = lambda repo: FAKE      # the one place a pull request is read: never the network

    def item(i, nxt, **meta):
        (T / f"store/a/{i}.json").write_text(json.dumps({"id": str(i), "subject": f"[home] item {i}", "description": "- A thing. It lives here. Done when done.", "status": "open",
                                                           "updated": now - 3600, "state_updated": now - 3600, "confirmed": now - 3600,
                                                           "metadata": {"owner": U["home-builder"], "mover": U["home-builder"], "project": "projects/alpha", "next": nxt, **meta}}))
    def phase(*items, anchors=()):
        for f in (T / "store/a").glob("*.json"): f.unlink()
        for i, nxt, meta in items: item(i, nxt, **meta)
        (T / "store/next-id").write_text("90")
        (T / "store/anchors.json").write_text(json.dumps({"projects/alpha": [{"url": u, "items": [f"a{i}" for i in ids], "added": 1, "by": "t"} for u, ids in anchors]}))
        _prs.reset(); [getattr(rlive_svc, nm, {}).clear() for nm in ("MERGED_AT", "MERGED_AT_SAID")]; rlive_svc.PROOF_GIT.clear(); evwaits_svc.EVW_SEEN[0] = None; ASKED.clear(); DOWN.clear(); NOTIME.clear()
    when = stall_svc.stall_when
    check("the stand-in's two times differ in the notice's words", when(real(41)) != when(COMMIT) and all(when(real(n)) != when(COMMIT) for n in (7, 43, 45, 47, 49, 51)), (when(real(41)), when(COMMIT)))
    def shows(name, text, n):
        check(f"{name}: the notice gives GitHub's merge time, not the merge commit's", when(real(n)) in text and when(COMMIT) not in text, text)
    merged_time = getattr(rlive_svc, "merged_time", lambda *a, **k: None)      # absent before the fix: the checks below fail, they do not stop the run
    def eventwait(i, event, **meta): return (i, "home-back: wait", {"wait_kind": "event", "wait_event": event, "ask_by": "2099-01-02", "mover": U["home-back"], "needs": [], **meta})

    try:
        # ---- 1. release.sh's call (released.py), for this repository's pull request and another repository's
        phase((1, "home-builder: release PR #41", {}), anchors=[(url(41), [1])])
        released_svc.released(url(41), sha=OWN[41])
        shows("released (this repository)", rd(1)["metadata"].get("reason", ""), 41)
        check("…read once from GitHub, through the one reader (the shared record carries the time)", ASKED == [key(41)] and _prs._SHARED[key(41)].get("merged_at") == real(41), (ASKED, _prs._SHARED.get(key(41))))
        _cfg.CFG["released"] = {"repos": {SIB: {"checkout": str(SC)}}}
        phase((2, f"home-builder: release PR {url(7, SIB)}", {}))
        released_svc.released(url(7, SIB), sha=SIBM[7])
        shows("released (another repository's pull request)", rd(2)["metadata"].get("reason", ""), 7)
        _cfg.CFG.pop("released", None)

        # ---- 2. the sweep of releases (released.py sweep_released)
        phase((3, "home-builder: release PR #43", {}), anchors=[(url(43), [3])])
        released_svc.sweep_released()
        shows("sweep-released", rd(3)["metadata"].get("reason", ""), 43)

        # ---- 3. the step proofs (proofs.py): a release step, a merge step (merged in HEAD, not yet in last-good), a release step of another repository
        _cfg.CFG["released"] = {"repos": {SIB: {"checkout": str(SC)}}}
        phase((4, "home-builder: release PR #45", {}), (5, "home-builder: merge PR #47", {}), (6, f"home-builder: release PR {url(7, SIB)}", {}), anchors=[(url(45), [4]), (url(47), [5])])
        proofs_svc.sweep_proofs()
        shows("step proof of a release step", rd(4)["metadata"].get("reason", ""), 45)
        shows("step proof of a merge step", rd(5)["metadata"].get("reason", ""), 47)
        shows("step proof of another repository's release step", rd(6)["metadata"].get("reason", ""), 7)
        check("…each pull request read once", sorted(ASKED) == sorted([key(45), key(47), key(7, SIB)]), ASKED)

        # ---- 4. the event waits (event_waits.py): the catch-up for a release of this repository and of another
        phase(eventwait(7, f"pr_released {key(49)}"), eventwait(8, f"pr_released {key(7, SIB)}"))
        fired = evwaits_svc.evwait_poll(now=now)
        check("the event waits on a release fire", set(fired) == {"a7", "a8"}, fired)
        shows("event wait on a release (this repository)", ((rd(7)["metadata"].get("woke") or {}).get("what", "")), 49)
        shows("event wait on a release (another repository)", ((rd(8)["metadata"].get("woke") or {}).get("what", "")), 7)
        _cfg.CFG.pop("released", None)

        # ---- 5. the time is kept: a pull request read once is not read again, and GitHub going down later changes nothing
        phase((9, "home-builder: release PR #49", {}), anchors=[(url(49), [9])])
        t1 = merged_time(REPO, 49, COMMIT)
        DOWN.add(key(49)); asked = len(ASKED)
        check("a kept merge time is given again with no read, whether or not GitHub answers", t1 == real(49) and merged_time(REPO, 49, COMMIT) == real(49) and len(ASKED) == asked, (t1, ASKED))

        # ---- 6. the fallback: GitHub down, or an answer with no merge time: the merge commit's time, one log line, the notice still goes
        for what, bad in (("GitHub does not answer", DOWN), ("GitHub's answer has no merge time", NOTIME)):
            phase((10, "home-builder: release PR #51", {}), anchors=[(url(51), [10])])
            bad.add(key(51))
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                released_svc.released(url(51), sha=OWN[51])
            reason = rd(10)["metadata"].get("reason", "")
            check(f"fallback ({what}): the release still settles the item, with the merge commit's time", rd(10)["status"] == "completed" and when(COMMIT) in reason and when(real(51)) not in reason, (rd(10)["status"], reason))
            lines = [l for l in err.getvalue().splitlines() if "merge time" in l]
            check(f"fallback ({what}): one log line says the commit's time is shown, and names the pull request", len(lines) == 1 and key(51) in lines[0] and "merge commit" in lines[0], err.getvalue())
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                merged_time(REPO, 51, COMMIT)
            check(f"fallback ({what}): asked again, it does not repeat the log line", "merge time" not in err.getvalue(), err.getvalue())
    finally:
        _cfg.CFG.pop("released", None)

    print(f"{len(ran) - len(fails)}/{len(ran)} passed" + (f" — FAILED: {', '.join(fails)}" if fails else ""))
    sys.exit(1 if fails else 0)


_parts.main(__file__, "merge_tools", [("generated_conflict", part_generated_conflict, []), ("snapshot_regen", part_snapshot_regen, []), ("merge_time", part_merge_time, [])])
