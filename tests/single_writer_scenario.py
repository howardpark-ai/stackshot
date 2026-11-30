#!/usr/bin/env python3
"""Scenario test for tools/single_writer.py: a file written by one step (a generator) is not edited by hand in a pull request.
Fixture data only: a throwaway git repository in a scratch folder (global git config off) that holds the list `.github/single-writer-files`, a
stand-in `tools/tool_text.py` (its `check` passes when tests/tool_text.snapshot.json equals source.txt, as the real one passes when the snapshot is the
live text), and the script run as a subprocess with --base and --head.

Covers: an empty list or a list of comments passes; a change to an unlisted file passes; the listed file edited the way the generator writes it passes;
the listed file edited by hand (a value the generator does not write) fails, and the output names the file and the command that refreshes it; the source
changed with the file regenerated passes; the source changed with the file left as it was fails; a PR that does not touch the listed file passes even when the
file is stale on its own; a listed file deleted, renamed away, or replaced by a rename onto it from a changed file fails; a listed path no generator is
known for is a configuration error whatever the PR changes; the list's comments, blank lines and surrounding spaces are read; the real list of this repository
names only files with a generator.

    tests/run-suite single_writer   (or python3, stdlib only)   → exit 0 / 1"""
import importlib.util, os, subprocess, sys

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR)
import _scratch
tmp = _scratch.mkdtemp(prefix="singlewriter-")
SCRIPT = os.path.join(STACK, "tools", "single_writer.py")

fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:700]}" if got is not None else ""))

ENV = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": tmp, "LANG": "C.UTF-8",
       "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null", "GIT_TERMINAL_PROMPT": "0",
       "GIT_AUTHOR_NAME": "T", "GIT_AUTHOR_EMAIL": "t@example.invalid", "GIT_COMMITTER_NAME": "T", "GIT_COMMITTER_EMAIL": "t@example.invalid"}
SNAP = "tests/tool_text.snapshot.json"
LIST = ".github/single-writer-files"
FAKE_GEN = '''import sys
src = open("source.txt").read()
snap = open("tests/tool_text.snapshot.json").read()
if sys.argv[1] == "check":
    sys.exit(0 if snap == "snapshot of: " + src else 1)
'''

def git(repo, *args):
    r = subprocess.run(["git", *args], cwd=repo, env=ENV, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, (args, r.stderr)
    return r.stdout.strip()

def write(repo, rel, text):
    p = os.path.join(repo, rel); os.makedirs(os.path.dirname(p) or repo, exist_ok=True)
    with open(p, "w", encoding="utf-8") as f: f.write(text)

def generate(repo):
    write(repo, SNAP, "snapshot of: " + open(os.path.join(repo, "source.txt")).read())

n = [0]
def fresh(list_text):
    """a repository whose first commit (the base) holds the list, the stand-in generator, a source and its generated snapshot."""
    n[0] += 1
    repo = os.path.join(tmp, f"r{n[0]}"); os.makedirs(repo)
    git(repo, "init", "-q", "-b", "main")
    write(repo, LIST, list_text); write(repo, "tools/tool_text.py", FAKE_GEN)
    write(repo, "source.txt", "one\n"); generate(repo); write(repo, "other.txt", "x\n")
    git(repo, "add", "-A"); git(repo, "commit", "-q", "-m", "base")
    git(repo, "checkout", "-q", "-b", "pr")
    return repo

def verdict(repo, extra=None):
    git(repo, "add", "-A"); git(repo, "commit", "-q", "--allow-empty", "-m", "change")
    r = subprocess.run([sys.executable, SCRIPT, "--repo", repo, "--base", "main", "--head", "pr"], env=ENV, cwd=repo, capture_output=True, timeout=120)
    return r.returncode, (r.stdout + r.stderr).decode("utf-8", "replace")

HEADER = "# the files one step writes\n\n"
LISTED = HEADER + SNAP + "\n"

rc, out = verdict(fresh(""))
check("an empty list passes", rc == 0, (rc, out))
repo = fresh(HEADER)
write(repo, SNAP, "by hand\n")
rc, out = verdict(repo)
check("a list of comments only passes, whatever changes", rc == 0, (rc, out))

repo = fresh(LISTED)
write(repo, "other.txt", "y\n")
rc, out = verdict(repo)
check("a change to an unlisted file passes", rc == 0, (rc, out))

repo = fresh(LISTED)
write(repo, "source.txt", "two\n"); generate(repo)
rc, out = verdict(repo)
check("the listed file edited by the generator passes", rc == 0, (rc, out))

repo = fresh(LISTED)
write(repo, SNAP, "snapshot of: one\nand a line by hand\n")
rc, out = verdict(repo)
check("the listed file edited by hand fails", rc == 1, (rc, out))
check("the failure names the file and the refresh command", SNAP in out and "python3 tools/tool_text.py update" in out, out)

repo = fresh(LISTED)
write(repo, "source.txt", "two\n")
rc, out = verdict(repo)
check("the source changed and the listed file left as it was passes: it is not edited", rc == 0, (rc, out))

repo = fresh(LISTED)
write(repo, "source.txt", "two\n"); write(repo, SNAP, "snapshot of: three\n")
rc, out = verdict(repo)
check("the listed file written for a source other than the PR's fails", rc == 1, (rc, out))

repo = fresh(LISTED)
write(repo, "source.txt", "two\n"); generate(repo); write(repo, "source.txt", "three\n")
rc, out = verdict(repo)
check("the file regenerated and the source changed again afterwards fails", rc == 1, (rc, out))

repo = fresh(LISTED)
os.remove(os.path.join(repo, SNAP))
rc, out = verdict(repo)
check("a listed file deleted fails", rc == 1 and SNAP in out and "deleted" in out, (rc, out))

repo = fresh(LISTED)
git(repo, "mv", SNAP, "tests/moved.json")
rc, out = verdict(repo)
check("a listed file renamed away fails", rc == 1 and SNAP in out and "renamed" in out, (rc, out))

repo = fresh(LISTED)
git(repo, "rm", "-q", SNAP); os.remove(os.path.join(repo, "other.txt"))
write(repo, SNAP, "snapshot of: one\nedited\n")
rc, out = verdict(repo)
check("another file renamed onto the listed path with other content fails", rc == 1 and SNAP in out, (rc, out))

repo = fresh(LISTED)
git(repo, "rm", "-q", SNAP); generate(repo)
rc, out = verdict(repo)
check("the listed file deleted and written again by the generator passes (no change)", rc == 0, (rc, out))

repo = fresh(HEADER + "  " + SNAP + "  \n# docs/other.md\n\n")
write(repo, SNAP, "by hand\n")
rc, out = verdict(repo)
check("a path with spaces around it is read, a comment line is not a path", rc == 1, (rc, out))

repo = fresh(HEADER + "stackshot.example.toml\n")
write(repo, "other.txt", "y\n")
rc, out = verdict(repo)
check("a listed path no generator is known for is a configuration error", rc == 2 and "stackshot.example.toml" in out and "generator" in out, (rc, out))

repo = fresh("")
os.remove(os.path.join(repo, LIST))
rc, out = verdict(repo)
check("a repository with no list file passes", rc == 0, (rc, out))

# the repository's own list: every path has a generator
spec = importlib.util.spec_from_file_location("single_writer", SCRIPT); sw = importlib.util.module_from_spec(spec); spec.loader.exec_module(sw)
real = sw.read_list(open(os.path.join(STACK, LIST), encoding="utf-8").read())
check("the list of this repository names the tool-text snapshot", SNAP in real, real)
check("every file the list of this repository names has a generator", all(p in sw.GENERATORS for p in real), real)

if fails: print(f"{len(fails)} of {len(ran)} checks failed"); sys.exit(1)
print(f"ok: single_writer, {len(ran)} checks"); sys.exit(0)
