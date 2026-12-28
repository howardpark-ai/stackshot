#!/usr/bin/env python3
"""Scenario test for tools/lint_ratchet.py: CI fails on a ruff finding the base commit does not have, with no stored baseline.
Fixture data only: a throwaway git repository in a scratch folder (global git config off) with its own pyproject.toml, and the script run as a subprocess
with the real ruff.

Covers: findings the base has pass; a new finding fails and is named, as is a second finding of a rule in a file that had one; an edit that only moves lines
passes; a fixed finding passes; a renamed file keeps its count; code moved into another file fails; the base is the merge base, so what the base branch gained
later is not counted; a rule newly selected counts what the base already had; a base commit that does not exist is not a pass; a script with no .py suffix that
pyproject.toml lists is linted on both commits, and every such script of the tree is listed; the workflow step picks the base by the run (a two-commit push to
main, a queue/** push, a merge-queue entry, a manual run, a pull request) from a shallow checkout and writes no origin/main; no file is left in TMPDIR.

    tests/run-suite lint_ratchet   → exit 0 / 1"""
import json, os, subprocess, sys, tomllib
import yaml

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR)
import _scratch
tmp = _scratch.mkdtemp(prefix="lintratchet-")
SCRIPT = os.path.join(STACK, "tools", "lint_ratchet.py")

fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))

scratch = os.path.join(tmp, "t"); os.makedirs(scratch)
ENV = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": tmp, "TMPDIR": scratch, "LANG": "C.UTF-8", "GIT_CONFIG_GLOBAL": "/dev/null",
       "GIT_CONFIG_SYSTEM": "/dev/null",
       "GIT_AUTHOR_NAME": "T", "GIT_AUTHOR_EMAIL": "t@example.invalid", "GIT_COMMITTER_NAME": "T", "GIT_COMMITTER_EMAIL": "t@example.invalid"}
repo = os.path.join(tmp, "repo"); os.makedirs(repo)

def git(*args):
    r = subprocess.run(["git", *args], cwd=repo, env=ENV, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, (args, r.stderr)

def write(rel, text):
    with open(os.path.join(repo, rel), "w", encoding="utf-8") as f: f.write(text)

def ratchet(base="HEAD"):
    r = subprocess.run([sys.executable, SCRIPT, "check", "--base", base, "--root", repo], env=ENV, capture_output=True, text=True, timeout=300)
    return r.returncode, r.stdout + r.stderr

def pyproject(select):
    write("pyproject.toml", f"[tool.ruff.lint]\nselect = {json.dumps(select)}\n")

OLD = "import os\n\n\ndef f(x=[]):\n    return x\n\n\ndef g(y):\n    return y\n"
pyproject(["F"])
write("old.py", OLD)
git("init", "-q", "-b", "main")
git("add", "-A"); git("commit", "-q", "-m", "base")
rc, out = ratchet()
check("the findings the base has pass", rc == 0 and "no new finding" in out, (rc, out))

write("new.py", "print(nowhere)\n")
rc, out = ratchet()
check("a new undefined name fails and is named", rc == 1 and "new.py:1: F821" in out and "old.py" not in out, (rc, out))
os.remove(os.path.join(repo, "new.py"))

write("old.py", "import re\n" + OLD)
rc, out = ratchet()
check("a second finding of a rule in the same file fails", rc == 1 and "old.py:1: F401" in out and "1 on the base, 2 here" in out, (rc, out))

write("old.py", "# a line above\n\n" + OLD)
rc, out = ratchet()
check("a finding that only moved down the file passes", rc == 0, (rc, out))

write("old.py", OLD.replace("import os\n", ""))
rc, out = ratchet()
check("a fixed finding passes", rc == 0, (rc, out))
git("checkout", "-q", "--", "old.py")

git("mv", "old.py", "renamed.py")
rc, out = ratchet()
check("a renamed file keeps its count", rc == 0, (rc, out))
git("mv", "renamed.py", "old.py")

write("old.py", OLD.replace("import os\n", ""))
write("other.py", "import os\n")
git("add", "-A")
rc, out = ratchet()
check("code moved into another file counts as new there", rc == 1 and "other.py:1: F401" in out, (rc, out))
git("reset", "-q", "--hard")

git("checkout", "-q", "-b", "topic")
write("topic.py", "x = 1\n")
git("add", "-A"); git("commit", "-q", "-m", "topic")
git("checkout", "-q", "main")
write("old.py", OLD.replace("import os\n", ""))
git("commit", "-q", "-a", "-m", "main fixes one")
git("checkout", "-q", "topic")
rc, out = ratchet("main")
check("the base is the merge base, not the tip the base branch moved to", rc == 0, (rc, out))

pyproject(["F", "B006"])
rc, out = ratchet()
check("a newly selected rule counts what the base already had", rc == 0, (rc, out))

rc, out = ratchet("nowhere")
check("a base commit that does not exist is not a pass", rc == 2, (rc, out))

# a script with no suffix, listed in extend-include: its old findings are counted on the base too, a new one fails
write("pyproject.toml", '[tool.ruff]\nextend-include = ["tool"]\n[tool.ruff.lint]\nselect = ["F"]\n')
write("tool", "#!/usr/bin/env python3\nimport os\n")
git("add", "-A"); git("commit", "-q", "-m", "a script")
rc, out = ratchet()
check("the findings a listed script has on the base pass", rc == 0, (rc, out))
write("tool", "#!/usr/bin/env python3\nimport os\nprint(nowhere)\n")
rc, out = ratchet()
check("a new finding in a listed script fails", rc == 1 and "tool:3: F821" in out, (rc, out))
check("the base tree is removed", os.listdir(scratch) == [], os.listdir(scratch))

with open(os.path.join(STACK, "pyproject.toml"), "rb") as fh:
    listed = tomllib.load(fh)["tool"]["ruff"]["extend-include"]
scripts = []
for dirpath, dirs, names in os.walk(STACK):
    dirs[:] = [d for d in dirs if not d.startswith(".") and d != "node_modules"]
    for n in names:
        path = os.path.join(dirpath, n)
        if n.endswith((".py", ".pyi")) or os.path.islink(path) or not os.path.isfile(path): continue
        with open(path, "rb") as fh: first = fh.readline(200)
        if first.startswith(b"#!") and (b"python" in first or b"uv run" in first): scripts.append(os.path.relpath(path, STACK))
check("every Python script with no .py suffix is linted", sorted(scripts) == sorted(listed), (scripts, listed))

# the workflow step: run its shell in a shallow checkout of a fixture origin, with a stand-in `uv` that records the base it was given
with open(os.path.join(STACK, ".github", "workflows", "tests.yml"), encoding="utf-8") as fh:
    jobs = yaml.safe_load(fh)["jobs"]
step = next(s for s in jobs["suites"]["steps"] if s.get("name") == "no new lint finding")
early = next(s for s in jobs["shards"]["steps"] if s.get("name") == "no new lint finding, before the shards start")
check("the shards wait for the early lint check, which runs for a large pull request selection only",
      "shards" in jobs["measure"]["needs"] and "needs.shards.result == 'success'" in jobs["measure"]["if"]
      and early["if"] == "github.event_name == 'pull_request' && steps.plan.outputs.large == 'true'" and "continue-on-error" not in early, early)
check("the early lint check runs the gate's ratchet against a pull request's base",
      early["run"].endswith("python tools/lint_ratchet.py check --base HEAD^1") and "python tools/lint_ratchet.py check --base \"$base\"" in step["run"], early["run"])
origin = os.path.join(tmp, "origin"); os.makedirs(origin)
shas = []
repo = origin
git("init", "-q", "-b", "main")
for n in range(4):
    write("f", f"{n}\n"); git("add", "-A"); git("commit", "-q", "-m", f"c{n}")
    shas.append(subprocess.run(["git", "rev-parse", "HEAD"], cwd=origin, env=ENV, capture_output=True, text=True, check=True).stdout.strip())
git("branch", "queue/g")
git("reset", "-q", "--hard", shas[1])        # main: c0 c1; queue/g: c2 c3 on top
stand = os.path.join(tmp, "bin"); os.makedirs(stand)
with open(os.path.join(stand, "uv"), "w") as fh: fh.write('#!/bin/sh\nfor a; do last=$a; done\ngit merge-base "$last" HEAD\n')
os.chmod(os.path.join(stand, "uv"), 0o755)

def picks(name, branch, event, ref, want, **extra):
    repo_dir = os.path.join(tmp, "co-" + name)
    subprocess.run(["git", "clone", "-q", "--depth=2", "--branch", branch, "file://" + origin, repo_dir], env=ENV, check=True, capture_output=True, timeout=60)
    subprocess.run(["git", "update-ref", "-d", "refs/remotes/origin/main"], cwd=repo_dir, env=ENV, check=True, capture_output=True, timeout=60)
    env = {**ENV, "PATH": stand + os.pathsep + ENV["PATH"], "EVENT": event, "REF": ref, "QUEUE_BASE": "", "BEFORE": "", **extra}
    r = subprocess.run(["bash", "-e", "-c", step["run"]], cwd=repo_dir, env=env, capture_output=True, text=True, timeout=120)
    main = subprocess.run(["git", "rev-parse", "--verify", "-q", "refs/remotes/origin/main"], cwd=repo_dir, env=ENV, capture_output=True, timeout=60)
    check(name, r.returncode == 0 and r.stdout.strip().splitlines()[-1:] == [want] and main.returncode != 0, (r.returncode, r.stdout, r.stderr, want))

picks("a push of several commits to main compares with the tip before it", "queue/g", "push", "refs/heads/main", shas[0], BEFORE=shas[0])
picks("a queue branch compares with main", "queue/g", "push", "refs/heads/queue/g", shas[1])
picks("a manual run on a branch compares with main", "queue/g", "workflow_dispatch", "refs/heads/g", shas[1])
picks("a merge-queue entry compares with the queue's base", "queue/g", "merge_group", "refs/heads/gh-readonly-queue/main/pr-1", shas[1], QUEUE_BASE=shas[1])
picks("a pull request compares with its first parent", "queue/g", "pull_request", "refs/pull/1/merge", shas[2])

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
