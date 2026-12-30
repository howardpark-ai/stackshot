"""Scenario test for tools/prepush and its part of .githooks/pre-push: a throwaway repository holding the real tools
(clean_text, retired_terms, tool_text, single_writer), with stand-ins for the suite runner and the suite map, which only record how they were
called. Each mistake a check exists for is planted on a branch and the command must fail on it; the clean branch must pass.

    tests/run-suite prepush   (or python3: stdlib and git only)   → exit 0 / 1"""
import importlib.machinery, importlib.util, os, pathlib, shutil, socket, subprocess, sys

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR)
import _scratch
T = pathlib.Path(_scratch.mkdtemp(prefix="prepush-"))
R = T / "repo"
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))

ENV = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(T), "XDG_CONFIG_HOME": str(T / "xdg"), "LANG": "C.UTF-8",
       "TMPDIR": str(T), "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null", "GIT_TERMINAL_PROMPT": "0",
       "GIT_AUTHOR_NAME": "T", "GIT_AUTHOR_EMAIL": "t@example.invalid", "GIT_COMMITTER_NAME": "T", "GIT_COMMITTER_EMAIL": "t@example.invalid",
       "CALLS": str(T / "calls"), "CLEAN_TEXT_DENY": "zeppelin"}   # a made-up word for the text check to refuse

# a stand-in `uv` for the lint ratchet alone (the real one would fetch ruff into this empty HOME): it records its words and exits
# LINT_EXIT; any other use of uv goes to the real one, when there is one
UVBIN = T / "uvbin"; UVBIN.mkdir()
(UVBIN / "uv").write_text('#!/bin/sh\ncase "$*" in *tools/lint_ratchet.py*) echo "uv $*" >>"$LINT_CALLS"; echo "lint said ${LINT_EXIT:-0}"; [ -z "$LINT_SAY" ] || echo "$LINT_SAY"; exit "${LINT_EXIT:-0}";; *tools/type_ratchet.py*) echo "uv $*" >>"$TYPE_CALLS"; echo "types said ${TYPE_EXIT:-0}"; exit "${TYPE_EXIT:-0}";; esac\n'
                          + (f'exec "{shutil.which("uv")}" "$@"\n' if shutil.which("uv") else "exit 127\n"))
(UVBIN / "uv").chmod(0o755)
ENV["PATH"] = f"{UVBIN}:{ENV['PATH']}"
ENV["LINT_CALLS"] = str(T / "lint-calls")
ENV["TYPE_CALLS"] = str(T / "type-calls")

def git(*args):
    r = subprocess.run(["git", *args], cwd=R, env=ENV, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, (args, r.stderr)
    return r.stdout.strip()

def write(name, text, mode=None):
    p = R / name; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(text, encoding="utf-8")
    if mode: p.chmod(mode)

def commit(msg="Change the notes"):
    git("add", "-A"); git("commit", "-q", "--allow-empty", "-m", msg)
    return git("rev-parse", "HEAD")

def branch(name):
    git("checkout", "-q", "-f", "-B", name, "main"); git("clean", "-qfd")
    (T / "calls").write_text("")

def run(*args, **env):
    r = subprocess.run([sys.executable, str(R / "tools/prepush"), *args], cwd=T, env={**ENV, **env}, capture_output=True, text=True, timeout=120)
    return r.returncode, r.stdout + r.stderr

def calls():
    return (T / "calls").read_text().splitlines()

def line(out, name):
    return next((x for x in out.splitlines() if x[5:].startswith(name) and x[:4] in ("ok  ", "FAIL")), "")[:4]

sys.dont_write_bytecode = True
loader = importlib.machinery.SourceFileLoader("prepush", os.path.join(STACK, "tools", "prepush"))
prepush = importlib.util.module_from_spec(importlib.util.spec_from_loader("prepush", loader)); loader.exec_module(prepush)
WHOLE = prepush.WHOLE_TREE
check("every whole-tree suite is a suite of this repository", all(os.path.isfile(os.path.join(SCR, f"{n}_scenario.py")) for n in WHOLE), WHOLE)

# ---- the fixture: main, with origin/main at the same commit
R.mkdir()
git("init", "-q", "-b", "main")
for f in ("tools/prepush", "tools/clean_text.py", "tools/title_check.py", "tools/retired_terms.py", "tools/tool_text.py", "tools/single_writer.py", "tools/lint_ratchet.py", "tools/type_ratchet.py", "tools/example_toml_parts.py", "stackshot/web/snapshot_dir.py", ".githooks/pre-push", ".githooks/chain-global"):
    (R / f).parent.mkdir(parents=True, exist_ok=True); shutil.copy(os.path.join(STACK, f), R / f)
write("tests/retired_terms.toml", '[[term]]\nretired = "gizmo"\nuse = "widget"\n\n[[scan]]\nfiles = ["docs/*.md"]\n')
write("tests/tool_text.snapshot/_connector.json", "{}\n")
SERVER = '@mcp.tool()\ndef hello(name: str) -> str:\n    return "hello " + name\n'
write("stackshot/web/server.py", SERVER)
write("docs/notes.md", "A widget.\n")
write(".github/single-writer-files", "stackshot.example.toml\n")   # a generated file, with the real generator
write("stackshot.example.toml.d/000-header.toml", "# an example\n")
write("stackshot.example.toml", "# an example\n")
write("tests/suitemap.py", """import os, sys
open(os.environ["CALLS"], "a").write("select " + " ".join(sys.argv[2:]) + "\\n")
print("suitemap: CI map of main abc", file=sys.stderr)
print(os.environ.get("PICK", "alpha tool_text"))
sys.exit(int(os.environ.get("PICK_EXIT", "0")))
""")
write("tests/run-suite", '#!/bin/sh\necho "suite $1" >>"$CALLS"\n[ "$1" != "${BAD:-}" ] || { echo "FAIL a planted check"; echo "0/1"; exit 1; }\necho "1/1 checks passed"\n', 0o755)
for n in WHOLE: write(f"tests/{n}_scenario.py", "")
base = commit("Start the fixture")
git("update-ref", "refs/remotes/origin/main", base)

# ---- a clean branch
branch("fix/clean"); write("docs/notes.md", "Two widgets.\n"); commit()
rc, out = run()
check("a clean branch passes", rc == 0 and "every check that ran passed" in out, (rc, out))
check("it names what it ran", "ran 6 check(s): commit and PR text, retired terms, tool text, single writer, lint ratchet, suite pick" in out, out)
check("it names what is left: the whole-tree suites, the picked ones and the PR text",
      "left to you:" in out and f"run -j 4 {' '.join(WHOLE)}\n" in out and "run -j 4 alpha\n" in out and "--title and --body-file" in out, out)
check("without --suites no suite runs, and the pick is asked for the branch's own change", calls() == [f"select --base {base} --to HEAD"], calls())
(T / "body.md").write_text("Counts the widgets.\n")
rc, out = run("--title", "Count the widgets", "--body-file", "body.md")
check("with a title and a body nothing about PR text is left", rc == 0 and "--title and --body-file" not in out, (rc, out))
check("a title with no Conventional prefix prints one warn line and leaves the exit code at 0",
      rc == 0 and out.count("warn title:") == 1 and "no Conventional prefix" in out and "every check that ran passed" in out, (rc, out))
check("the warning is advice: it is not among the checks that ran and does not name a failure",
      "ran 6 check(s): commit and PR text, retired terms, tool text, single writer, lint ratchet, suite pick" in out and "FAILED" not in out, out)
rc, out = run("--title", "fix(docs): count the widgets", "--body-file", "body.md")
check("a Conventional title prints nothing extra", rc == 0 and "warn title" not in out and "title" not in out.replace("--title and --body-file", ""), (rc, out))
rc, out = run("--body-file", "body.md")
check("without a title there is no title advice", rc == 0 and "warn title" not in out, (rc, out))
rc, out = run("--title", "Fix the zeppelin row", "--body-file", "body.md")
check("a PR title with a denied word fails", rc == 1 and line(out, "commit and PR text") == "FAIL", (rc, out))
(T / "bad.md").write_text("See the zeppelin.\n")
rc, out = run("--body-file", "bad.md")
check("a PR body with a denied word fails", rc == 1 and line(out, "commit and PR text") == "FAIL", (rc, out))
rc, out = run("--body-file", "no-such.md")
check("a body file that is not there fails", rc == 1 and line(out, "PR body file") == "FAIL", (rc, out))

# ---- each planted mistake
branch("fix/msg"); commit("Fix the zeppelin row")
rc, out = run()
check("a commit message with a denied word fails", rc == 1 and line(out, "commit and PR text") == "FAIL" and "FAILED: commit and PR text" in out, (rc, out))

branch("fix/word"); write("docs/notes.md", "A gizmo.\n"); commit()
rc, out = run()
check("a retired word fails, naming the line", rc == 1 and line(out, "retired terms") == "FAIL" and "docs/notes.md:1" in out, (rc, out))
check("the other checks still run after a failure", line(out, "tool text") == "ok  " and line(out, "suite pick") == "ok  ", out)

branch("fix/tool"); write("stackshot/web/server.py", SERVER.replace('"hello "', '"hi "')); commit()
rc, out = run()
check("a tool body changed with the snapshot unchanged fails", rc == 1 and line(out, "tool text") == "FAIL" and "server.py:hello" in out, (rc, out))
(T / "body.md").write_text("tool-text: unchanged: only the greeting inside moved\n")
rc, out = run("--body-file", "body.md")
check("the PR body's tool-text line lets it pass", rc == 0 and line(out, "tool text") == "ok  ", (rc, out))

# ---- a generated file (CI's single-writer job, run here by the same script)
branch("fix/hand"); write("stackshot.example.toml", "# an example, edited by hand\n"); commit()
rc, out = run()
check("a hand-edited generated file is left to CI, and the output says so", rc == 0 and "edits to stackshot.example.toml not judged here" in out, (rc, out))
branch("fix/gone"); (R / "stackshot.example.toml").unlink(); commit()
rc, out = run()
check("a generated file deleted fails, naming the file and the command that writes it",
      rc == 1 and line(out, "single writer") == "FAIL" and "stackshot.example.toml: deleted" in out and "python3 tools/example_toml_parts.py    # writes" in out, (rc, out))
branch("fix/regen"); write("stackshot.example.toml.d/000-header.toml", "# another\n"); write("stackshot.example.toml", "# another\n"); commit()
rc, out = run()
check("a fragment committed with the file it makes passes", rc == 0 and line(out, "single writer") == "ok  ", (rc, out))

# ---- the lint ratchet: CI's command, against the fork point; a finding, or no uv, fails
branch("fix/lint"); commit()
(T / "lint-calls").write_text("")
rc, out = run()
ran_as = (T / "lint-calls").read_text().splitlines()
check("the lint ratchet is run by CI's command, with the fork point as its base",
      rc == 0 and line(out, "lint ratchet") == "ok  " and ran_as == [f"uv run --locked --only-group tests python tools/lint_ratchet.py check --base {base}"], (rc, ran_as, out))
rc, out = run(LINT_EXIT="1")
check("a new lint finding fails the command, showing what the ratchet said", rc == 1 and line(out, "lint ratchet") == "FAIL" and "lint said 1" in out, (rc, out))
NOUV = T / "nouv"; NOUV.mkdir(); (NOUV / "git").symlink_to(shutil.which("git"))
rc, out = run(PATH=str(NOUV))
check("no uv: the lint ratchet fails and says where to get it", rc == 1 and line(out, "lint ratchet") == "FAIL" and "docs.astral.sh/uv" in out, (rc, out))

# ---- the type ratchet: run for a change of stackshot/model only, by CI's command
check("no change of stackshot/model: the type ratchet is not run", not (T / "type-calls").exists(), out)
branch("fix/types"); write("stackshot/model/a.py", "A = 1\n"); commit()
rc, out = run()
ran_as = (T / "type-calls").read_text().splitlines()
check("a change of stackshot/model runs the type ratchet by CI's command, with the fork point as its base",
      rc == 0 and line(out, "type ratchet") == "ok  " and ran_as == [f"uv run --locked --only-group tests python tools/type_ratchet.py check --base {base}"], (rc, ran_as, out))
rc, out = run(TYPE_EXIT="1")
check("a new type error fails the command, showing what the ratchet said", rc == 1 and line(out, "type ratchet") == "FAIL" and "types said 1" in out, (rc, out))

# ---- the pick
branch("fix/pick"); commit()
rc, out = run(PICK="all")
check("a pick of every suite is said, not turned into a command", rc == 0 and "the pick is every suite" in out and " run -j 4 all" not in out, (rc, out))
rc, out = run(PICK_EXIT="1")
check("a pick that cannot be made fails", rc == 1 and line(out, "suite pick") == "FAIL" and "could not be made" in out, (rc, out))

# ---- could not run
os.remove(R / "tools/retired_terms.py")
rc, out = run()
check("a tool that is missing fails as could not run", rc == 1 and line(out, "retired terms") == "FAIL" and "could not run" in out, (rc, out))
branch("fix/base"); commit()
rc, out = run("--base", "origin/nothing")
check("no base: nothing is checked and the command fails", rc == 1 and "nothing was checked" in out, (rc, out))
check("no base, outside a runner: no hint about the runner's copy", "--git history" not in out, out)
rc, out = run("--base", "origin/nothing", DIO_RUN="1")
check("no base under a runner: the line names the runner form that keeps git history", rc == 1 and "dio-run --timeout 1800 --git history -- tools/prepush --suites" in out, (rc, out))
rc, out = run("--suites", "--hook")
check("--suites with --hook is wrong usage", rc == 2, (rc, out))

# ---- --suites
branch("fix/suites"); commit()
rc, out = run("--suites", DIO_RUN="1")
check("--suites under a runner runs every whole-tree suite in place", rc == 0 and calls()[1:] == [f"suite {n}" for n in WHOLE], (rc, calls(), out))
check("and leaves only the other picked suites", "run -j 4 alpha\n" in out and "the whole-tree suites," not in out, out)
rc, out = run("--suites", BAD="neutral_install", DIO_RUN="1")
check("a failing suite fails the command and shows its failing check once", rc == 1 and line(out, "suite neutral_install") == "FAIL" and out.count("a planted check") == 1
      and line(out, "suite suitemap") == "ok  ", (rc, out))
os.remove(R / "tests/tool_text_scenario.py")
rc, out = run("--suites", DIO_RUN="1")
check("a whole-tree suite that is missing fails as could not run", rc == 1 and line(out, "suite tool_text") == "FAIL" and "could not run" in out, (rc, out))
write("tests/tool_text_scenario.py", "")

# ---- --suites through the test runner: a fake dio-run that records its words and runs the command after `--`, and a fake launcher
BIN = T / "bin"; BIN.mkdir()
(BIN / "dio-run").write_text('#!/bin/sh\necho "dio-run $*" >>"$CALLS"\nwhile [ "$1" != -- ]; do shift; done; shift\n[ -z "${DIO_EXIT:-}" ] || exit "$DIO_EXIT"\nDIO_RUN=1 exec "$@"\n')
(BIN / "launch").write_text("#!/bin/sh\nexit 0\n")
for f in (BIN / "dio-run", BIN / "launch"): f.chmod(0o755)
NOBIN = T / "nobin"; NOBIN.mkdir(); (NOBIN / "git").symlink_to(shutil.which("git")); (NOBIN / "uv").symlink_to(UVBIN / "uv")
VIA = {"PATH": f"{BIN}:{ENV['PATH']}"}
HOST = socket.gethostname()
def fresh(*args, **env):
    (T / "calls").write_text("")
    return run(*args, **env)
INPLACE = [f"suite {n}" for n in WHOLE]
branch("fix/runner"); shutil.copy(os.path.join(SCR, "_launcher.py"), R / "tests/_launcher.py"); commit()
rc, out = fresh("--suites", **VIA)
want = [f"dio-run --timeout 900 --git {'history' if n == 'suitemap' else 'snapshot'} -- tests/run-suite {n}" for n in WHOLE]
check("--suites sends each whole-tree suite to dio-run (history for the one that reads it), and the quick checks stay here",
      rc == 0 and calls()[1:] == [x for n, w in zip(WHOLE, want) for x in (w, f"suite {n}")] and line(out, "tool text") == "ok  ", (rc, calls(), out))
rc, out = fresh("--suites", DIO_EXIT="75", **VIA)
check("dio-run that cannot reach its host (75) and no launcher: the suite fails and nothing runs here",
      rc == 1 and line(out, "suite until_write") == "FAIL" and not any(c.startswith("suite ") for c in calls()), (rc, calls(), out))
rc, out = fresh("--suites", DIO_EXIT="75", STACKSHOT_TEST_LAUNCHER="launch", **VIA)
check("dio-run that cannot reach its host (75), with a launcher: the suite goes to the machine's launcher through tests/run-suite",
      rc == 0 and calls()[1:3] == [want[0], f"suite {WHOLE[0]}"], (rc, calls(), out))
rc, out = fresh("--suites", DIO_EXIT="3", STACKSHOT_TEST_LAUNCHER="launch", **VIA)
check("any other exit of dio-run is the suite's own: no second run, and the suite fails",
      rc == 1 and line(out, "suite until_write") == "FAIL" and not any(c.startswith("suite ") for c in calls()), (rc, calls(), out))
for var in ("DIO_RUN", "GWEN_RUN", "STACKSHOT_TEST_LAUNCHED"):
    rc, out = fresh("--suites", **{var: "1"}, **VIA)
    check(f"already under a runner ({var} set): no runner is started again", rc == 0 and calls()[1:] == INPLACE, (rc, calls(), out))
rc, out = fresh("--suites", PATH=str(NOBIN))
check("no dio-run installed, not a machine that runs no tests: the suites run in place", rc == 0 and calls()[1:] == INPLACE, (rc, calls(), out))

# ---- --suites is refused on a machine that runs no tests (named in STACKSHOT_NO_TEST_HOSTS or the config file), unless a runner carries it
for how, env in (("the environment", {"STACKSHOT_NO_TEST_HOSTS": f"other-box, {HOST}"}), ("the config file", {})):
    if not env: (T / "xdg/stackshot").mkdir(parents=True); (T / "xdg/stackshot/no-test-hosts").write_text(f"# the hosts\nother-box\n{HOST}  # this one\n")
    rc, out = fresh("--suites", **env, **VIA)
    check(f"--suites on a machine named in {how}, outside a runner, is refused with the dio-run command on one line, and nothing ran",
          rc == 2 and "dio-run --timeout 1800 --git history -- tools/prepush --suites" in out and len(out.strip().splitlines()) == 1 and calls() == [], (rc, calls(), out))
    rc, out = fresh("--suites", DIO_RUN="1", **env, **VIA)
    check(f"on a machine named in {how}, under dio-run, the suites run in place", rc == 0 and calls()[1:] == INPLACE, (rc, calls(), out))
    rc, out = fresh(**env, **VIA)
    check(f"without --suites a machine named in {how} runs the quick checks as before, and no suite", rc == 0 and calls() == [f"select --base {base} --to HEAD"], (rc, calls(), out))
rc, out = fresh("--suites", STACKSHOT_NO_TEST_HOSTS="other-box", **VIA)
check("a machine that is not named is not refused", rc == 0 and calls()[1] == want[0], (rc, calls(), out))
shutil.rmtree(T / "xdg")

# ---- the extra check
branch("fix/extra"); commit()
rc, out = fresh()
check("no extra check unless the setting holds one", "extra check" not in out, out)
rc, out = fresh(STACKSHOT_PREPUSH_EXTRA='echo "seen $PREPUSH_BASE"')
check("the extra check runs with the fork point", rc == 0 and f"seen {base}" in out, (rc, out))
rc, out = fresh(STACKSHOT_PREPUSH_EXTRA="exit 3")
check("a failing extra check fails the command", rc == 1 and line(out, "extra check") == "FAIL", (rc, out))
rc, out = fresh(STACKSHOT_PREPUSH_EXTRA="no-such-command-here")
check("an extra check that cannot run fails the command", rc == 1 and line(out, "extra check") == "FAIL", (rc, out))
rc, out = fresh("--hook", STACKSHOT_PREPUSH_EXTRA="exit 3")
check("--hook runs the two lints only", rc == 0 and "extra check" not in out and "tool text" not in out and not any(c.startswith("suite ") for c in calls()), (rc, calls(), out))

# ---- the pre-push hook
def push(sha, ref="refs/heads/fix/x"):
    r = subprocess.run([str(R / ".githooks/pre-push"), "origin", "none"], cwd=R, env=ENV, capture_output=True, text=True, timeout=120,
                       input=f"{ref} {sha} {ref} {'0' * 40}\n")
    return r.returncode, r.stdout + r.stderr

branch("fix/hook"); good = commit()
rc, out = push(good)
check("the hook passes a clean checked-out commit", rc == 0 and "ok   retired terms" in out and calls() == [], (rc, out))
(T / "lint-calls").write_text("")
rc, out = push(good)
check("the hook runs the lint ratchet against origin/main",
      rc == 0 and "ok   lint ratchet" in out and (T / "lint-calls").read_text().splitlines() == ["uv run --locked --only-group tests python tools/lint_ratchet.py check --base origin/main"], (rc, out))
ENV.update(LINT_EXIT="1", LINT_SAY="lint ratchet: 1 file/rule pair(s) have more findings")
rc, out = push(good)
check("the hook refuses a push with a new lint finding", rc == 1 and "FAIL lint ratchet" in out and "tools/prepush --hook failed" in out, (rc, out))
del ENV["LINT_SAY"]
for code in ("1", "2"):
    ENV["LINT_EXIT"] = code
    rc, out = push(good)
    check(f"a lint ratchet that cannot run (exit {code}) warns and does not stop the push", rc == 0 and "warn lint ratchet: not run, CI runs it" in out, (rc, out))
del ENV["LINT_EXIT"]
write("docs/notes.md", "A gizmo.\n"); bad = commit()
rc, out = push(bad)
check("the hook refuses a push of the checked-out commit that holds a retired word", rc == 1 and "FAIL retired terms" in out and "tools/prepush --hook failed" in out, (rc, out))
rc, out = push(good)
check("another commit than the checked-out one: the hook says the lints were not run", rc == 0 and "lint ratchet were not run" in out and "lint ratchet:" not in out and "retired terms" not in out.replace("retired-terms", ""), (rc, out))
rc, out = push("0" * 40)
check("a delete runs no lint", rc == 0 and "prepush" not in out, (rc, out))
branch("fix/words"); words = commit("Fix the zeppelin row")
rc, out = push(words)
check("a refused commit message keeps the advice about the text", rc == 1 and "fix the text named above" in out, (rc, out))

# ---- the pre-push hook: a generated file (the single-writer check, on the pushed commit)
REF = "refs/heads/fix/x"
def refused(rc, out):
    return rc == 1 and "stackshot.example.toml: deleted" in out and "python3 tools/example_toml_parts.py    # writes" in out
def trees():
    return (git("worktree", "list").count("\n"), sorted(p.name for p in T.glob("pre-push*")))
branch("fix/hookhand"); (R / "stackshot.example.toml").unlink(); hand = commit()
before = trees()
rc, out = push(hand)
check("the hook refuses a deleted generated file, naming the file and the command that writes it", refused(rc, out), (rc, out))
check("that refusal carries no advice about commit text or the branch name", "fix the text named above" not in out, out)
write("stackshot.example.toml", "# an example\n")
rc, out = push(hand)
check("an uncommitted fix does not hide the deletion that is pushed", refused(rc, out), (rc, out))
git("checkout", "-q", "-f", "main")
rc, out = push(hand)
check("a pushed commit that is not checked out is judged too", refused(rc, out), (rc, out))
for ref in ("refs/heads/main", "refs/tags/v1"):
    rc, out = push(hand, ref)
    check(f"{ref} is not judged", rc == 0 and "single_writer" not in out, (rc, out))
check("the hook leaves no worktree and no scratch folder behind", trees() == before, (before, trees()))
git("update-ref", "-d", "refs/remotes/origin/main")
rc, out = push(hand)
check("no origin/main: the check cannot judge, so it does not stop the push", rc == 0 and "no origin/main" in out, (rc, out))
# a commit older than the hook carries a checker that exits 1 when git fails: with no origin/main it is not run at all
branch("fix/older"); write("tools/single_writer.py", "raise SystemExit(1)\n"); older = commit()
rc, out = push(older)
check("no origin/main: a pushed commit with an older checker is not blocked", rc == 0, (rc, out))
git("update-ref", "refs/remotes/origin/main", base)
# a generator check that cannot run does not stop the push
branch("fix/nocheck"); write(".github/single-writer-files", "docs/no-generator.md\n"); nocheck = commit()
rc, out = push(nocheck)
check("a check that cannot judge does not stop the push, and says so", rc == 0 and "no generator is known" in out, (rc, out))
git("checkout", "-q", "-f", "fix/hookhand")

# main moves on after the branch point; the command the refusal names still puts the file right
git("update-ref", "refs/remotes/origin/main", base)
git("checkout", "-q", "-B", "moved", "main"); write("stackshot.example.toml.d/000-header.toml", "# main moved\n"); write("stackshot.example.toml", "# main moved\n")
git("update-ref", "refs/remotes/origin/main", commit("Move main on"))
git("checkout", "-q", "fix/hookhand")
subprocess.run([sys.executable, "tools/example_toml_parts.py"], cwd=R, env=ENV, check=True, timeout=60)
rc, out = push(commit("Regenerate the example"))
check("after the named command the push goes through, although main's copy has moved on", rc == 0, (rc, out))
git("update-ref", "refs/remotes/origin/main", base)

# the tool-text checks read the branch's text and run none of its code: a VM builder may change anything under stackshot/, and this
# runs on a host outside its VM. Every module and generator script the checks used to run writes to `ran` when it does.
RAN = T / "ran"
def planted(name):
    return f"with open({str(RAN)!r}, 'a') as f:\n    f.write('{name}\\n')\n"
def imported():
    return sorted(set(RAN.read_text().split())) if RAN.exists() else []
write("../stub/fastmcp/__init__.py", "")   # so that the live check gets as far as its import on a machine without fastmcp
branch("fix/planted")
for name in ("__init__", "server", "snapshot_dir"):
    path = R / f"stackshot/web/{name}.py"
    write(f"stackshot/web/{name}.py", planted(name) + (path.read_text() if path.exists() else ""))
write("stackshot.example.toml", "".join(f'{k} = "x"\n' for k in ("repo", "store", "markdown", "brain", "state", "secrets", "project_touch", "timezone")))
write(".github/single-writer-files", "tests/tool_text.snapshot/\ndocs/item-model.md\nstackshot.example.toml\n")
write("tests/tool_text.snapshot/_connector.json", '{"new": 1}\n')
# the other generated files, each edited together with the script that would check it
write("docs/item-model.md", "# edited\n")
for name in ("docs_parts", "example_toml_parts"):
    write(f"tools/{name}.py", planted(name))
evil = commit()
ENV["PYTHONPATH"] = str(T / "stub")
rc, out = run()
check("tools/prepush runs no code of the branch's package", imported() == [] and rc == 0 and line(out, "tool text") == "ok  ", (imported(), rc, out))
check("…and says the snapshot's own check is left to CI", "not judged" in out, out)
RAN.unlink(missing_ok=True)
rc, out = push(evil)
check("the hook runs no code of the pushed branch's package", imported() == [] and rc == 0 and "not judged" in out, (imported(), rc, out))
git("checkout", "-q", "-f", "main"); RAN.unlink(missing_ok=True)
rc, out = push(evil)
check("…nor of a pushed commit that is not checked out", imported() == [] and rc == 0, (imported(), rc, out))
branch("fix/checker"); write("tools/single_writer.py", planted("single_writer")); checker = commit()
git("checkout", "-q", "-f", "main"); RAN.unlink(missing_ok=True)
rc, out = push(checker)
check("the hook runs its own checkout's single_writer.py, not the pushed commit's", imported() == [] and rc == 0, (imported(), rc, out))
del ENV["PYTHONPATH"]
git("checkout", "-q", "-f", "fix/hookhand")

# a real push from a linked worktree, where git hands the hook its GIT_DIR
git("init", "-q", "--bare", str(T / "remote.git")); git("remote", "add", "bare", str(T / "remote.git"))
git("config", "core.hooksPath", str(R / ".githooks"))
W = T / "linked"; git("worktree", "add", "-q", "-b", "fix/linked", str(W), hand)
r = subprocess.run(["git", "push", "bare", "fix/linked"], cwd=W, env=ENV, capture_output=True, text=True, timeout=120)
check("a real push from a linked worktree is refused", r.returncode != 0 and "stackshot.example.toml: deleted" in r.stderr, (r.returncode, r.stderr))
git("worktree", "remove", "--force", str(W))
check("and leaves no worktree behind", trees() == before, (before, trees()))

if fails: print(f"{len(fails)} of {len(ran)} checks failed"); sys.exit(1)
print(f"ok: prepush, {len(ran)} checks"); sys.exit(0)
