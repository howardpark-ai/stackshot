#!/usr/bin/env python3
"""tests/vm_test_workflow_scenario.py: .github/workflows/vm-test.yml. Its three shell steps run as written, on a throwaway repository and a stub gh."""
import os, re, subprocess, sys
from pathlib import Path

import _scratch

ROOT = Path(__file__).resolve().parent.parent
TEXT = (ROOT / ".github/workflows/vm-test.yml").read_text()
tmp = Path(_scratch.mkdtemp(prefix="vm-test-"))
passed = failed = 0


def check(name, ok, detail=""):
    global passed, failed
    passed, failed = passed + bool(ok), failed + (not ok)
    if not ok:
        print(f"FAIL {name} {detail}")


def step(name):
    """the `run: |` block of the step of this name"""
    lines = TEXT.split("\n")
    at = next(i for i, x in enumerate(lines) if x.strip() == f"- name: {name}")
    at = next(i for i in range(at, len(lines)) if lines[i].strip() == "run: |")
    body = []
    for line in lines[at + 1:]:
        if line and not line.startswith(" " * 10):
            break
        body.append(line[10:])
    return "\n".join(body)


ENV = {**{k: v for k, v in os.environ.items() if not k.startswith("GIT_")}, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull}
WHO = {f"GIT_{who}_{what}": value for who in ("AUTHOR", "COMMITTER") for what, value in (("NAME", "t"), ("EMAIL", "t@example.invalid"))}


def sh(script, cwd, **env):
    return subprocess.run(["bash", "-e", "-c", script], cwd=cwd, env={**ENV, **env}, capture_output=True, text=True, timeout=60)


def git(cwd, *args, stdin=None):
    return subprocess.run(["git", "-C", str(cwd), *args], env={**ENV, **WHO}, check=True, capture_output=True, text=True, input=stdin, timeout=60).stdout.strip()


def write(path, text, mode=0o644):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    path.chmod(mode)


# ---- what the file asks for
check("starts on a test branch's push alone", re.search(r"^on:\n  push:\n    branches: \['vm/\*/_test/\*'\]\npermissions:", TEXT, re.M))
check("no secret and no right to write", "secrets." not in TEXT and not re.search(r":\s*write", TEXT))
check("hosted runners only", re.findall(r"runs-on: (.*)", TEXT) == ["ubuntu-latest", "ubuntu-latest"])
check("one run a branch, the newer one", "group: vm-test-${{ github.ref }}\n  cancel-in-progress: true" in TEXT)
check("the branch's code gets no token", TEXT.count("github.token") == 1 and "persist-credentials: false" in TEXT)

# ---- not while the queue waits
stubs = tmp / "bin"
write(stubs / "gh", """#!/bin/sh
case $2 in
    *status=queued*) echo "$QUEUED" ;;
    *status=in_progress*) echo 7 ;;
    */runs/7/jobs*) echo "$WAITING_JOBS" ;;
    *) exit 9 ;;
esac
""", 0o755)
gate = step("not while the merge queue waits for a runner")
for queued, jobs, code in (("0", "0", 0), ("1", "0", 1), ("0", "2", 1), ("", "0", 2)):
    got = sh(gate, tmp, PATH=f"{stubs}:{ENV['PATH']}", GITHUB_REPOSITORY="example-account/example", QUEUED=queued, WAITING_JOBS=jobs).returncode
    check(f"queue gate: {queued!r} runs and {jobs!r} jobs waiting", (got == 0) is (code == 0), got)

# ---- the changed files on their commit of main, and the changed suites
repo = tmp / "repo"
repo.mkdir()
git(repo, "init", "-q", "-b", "main")
for path, text in (("kept", "kept\n"), ("gone", "x\n"), ("tests/old_scenario.py", "old\n"), ("tests/edited_scenario.py", "before\n")):
    write(repo / path, text)
git(repo, "add", "-A")
git(repo, "commit", "-q", "-m", "main")
base = git(repo, "rev-parse", "HEAD")
git(repo, "update-ref", "refs/remotes/origin/main", base)
git(repo, "switch", "-q", "--orphan", "test-branch")
for path, text in (("tests/edited_scenario.py", "after\n"), ("tests/new_scenario.py", "new\n"), ("tests/look_check.py", "c\n"), ("tests/_helper.py", "h\n")):
    write(repo / path, text)
git(repo, "add", "-A")
git(repo, "commit", "-q", "-F", "-", stdin=f"test run of a VM branch\n\nbase: {base}\ndeleted: gone\n")
overlaid = sh(step("put the changed files on their commit of main"), repo)
check("overlay runs", overlaid.returncode == 0, overlaid.stderr)
check("main's files, the branch's over them, the deleted ones gone", (repo / "kept").is_file() and not (repo / "gone").exists()
      and (repo / "tests/old_scenario.py").is_file() and (repo / "tests/edited_scenario.py").read_text() == "after\n")
check("one commit on main's", git(repo, "rev-parse", "HEAD~1") == base)

write(repo / "tests/run-suite", '#!/bin/sh\necho "$1" >> "$RAN"\n[ "$1" != "$BROKEN" ]\n', 0o755)
suites, ran = step("the changed test suites"), tmp / "ran"
for broken, code in (("none", 0), ("edited", 1)):
    ran.write_text("")
    got = sh(suites, repo, RAN=str(ran), BROKEN=broken, RUNNER_TEMP=str(tmp))
    check(f"changed suites alone run, {broken} broken", sorted(ran.read_text().split()) == ["edited", "new"] and (got.returncode == 0) is (code == 0),
          (ran.read_text(), got.stdout, got.stderr))
check("a browser check is named, not run", "look_check.py needs a browser" in got.stdout)

git(repo, "update-ref", "refs/remotes/origin/main", git(repo, "commit-tree", "-m", "elsewhere", git(repo, "rev-parse", f"{base}^{{tree}}")))
git(repo, "switch", "-q", "-f", "test-branch")
check("a base that is not on main is refused", sh(step("put the changed files on their commit of main"), repo).returncode != 0)

print(f"{passed}/{passed + failed} checks passed")
sys.exit(1 if failed else 0)
