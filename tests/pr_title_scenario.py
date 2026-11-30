"""Scenario test for tools/title_check.py, the advisory check of a pull request title: which titles are Conventional, what each means
for a 0.x release, that the output never carries the title and that no title makes the tool fail. It also reads the workflow step
that runs it. The tool is run as a process, the way CI and tools/prepush run it.

    tests/run-suite pr_title   (or python3: stdlib only)   → exit 0 / 1"""
import importlib.util, os, subprocess, sys

SCR = os.path.dirname(os.path.abspath(__file__)); STACK = os.path.dirname(SCR)
sys.path.insert(0, SCR)
import _scratch
TOOL = os.path.join(STACK, "tools", "title_check.py")
fails = []; ran = []
def check(name, cond, got=None):
    ran.append(name)
    if not cond: fails.append(name); print(f"FAIL {name}" + (f": {str(got)[:900]}" if got is not None else ""))

sys.dont_write_bytecode = True
spec = importlib.util.spec_from_file_location("title_check", TOOL); tc = importlib.util.module_from_spec(spec); spec.loader.exec_module(tc)

# (title, kind, breaking, bump): the table that the version job mirrors
TABLE = [
    ("feat: add the card", "releasable", False, "patch"),
    ("feat(ui): add the card", "releasable", False, "patch"),
    ("fix(web/routes): wrap the row", "releasable", False, "patch"),
    ("perf(core): cache the read", "releasable", False, "patch"),
    ("refactor: split the module", "releasable", False, "patch"),
    ("build(deps): bump a pin", "releasable", False, "patch"),
    ("revert: put the card back", "releasable", False, "patch"),
    ("feat!: drop the old card", "releasable", True, "minor"),
    ("feat(api)!: drop the old card", "releasable", True, "minor"),
    ("docs!: rewrite the guide", "quiet", True, "minor"),
    ("docs: explain the card", "quiet", False, "none"),
    ("test(ui): cover the card", "quiet", False, "none"),
    ("chore: tidy", "quiet", False, "none"),
    ("ci: pin a runner", "quiet", False, "none"),
    ("style: format", "quiet", False, "none"),
    ("fix(a.b_c-d/e1): dotted scope", "releasable", False, "patch"),
    ("Fix: capital type", "untyped", False, "patch"),
    ("FEAT: upper case type", "untyped", False, "patch"),
    ("feat(UI): capital scope", "untyped", False, "patch"),
    ("feat(): empty scope", "untyped", False, "patch"),
    ("feat:no space", "untyped", False, "patch"),
    ("feat: ", "untyped", False, "patch"),
    ("feat", "untyped", False, "patch"),
    ("feature: not a type", "untyped", False, "patch"),
    ("feat !: space before the bang", "untyped", False, "patch"),
    ("feat(x)!!: two bangs", "untyped", False, "patch"),
    ("Add the card", "untyped", False, "patch"),
    ("Merge remote-tracking branch 'origin/main' into fix/x", "untyped", False, "patch"),
    ("Merge pull request #5 from a/b", "untyped", False, "patch"),
    ("", "untyped", False, "patch"),
    (" feat: leading space", "untyped", False, "patch"),
    ("x" * 100000, "untyped", False, "patch"),
    ("fix: " + "x" * 100000, "releasable", False, "patch"),
]
for title, kind, breaking, bump in TABLE:
    shown = repr(title if len(title) < 60 else title[:20] + "...")
    got = tc.classify(title)
    check(f"{shown} is {kind}{', breaking' if breaking else ''}", got == (kind, breaking), got)
    check(f"{shown} bumps {bump}", tc.bump(kind, breaking) == bump, tc.bump(kind, breaking))
check("the types are the worker rule's list: eleven, releasable and quiet disjoint",
      len(tc.TYPES) == 11 and not set(tc.RELEASABLE) & set(tc.QUIET) and set(tc.QUIET) == {"docs", "test", "chore", "ci", "style"}, tc.TYPES)

def run(*args, env=None, cwd=None):
    e = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "LANG": "C.UTF-8", **(env or {})}
    r = subprocess.run([sys.executable, "-B", TOOL, *args], cwd=cwd, env=e, capture_output=True, text=True, timeout=60)
    return r.returncode, r.stdout, r.stderr

# ---- the process: one line, exit 0, whatever the title
rc, out, err = run("--title", "feat(ui)!: drop the old card")
check("a breaking title prints one ok line naming type and bump", rc == 0 and out == "ok title: feat (releasable), breaking: bumps minor while the version is 0.x\n" and not err, (rc, out, err))
rc, out, err = run("--title", "docs: explain")
check("a quiet title says it makes no release", rc == 0 and out.startswith("ok title: docs (quiet): bumps none"), (rc, out))
rc, out, err = run("--title", "Add the card")
check("an untyped title prints one warn line", rc == 0 and out.startswith("warn title: no Conventional prefix") and out.count("\n") == 1, (rc, out))
check("the warn line names the types and the 0.x patch", all(t in out for t in tc.TYPES) and "patch release" in out, out)
rc, out, err = run("--title", "")
check("an empty title warns and exits 0", rc == 0 and out.startswith("warn title:"), (rc, out, err))
rc, out, err = run("--title", "fix: y" * 20000)
check("a very long title exits 0 with one line", rc == 0 and out.count("\n") == 1, (rc, len(out)))

# ---- the workflow annotation: a warning for a bad title, nothing for a good one, never the title itself
rc, out, err = run("--title", "Add the card", "--github")
check("--github prints a warning command with a fixed text", rc == 0 and out.startswith("::warning title=PR title::no Conventional prefix") and out.count("\n") == 1, (rc, out))
rc, out, err = run("--title", "fix(x): y", "--github")
check("--github prints nothing for a Conventional title", rc == 0 and out == "" and not err, (rc, out, err))
hostile = "::error::pwned%0A$(touch pwned) `touch pwned2` ; touch pwned3 \" ' \\ \n::warning::second line"
T = _scratch.mkdtemp(prefix="title-check-")
rc, out, err = run("--github", "--from-env", env={"PR_TITLE": hostile}, cwd=T)
check("a title of shell and workflow-command text is read from the environment as data: no file made, not echoed",
      rc == 0 and os.listdir(T) == [] and "pwned" not in out and "second line" not in out and out.count("\n") == 1 and out.startswith("::warning title=PR title::"),
      (rc, out, os.listdir(T)))
rc, out, err = run("--from-env", env={"PR_TITLE": "fix(x): y"}, cwd=T)
check("--from-env reads PR_TITLE", rc == 0 and out.startswith("ok title: fix"), (rc, out))
rc, out, err = run("--from-env", env={}, cwd=T)
check("--from-env with no PR_TITLE reads an empty title and warns", rc == 0 and out.startswith("warn title:"), (rc, out))
check("the titles in this table never reach the output", all(t[:12] not in run("--title", t)[1] for t, *_ in TABLE if len(t) > 12 and t.strip() and t != "x" * 100000
                                                                 and not t.startswith("fix: x")), "echoed")

# ---- wrong usage is the only non-zero exit
rc, out, err = run()
check("no title is wrong usage, exit 2", rc == 2, (rc, out, err))
rc, out, err = run("--title", "a", "--from-env")
check("both sources is wrong usage, exit 2", rc == 2, (rc, out, err))

# ---- the workflow step
wf = open(os.path.join(STACK, ".github", "workflows", "clean-text.yml"), encoding="utf-8").read()
i = wf.find("title prefix (advisory")
step = wf[i:] if i >= 0 else ""
check("the workflow has the advisory title step, after the text check", i > wf.find("tools/clean_text.py --from-env") > 0, i)
check("the step runs the tool on PR_TITLE from the environment and never fails the job",
      "python3 tools/title_check.py --from-env --github" in step and "continue-on-error: true" in step, step)
check("the step runs on a pull request only, and after a failed text check", "github.event_name == 'pull_request'" in step and "!cancelled()" in step, step)
check("no event value is written into the shell text of the step", "${{" not in step.split("run:")[1], step)

if fails: print(f"{len(fails)} of {len(ran)} checks failed"); sys.exit(1)
print(f"ok: pr_title, {len(ran)} checks"); sys.exit(0)
