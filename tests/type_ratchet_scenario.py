#!/usr/bin/env python3
"""Scenario test for tools/type_ratchet.py: CI fails on a pyright error in stackshot/model that the base commit does not have.
Fixture data only: a throwaway git repository in a scratch folder (global git config off) with its own pyproject.toml, and the script run as a subprocess
with the real pyright. The counting it shares with the lint ratchet (moved lines, renames, the merge base) is tests/lint_ratchet_scenario.py's.

Covers: errors the base has pass; a new error fails and is named; an error that a change outside stackshot/model causes inside it fails; an error outside
stackshot/model is not counted; a fixed error passes; a run that reads no file is not a pass.

    tests/run-suite type_ratchet   → exit 0 / 1"""
import os, subprocess, sys

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR)
import _scratch
tmp = _scratch.mkdtemp(prefix="typeratchet-")
SCRIPT = os.path.join(STACK, "tools", "type_ratchet.py")

fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))

repo = os.path.join(tmp, "repo"); os.makedirs(repo)
ENV = {**os.environ, "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null",
       "GIT_AUTHOR_NAME": "T", "GIT_AUTHOR_EMAIL": "t@example.invalid", "GIT_COMMITTER_NAME": "T", "GIT_COMMITTER_EMAIL": "t@example.invalid"}

def git(*args):
    subprocess.run(["git", *args], cwd=repo, env=ENV, capture_output=True, text=True, timeout=60, check=True)

def write(name, text):
    p = os.path.join(repo, name); os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f: f.write(text)

def ratchet():
    r = subprocess.run([sys.executable, SCRIPT, "check", "--root", repo, "--base", "main"], env=ENV, capture_output=True, text=True, timeout=600)
    return r.returncode, r.stdout + r.stderr

OLD = "def old() -> int:\n    return 'old'\n"
CORE = "def name() -> str:\n    return 'n'\n"
USE = "from core import name\n\ndef use() -> str:\n    return name()\n"
write("pyproject.toml", '[tool.pyright]\ntypeCheckingMode = "basic"\n')
write("stackshot/model/a.py", OLD)
write("stackshot/model/use.py", USE)
write("core.py", CORE)
git("init", "-q", "-b", "main"); git("add", "-A"); git("commit", "-q", "-m", "base"); git("checkout", "-q", "-b", "change")

rc, out = ratchet()
check("an error the base has passes", rc == 0 and "no new finding (1 here, 1 on" in out, (rc, out))
write("stackshot/model/a.py", OLD + "\ndef new() -> int:\n    return 'new'\n")
rc, out = ratchet()
check("a new error fails and is named", rc == 1 and "stackshot/model/a.py:5: reportReturnType" in out and "1 on the base, 2 here" in out, (rc, out))
write("stackshot/model/a.py", OLD)
write("core.py", "def name() -> int:\n    return 1\n")
rc, out = ratchet()
check("an error a change outside stackshot/model causes in it fails", rc == 1 and "stackshot/model/use.py:4: reportReturnType" in out, (rc, out))
write("core.py", CORE + "\ndef bad() -> int:\n    return 'bad'\n")
rc, out = ratchet()
check("an error outside stackshot/model is not counted", rc == 0, (rc, out))
write("stackshot/model/a.py", "def old() -> int:\n    return 1\n")
rc, out = ratchet()
check("a fixed error passes", rc == 0 and "no new finding (0 here, 1 on" in out, (rc, out))
write("pyproject.toml", '[tool.pyright]\ntypeCheckingMode = "basic"\nexclude = ["stackshot"]\n')
os.remove(os.path.join(repo, "stackshot/model/a.py")); os.remove(os.path.join(repo, "stackshot/model/use.py"))
rc, out = ratchet()
check("a run that reads no file is not a pass", rc == 2 and "could not judge" in out, (rc, out))

print(f"{len(ran) - len(fails)}/{len(ran)} passed")
sys.exit(1 if fails else 0)
