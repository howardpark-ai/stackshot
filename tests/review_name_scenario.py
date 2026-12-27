#!/usr/bin/env python3
"""Scenario test for tools/review_name.py: the name `review` is one commit status posted from outside this repository, so no workflow takes it.
The script runs as a subprocess, on this checkout and on throwaway git repositories in a scratch folder (global git config off). The fixture texts are put
together from NAME, so this file itself holds no posting the checkout run would refuse.

Covers: this checkout passes; a job id or name `review` (any case, flow style, a quoted expression, a matrix value) fails; a workflow that is not YAML fails;
a status or check action given the name, and a tracked script (under tests/ too) that posts it, fail; another context, a step named `review` beside a read of
check runs, an artifact of that name and Markdown pass; a folder that is no checkout is exit 2; the required `suites` job runs it.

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

r = subprocess.run([sys.executable, SCRIPT, "--repo", STACK], env=ENV, capture_output=True, text=True, timeout=120)
check("this checkout passes", r.returncode == 0, (r.returncode, r.stderr))

NAME = "review"
W = ".github/workflows/w.yml"
HEAD = "on: pull_request\njobs:\n"
STEPS = HEAD + "  a:\n    steps:\n"
API = "gh api repos/o/r/statuses/$SHA -f state=success "
POST = API + "-f context=" + NAME
RUNS = "gh api repos/o/r/check-runs "
want(0, "a step id and a word are not the name", {W: HEAD + f"  advisory:\n    steps:\n      - id: {NAME}\n        run: echo {NAME}\n"})
want(1, "a job id", {W: HEAD + f"  {NAME}:\n    runs-on: x\n"})
want(1, "a job name, any case", {W: HEAD + f"  a:\n    name: {NAME.title()}\n"})
want(1, "a job in flow style", {W: f"on: pull_request\njobs: {{{NAME}: {{runs-on: x}}}}\n"})
want(1, "a name that is an expression of the word", {W: HEAD + f"  a:\n    name: ${{{{ '{NAME}' }}}}\n"})
want(1, "a name that formats the word", {W: HEAD + f"  a:\n    name: ${{{{ format('{{0}}', '{NAME}') }}}}\n"})
want(1, "a matrix value in the name", {W: HEAD + f"  a:\n    name: ${{{{ matrix.n }}}}\n    strategy:\n      matrix:\n        n: [lint, {NAME}]\n"})
want(0, "a matrix name that only holds the word", {W: HEAD + f"  a:\n    name: check ${{{{ matrix.n }}}}\n    strategy:\n      matrix:\n        n: [{NAME}]\n"})
want(1, "a workflow that cannot be read", {W: HEAD + "  a: [\n"})
want(1, "a step that posts the status", {W: STEPS + f"      - run: {POST}\n"})
want(1, "a context in backticks", {W: STEPS + f"      - uses: actions/github-script@v7\n        with:\n          script: github.rest.repos.createCommitStatus({{context: `{NAME}`}})\n"})
want(0, "another context", {W: STEPS + f"      - run: {POST}-size\n"})
want(1, "a status action given the context", {W: STEPS + f"      - uses: o/commit-status@v1\n        with:\n          context: {NAME}\n"})
want(1, "a check action given the name", {W: STEPS + f"      - uses: o/checks-action@v1\n        with:\n          name: {NAME}\n"})
want(0, "an artifact of that name", {W: STEPS + f"      - uses: actions/upload-artifact@v4\n        with:\n          name: {NAME}\n"})
want(0, "a step of that name beside a read of check runs", {W: STEPS + f"      - name: {NAME}\n        run: {RUNS}--jq .total_count\n"})
want(1, "a check run made with a field", {"tools/post.sh": RUNS + f"-f name={NAME} -f head_sha=$1\n"})
want(1, "a check run made in github-script", {W: STEPS + f"      - uses: actions/github-script@v7\n        with:\n          script: github.rest.checks.create({{...context.repo, name: '{NAME}'}})\n"})
want(1, "a PyGithub status", {"tools/post.py": f"commit.create_status('success', context='{NAME}')\n"})
want(1, "a PyGithub check run", {"tools/post.py": f"repo.create_check_run(name='{NAME}', head_sha=sha)\n"})
want(1, "a context held in a context variable", {W: STEPS + f"      - env:\n          STATUS_CONTEXT: {NAME}\n        run: {API}-f context=$STATUS_CONTEXT\n"})
want(1, "a context held in another variable", {"tools/post.sh": f"CTX={NAME}\n" + API + '-f context="$CTX"\n'})
want(1, "a context held in a JS constant", {"tools/post.js": f"const R = '{NAME}';\nawait github.rest.repos.createCommitStatus({{context: R}});\n"})
want(0, "a variable of that value that is no context", {"tools/post.sh": f"KIND={NAME}\n" + API + "-f context=size -f description=$KIND\n"})
want(1, "a context split over two lines", {"tools/post.sh": API + "-f context=\\\n" + NAME + "\n"})
want(1, "a tracked script that posts the status", {"tools/post.sh": f"#!/bin/sh\n{POST}\n"})
want(1, "a posting script under tests/", {"tests/post.sh": POST + "\n"})
want(1, "a JSON body that posts the status", {"tools/post.sh": "curl -d '{\"context\": \"" + NAME + "\"}' \"$API/statuses/$1\"\n"})
want(0, "the same words in Markdown", {"notes.md": POST + "\n"})

r = subprocess.run([sys.executable, SCRIPT, "--repo", os.path.join(tmp, "no-such")], env=ENV, capture_output=True, text=True, timeout=60)
check("a folder that is no checkout is not a pass", r.returncode == 2, (r.returncode, r.stderr))
with open(os.path.join(STACK, ".github", "workflows", "tests.yml"), encoding="utf-8") as f:
    steps = yaml.safe_load(f)["jobs"]["suites"]["steps"]
check("the required `suites` job runs it", any("tools/review_name.py" in s.get("run", "") for s in steps))

print(f"review_name: {len(ran) - len(fails)}/{len(ran)} checks passed")
sys.exit(1 if fails else 0)
