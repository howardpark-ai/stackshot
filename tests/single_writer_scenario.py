#!/usr/bin/env python3
"""Scenario test for tools/single_writer.py: a file written by one step (a generator) is not edited by hand in a pull request.
Fixture data only: a throwaway git repository in a scratch folder (global git config off) that holds the list `.github/single-writer-files`, a
stand-in `tools/tool_text.py` (its `check` passes when tests/tool_text.snapshot/all.json equals source.txt, as the real one passes when the snapshot is the
live text), and the script run as a subprocess with --base and --head.

Covers: an empty list or a list of comments passes; a change to an unlisted file passes; the listed file edited the way the generator writes it passes;
the listed file edited by hand (a value the generator does not write) fails, and the output names the file and the command that refreshes it; the source
changed with the file regenerated passes; the source changed with the file left as it was fails; a PR that does not touch the listed file passes even when the
file is stale on its own; a listed file deleted, renamed away, or replaced by a rename onto it from a changed file fails; a listed path no generator is
known for is a configuration error whatever the PR changes; a generator check that cannot run, crashes or times out is not a refusal (exit 2), for the real tools/tool_text.py too; the list's comments, blank lines and surrounding spaces are read; the docs written in parts: a part edited with the page regenerated passes, the page edited by hand fails, a page deleted fails; the real list of this repository
names only files with a generator and every page written in parts.

    tests/run-suite single_writer   (or python3, stdlib only)   → exit 0 / 1"""
import contextlib, importlib.util, io, os, subprocess, sys, tomllib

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
SNAPDIR = "tests/tool_text.snapshot/"
SNAP = SNAPDIR + "all.json"
LIST = ".github/single-writer-files"
FAKE_GEN = '''import sys
src = open("source.txt").read()
snap = open("tests/tool_text.snapshot/all.json").read()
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

def verdict(repo, *flags):
    git(repo, "add", "-A"); git(repo, "commit", "-q", "--allow-empty", "-m", "change")
    r = subprocess.run([sys.executable, SCRIPT, "--repo", repo, "--base", "main", "--head", "pr", *flags], env=ENV, cwd=repo, capture_output=True, timeout=120)
    return r.returncode, (r.stdout + r.stderr).decode("utf-8", "replace")

HEADER = "# the files one step writes\n\n"
LISTED = HEADER + SNAPDIR + "\n"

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
write(repo, SNAP, "by hand\n")
write(repo, "tools/tool_text.py", "raise SystemExit(1)\n")
rc, out = verdict(repo, "--static")
check("--static does not run the snapshot's check, and says on its last line that CI does",
      rc == 0 and "---" not in out and "not judged here" in out.strip().splitlines()[-1], (rc, out))

# no generator check runs under --static: each is a script of the tree being judged
for listed, script in (("docs/item-model.md", "tools/docs_parts.py"), ("stackshot.example.toml", "tools/example_toml_parts.py")):
    repo = fresh(HEADER + listed + "\n")
    ran_at = os.path.join(tmp, "ran-" + os.path.basename(script))
    write(repo, script, f"open({ran_at!r}, 'w').close()\n"); write(repo, listed, "by hand\n")
    rc, out = verdict(repo, "--static")
    last = out.strip().splitlines()[-1]
    check(f"--static does not run {script}, and names {listed} as not judged",
          rc == 0 and not os.path.exists(ran_at) and listed in last and "not judged here" in last, (rc, out))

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

repo = fresh(HEADER + "  " + SNAPDIR + "  \n# docs/other.md\n\n")
write(repo, SNAP, "by hand\n")
rc, out = verdict(repo)
check("a path with spaces around it is read, a comment line is not a path", rc == 1, (rc, out))

repo = fresh(HEADER + "docs/configuration.md\n")
write(repo, "other.txt", "y\n")
rc, out = verdict(repo)
check("a listed path no generator is known for is a configuration error", rc == 2 and "docs/configuration.md" in out and "generator" in out, (rc, out))

repo = fresh("")
os.remove(os.path.join(repo, LIST))
rc, out = verdict(repo)
check("a repository with no list file passes", rc == 0, (rc, out))

# the docs written in parts: the real tools/docs_parts.py in a throwaway repository with one split doc (docs/item-model/ and its page)
DP = os.path.join(STACK, "tools", "docs_parts.py")
PAGE = "docs/item-model.md"
def with_parts():
    repo = fresh(HEADER + PAGE + "\n")
    write(repo, "tools/docs_parts.py", open(DP, encoding="utf-8").read())
    write(repo, "docs/item-model/00-header.md", "# T\n\n"); write(repo, "docs/item-model/01-a.md", "**A** one.\n")
    write(repo, PAGE, "# T\n\n**A** one.\n")
    git(repo, "checkout", "-q", "main"); git(repo, "branch", "-q", "-D", "pr")      # the docs belong to the base: the PR starts from them
    git(repo, "add", "-A"); git(repo, "commit", "-q", "-m", "docs base"); git(repo, "checkout", "-q", "-b", "pr")
    return repo
def regen(repo):
    r = subprocess.run([sys.executable, "tools/docs_parts.py", "item-model"], cwd=repo, env=ENV, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr

repo = with_parts()
write(repo, "docs/item-model/01-a.md", "**A** two.\n"); regen(repo)
rc, out = verdict(repo)
check("a part edited and the page regenerated passes", rc == 0, (rc, out))

repo = with_parts()
write(repo, PAGE, "# T\n\n**A** by hand.\n")
rc, out = verdict(repo)
check("the generated page edited by hand fails, naming the command", rc == 1 and PAGE in out and "python3 tools/docs_parts.py" in out, (rc, out))

repo = with_parts()
write(repo, "docs/item-model/01-a.md", "**A** two.\n"); write(repo, PAGE, "# T\n\n**A** one.\n\nmore\n")
rc, out = verdict(repo)
check("a part changed and the page edited some other way fails", rc == 1, (rc, out))

repo = with_parts()
write(repo, "docs/item-model/02-b.md", "**B** new.\n"); regen(repo)
rc, out = verdict(repo)
check("a new part and the regenerated page passes", rc == 0, (rc, out))

repo = with_parts()
os.remove(os.path.join(repo, PAGE))
rc, out = verdict(repo)
check("a generated page deleted fails", rc == 1 and PAGE in out and "deleted" in out, (rc, out))

# the example config written in fragments: the real tools/example_toml_parts.py in a throwaway repository with two fragments and the file they make
EP = os.path.join(STACK, "tools", "example_toml_parts.py")
FILE = "stackshot.example.toml"
def with_fragments():
    repo = fresh(HEADER + FILE + "\n")
    write(repo, "tools/example_toml_parts.py", open(EP, encoding="utf-8").read())
    write(repo, FILE + ".d/000-header.toml", "# header\n\n"); write(repo, FILE + ".d/010-a.toml", "[a]\nx = 1\n")
    write(repo, FILE, "# header\n\n[a]\nx = 1\n")
    git(repo, "checkout", "-q", "main"); git(repo, "branch", "-q", "-D", "pr")      # the fragments belong to the base: the PR starts from them
    git(repo, "add", "-A"); git(repo, "commit", "-q", "-m", "fragments base"); git(repo, "checkout", "-q", "-b", "pr")
    return repo
def regen_fragments(repo):
    r = subprocess.run([sys.executable, "tools/example_toml_parts.py"], cwd=repo, env=ENV, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr

repo = with_fragments()
write(repo, FILE + ".d/010-a.toml", "[a]\nx = 2\n"); regen_fragments(repo)
rc, out = verdict(repo)
check("a fragment edited and the example config regenerated passes", rc == 0, (rc, out))

repo = with_fragments()
write(repo, FILE, "# header\n\n[a]\nx = 3\n")
rc, out = verdict(repo)
check("the example config edited by hand fails, naming the command", rc == 1 and FILE in out and "python3 tools/example_toml_parts.py" in out, (rc, out))

repo = with_fragments()
write(repo, FILE + ".d/020-b.toml", "\n[b]\ny = 1\n"); regen_fragments(repo)
rc, out = verdict(repo)
check("a new fragment and the regenerated example config passes", rc == 0, (rc, out))

repo = with_fragments()
os.remove(os.path.join(repo, FILE))
rc, out = verdict(repo)
check("the example config deleted fails", rc == 1 and FILE in out and "deleted" in out, (rc, out))

# a generator's check that cannot run is not a verdict: exit 2, and the file is not called edited
def with_check(body):
    repo = fresh(LISTED)
    git(repo, "checkout", "-q", "main"); write(repo, "tools/tool_text.py", body); git(repo, "commit", "-q", "-am", "a check")
    git(repo, "branch", "-q", "-f", "pr"); git(repo, "checkout", "-q", "pr")
    write(repo, SNAP, "regenerated\n")
    return repo
def unjudged(rc, out):
    return rc == 2 and "could not judge" in out and "edited, and it is not" not in out

for code in (2, 3, 127):
    rc, out = verdict(with_check(f"raise SystemExit({code})\n"))
    check(f"a generator check that exits {code} is not a refusal", unjudged(rc, out), (rc, out))
rc, out = verdict(with_check("import os, signal\nos.kill(os.getpid(), signal.SIGKILL)\n"))
check("a generator check that is killed is not a refusal", unjudged(rc, out), (rc, out))
repo = with_fragments()
write(repo, LIST, HEADER + SNAPDIR + "\n" + FILE + "\n"); write(repo, "tools/tool_text.py", "raise SystemExit(2)\n")
write(repo, SNAP, "regenerated\n"); write(repo, FILE, "# by hand\n")
rc, out = verdict(repo)
check("a hand edit is still refused beside a file that cannot be judged", rc == 1 and f"{FILE}: edited" in out and f"{SNAP}: edited" not in out, (rc, out))
repo = fresh(LISTED)
with open(os.path.join(repo, LIST), "wb") as fh: fh.write(b"\xff\n")
rc, out = verdict(repo)
check("a crash of the checker itself is not a refusal", rc == 2, (rc, out))

# the generator runs past its time: the module in-process, with every command but git timing out
spec = importlib.util.spec_from_file_location("single_writer_t", SCRIPT); swt = importlib.util.module_from_spec(spec); spec.loader.exec_module(swt)
repo = with_check("")
git(repo, "add", "-A"); git(repo, "commit", "-q", "-m", "change")
real_run = subprocess.run
def slow(cmd, **kw):
    if cmd[0] == "git": return real_run(cmd, **{**kw, "env": ENV})
    raise subprocess.TimeoutExpired(cmd, kw.get("timeout"))
buf = io.StringIO()
subprocess.run = slow
try:
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
        try: rc = swt.main(["--repo", repo, "--base", "main", "--head", "pr"])
        except BaseException as e: rc = repr(e)
finally:
    subprocess.run = real_run
check("a generator check that times out is not a refusal", unjudged(rc, buf.getvalue()), (rc, buf.getvalue()))

# the real tools/tool_text.py: `check` exits 2, not the 1 of a differing snapshot, when it cannot run (-S: no installed package is importable)
TT = os.path.join(STACK, "tools", "tool_text.py")
bare = os.path.join(tmp, "bare"); write(bare, "tools/tool_text.py", open(TT, encoding="utf-8").read())
def tool_check(**env):
    r = subprocess.run([sys.executable, "-S", os.path.join(bare, "tools", "tool_text.py"), "check"], env={**ENV, "PATH": os.path.join(bare, "bin"), **env},
                       cwd=bare, capture_output=True, text=True, timeout=120)
    return r.returncode, r.stdout + r.stderr
os.makedirs(os.path.join(bare, "bin"))
rc, out = tool_check()
check("tool_text check with no fastmcp and no uv exits 2", rc == 2 and "uv was not found" in out, (rc, out))
write(bare, "bin/uv", '#!/bin/sh\necho "error: Failed to download a package" >&2\nexit 1\n'); os.chmod(os.path.join(bare, "bin/uv"), 0o755)
rc, out = tool_check()
check("tool_text check when uv cannot build the environment exits 2, with uv's words", rc == 2 and "Failed to download" in out, (rc, out))
write(bare, "stub/fastmcp/__init__.py", "")
rc, out = tool_check(PYTHONPATH=os.path.join(bare, "stub"))
check("tool_text check that crashes reading the live text exits 2", rc == 2 and "Traceback" in out, (rc, out))

# the repository's own list: every path has a generator
spec = importlib.util.spec_from_file_location("single_writer", SCRIPT); sw = importlib.util.module_from_spec(spec); spec.loader.exec_module(sw)
real = sw.read_list(open(os.path.join(STACK, LIST), encoding="utf-8").read())
with open(os.path.join(STACK, ".github/mergequeue.toml"), "rb") as fh: queued = tomllib.load(fh)["conflict_paths"]
on_disk = sorted(SNAPDIR + f for f in os.listdir(os.path.join(STACK, SNAPDIR)))
check("the list of this repository names the tool-text snapshot", sw.SNAPSHOT == SNAPDIR and SNAPDIR in real and sorted(queued) == on_disk, (real, sorted(set(queued) ^ set(on_disk))))
dspec = importlib.util.spec_from_file_location("docs_parts", DP); dp = importlib.util.module_from_spec(dspec); dspec.loader.exec_module(dp)
check("the list of this repository names every page written in parts", all(f"docs/{n}.md" in real for n in dp.SPLIT), real)
check("the split docs single_writer knows are the ones docs_parts builds", tuple(sw.DOCS_SPLIT) == tuple(dp.SPLIT), (sw.DOCS_SPLIT, dp.SPLIT))
espec = importlib.util.spec_from_file_location("example_toml_parts", EP); etp = importlib.util.module_from_spec(espec); espec.loader.exec_module(etp)
check("the list of this repository names the example config, generated by tools/example_toml_parts.py",
      FILE in real and sw.GENERATORS[FILE][0][:2] == ["python3", "tools/example_toml_parts.py"], real)
check("the example config single_writer knows is the one example_toml_parts builds", sw.EXAMPLE_TOML == etp.TARGET, (sw.EXAMPLE_TOML, etp.TARGET))
check("every file the list of this repository names has a generator", all(p in sw.GENERATORS for p in real), real)

if fails: print(f"{len(fails)} of {len(ran)} checks failed"); sys.exit(1)
print(f"ok: single_writer, {len(ran)} checks"); sys.exit(0)
