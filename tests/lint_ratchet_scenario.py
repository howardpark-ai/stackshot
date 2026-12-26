#!/usr/bin/env python3
"""Scenario test for tools/lint_ratchet.py: CI fails on a new ruff finding only, and the baseline of old findings can only shrink.
Fixture data only: a throwaway git repository in a scratch folder (global git config off) with its own pyproject.toml, and the script run as a subprocess
with the real ruff.

Covers: `update` records the findings already there and `check` then passes; a new finding fails and is named; a second finding of a recorded rule in the
same file fails; an edit that only moves lines passes; `update` refuses to record a new finding; a baseline grown by hand passes alone and fails against the
base commit; a fixed finding passes, is reported, and `update` drops it; code moved to another file fails until `update`, which accepts it; a rule newly
selected has its findings recorded; a base commit that does not exist is not a pass.

    tests/run-suite lint_ratchet   → exit 0 / 1"""
import json, os, subprocess, sys

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR)
import _scratch
tmp = _scratch.mkdtemp(prefix="lintratchet-")
SCRIPT = os.path.join(STACK, "tools", "lint_ratchet.py")

fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))

ENV = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": tmp, "LANG": "C.UTF-8", "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null",
       "GIT_AUTHOR_NAME": "T", "GIT_AUTHOR_EMAIL": "t@example.invalid", "GIT_COMMITTER_NAME": "T", "GIT_COMMITTER_EMAIL": "t@example.invalid"}
repo = os.path.join(tmp, "repo"); os.makedirs(os.path.join(repo, "tools"))

def git(*args):
    r = subprocess.run(["git", *args], cwd=repo, env=ENV, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, (args, r.stderr)

def write(rel, text):
    with open(os.path.join(repo, rel), "w", encoding="utf-8") as f: f.write(text)

def ratchet(*args):
    r = subprocess.run([sys.executable, SCRIPT, *args, "--root", repo], env=ENV, capture_output=True, text=True, timeout=300)
    return r.returncode, r.stdout + r.stderr

def recorded():
    with open(os.path.join(repo, "tools", "lint_baseline.json"), encoding="utf-8") as f: return json.load(f)["findings"]

def pyproject(select):
    write("pyproject.toml", f"[tool.ruff.lint]\nselect = {json.dumps(select)}\n")

pyproject(["F"])
write("old.py", "import os\n\ndef f(x=[]):\n    return x\n")
git("init", "-q", "-b", "main")
rc, out = ratchet("update")
check("update records the findings already there", rc == 0 and recorded() == {"old.py": {"F401": 1}}, (rc, out))
git("add", "-A"); git("commit", "-q", "-m", "base")
rc, out = ratchet("check", "--base", "HEAD")
check("check passes on the recorded findings", rc == 0, (rc, out))

write("new.py", "print(nowhere)\n")
rc, out = ratchet("check")
check("a new undefined name fails and is named", rc == 1 and "new.py:1: F821" in out and "old.py" not in out, (rc, out))
rc, out = ratchet("update")
check("update refuses to record a new finding", rc == 1 and "F821: 0 -> 1" in out and "new.py" not in recorded(), (rc, out))
os.remove(os.path.join(repo, "new.py"))

write("old.py", "import os\nimport re\n")
rc, out = ratchet("check")
check("a second finding of a recorded rule in the same file fails", rc == 1 and "old.py:2: F401" in out, (rc, out))
write("tools/lint_baseline.json", json.dumps({"select": ["F"], "findings": {"old.py": {"F401": 2}}}))
rc, out = ratchet("check")
check("a baseline grown by hand passes without a base", rc == 0, (rc, out))
rc, out = ratchet("check", "--base", "HEAD")
check("a baseline grown by hand fails against the base commit", rc == 1 and "F401: 1 -> 2" in out, (rc, out))
git("checkout", "-q", "--", "tools/lint_baseline.json")

write("old.py", "# a line above\n\nimport os\n")
rc, out = ratchet("check", "--base", "HEAD")
check("a finding that only moved down the file passes", rc == 0, (rc, out))

write("old.py", "")
write("moved.py", "import os\n")
rc, out = ratchet("check")
check("code moved to another file fails until the baseline is updated", rc == 1 and "moved.py:1: F401" in out, (rc, out))
rc, out = ratchet("update")
check("update accepts a move, the rule's total being unchanged", rc == 0 and recorded() == {"moved.py": {"F401": 1}}, (rc, out))
rc, out = ratchet("check", "--base", "HEAD")
check("the moved baseline passes against the base commit", rc == 0, (rc, out))

write("moved.py", "")
rc, out = ratchet("check")
check("a fixed finding passes and is reported", rc == 0 and "1 recorded finding(s) are gone" in out, (rc, out))
rc, out = ratchet("update")
check("update drops a fixed finding", rc == 0 and recorded() == {}, (rc, out))

pyproject(["F", "B006"])
write("old.py", "def f(x=[]):\n    return x\n")
rc, out = ratchet("update")
check("a newly selected rule has its findings recorded", rc == 0 and recorded() == {"old.py": {"B006": 1}}, (rc, out))
rc, out = ratchet("check", "--base", "HEAD")
check("and passes against a base that did not select it", rc == 0, (rc, out))

rc, out = ratchet("check", "--base", "nowhere")
check("a base commit that does not exist is not a pass", rc == 2, (rc, out))

print(f"{len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
