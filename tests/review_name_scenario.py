#!/usr/bin/env python3
"""Scenario test for tools/review_name.py: the name `review` is one commit status posted from outside this repository, so no workflow takes it.
Fixture data only: a throwaway git repository in a scratch folder (global git config off), and the script run as a subprocess.

Covers: a job id or name `review` (any case, flow style too) fails; a workflow that is not YAML fails; a workflow step or a tracked script that posts the
status fails; another context, a step id and the same words under tests/ pass; a folder that is no checkout is exit 2; the required `suites` job runs it.

    tests/run-suite review_name   (or python3 with PyYAML)   → exit 0 / 1"""
import os, subprocess, sys

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR)
import _scratch
import yaml
tmp = _scratch.mkdtemp(prefix="reviewname-")
SCRIPT = os.path.join(STACK, "tools", "review_name.py")
ENV = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": tmp, "LANG": "C.UTF-8",
       "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null"}

fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))

def run(label, files):
    repo = os.path.join(tmp, f"r{len(ran)}")
    for path, text in files.items():
        full = os.path.join(repo, path); os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8") as f: f.write(text)
    for args in (["init", "-q"], ["add", "-A"]): subprocess.run(["git", "-C", repo, *args], env=ENV, check=True)
    return subprocess.run([sys.executable, SCRIPT, "--repo", repo], env=ENV, capture_output=True, text=True, timeout=60)

def want(code, label, files):
    r = run(label, files)
    check(label, r.returncode == code, (r.returncode, r.stderr))

W = ".github/workflows/w.yml"
HEAD = "on: pull_request\njobs:\n"
POST = "gh api repos/o/r/statuses/$SHA -f state=success -f context=review"
want(0, "a step id and a word are not the name", {W: HEAD + "  advisory:\n    steps:\n      - id: review\n        run: echo review\n"})
want(1, "a job id", {W: HEAD + "  review:\n    runs-on: x\n"})
want(1, "a job name, any case", {W: HEAD + "  a:\n    name: Review\n"})
want(1, "a job in flow style", {W: "on: pull_request\njobs: {review: {runs-on: x}}\n"})
want(1, "a workflow that cannot be read", {W: HEAD + "  a: [\n"})
want(1, "a step that posts the status", {W: HEAD + f"  a:\n    steps:\n      - run: {POST}\n"})
want(0, "another context", {W: HEAD + f"  a:\n    steps:\n      - run: {POST}-size\n"})
want(1, "a tracked script that posts the status", {"tools/post.sh": f"#!/bin/sh\n{POST}\n"})
want(1, "a JSON body that posts the status", {"tools/post.sh": "curl -d '{\"context\": \"review\"}' \"$API/statuses/$1\"\n"})
want(0, "the same words under tests/", {"tests/x.sh": POST + "\n"})

r = subprocess.run([sys.executable, SCRIPT, "--repo", os.path.join(tmp, "no-such")], env=ENV, capture_output=True, text=True, timeout=60)
check("a folder that is no checkout is not a pass", r.returncode == 2, (r.returncode, r.stderr))
with open(os.path.join(STACK, ".github", "workflows", "tests.yml"), encoding="utf-8") as f:
    steps = yaml.safe_load(f)["jobs"]["suites"]["steps"]
check("the required `suites` job runs it", any("tools/review_name.py" in s.get("run", "") for s in steps))

print(f"review_name: {len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
